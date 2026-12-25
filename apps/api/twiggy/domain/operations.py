"""What the admin watches: orders on their way, and the ones that got stuck."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from ..db import Delivery, Order, OrderEvent, User
from ..util import iso, utcnow
from .fulfilment import ACTIVE, WITH_RIDER
from .users import first_name

if TYPE_CHECKING:
    from .context import Context

LATE = timedelta(minutes=15)


def _stuck(o: Order, d: Delivery | None, cooking_since) -> str | None:
    """Why nobody is moving this order. The simulator never gets stuck, so this is always about a person."""
    now = utcnow()
    if d and d.problem:
        return f"The rider reported a problem: {d.problem}"
    if o.status == "PREPARING" and not o.ready_at and o.kitchen == "partner" and now - cooking_since > timedelta(minutes=o.cook_minutes or 0) + LATE:
        return "The kitchen is much later than it said."
    if d and d.mode == "partner":
        if o.status == "PREPARING" and o.ready_at and d.step in WITH_RIDER and now - o.ready_at > LATE:
            return "The food is ready, but the rider hasn’t picked it up."
        if o.status == "OUT_FOR_DELIVERY" and now - d.picked_up_at > timedelta(hours=1):
            return "The rider picked this up over an hour ago."
    return None


def live_orders(ctx: Context) -> list[dict]:
    with ctx.db.read() as s:
        customer = User.__table__.alias("customer")
        rows = s.execute(
            select(Order, customer.c.name, Delivery, User.name).join(customer, customer.c.id == Order.user_id)
            .outerjoin(Delivery, Delivery.order_id == Order.id).outerjoin(User, User.id == Delivery.rider_id)
            .where(Order.status.in_(ACTIVE), ~customer.c.is_eval).order_by(Order.placed_at).limit(200)
        ).all()
        cooking = dict(s.execute(
            select(OrderEvent.order_id, OrderEvent.at).where(OrderEvent.order_id.in_([r[0].id for r in rows]), OrderEvent.status == "PREPARING", OrderEvent.step.is_(None))
        ).all())
    out = [{
        "order_id": o.id, "restaurant": ctx.live.restaurants[o.restaurant_id].name, "city": o.city, "customer": first_name(name), "status": o.status,
        "kitchen": o.kitchen, "delivery": None if d is None or d.step == "SEARCHING" else d.mode, "delivery_step": d.step if d else None,
        "rider": rider if d and d.step in WITH_RIDER else None, "food_ready": o.ready_at is not None, "placed_at": iso(o.placed_at),
        "stuck": _stuck(o, d, cooking.get(o.id)),
    } for o, name, d, rider in rows]
    return sorted(out, key=lambda x: x["stuck"] is None)
