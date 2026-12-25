"""A restaurant's own side: order board, opening switch, menu, details and team."""

from __future__ import annotations

import hmac
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import Delivery, Dish, DishChange, Order, OrderEvent, OrderItem, RestaurantMember, RestaurantSettings, Rider, User
from ..errors import TwiggyError
from ..schemas import DetailsEdit, DishEdit, NewDish
from ..util import IST, iso, utcnow
from .fulfilment import ACTIVE, AWAY_AFTER, CANCEL_REASONS, WITH_RIDER
from .roles import assert_plain_name, my_restaurant, next_id, require_member, team_code
from .users import first_name

if TYPE_CHECKING:
    from .context import Context

SEEN_EVERY = timedelta(seconds=30)


def board(ctx: Context, user_id: str, restaurant_id: str) -> dict:
    """Orders in progress. Loading it also shows that someone is at the board."""
    with ctx.db.read() as s:
        restaurant = my_restaurant(ctx, require_member(s, user_id, restaurant_id))
        seen_at = s.get(RestaurantSettings, restaurant_id).seen_at
        orders = _orders(ctx, s, restaurant_id, Order.status.in_(ACTIVE), Order.placed_at)
        riders = s.scalar(select(func.count()).select_from(Rider).where(Rider.city == restaurant["city"], Rider.is_online, Rider.seen_at > utcnow() - AWAY_AFTER))
    if seen_at is None or utcnow() - seen_at > SEEN_EVERY:
        with ctx.db.tx() as s:
            s.get(RestaurantSettings, restaurant_id).seen_at = utcnow()
    return {"restaurant": restaurant, "riders_online": riders, "orders": orders}


def past_orders(ctx: Context, user_id: str, restaurant_id: str) -> list[dict]:
    with ctx.db.read() as s:
        require_member(s, user_id, restaurant_id)
        return _orders(ctx, s, restaurant_id, Order.status.not_in(ACTIVE), Order.placed_at.desc())


def _orders(ctx: Context, s: Session, restaurant_id: str, which, order_by) -> list[dict]:
    customer = User.__table__.alias("customer")
    rows = s.execute(
        select(Order, customer.c.name, Delivery, User.name).join(customer, customer.c.id == Order.user_id)
        .outerjoin(Delivery, Delivery.order_id == Order.id).outerjoin(User, User.id == Delivery.rider_id)
        .where(Order.restaurant_id == restaurant_id, ~customer.c.is_eval, which).order_by(order_by).limit(100)
    ).all()
    ids = [row[0].id for row in rows]
    items = s.scalars(select(OrderItem).where(OrderItem.order_id.in_(ids)).order_by(OrderItem.position)).all() if ids else []
    events = s.scalars(select(OrderEvent).where(OrderEvent.order_id.in_(ids), OrderEvent.step.is_(None))).all() if ids else []
    when = {(e.order_id, e.status): iso(e.at) for e in events}
    dishes = ctx.live.dishes
    return [{
        "order_id": o.id, "customer": first_name(name), "total_inr": o.total_inr, "note": o.kitchen_note, "status": o.status, "kitchen": o.kitchen,
        "items": [{"name": i.name, "quantity": i.quantity, "veg_type": dishes[i.dish_id].veg_type} for i in items if i.order_id == o.id],
        "placed_at": iso(o.placed_at),
        "answer_by": iso(o.next_transition_at) if o.status == "PLACED" and o.kitchen == "partner" else None,
        "cook_minutes": o.cook_minutes, "cooking_since": when.get((o.id, "PREPARING")), "ready_at": iso(o.ready_at) if o.ready_at else None,
        "ended_at": when.get((o.id, "DELIVERED")) or when.get((o.id, "CANCELLED")),
        "cancel_reason": CANCEL_REASONS.get(o.cancel_reason) if o.cancel_reason else None,
        "delivery": None if d is None or d.step == "SEARCHING" else d.mode, "delivery_step": d.step if d else None,
        "rider": first_name(rider) if rider and d.step in WITH_RIDER else None,
        "pickup_code": d.pickup_code if d and d.mode == "partner" and d.step in ("ASSIGNED", "AT_RESTAURANT") else None,
    } for o, name, d, rider in rows]


