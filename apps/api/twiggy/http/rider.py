"""The delivery partner's side. Website sessions only."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from ..domain import riders
from ..schemas import RiderScreen
from .auth import Ctx, WebUserId
from .partner import OK, Switch

router = APIRouter(prefix="/api/rider", tags=["riders"])


class Position(BaseModel):
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)


class HandOver(BaseModel):
    code: str = Field(pattern=r"^\d{4}$")
    cash_inr: int = Field(gt=0)


class Problem(BaseModel):
    problem: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


@router.get("", response_model=RiderScreen)
def screen(ctx: Ctx, user_id: WebUserId):
    return riders.screen(ctx, user_id)


@router.put("/online", response_model=RiderScreen)
def set_online(body: Switch, ctx: Ctx, user_id: WebUserId):
    riders.set_online(ctx, user_id, body.on)
    return riders.screen(ctx, user_id)


@router.post("/ping")
def ping(body: Position, ctx: Ctx, user_id: WebUserId):
    riders.ping(ctx, user_id, body.lat, body.lng)
    return OK


@router.post("/orders/{order_id}/take", response_model=RiderScreen)
def take(order_id: str, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.take(user_id, order_id)
    return riders.screen(ctx, user_id)


@router.post("/orders/{order_id}/skip", response_model=RiderScreen)
def skip(order_id: str, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.skip(user_id, order_id)
    return riders.screen(ctx, user_id)


@router.post("/orders/{order_id}/arrive", response_model=RiderScreen)
def arrive(order_id: str, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.arrive(user_id, order_id)
    return riders.screen(ctx, user_id)


@router.post("/orders/{order_id}/pick-up", response_model=RiderScreen)
def pick_up(order_id: str, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.pick_up(user_id, order_id)
    return riders.screen(ctx, user_id)


@router.post("/orders/{order_id}/hand-over", response_model=RiderScreen)
def hand_over(order_id: str, body: HandOver, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.hand_over(user_id, order_id, body.code, body.cash_inr)
    return riders.screen(ctx, user_id)


@router.post("/orders/{order_id}/drop", response_model=RiderScreen)
def drop(order_id: str, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.drop(user_id, order_id)
    return riders.screen(ctx, user_id)


@router.post("/orders/{order_id}/problem", response_model=RiderScreen)
def report(order_id: str, body: Problem, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.report(user_id, order_id, body.problem)
    return riders.screen(ctx, user_id)
