"""The server-side cart: one open cart per user, one restaurant per cart, every rule checked on every write."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..catalog import Catalog, Dish, eta_minutes
from ..db import Cart, CartItem, Confirmation, Group, User, insert_into
from ..errors import TwiggyError
from ..policy import ALLERGEN_LABEL, DIET_LABEL, limits_for
from ..schemas import SessionConstraints
from ..util import format_inr, random_id
from .users import outstanding, to_profile, withdraw_confirmations

if TYPE_CHECKING:
    from .context import Context

MAX_QTY = 50
# dish_id -> quantity, in the order the dishes were added.
Lines = dict[str, int]


def cart_lines(s: Session, cart_id: str) -> Lines:
    rows = s.execute(select(CartItem.dish_id, CartItem.quantity).where(CartItem.cart_id == cart_id).order_by(CartItem.position))
    return {dish_id: quantity for dish_id, quantity in rows}


def lock_cart(s: Session, user_id: str) -> tuple[User, Cart, bool]:
    """The user, their open cart and whether it is shared. Other edits of the cart wait until this transaction ends."""
    shared = select(Group.id).where(Group.cart_id == Cart.id).exists()
    query = (
        select(User, Cart, shared).join(Cart, (Cart.user_id == User.id) & (Cart.status == "open")).where(User.id == user_id)
        .with_for_update(of=Cart).execution_options(populate_existing=True)
    )
    row = s.execute(query).first()
    if not row:
        try:
            # Does nothing when another request has just created it.
            s.execute(insert_into(s, Cart).values(id=random_id("crt_"), user_id=user_id, version=0, status="open").on_conflict_do_nothing())
        except IntegrityError:
            raise TwiggyError("UNAUTHENTICATED", "Please sign in again.") from None
        row = s.execute(query).one()
    return row[0], row[1], row[2]


def locked_lines(s: Session, cart: Cart) -> tuple[Lines, bool]:
    """What is in a locked cart, and whether a preview of it is still waiting for approval."""
    waiting = select(Confirmation.id).where(Confirmation.user_id == cart.user_id, outstanding()).exists()
    rows = s.execute(
        select(CartItem.dish_id, CartItem.quantity, waiting).select_from(Cart).outerjoin(CartItem, CartItem.cart_id == Cart.id)
        .where(Cart.id == cart.id).order_by(CartItem.position)
    ).all()
    return {dish_id: quantity for dish_id, quantity, _ in rows if dish_id}, rows[0][2]


def write_cart(s: Session, cart: Cart, restaurant_id: str | None, lines: Lines, before: Lines | None = None, previewed: bool = True) -> None:
    """Sets the contents, bumps the version and withdraws outstanding confirmations. The caller holds the lock.

    `before` and `previewed` come from locked_lines and save the statements that would change nothing.
    """
    if before is None or before.keys() - lines.keys():
        s.execute(delete(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id.not_in(lines)))
    if lines:
        insert = insert_into(s, CartItem).values(
            [{"cart_id": cart.id, "dish_id": dish_id, "quantity": q, "position": i} for i, (dish_id, q) in enumerate(lines.items())]
        )
        new = insert.excluded
        s.execute(insert.on_conflict_do_update(index_elements=["cart_id", "dish_id"], set_={"quantity": new.quantity, "position": new.position}))
    cart.restaurant_id = restaurant_id if lines else None
    cart.version += 1
    if previewed:
        withdraw_confirmations(s, Confirmation.cart_id == cart.id)
    s.flush()


def line_card(d: Dish, name: str, quantity: int, unit_price: int) -> dict:
    return {
        "dish_id": d.id, "name": name, "quantity": quantity, "unit_price_inr": unit_price, "line_total_inr": unit_price * quantity,
        "veg_type": d.veg_type, "jain_friendly": d.jain_friendly, "spice_level": d.spice_level, "allergens": d.allergens,
        "prep_minutes": d.prep_minutes,
    }


def snapshot(cat: Catalog, profile: dict, cart: Cart, lines: Lines, constraints: SessionConstraints | None = None) -> dict:
    """The single source of truth for totals, ETA and issues."""
    r = cat.restaurants.get(cart.restaurant_id) if cart.restaurant_id else None
    limits = limits_for(profile, constraints)
    items, issues = [], []
    for dish_id, quantity in lines.items():
        d = cat.dishes[dish_id]
        items.append(line_card(d, d.name, quantity, d.price))
        # Checked again on every read: the profile may have changed since the dish was added.
        if not limits.allows_diet(d):
            issues.append({"code": "DIET_VIOLATION", "dish_id": d.id, "message": f"{d.name} doesn’t fit your {DIET_LABEL[limits.diet]} diet."})
        if bad := limits.conflicts(d):
            issues.append({"code": "ALLERGEN_VIOLATION", "dish_id": d.id, "message": f"{d.name} lists {', '.join(ALLERGEN_LABEL[a] for a in bad)}."})
        elif usual := limits.usually_in(d):
            issues.append({"code": "ALLERGEN_VIOLATION", "dish_id": d.id, "message": usually_made_with(d, usual)})
        if d.state != "on":
            issues.append({"code": "DISH_UNAVAILABLE", "dish_id": d.id, "message": f"{d.name} has run out."})
    city = profile["address"]["city"]
    if r and not r.is_open:
        issues.append({"code": "RESTAURANT_CLOSED", "message": f"{r.name} is closed right now."})
    if r and r.city != city:
        issues.append({"code": "OTHER_CITY", "message": f"{r.name} doesn’t deliver to {city}."})
    total = sum(i["line_total_inr"] for i in items)
    return {
        "restaurant": {"restaurant_id": r.id, "name": r.name, "is_open": r.is_open} if r else None,
        "items": items, "subtotal_inr": total, "delivery_fee_inr": 0, "total_inr": total,
        "eta_minutes": eta_minutes([i["prep_minutes"] for i in items], r, profile["address"]) if r and items else None,
        "cart_version": cart.version, "issues": issues,
    }


# ---------- guardrails on the write path ----------


def usually_made_with(d: Dish, words: list[str]) -> str:
    return f"{d.name} is usually made with {' and '.join(words)}, which you’re allergic to."


def assert_dish_allowed(cat: Catalog, profile: dict, d: Dish, constraints: SessionConstraints | None = None) -> None:
    """Every add and swap goes through here, whoever asks."""
    limits = limits_for(profile, constraints)
    r = cat.restaurants[d.restaurant_id]
    city = profile["address"]["city"]
    if r.city != city:
        raise TwiggyError("OTHER_CITY", f"{r.name} doesn’t deliver to {city}.", "Search in your city.")
    if not r.is_open:
        raise TwiggyError("RESTAURANT_CLOSED", f"{r.name} is closed and can’t take orders.", "Pick an open restaurant.")
    if d.state != "on":
        raise TwiggyError("DISH_UNAVAILABLE", f"{d.name} has run out at {r.name}.", "Pick another dish.")
    if not limits.allows_diet(d):
        raise TwiggyError("DIET_VIOLATION", f"{d.name} isn’t {DIET_LABEL[limits.diet].lower()}.", "Search again; results already exclude dishes outside your diet.")
    if bad := limits.conflicts(d):
        raise TwiggyError("ALLERGEN_VIOLATION", f"{d.name} lists {' and '.join(ALLERGEN_LABEL[a].lower() for a in bad)}.", "Choose a dish without it.")
    if usual := limits.usually_in(d):
        raise TwiggyError("ALLERGEN_VIOLATION", usually_made_with(d, usual), "Choose another dish.")
    if limits.max_eta_minutes and (eta := eta_minutes([d.prep_minutes], r, profile["address"])) > limits.max_eta_minutes:
        raise TwiggyError("TOO_SLOW", f"{d.name} takes about {eta} min, longer than the {limits.max_eta_minutes} min limit.", "Choose a quicker dish.")


def assert_under_cap(total: int, constraints: SessionConstraints | None) -> None:
    cap = constraints.max_total_inr if constraints else None
    if cap and total > cap:
        raise TwiggyError(
            "OVER_LIMIT", f"That would bring the total to {format_inr(total)}, over the {format_inr(cap)} limit.",
            "Keep the current quantity or choose something cheaper.",
        )


def assert_quantity(quantity: int) -> None:
    if not 1 <= quantity <= MAX_QTY:
        raise TwiggyError("VALIDATION", f"Quantity must be between 1 and {MAX_QTY}.")


def _total(cat: Catalog, lines: Lines) -> int:
    return sum(cat.dishes[dish_id].price * q for dish_id, q in lines.items())


def _dish(cat: Catalog, dish_id: str) -> Dish:
    d = cat.dishes.get(dish_id)
    if not d:
        raise TwiggyError("NOT_FOUND", f"No dish with id {dish_id}.", "Use dish ids from search_restaurants or get_menu.")
    return d


class CartService:
    """Cart operations shared by REST and MCP. Each is one transaction with the cart locked."""

    def __init__(self, ctx: Context):
        self.ctx = ctx

    def view(self, user_id: str, constraints: SessionConstraints | None = None) -> dict:
        """`constraints` adds what an assistant was told to the profile, so a dish that breaks it shows as an issue."""
        with self.ctx.db.read() as s:
            rows = s.execute(
                select(User, Cart, CartItem.dish_id, CartItem.quantity).outerjoin(Cart, (Cart.user_id == User.id) & (Cart.status == "open"))
                .outerjoin(CartItem, CartItem.cart_id == Cart.id).where(User.id == user_id).order_by(CartItem.position)
            ).all()
        if not rows:
            raise TwiggyError("UNAUTHENTICATED", "Please sign in again.")
        cart = rows[0][1] or Cart(restaurant_id=None, version=0)
        profile = to_profile(rows[0][0])
        return snapshot(self.ctx.catalog_for(profile), profile, cart, {dish_id: q for _, _, dish_id, q in rows if dish_id}, constraints)

    def _edit(self, user_id: str, change: Callable[[Catalog, dict, Cart, Lines], tuple[str | None, Lines]]) -> dict:
        with self.ctx.db.tx() as s:
            user, cart, shared = lock_cart(s, user_id)
            profile = to_profile(user)
            cat = self.ctx.catalog_for(profile)
            before, previewed = locked_lines(s, cart)
            restaurant_id, lines = change(cat, profile, cart, before)
            if shared:
                self.ctx.groups.take_over(s, cart, before, lines)
            write_cart(s, cart, restaurant_id, lines, before, previewed)
            out = snapshot(cat, profile, cart, lines)
        self.ctx.events.publish(user_id, {"type": "cart.updated", "cart": out})
        if shared:
            self.ctx.groups.notify_cart(cart.id)
        return out

    def add(self, user_id: str, dish_id: str, quantity: int = 1, constraints: SessionConstraints | None = None, replace_restaurant: bool = False) -> dict:
        def change(cat: Catalog, profile: dict, cart: Cart, lines: Lines):
            d = _dish(cat, dish_id)
            assert_quantity(quantity)
            assert_dish_allowed(cat, profile, d, constraints)
            if lines and cart.restaurant_id != d.restaurant_id:
                if not replace_restaurant:
                    current = cat.restaurants[cart.restaurant_id].name
                    raise TwiggyError(
                        "CART_CONFLICT", f"Your cart has items from {current}. A cart holds one restaurant.",
                        "Ask the user, then retry with replace_restaurant: true, or clear the cart.",
                    )
                lines = {}
            lines = {**lines, dish_id: lines.get(dish_id, 0) + quantity}
            assert_quantity(lines[dish_id])
            assert_under_cap(_total(cat, lines), constraints)
            return d.restaurant_id, lines

        return self._edit(user_id, change)

    def set_quantity(self, user_id: str, dish_id: str, quantity: int, constraints: SessionConstraints | None = None) -> dict:
        """Sets an absolute quantity. 0 removes the line."""

        def change(cat: Catalog, profile: dict, cart: Cart, lines: Lines):
            if dish_id not in lines:
                raise TwiggyError("NOT_FOUND", "That dish isn’t in the cart.", "Call view_cart to see the dish ids in it.")
            before = lines[dish_id]
            if quantity == 0:
                lines = {k: q for k, q in lines.items() if k != dish_id}
            else:
                assert_quantity(quantity)
                lines = {**lines, dish_id: quantity}
            # A cap only blocks increases; reducing is always allowed.
            if quantity > before:
                # A diet or an allergy may have been stated after the dish was added. The time was accepted with the dish.
                assert_dish_allowed(cat, profile, _dish(cat, dish_id), constraints.model_copy(update={"max_eta_minutes": None}) if constraints else None)
                assert_under_cap(_total(cat, lines), constraints)
            return cart.restaurant_id, lines

        return self._edit(user_id, change)

    def replace(self, user_id: str, old_id: str, new_id: str, constraints: SessionConstraints | None = None) -> dict:
        """Atomic swap: both the removal and the addition happen, or neither."""

        def change(cat: Catalog, profile: dict, cart: Cart, lines: Lines):
            if old_id not in lines:
                raise TwiggyError("NOT_FOUND", "That dish isn’t in the cart.")
            d = _dish(cat, new_id)
            if d.restaurant_id != cart.restaurant_id:
                raise TwiggyError("CART_CONFLICT", "A swap must come from the same restaurant.")
            assert_dish_allowed(cat, profile, d, constraints)
            # Swapping to a dish that is already there adds to it.
            swapped = {new_id if k == old_id else k: q for k, q in lines.items() if k != new_id or k == old_id}
            swapped[new_id] = min(MAX_QTY, lines[old_id] + (lines.get(new_id, 0) if new_id != old_id else 0))
            assert_under_cap(_total(cat, swapped), constraints)
            return cart.restaurant_id, swapped

        return self._edit(user_id, change)

    def clear(self, user_id: str) -> dict:
        """Empties the cart. A group order in it ends: the people in it have nothing left to order together."""
        self.ctx.groups.end(user_id)

        def change(_cat: Catalog, _profile: dict, cart: Cart, _lines: Lines):
            cart.stated = None
            return None, {}

        return self._edit(user_id, change)
