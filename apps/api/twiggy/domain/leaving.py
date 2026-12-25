"""When an account is deleted, or an admin takes a restaurant or a rider's job away from someone."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..catalog import CITY_CENTRES
from ..db import (
    AccessToken, Application, Cart, Confirmation, Conversation, Delivery, Dish, DishChange, Favourite, FavouriteDish, GoogleAccount, Group, GroupLine, GroupMember, Order, OrderRating,
    RestaurantMember, RestaurantSettings, Rider, SavedAddress, Taste, User, WebSession,
)
from ..errors import TwiggyError
from ..util import random_id, utcnow
from .fulfilment import ACTIVE, WITH_RIDER, withdraw_rider
from .users import confirm_password, withdraw_confirmations

if TYPE_CHECKING:
    from .context import Context

GONE = "Deleted account"


def _leave_restaurant(s: Session, restaurant_id: str) -> None:
    """Nobody runs it any more. Orders in the kitchen go on without a person, and someone else can ask for the restaurant."""
    s.execute(
        update(Order).where(Order.restaurant_id == restaurant_id, Order.status.in_(ACTIVE), Order.kitchen == "partner")
        .values(kitchen="simulated", next_transition_at=utcnow())
    )
    s.execute(delete(RestaurantMember).where(RestaurantMember.restaurant_id == restaurant_id))
    s.execute(delete(RestaurantSettings).where(RestaurantSettings.restaurant_id == restaurant_id))
    # The dataset's own dishes go back to how they were. A partner's changes were theirs.
    original = select(Dish.id).where(Dish.restaurant_id == restaurant_id, ~Dish.added_by_partner)
    s.execute(delete(DishChange).where(DishChange.dish_id.in_(original)))


def _stop_delivering(s: Session, user_id: str) -> None:
    if s.scalar(select(Delivery.order_id).where(Delivery.rider_id == user_id, Delivery.step.in_(WITH_RIDER))):
        raise TwiggyError("NOT_READY", "There is a delivery in progress.", "Finish it first, or let an admin give it to someone else.")
    withdraw_rider(s, user_id)
    # The deliveries stay part of their orders. Who made them is still in the orders' events.
    s.execute(update(Delivery).where(Delivery.rider_id == user_id).values(rider_id=None))
    s.execute(delete(Rider).where(Rider.user_id == user_id))


def close_restaurant(ctx: Context, restaurant_id: str) -> None:
    """For an admin: the people who run it lose it at once."""
    with ctx.db.tx() as s:
        people = s.scalars(select(RestaurantMember.user_id).where(RestaurantMember.restaurant_id == restaurant_id)).all()
        if not s.get(RestaurantSettings, restaurant_id):
            raise TwiggyError("NOT_FOUND", "Nobody runs this restaurant.")
        _leave_restaurant(s, restaurant_id)
    ctx.fulfilment.moving = True
    ctx.refresh_live()
    for person in people:
        ctx.events.publish(person, {"type": "roles.changed"})
    ctx.events.publish("admin", {"type": "admin.changed"})


def remove_rider(ctx: Context, user_id: str) -> None:
    with ctx.db.tx() as s:
        if not s.get(Rider, user_id):
            raise TwiggyError("NOT_FOUND", "No such rider.")
        _stop_delivering(s, user_id)
    ctx.fulfilment.moving = True
    ctx.events.publish(user_id, {"type": "roles.changed"})
    ctx.events.publish("admin", {"type": "admin.changed"})


def delete_account(ctx: Context, user_id: str, password: str) -> None:
    """Everything about the person goes. Their past orders stay with the restaurants, without a name or an address."""
    with ctx.db.tx() as s:
        user = s.get(User, user_id, with_for_update=True)
        if not user:
            raise TwiggyError("UNAUTHENTICATED", "Please sign in again.")
        confirm_password(user, password)
        if s.scalar(select(Order.id).where(Order.user_id == user_id, Order.status.in_(ACTIVE)).limit(1)):
            raise TwiggyError("NOT_READY", "You have an order on its way.", "Wait until it arrives, or cancel it, and then delete your account.")
        if user.is_admin and s.scalar(select(func.count()).select_from(User).where(User.is_admin)) == 1:
            raise TwiggyError("FORBIDDEN", "You are Twiggy’s only admin.", "Make someone else an admin first.")
        _stop_delivering(s, user_id)
        owned = s.scalars(select(RestaurantMember.restaurant_id).where(RestaurantMember.user_id == user_id, RestaurantMember.role == "owner")).all()
        for restaurant_id in owned:
            _leave_restaurant(s, restaurant_id)

        # A group order they host ends. One they only joined loses their dishes, through the same code as leaving it.
        hosted = select(Group.id).where(Group.host_user_id == user_id)
        joined = s.execute(
            select(GroupMember.group_id, Cart).join(Group, Group.id == GroupMember.group_id).join(Cart, Cart.id == Group.cart_id)
            .where(GroupMember.user_id == user_id, Group.host_user_id != user_id)
        ).all()
        for group_id, cart in joined:
            ctx.groups.take_out(s, group_id, user_id, cart)
        s.execute(delete(Group).where(Group.id.in_(hosted)))
        s.execute(delete(GroupLine).where(GroupLine.user_id == user_id))

        withdraw_confirmations(s, Confirmation.user_id == user_id)
        s.execute(update(Cart).where(Cart.user_id == user_id, Cart.status == "open").values(status="closed"))
        for table in (
            WebSession, AccessToken, GoogleAccount, Conversation, Taste, Favourite, FavouriteDish, SavedAddress, OrderRating, RestaurantMember,
            Application,
        ):
            s.execute(delete(table).where(table.user_id == user_id))
        lat, lng, _ = CITY_CENTRES[user.city]
        place = {"address_label": "Removed", "address_line": "Removed", "lat": lat, "lng": lng}
        s.execute(update(Order).where(Order.user_id == user_id).values(**place, kitchen_note=""))
        for name, value in place.items():
            setattr(user, name, value)
        user.name, user.email, user.password_hash = GONE, f"{random_id('deleted+', 16)}@deleted.twiggy.local".lower(), None
        user.allergens, user.other_allergies, user.diet, user.is_admin = [], [], "veg", False
    ctx.fulfilment.moving = True
    ctx.refresh_live()
    ctx.events.publish("admin", {"type": "admin.changed"})
