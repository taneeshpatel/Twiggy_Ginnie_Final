"""Group orders: the host's open cart, shared through an invite link.

Everyone edits only their own lines; the cart holds the per-dish sums. Only the
host can preview and place, through the normal checkout, so any participant's
edit bumps the cart version and withdraws the host's preview.

A line must suit the person adding it and the host, whose account the order is
placed under. Rejections never reveal whose restriction blocked a dish, or what it is.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..catalog import public_restaurant
from ..db import Cart, Group, GroupLine, GroupMember, User
from ..errors import TwiggyError
from ..policy import limits_for
from ..util import iso, random_id, sha256, utcnow
from .cart import MAX_QTY, Lines, assert_dish_allowed, assert_quantity, cart_lines, lock_cart, write_cart
from .users import first_name, get_user, to_profile

if TYPE_CHECKING:
    from .context import Context

INVITE_TTL = timedelta(hours=2)
MAX_MEMBERS = 20


def member_key(group_id: str, user_id: str) -> str:
    """Tells two people with the same first name apart, without giving anyone's id away."""
    return sha256(f"{group_id}:{user_id}")[:12]


class GroupService:
    def __init__(self, ctx: Context):
        self.ctx = ctx

    def create(self, host_id: str) -> dict:
        """Shares the host's cart; what's in it becomes their own lines. Sharing again replaces the link."""
        invite = random_id("twg_inv_", 32)
        expires = utcnow() + INVITE_TTL
        with self.ctx.db.tx() as s:
            _, cart, _ = lock_cart(s, host_id)
            group = s.scalar(select(Group).where(Group.cart_id == cart.id))
            if group:
                group.invite_hash, group.expires_at = sha256(invite), expires
            else:
                group = Group(id=random_id("grp_"), host_user_id=host_id, cart_id=cart.id, invite_hash=sha256(invite), expires_at=expires)
                s.add(group)
                s.flush()
                s.add(GroupMember(group_id=group.id, user_id=host_id))
                s.add_all(GroupLine(group_id=group.id, user_id=host_id, dish_id=d, quantity=q) for d, q in cart_lines(s, cart.id).items())
            return {"group_id": group.id, "invite_token": invite, "expires_at": iso(expires)}

    def join(self, user_id: str, invite: str) -> dict:
        with self.ctx.db.tx() as s:
            group = s.scalar(select(Group).where(Group.invite_hash == sha256(invite)))
            if not group:
                raise TwiggyError("INVITE_INVALID", "This invite link isn’t valid.", "Ask the host for a new link.")
            if group.expires_at < utcnow() or s.get(Cart, group.cart_id).status != "open":
                raise TwiggyError("INVITE_EXPIRED", "This invite has expired.", "Ask the host for a new link.")
            if not s.get(GroupMember, (group.id, user_id)):
                s.get(Cart, group.cart_id, with_for_update=True)  # one at a time, so the count is right
                if s.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.group_id == group.id)) >= MAX_MEMBERS:
                    raise TwiggyError("VALIDATION", f"This group order is full: it takes {MAX_MEMBERS} people.")
                try:
                    with s.begin_nested():
                        s.add(GroupMember(group_id=group.id, user_id=user_id))
                except IntegrityError:
                    pass  # they pressed twice
            group_id = group.id
        self._notify(group_id)
        return self.view(user_id, group_id)

    def _load(self, s: Session, user_id: str, group_id: str, lock: bool = False) -> tuple[Group, Cart]:
        group = s.get(Group, group_id)
        if not group or not s.get(GroupMember, (group_id, user_id)):
            raise TwiggyError("NOT_A_MEMBER", "You’re not part of this group order.", "Open the invite link first.")
        return group, s.get(Cart, group.cart_id, with_for_update=lock or None)

    def view(self, user_id: str, group_id: str) -> dict:
        with self.ctx.db.read() as s:
            group, cart = self._load(s, user_id, group_id)
            host = get_user(s, group.host_user_id)
            cat = self.ctx.catalog_for(to_profile(host))
            rows = s.execute(
                select(GroupLine.user_id, User.name, GroupLine.dish_id, GroupLine.quantity).join(User, User.id == GroupLine.user_id)
                .where(GroupLine.group_id == group_id).order_by(GroupLine.added_at, GroupLine.dish_id)
            ).all()
            members = s.execute(
                select(GroupMember.user_id, User.name).join(User, User.id == GroupMember.user_id).where(GroupMember.group_id == group_id)
                .order_by(GroupMember.joined_at)
            ).all()
        lines = []
        split = {
            person: {
                "member": member_key(group_id, person), "name": "You" if person == user_id else first_name(name), "total_inr": 0,
                "mine": person == user_id, "is_host": person == group.host_user_id,
            } for person, name in members
        }
        for person, name, dish_id, quantity in rows:
            cost = cat.dishes[dish_id].price * quantity
            lines.append({
                "dish_id": dish_id, "name": cat.dishes[dish_id].name, "quantity": quantity, "line_total_inr": cost,
                "added_by": "You" if person == user_id else first_name(name), "member": member_key(group_id, person), "mine": person == user_id,
            })
            # Someone who left after the order was placed still has their dishes in it.
            who = split.setdefault(person, {"member": member_key(group_id, person), "name": first_name(name), "total_inr": 0, "mine": False, "is_host": False})
            who["total_inr"] += cost
        r = cat.restaurants.get(cart.restaurant_id) if cart.restaurant_id else None
        is_host = group.host_user_id == user_id
        return {
            "group_id": group_id, "is_host": is_host, "host_name": "You" if is_host else first_name(host.name),
            "expires_at": iso(group.expires_at), "open": cart.status == "open",
            "restaurant": {"restaurant_id": r.id, "name": r.name, "is_open": r.is_open} if r else None,
            "lines": lines, "split": list(split.values()), "total_inr": sum(x["line_total_inr"] for x in lines),
            "cart_version": cart.version, "members": len(members),
        }

    def _as_guest(self, s: Session, user_id: str, group: Group) -> tuple[dict, dict]:
        """The member's own profile delivered to the host's address, and the host's profile."""
        host = to_profile(get_user(s, group.host_user_id))
        return {**to_profile(get_user(s, user_id)), "address": host["address"]}, host

    def menu(self, user_id: str, group_id: str) -> dict:
        """The member's menu, with dishes the host can't receive simply not offered."""
        with self.ctx.db.read() as s:
            group, cart = self._load(s, user_id, group_id)
            if not cart.restaurant_id:
                return {"restaurant": None, "dishes": []}
            me, host = self._as_guest(s, user_id, group)
        cat = self.ctx.catalog_for(host)
        menu = cat.menu(me, cart.restaurant_id)
        host_limits = limits_for(host)
        for card in menu["dishes"]:
            if not host_limits.suits(cat.dishes[card["dish_id"]]):
                card["allowed_for_you"] = False
        return {"restaurant": public_restaurant(menu["restaurant"]), "dishes": menu["dishes"]}

    def set_line(self, user_id: str, group_id: str, dish_id: str, quantity: int) -> dict:
        """Sets the caller's own quantity of a dish. 0 removes their line."""
        with self.ctx.db.tx() as s:
            group, cart = self._load(s, user_id, group_id, lock=True)
            if cart.status != "open":
                raise TwiggyError("INVITE_EXPIRED", "This group order has already been placed.")
            me, host = self._as_guest(s, user_id, group)
            cat = self.ctx.catalog_for(host)  # the order will be the host's
            d = cat.dishes.get(dish_id)
            if not d:
                raise TwiggyError("NOT_FOUND", f"No dish with id {dish_id}.")
            line = s.get(GroupLine, (group_id, user_id, dish_id))
            if quantity == 0:
                if not line:
                    raise TwiggyError("NOT_FOUND", "You have none of that dish in this group order.", "You can only change your own dishes.")
                s.delete(line)
            else:
                assert_quantity(quantity)
                if cart.restaurant_id and cart.restaurant_id != d.restaurant_id:
                    current = cat.restaurants[cart.restaurant_id].name
                    raise TwiggyError("CART_CONFLICT", f"This group is ordering from {current}.", "Pick a dish from that menu.")
                # The member's own restrictions, explained plainly: they are about themselves.
                assert_dish_allowed(cat, me, d)
                if not limits_for(host).suits(d):
                    raise TwiggyError("DIET_VIOLATION", f"{d.name} doesn’t suit everyone in this group order.", "Choose another dish.")
                if line:
                    line.quantity = quantity
                else:
                    s.add(GroupLine(group_id=group_id, user_id=user_id, dish_id=dish_id, quantity=quantity))
            self._rebuild(s, group_id, cart)
            host_id = group.host_user_id
        self._notify(group_id, host_id)
        return self.view(user_id, group_id)

    def leave(self, user_id: str, group_id: str) -> None:
        with self.ctx.db.tx() as s:
            group, cart = self._load(s, user_id, group_id, lock=True)
            if group.host_user_id == user_id:
                raise TwiggyError("VALIDATION", "The host can’t leave their own group order.", "Stop sharing it instead.")
            self.take_out(s, group_id, user_id, cart)
            host_id = group.host_user_id
        self._notify(group_id, host_id)

    def remove(self, host_id: str, group_id: str, member: str) -> dict:
        """The host takes someone out, with their dishes. The old link stops working, or they would be back at once."""
        with self.ctx.db.tx() as s:
            group, cart = self._load(s, host_id, group_id, lock=True)
            self._assert_host(group, host_id)
            people = s.scalars(select(GroupMember.user_id).where(GroupMember.group_id == group_id)).all()
            person = next((p for p in people if p != host_id and member_key(group_id, p) == member), None)
            if not person:
                raise TwiggyError("NOT_FOUND", "They already left this group order.")
            self.take_out(s, group_id, person, cart)
            group.invite_hash = sha256(random_id("twg_inv_", 32))
        self._notify(group_id, host_id)
        self.ctx.events.publish(person, {"type": "group.updated", "group_id": group_id})
        return self.view(host_id, group_id)

    def stop(self, host_id: str, group_id: str) -> None:
        """The host orders alone again: their own dishes stay in the cart, the others' go."""
        with self.ctx.db.tx() as s:
            group, cart = self._load(s, host_id, group_id, lock=True)
            self._assert_host(group, host_id)
            if cart.status != "open":
                raise TwiggyError("INVITE_EXPIRED", "This group order has already been placed.")
            s.execute(delete(GroupLine).where(GroupLine.group_id == group_id, GroupLine.user_id != host_id))
            self._rebuild(s, group_id, cart)
            people = self._dissolve(s, group)
        self._say_ended(people, group_id)
        self.ctx.events.publish(host_id, {"type": "cart.updated", "cart": self.ctx.carts.view(host_id)})

    def end(self, host_id: str) -> None:
        """Before the host empties their cart."""
        with self.ctx.db.tx() as s:
            group = s.scalar(select(Group).join(Cart, Cart.id == Group.cart_id).where(Cart.user_id == host_id, Cart.status == "open"))
            people, group_id = (self._dissolve(s, group), group.id) if group else ([], "")
        self._say_ended(people, group_id)

    def take_over(self, s: Session, cart: Cart, before: Lines, after: Lines) -> None:
        """An edit of the shared cart outside the group page, by the host or by Genie for them. It changes the host's own dishes."""
        group = s.scalar(select(Group).where(Group.cart_id == cart.id))
        own = {line.dish_id: line for line in s.scalars(select(GroupLine).where(GroupLine.group_id == group.id, GroupLine.user_id == group.host_user_id))}
        for dish_id in before.keys() | after.keys():
            change = after.get(dish_id, 0) - before.get(dish_id, 0)
            line = own.get(dish_id)
            quantity = (line.quantity if line else 0) + change
            if quantity < 0:
                raise TwiggyError(
                    "GROUP_LOCKED", "Friends in your group order added that dish, so only they can take it out.",
                    "Open the group order to remove someone or to stop sharing the cart.",
                )
            if not change:
                continue
            if quantity == 0:
                s.delete(line)
            elif line:
                line.quantity = quantity
            else:
                s.add(GroupLine(group_id=group.id, user_id=group.host_user_id, dish_id=dish_id, quantity=quantity))

    def notify_cart(self, cart_id: str) -> None:
        with self.ctx.db.read() as s:
            group_id = s.scalar(select(Group.id).where(Group.cart_id == cart_id))
        if group_id:
            self._notify(group_id)

    @staticmethod
    def _assert_host(group: Group, user_id: str) -> None:
        if group.host_user_id != user_id:
            raise TwiggyError("FORBIDDEN", "Only the host can do this.")

    def take_out(self, s: Session, group_id: str, user_id: str, cart: Cart) -> None:
        s.execute(delete(GroupMember).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id))
        if cart.status == "open":  # after the order, the lines are its record of who had what
            s.execute(delete(GroupLine).where(GroupLine.group_id == group_id, GroupLine.user_id == user_id))
            self._rebuild(s, group_id, cart)

    @staticmethod
    def _dissolve(s: Session, group: Group) -> list[str]:
        people = list(s.scalars(select(GroupMember.user_id).where(GroupMember.group_id == group.id)))
        s.execute(delete(GroupLine).where(GroupLine.group_id == group.id))
        s.execute(delete(GroupMember).where(GroupMember.group_id == group.id))
        s.delete(group)
        return people

    def _say_ended(self, people: list[str], group_id: str) -> None:
        for person in people:
            self.ctx.events.publish(person, {"type": "group.updated", "group_id": group_id})

    def _rebuild(self, s: Session, group_id: str, cart: Cart) -> None:
        """The cart is the per-dish sum of everyone's lines."""
        s.flush()
        rows = s.execute(
            select(GroupLine.dish_id, func.sum(GroupLine.quantity)).where(GroupLine.group_id == group_id)
            .group_by(GroupLine.dish_id).order_by(func.min(GroupLine.added_at), GroupLine.dish_id)
        )
        sums = {dish_id: int(quantity) for dish_id, quantity in rows}
        if any(q > MAX_QTY for q in sums.values()):
            raise TwiggyError("VALIDATION", f"That’s more than {MAX_QTY} of one dish for the group.")
        restaurant_id = self.ctx.live.dishes[next(iter(sums))].restaurant_id if sums else None
        write_cart(s, cart, restaurant_id, sums)

    def _notify(self, group_id: str, host_id: str | None = None) -> None:
        with self.ctx.db.read() as s:
            members = s.scalars(select(GroupMember.user_id).where(GroupMember.group_id == group_id)).all()
        for member in members:
            self.ctx.events.publish(member, {"type": "group.updated", "group_id": group_id})
        if host_id:
            self.ctx.events.publish(host_id, {"type": "cart.updated", "cart": self.ctx.carts.view(host_id)})
