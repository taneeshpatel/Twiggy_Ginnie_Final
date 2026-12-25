"""Checkout, a customer's view of their orders, and preference memory. What happens to an order next is in fulfilment.py.

A preview mints a confirmation id bound to the exact cart, profile and address.
Placing re-checks everything in one transaction and consumes the id, so an order
can never exist without a valid, unexpired, unchanged preview.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import Row, func, select
from sqlalchemy.orm import Session

from ..catalog import haversine_km
from ..db import Cart, Confirmation, Delivery, Order, OrderEvent, OrderItem, Rider, User
from ..errors import TwiggyError
from ..policy import ALLERGEN_LABEL, CONFIRMATION_TTL_S, DIET_LABEL, HIGH_VALUE_INR, conflicting_allergens, diet_allows, limits_for
from ..schemas import SessionConstraints
from ..util import format_inr, iso, random_id, sha256, utcnow
from .cart import Lines, assert_under_cap, cart_lines, line_card, lock_cart, locked_lines, snapshot
from .fulfilment import CANCEL_REASONS, CANCELLABLE, WITH_RIDER
from .users import first_name, get_user, to_profile, withdraw_confirmations

if TYPE_CHECKING:
    from .context import Context

def _live(o: Order, events: list[OrderEvent], d: Delivery | None, rider: Rider | None, rider_name: str | None) -> dict:
    """Who is behind each half of the order, and the steps between the official statuses. Customers only: it holds their delivery code."""
    with_rider = rider is not None and d.step in WITH_RIDER
    return {
        "kitchen": o.kitchen,
        # Until the search for a rider ends, nobody knows whether a person will deliver.
        "delivery": None if d is None or d.step == "SEARCHING" else d.mode,
        "delivery_step": d.step if d else None,
        "cook_minutes": o.cook_minutes,
        "ready_at": iso(o.ready_at) if o.ready_at else None,
        "kitchen_note": o.kitchen_note,
        "cancel_reason": CANCEL_REASONS.get(o.cancel_reason) if o.cancel_reason else None,
        "delivery_code": d.code if with_rider else None,
        "rider": {
            "name": first_name(rider_name), "vehicle": rider.vehicle, "lat": rider.lat, "lng": rider.lng,
            "seen_at": iso(rider.seen_at) if rider.seen_at else None,
        } if with_rider else None,
        "steps": [{"step": e.step, "at": iso(e.at)} for e in events if e.step],
    }


def progress_words(o: dict) -> str:
    """Who is doing what with an order right now, in one or two sentences."""
    live, place = o["live"], o["restaurant"]["name"]
    if o["status"] == "PLACED":
        return f"{place} hasn’t answered yet." if live["kitchen"] == "partner" else f"Waiting for {place} to accept it."
    if o["status"] == "ACCEPTED":
        cook = f" It needs about {live['cook_minutes']} minutes to cook." if live["cook_minutes"] else ""
        return f"{place} has accepted it and will start cooking soon.{cook}"
    if o["status"] == "CANCELLED":
        return live["cancel_reason"] or "It was cancelled."
    if o["status"] == "DELIVERED":
        return "It has been delivered."
    rider = live["rider"]
    who = f"{rider['name']} ({rider['vehicle'].lower()})" if rider else ""
    if o["status"] == "OUT_FOR_DELIVERY":
        if not rider:
            return "Your food is on its way."
        if rider["lat"] is None:
            return f"{who} has your food and is on the way."
        km = haversine_km(rider["lat"], rider["lng"], o["address"]["lat"], o["address"]["lng"])
        return f"{who} has your food and is {'nearly there' if km < 0.1 else f'{km:.1f} km away'}. Give them the code on your order page at the door."
    if live["ready_at"]:
        food = "The food is ready."
    else:
        started = next(datetime.fromisoformat(e["at"]) for e in o["events"] if e["status"] == "PREPARING")
        left = math.ceil(((live["cook_minutes"] or 0) * 60 - (utcnow() - started).total_seconds()) / 60)
        food = f"{place} is cooking it, about {left} more minute{'' if left == 1 else 's'}." if left > 0 else f"{place} is still cooking it."
    return food + {
        "SEARCHING": " A rider is being found.", "ASSIGNED": f" {who} is on the way to the restaurant." if rider else "",
        "AT_RESTAURANT": f" {who} is at the restaurant." if rider else "",
    }.get(live["delivery_step"], "")


def cart_hash(u: User, cart: Cart, lines: Lines) -> str:
    return sha256(json.dumps([cart.id, cart.version, list(lines.items()), u.profile_version, u.diet, u.allergens, u.city, u.lat, u.lng]))


class OrderService:
    def __init__(self, ctx: Context):
        self.ctx = ctx

    def card(self, s: Session, o: Order) -> dict:
        found = s.execute(self._with_delivery().where(Order.id == o.id)).one()
        return self._cards(s, [found])[0]

    @staticmethod
    def _with_delivery():
        return (
            select(Order, Delivery, Rider, User.name).outerjoin(Delivery, Delivery.order_id == Order.id)
            .outerjoin(Rider, Rider.user_id == Delivery.rider_id).outerjoin(User, User.id == Rider.user_id)
        )

    def _cards(self, s: Session, found: Sequence[Row]) -> list[dict]:
        """Two more queries, however many orders there are."""
        ids = [row[0].id for row in found]
        items, events = defaultdict(list), defaultdict(list)
        if ids:
            for i in s.scalars(select(OrderItem).where(OrderItem.order_id.in_(ids)).order_by(OrderItem.position)):
                items[i.order_id].append(i)
            for e in s.scalars(select(OrderEvent).where(OrderEvent.order_id.in_(ids)).order_by(OrderEvent.id)):
                events[e.order_id].append(e)
        return [self._build(o, items[o.id], events[o.id], delivery, rider, name) for o, delivery, rider, name in found]

    def _build(
        self, o: Order, items: list[OrderItem], events: list[OrderEvent],
        delivery: Delivery | None = None, rider: Rider | None = None, rider_name: str | None = None,
    ) -> dict:
        cat = self.ctx.live
        return {
            "order_id": o.id,
            "restaurant": {"restaurant_id": o.restaurant_id, "name": cat.restaurants[o.restaurant_id].name},
            "items": [line_card(cat.dishes[i.dish_id], i.name, i.quantity, i.unit_price_inr) for i in items],
            "total_inr": o.total_inr,
            "address": {"label": o.address_label, "line": o.address_line, "city": o.city, "lat": o.lat, "lng": o.lng},
            "status": o.status,
            "events": [{"status": e.status, "at": iso(e.at)} for e in events if not e.step],
            "placed_at": iso(o.placed_at),
            "eta_minutes": o.eta_minutes,
            "arrives_by": iso(o.placed_at + timedelta(minutes=o.eta_minutes)),
            "demo_speed": self.ctx.config.sim_speed == "demo" and o.kitchen != "partner" and (delivery is None or delivery.mode != "partner"),
            "cancellable": o.status in CANCELLABLE,
            "live": _live(o, events, delivery, rider, rider_name),
        }

    # ---------- checkout ----------

    def preview(self, user_id: str, constraints: SessionConstraints | None = None) -> dict:
        with self.ctx.db.tx() as s:
            user, cart, _shared = lock_cart(s, user_id)
            profile = to_profile(user)
            lines, previewed = locked_lines(s, cart)
            snap = snapshot(self.ctx.catalog_for(profile), profile, cart, lines, constraints)
            if not snap["items"]:
                raise TwiggyError("CART_EMPTY", "The cart is empty.", "Add a dish with add_to_cart first.")
            if snap["issues"]:
                issue = snap["issues"][0]
                raise TwiggyError(issue["code"], issue["message"], "Remove or swap that item, then preview again.")
            total, eta = snap["total_inr"], snap["eta_minutes"]
            assert_under_cap(total, constraints)
            # A limit the user stated for this order counts for more than the budget in their profile, and the total is within it.
            stated_cap = constraints.max_total_inr if constraints else None
            high, over_budget = total > HIGH_VALUE_INR, total > profile["budget_inr"]
            approvals = 2 if high or over_budget and not stated_cap else 1

            if previewed:
                withdraw_confirmations(s, Confirmation.user_id == user_id)
            confirmation = Confirmation(
                id=random_id("cnf_", 24), user_id=user_id, cart_id=cart.id, cart_hash=cart_hash(user, cart, lines), total_inr=total,
                approvals_required=approvals, expires_at=utcnow() + timedelta(seconds=CONFIRMATION_TTL_S),
            )
            s.add(confirmation)

        limits = limits_for(profile, constraints)
        items = snap["items"]
        checks = []
        if limits.diet != "nonveg":  # who eats everything has nothing to check, and "Non-veg" would read as a label of the food
            checks.append({"label": DIET_LABEL[limits.diet], "ok": all(diet_allows(limits.diet, i["veg_type"], i["jain_friendly"]) for i in items)})
        for a in limits.allergens:
            ok = not any(conflicting_allergens(i["allergens"], i["veg_type"], [a]) for i in items)
            checks.append({"label": f"No {ALLERGEN_LABEL[a].lower()}", "ok": ok})
        for word in limits.other:
            checks.append({"label": f"Not usually made with {word}", "ok": True})  # snapshot has refused the others
        if limits.max_total_inr:
            checks.append({"label": f"Under {format_inr(limits.max_total_inr)}", "ok": total <= limits.max_total_inr})
        if limits.max_eta_minutes:
            checks.append({"label": f"Within {limits.max_eta_minutes} min", "ok": eta <= limits.max_eta_minutes})

        warnings = []
        if limits.other:
            warnings.append(f"Restaurants don’t list {' or '.join(limits.other)}, so Twiggy can’t check it for certain. Please ask {snap['restaurant']['name']} before ordering.")
        if over_budget:
            warnings.append(f"This is over the usual budget of {format_inr(profile['budget_inr'])}.")
        if limits.max_eta_minutes and eta > limits.max_eta_minutes:
            warnings.append(f"Estimated {eta} min, slower than the {limits.max_eta_minutes} min asked for.")
        if approvals == 2:
            what = f"Orders above {format_inr(HIGH_VALUE_INR)}" if high else "Orders over the usual budget"
            warnings.append(f"{what} need a second confirmation: pass acknowledge_total_inr={total} only after the user confirms this amount again.")
        return {
            "confirmation_id": confirmation.id, "expires_at": iso(confirmation.expires_at), "cart": snap, "address": profile["address"],
            "checks": checks, "warnings": warnings, "approvals_required": approvals, "approvals_received": 0, "over_budget": over_budget,
        }

    def place(self, user_id: str, confirmation_id: str, acknowledge_total: int | None = None, kitchen_note: str = "") -> dict:
        """Calling again with the same id returns the same order, never a duplicate.

        An order that needs two approvals is refused the first time, whatever the call says. So the user always gets the
        chance to answer twice, and a client that acknowledges the total before anybody has asked for it gains nothing.
        """
        called_at = utcnow()
        with self.ctx.db.tx() as s:
            # Same lock order as every cart edit (cart, then confirmation), so the two can't deadlock.
            found = s.execute(
                select(Cart, Confirmation, User).join(Confirmation, Confirmation.cart_id == Cart.id).join(User, User.id == Confirmation.user_id)
                .where(Confirmation.id == confirmation_id, Confirmation.user_id == user_id).with_for_update(of=[Cart, Confirmation])
            ).first()
            if not found:
                raise TwiggyError("CONFIRMATION_INVALID", "That confirmation id isn’t valid.", "Call preview_order and use the confirmation_id it returns.")
            cart, c, user = found
            if c.consumed_at:
                return self.card(s, s.scalars(select(Order).where(Order.confirmation_id == c.id)).one())
            again = "Call preview_order again and show the user the new summary."
            if c.superseded_at:
                raise TwiggyError("CONFIRMATION_STALE", "The cart or profile changed after this preview.", again)
            if c.expires_at < utcnow():
                raise TwiggyError("CONFIRMATION_EXPIRED", "This confirmation expired.", again)
            if cart.status != "open":
                raise TwiggyError("CONFIRMATION_STALE", "That cart is no longer open.", again)

            lines = cart_lines(s, cart.id)
            if cart_hash(user, cart, lines) != c.cart_hash:
                raise TwiggyError("CONFIRMATION_STALE", "The cart changed after this preview.", again)
            profile = to_profile(user)
            snap = snapshot(self.ctx.catalog_for(profile), profile, cart, lines)
            if snap["issues"]:
                raise TwiggyError(snap["issues"][0]["code"], snap["issues"][0]["message"])
            total = snap["total_inr"]
            if total != c.total_inr:
                raise TwiggyError("CONFIRMATION_STALE", "Prices changed after this preview.", again)
            # A call that was already on its way when the user was asked again can't hold their second answer.
            asked_before = c.asked_again_at and c.asked_again_at < called_at
            ask_again = (total > HIGH_VALUE_INR or c.approvals_required == 2) and not (asked_before and acknowledge_total == total)
            if ask_again:
                c.asked_again_at = c.asked_again_at or utcnow()  # saved, so the refusal itself is raised outside the transaction
            else:
                order, card = self._create(s, user, cart, c, snap, kitchen_note)
        if ask_again:
            limit = format_inr(HIGH_VALUE_INR) if total > HIGH_VALUE_INR else f"the user’s usual budget of {format_inr(profile['budget_inr'])}"
            raise TwiggyError(
                "SECOND_APPROVAL_REQUIRED", f"This order is {format_inr(total)}, above {limit}. Ask the user to confirm this amount again. Nothing is ordered yet.",
                f"After their second yes, call place_order again with acknowledge_total_inr={total}.",
            )
        self.ctx.fulfilment.announce(order, card)
        return card

    def _create(self, s: Session, user: User, cart: Cart, c: Confirmation, snap: dict, kitchen_note: str) -> tuple[Order, dict]:
        """The order itself. Uses up the confirmation and closes the cart in the same transaction."""
        order = Order(
            id=random_id("ord_", 10), user_id=user.id, confirmation_id=c.id, restaurant_id=cart.restaurant_id, total_inr=snap["total_inr"],
            address_label=user.address_label, address_line=user.address_line, city=user.city, lat=user.lat, lng=user.lng,
            eta_minutes=snap["eta_minutes"], cook_minutes=max(i["prep_minutes"] for i in snap["items"]), kitchen_note=kitchen_note,
            status="PLACED", placed_at=utcnow(),
        )
        placed = self.ctx.fulfilment.open(s, order, user.is_eval)
        s.add(order)
        s.flush()
        items = [
            OrderItem(order_id=order.id, dish_id=i["dish_id"], name=i["name"], quantity=i["quantity"], unit_price_inr=i["unit_price_inr"], position=n)
            for n, i in enumerate(snap["items"])
        ]
        s.add_all([*items, placed])
        c.consumed_at = order.placed_at
        cart.status = "closed"
        s.flush()
        return order, self._build(order, items, [placed])

    # ---------- orders ----------

    def track(self, user_id: str, order_id: str) -> dict:
        with self.ctx.db.read() as s:
            found = s.execute(self._with_delivery().where(Order.id == order_id, Order.user_id == user_id)).first()
            # The same answer for missing and foreign orders, so ids can't be probed.
            if not found:
                raise TwiggyError("NOT_FOUND", f"No order {order_id} on this account.")
            return self._cards(s, [found])[0]

    def progress(self, user_id: str, order_id: str) -> dict:
        """The same order in words, for an assistant. Leaves out the delivery code, which is only for the customer's own eyes."""
        o = self.track(user_id, order_id)
        rider = o["live"]["rider"]
        near = rider and rider["lat"] is not None and o["status"] == "OUT_FOR_DELIVERY"
        return {
            "order_id": o["order_id"], "status": o["status"], "arrives_by": o["arrives_by"],
            "progress": progress_words(o),
            "restaurant_is_simulated": o["live"]["kitchen"] == "simulated", "rider_is_simulated": o["live"]["delivery"] == "simulated",
            "rider": {
                "name": rider["name"], "vehicle": rider["vehicle"],
                "km_away": round(haversine_km(rider["lat"], rider["lng"], o["address"]["lat"], o["address"]["lng"]), 1) if near else None,
            } if rider else None,
        }

    def list(self, user_id: str, limit: int = 50) -> list[dict]:
        with self.ctx.db.read() as s:
            return self._cards(s, s.execute(self._with_delivery().where(Order.user_id == user_id).order_by(Order.placed_at.desc()).limit(limit)).all())

    # ---------- preference memory ----------

    def usuals(self, user_id: str) -> list[dict]:
        """Favourites from delivered orders, checked against today's profile."""
        times, last = func.count().label("times"), func.max(Order.placed_at).label("last")
        with self.ctx.db.read() as s:
            user = get_user(s, user_id)
            profile = to_profile(user)
            rows = s.execute(
                select(OrderItem.dish_id, times, last).join(Order, Order.id == OrderItem.order_id)
                .where(Order.user_id == user_id, Order.status == "DELIVERED", Order.placed_at > user.usuals_since)
                .group_by(OrderItem.dish_id).order_by(times.desc(), last.desc()).limit(10)
            ).all()
        limits, cat = limits_for(profile), self.ctx.catalog_for(profile)
        out = []
        for dish_id, count, last_at in rows:
            d = cat.dishes[dish_id]
            r = cat.restaurants[d.restaurant_id]
            out.append({
                "dish_id": d.id, "name": d.name, "restaurant_id": r.id, "restaurant_name": r.name, "times": count, "last_ordered_at": iso(last_at),
                "allowed_for_you": r.is_open and r.city == profile["address"]["city"] and d.state == "on" and limits.suits(d),
            })
        return out

    def forget_usuals(self, user_id: str) -> None:
        with self.ctx.db.tx() as s:
            get_user(s, user_id).usuals_since = utcnow()