def set_open(ctx: Context, user_id: str, restaurant_id: str, is_open: bool) -> dict:
    with ctx.db.tx() as s:
        member = require_member(s, user_id, restaurant_id)
        settings = s.get(RestaurantSettings, restaurant_id)
        settings.is_open, settings.seen_at, settings.opened_at = is_open, utcnow(), utcnow() if is_open else None
    ctx.refresh_live()
    ctx.events.publish(f"restaurant:{restaurant_id}", {"type": "kitchen.changed", "restaurant_id": restaurant_id})
    return my_restaurant(ctx, member)


def all_day(open_hours: str) -> bool:
    return open_hours[:5] == open_hours[-5:] or open_hours == "00:00-23:59"


def closing_time(open_hours: str, opened_at: datetime) -> datetime:
    """The first closing time after the switch was turned on, so opening late for a night stays possible."""
    hour, minute = map(int, open_hours[-5:].split(":"))
    closes = opened_at.astimezone(IST).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return closes if closes > opened_at else closes + timedelta(days=1)


def close_for_the_night(ctx: Context, now: datetime | None = None) -> None:
    """A partner who forgets the switch would get orders all night, with nobody there to cook them."""
    late = [r for r, closes in ctx.closing.items() if closes <= (now or utcnow())]
    if not late:
        return
    with ctx.db.tx() as s:
        s.execute(update(RestaurantSettings).where(RestaurantSettings.restaurant_id.in_(late)).values(is_open=False, opened_at=None))
    ctx.refresh_live()
    for restaurant_id in late:
        ctx.events.publish(f"restaurant:{restaurant_id}", {"type": "kitchen.changed", "restaurant_id": restaurant_id})


# ---------- details and team ----------


def details(ctx: Context, user_id: str, restaurant_id: str) -> dict:
    r = ctx.live.restaurants.get(restaurant_id)
    with ctx.db.read() as s:
        member = require_member(s, user_id, restaurant_id)
        typed = s.get(RestaurantSettings, restaurant_id).description
        team = s.execute(
            select(RestaurantMember, User).join(User, User.id == RestaurantMember.user_id).where(RestaurantMember.restaurant_id == restaurant_id)
            .order_by(RestaurantMember.added_at)
        ).all()
    return {
        "restaurant": my_restaurant(ctx, member), "cuisine": r.cuisine, "open_hours": r.open_hours,
        "description": r.description if typed is None else typed, "description_shown": r.description,
        "team": [{"user_id": u.id, "name": u.name, "email": u.email, "role": m.role} for m, u in team],
    }


def edit_details(ctx: Context, user_id: str, restaurant_id: str, change: DetailsEdit) -> dict:
    with ctx.db.tx() as s:
        _require_owner(s, user_id, restaurant_id)
        settings = s.get(RestaurantSettings, restaurant_id)
        for name, value in change.model_dump(exclude_none=True).items():
            setattr(settings, name, value)
    ctx.refresh_live()
    return details(ctx, user_id, restaurant_id)


def _require_owner(s: Session, user_id: str, restaurant_id: str) -> None:
    if require_member(s, user_id, restaurant_id).role != "owner":
        raise TwiggyError("FORBIDDEN", "Only the restaurant’s owner can do this.")


def add_staff(ctx: Context, user_id: str, restaurant_id: str, email: str, code: str) -> dict:
    with ctx.db.tx() as s:
        _require_owner(s, user_id, restaurant_id)
        person = s.scalar(select(User).where(User.email == email.strip().lower(), ~User.is_eval))
        # One answer for both, so the form can't be used to find out who has an account.
        if not person or not hmac.compare_digest(team_code(ctx, person.id), code.strip().upper()):
            raise TwiggyError("NOT_FOUND", "That email and team code don’t belong together.", "Ask them to open the Partner page on Twiggy and read you their team code.")
        if s.get(RestaurantMember, (restaurant_id, person.id)):
            raise TwiggyError("ALREADY_DONE", f"{first_name(person.name)} is already on the team.")
        s.add(RestaurantMember(restaurant_id=restaurant_id, user_id=person.id, role="staff"))
        added = person.id
    ctx.events.publish(added, {"type": "roles.changed"})
    return details(ctx, user_id, restaurant_id)


