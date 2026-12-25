"""Approvals and stuck orders. Every route needs the admin role, checked in the database each time."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..domain import leaving, operations, riders, roles
from ..schemas import AdminRider, ApplicationForAdmin, LiveOrder, RunningRestaurant
from .auth import Ctx, WebUserId
from .partner import OK, Message

router = APIRouter(prefix="/api/admin", tags=["admin"])


def admin_user(ctx: Ctx, user_id: WebUserId) -> str:
    with ctx.db.read() as s:
        roles.require_admin(s, user_id)
    return user_id


AdminId = Annotated[str, Depends(admin_user)]


class Decision(BaseModel):
    approve: bool
    reply: Message = ""


class NewRider(BaseModel):
    rider_id: str | None  # null hands the delivery to the simulator


@router.get("/applications", response_model=list[ApplicationForAdmin])
def applications(ctx: Ctx, _: AdminId):
    return roles.applications(ctx)


@router.post("/applications/{application_id}", response_model=list[ApplicationForAdmin])
def decide(application_id: str, body: Decision, ctx: Ctx, admin_id: AdminId):
    roles.decide(ctx, admin_id, application_id, body.approve, body.reply)
    return roles.applications(ctx)


@router.get("/orders", response_model=list[LiveOrder])
def live_orders(ctx: Ctx, _: AdminId):
    return operations.live_orders(ctx)


@router.get("/riders", response_model=list[AdminRider])
def all_riders(ctx: Ctx, _: AdminId):
    return riders.all_riders(ctx)


@router.delete("/riders/{rider_id}", response_model=list[AdminRider])
def remove_rider(rider_id: str, ctx: Ctx, _: AdminId):
    leaving.remove_rider(ctx, rider_id)
    return riders.all_riders(ctx)


@router.get("/restaurants", response_model=list[RunningRestaurant])
def running_restaurants(ctx: Ctx, _: AdminId):
    return roles.running_restaurants(ctx)


@router.delete("/restaurants/{restaurant_id}", response_model=list[RunningRestaurant])
def close_restaurant(restaurant_id: str, ctx: Ctx, _: AdminId):
    leaving.close_restaurant(ctx, restaurant_id)
    return roles.running_restaurants(ctx)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, ctx: Ctx, admin_id: AdminId):
    ctx.fulfilment.cancel_for_admin(admin_id, order_id)
    return OK


@router.post("/orders/{order_id}/ready")
def mark_ready(order_id: str, ctx: Ctx, admin_id: AdminId):
    ctx.fulfilment.mark_ready_for_admin(admin_id, order_id)
    return OK


@router.post("/orders/{order_id}/finish")
def finish(order_id: str, ctx: Ctx, admin_id: AdminId):
    ctx.fulfilment.finish_for_admin(admin_id, order_id)
    return OK


@router.post("/orders/{order_id}/rider")
def reassign(order_id: str, body: NewRider, ctx: Ctx, admin_id: AdminId):
    ctx.fulfilment.reassign(admin_id, order_id, body.rider_id)
    return OK
