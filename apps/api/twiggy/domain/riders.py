"""A rider's own screen: the online switch, the offer, the delivery in hand and past ones."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from ..catalog import CITY_CENTRES, haversine_km
from ..db import Delivery, DeliveryOffer, Order, OrderItem, Rider, User
from ..errors import TwiggyError
from ..util import iso, utcnow
from .fulfilment import WITH_RIDER, withdraw_rider
from .roles import require_rider
from .users import MAX_KM_FROM_CENTRE, first_name

if TYPE_CHECKING:
    from .context import Context


def _place(ctx: Context, restaurant_id: str) -> dict:
    r = ctx.live.restaurants[restaurant_id]
    return {"name": r.name, "lat": r.lat, "lng": r.lng}


def screen(ctx: Context, user_id: str) -> dict:
    with ctx.db.read() as s:
        rider = require_rider(s, user_id)
        offer = s.execute(
            select(DeliveryOffer, Order).join(Order, Order.id == DeliveryOffer.order_id)
            .where(DeliveryOffer.rider_id == user_id, DeliveryOffer.state == "open", DeliveryOffer.expires_at > utcnow())
        ).first()
        job = s.execute(
            select(Delivery, Order, User.name).join(Order, Order.id == Delivery.order_id).join(User, User.id == Order.user_id)
            .where(Delivery.rider_id == user_id, Delivery.step.in_(WITH_RIDER))
        ).first()
        shown = [row.id for row in ([offer[1]] if offer else []) + ([job[1]] if job else [])]
        items = s.scalars(select(OrderItem).where(OrderItem.order_id.in_(shown)).order_by(OrderItem.position)).all() if shown else []
        past = s.execute(
            select(Delivery, Order.restaurant_id).join(Order, Order.id == Delivery.order_id)
            .where(Delivery.rider_id == user_id, Delivery.step == "DELIVERED").order_by(Delivery.delivered_at.desc()).limit(30)
        ).all()
    out = {"city": rider.city, "vehicle": rider.vehicle, "is_online": rider.is_online, "offer": None, "job": None, "history": [
        {"order_id": d.order_id, "restaurant": ctx.live.restaurants[r].name, "delivered_at": iso(d.delivered_at), "cash_inr": d.cash_inr} for d, r in past
    ]}
    if offer:
        o, place = offer[1], _place(ctx, offer[1].restaurant_id)
        out["offer"] = {
            "order_id": o.id, "restaurant": place, "cash_inr": o.total_inr, "expires_at": iso(offer[0].expires_at),
            "to_restaurant_km": round(haversine_km(rider.lat, rider.lng, place["lat"], place["lng"]), 1) if rider.lat is not None else None,
            "trip_km": round(haversine_km(place["lat"], place["lng"], o.lat, o.lng), 1), "items": sum(i.quantity for i in items if i.order_id == o.id),
        }
    if job:
        d, o, customer = job
        out["job"] = {
            "order_id": o.id, "step": d.step, "restaurant": _place(ctx, o.restaurant_id), "customer": first_name(customer),
            "address": {"label": o.address_label, "line": o.address_line, "city": o.city, "lat": o.lat, "lng": o.lng},
            "items": [{"name": i.name, "quantity": i.quantity, "veg_type": ctx.live.dishes[i.dish_id].veg_type} for i in items if i.order_id == o.id],
            "cash_inr": o.total_inr, "pickup_code": d.pickup_code, "food_ready": o.ready_at is not None, "problem": d.problem,
        }
    return out


def set_online(ctx: Context, user_id: str, is_online: bool) -> None:
    """Going offline stops new offers. A delivery in hand still has to be finished."""
    with ctx.db.tx() as s:
        rider = require_rider(s, user_id)
        rider.is_online, rider.seen_at = is_online, utcnow()
        if not is_online:
            withdraw_rider(s, user_id)
    ctx.fulfilment.moving = True


def ping(ctx: Context, user_id: str, lat: float | None, lng: float | None) -> None:
    """Every few seconds while the rider's page is open: still here, and where. The customer sees the position only during their delivery."""
    with ctx.db.tx() as s:
        rider = require_rider(s, user_id)
        rider.seen_at = utcnow()
        if lat is None or lng is None:
            return
        centre = CITY_CENTRES[rider.city]
        if haversine_km(centre[0], centre[1], lat, lng) > MAX_KM_FROM_CENTRE:
            raise TwiggyError("VALIDATION", f"You’re too far from {rider.city}, where you deliver.")
        rider.lat, rider.lng = lat, lng
        order = s.execute(
            select(Order.id, Order.user_id).join(Delivery, Delivery.order_id == Order.id).where(Delivery.rider_id == user_id, Delivery.step.in_(WITH_RIDER))
        ).first()
    if order:
        ctx.events.publish(order.user_id, {"type": "order.rider_moved", "order_id": order.id, "lat": lat, "lng": lng})


def all_riders(ctx: Context) -> list[dict]:
    busy = select(func.count()).where(Delivery.rider_id == Rider.user_id, Delivery.step.in_(WITH_RIDER)).scalar_subquery()
    with ctx.db.read() as s:
        rows = s.execute(select(Rider, User.name, busy).join(User, User.id == Rider.user_id).order_by(Rider.city, User.name)).all()
    return [{"user_id": r.user_id, "name": name, "city": r.city, "vehicle": r.vehicle, "is_online": r.is_online, "busy": bool(n)} for r, name, n in rows]