def remove_staff(ctx: Context, user_id: str, restaurant_id: str, staff_id: str) -> dict:
    with ctx.db.tx() as s:
        _require_owner(s, user_id, restaurant_id)
        member = s.get(RestaurantMember, (restaurant_id, staff_id))
        if not member or member.role == "owner":
            raise TwiggyError("NOT_FOUND", "No such person on the staff.")
        s.delete(member)
    ctx.events.publish(staff_id, {"type": "roles.changed"})
    return details(ctx, user_id, restaurant_id)


# ---------- menu ----------


def menu(ctx: Context, user_id: str, restaurant_id: str) -> list[dict]:
    with ctx.db.read() as s:
        require_member(s, user_id, restaurant_id)
    return [{
        "dish_id": d.id, "name": d.name, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly, "spice_level": d.spice_level,
        "allergens": d.allergens, "price_inr": d.price, "prep_minutes": d.prep_minutes, "sold_out": d.state == "sold_out",
        "added_by_partner": d.id not in ctx.catalog.dishes,
    } for d in sorted(ctx.live.by_restaurant[restaurant_id], key=lambda d: (d.name, d.price))]


def _change_dish(ctx: Context, user_id: str, restaurant_id: str, dish_id: str, **changes) -> list[dict]:
    with ctx.db.tx() as s:
        require_member(s, user_id, restaurant_id)
        dish = s.get(Dish, dish_id)
        if not dish or dish.restaurant_id != restaurant_id:
            raise TwiggyError("NOT_FOUND", "That dish isn’t on your menu.")
        row = s.get(DishChange, dish_id, with_for_update=True) or DishChange(dish_id=dish_id, state="on")
        if row.state == "removed":
            raise TwiggyError("NOT_FOUND", "That dish isn’t on your menu any more.")
        for name, value in changes.items():
            setattr(row, name, value)
        row.changed_by = user_id
        s.add(row)
    ctx.refresh_live()
    ctx.events.publish(f"restaurant:{restaurant_id}", {"type": "kitchen.changed", "restaurant_id": restaurant_id})
    return menu(ctx, user_id, restaurant_id)


def edit_dish(ctx: Context, user_id: str, restaurant_id: str, dish_id: str, edit: DishEdit) -> list[dict]:
    """A changed price or allergen counts at once: carts show it, and an order previewed before it is refused."""
    changes = {"price": edit.price_inr, "prep_minutes": edit.prep_minutes, "allergens": edit.allergens}
    changes = {k: v for k, v in changes.items() if v is not None}
    if edit.sold_out is not None:
        changes["state"] = "sold_out" if edit.sold_out else "on"
    return _change_dish(ctx, user_id, restaurant_id, dish_id, **changes)


def remove_dish(ctx: Context, user_id: str, restaurant_id: str, dish_id: str) -> list[dict]:
    return _change_dish(ctx, user_id, restaurant_id, dish_id, state="removed")


def add_dish(ctx: Context, user_id: str, restaurant_id: str, new: NewDish) -> list[dict]:
    assert_plain_name(new.name)
    if new.jain_friendly and new.veg_type != "veg":
        raise TwiggyError("VALIDATION", "A Jain dish has to be vegetarian.")
    with ctx.db.setup() as s:  # one at a time, because the id is the next free number
        require_member(s, user_id, restaurant_id)
        names = {d.name.lower() for d in ctx.live.by_restaurant[restaurant_id]}
        if new.name.lower() in names:
            raise TwiggyError("ALREADY_DONE", f"{new.name} is already on your menu.")
        s.add(Dish(
            id=next_id(s, Dish, "D", 4), restaurant_id=restaurant_id, name=new.name, veg_type=new.veg_type, jain_friendly=new.jain_friendly,
            spice_level=new.spice_level, allergens=sorted(set(new.allergens)), price=new.price_inr, prep_minutes=new.prep_minutes, rating=0,
            added_by_partner=True,
        ))
    ctx.refresh_live()
    return menu(ctx, user_id, restaurant_id)
