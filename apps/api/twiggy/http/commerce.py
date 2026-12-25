"""Search, menus, cart, checkout, orders and live updates (M2, G2, G3)."""

import asyncio
import json
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from ..domain import roles, tastes
from ..domain.users import get_user, to_profile
from ..errors import TwiggyError
from ..schemas import Cart, City, DishId, Menu, Positive, Preview, SearchFilters, SearchResponse, SessionConstraints, Storefront, Taste, TasteKind, TrackedOrder, Usual
from .auth import Caller, Ctx, UserId, current_caller

# Fields a handler leaves out (an issue without a dish, say) stay out of the JSON, as the web app's types expect.
router = APIRouter(prefix="/api", tags=["commerce"])
SPARSE = {"response_model_exclude_unset": True}
HEARTBEAT_S = 15
LONGEST_S = 1800  # then the stream ends, and a browser that is still there connects again
CHECK_EVERY_S = 5
MAX_STREAMS = 20


def _profile(ctx, user_id: str) -> dict:
    with ctx.db.read() as s:
        return to_profile(get_user(s, user_id))


# ---------- catalogue ----------


@router.post("/search", response_model=SearchResponse)
def search(ctx: Ctx, user_id: UserId, filters: SearchFilters | None = None):
    profile = _profile(ctx, user_id)
    return ctx.catalog_for(profile).search(profile, filters or SearchFilters())


@router.get("/storefront", response_model=Storefront)
def storefront(ctx: Ctx, user_id: UserId, city: City | None = None):
    profile = _profile(ctx, user_id)
    return ctx.catalog_for(profile).storefront(profile, city or profile["address"]["city"])


@router.get("/restaurants/{restaurant_id}/menu", response_model=Menu)
def menu(restaurant_id: str, ctx: Ctx, user_id: UserId, constraints: Annotated[str | None, Query(description="JSON")] = None):
    try:
        limits = SessionConstraints.model_validate_json(constraints) if constraints else None
    except ValidationError:
        raise TwiggyError("VALIDATION", "constraints is not valid.") from None
    profile = _profile(ctx, user_id)
    found = ctx.catalog_for(profile).menu(profile, restaurant_id, limits)
    if not found:
        raise TwiggyError("NOT_FOUND", f"No restaurant with id {restaurant_id}.")
    return found


# ---------- cart ----------


class AddItem(BaseModel):
    dish_id: DishId
    quantity: int = 1
    constraints: SessionConstraints | None = None
    replace_restaurant: bool | None = None


class SetQuantity(BaseModel):
    quantity: int = Field(ge=0)
    constraints: SessionConstraints | None = None


class Swap(BaseModel):
    old_dish_id: DishId
    new_dish_id: DishId
    constraints: SessionConstraints | None = None


@router.get("/cart", response_model=Cart, **SPARSE)
def view_cart(ctx: Ctx, user_id: UserId):
    return ctx.carts.view(user_id)


@router.post("/cart/items", response_model=Cart, **SPARSE)
def add_item(body: AddItem, ctx: Ctx, user_id: UserId):
    return ctx.carts.add(user_id, body.dish_id, body.quantity, body.constraints, bool(body.replace_restaurant))


@router.patch("/cart/items/{dish_id}", response_model=Cart, **SPARSE)
def set_quantity(dish_id: DishId, body: SetQuantity, ctx: Ctx, user_id: UserId):
    return ctx.carts.set_quantity(user_id, dish_id, body.quantity, body.constraints)


@router.delete("/cart/items/{dish_id}", response_model=Cart, **SPARSE)
def remove_item(dish_id: DishId, ctx: Ctx, user_id: UserId):
    return ctx.carts.set_quantity(user_id, dish_id, 0)


@router.post("/cart/replace", response_model=Cart, **SPARSE)
def swap_item(body: Swap, ctx: Ctx, user_id: UserId):
    return ctx.carts.replace(user_id, body.old_dish_id, body.new_dish_id, body.constraints)


@router.delete("/cart", response_model=Cart, **SPARSE)
def clear_cart(ctx: Ctx, user_id: UserId):
    return ctx.carts.clear(user_id)


# ---------- checkout and orders ----------


class PreviewRequest(BaseModel):
    constraints: SessionConstraints | None = None


class PlaceRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=64)
    acknowledge_total_inr: Positive | None = None
    kitchen_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


@router.post("/checkout/preview", response_model=Preview, **SPARSE)
def preview(ctx: Ctx, user_id: UserId, body: PreviewRequest | None = None):
    return ctx.orders.preview(user_id, body.constraints if body else None)


@router.post("/checkout/place", status_code=201, response_model=TrackedOrder)
def place(body: PlaceRequest, ctx: Ctx, user_id: UserId):
    return ctx.orders.place(user_id, body.confirmation_id, body.acknowledge_total_inr, body.kitchen_note)


@router.get("/orders", response_model=list[TrackedOrder])
def orders(ctx: Ctx, user_id: UserId):
    return ctx.orders.list(user_id)


@router.get("/orders/{order_id}", response_model=TrackedOrder)
def order(order_id: str, ctx: Ctx, user_id: UserId):
    return ctx.orders.track(user_id, order_id)


@router.post("/orders/{order_id}/cancel", response_model=TrackedOrder)
def cancel(order_id: str, ctx: Ctx, user_id: UserId):
    return ctx.fulfilment.cancel(user_id, order_id)


@router.get("/memory/usuals", response_model=list[Usual])
def usuals(ctx: Ctx, user_id: UserId):
    return ctx.orders.usuals(user_id)


@router.delete("/memory/usuals")
def forget_usuals(ctx: Ctx, user_id: UserId):
    ctx.orders.forget_usuals(user_id)
    return {"ok": True}


@router.get("/memory/tastes", response_model=list[Taste])
def my_tastes(ctx: Ctx, user_id: UserId):
    with ctx.db.read() as s:
        return tastes.list_tastes(s, user_id)


@router.delete("/memory/tastes", response_model=list[Taste])
def forget_tastes(ctx: Ctx, user_id: UserId, kind: TasteKind | None = None, value: Annotated[str | None, Query(max_length=40)] = None):
    """One taste, or all of them without a query."""
    with ctx.db.tx() as s:
        tastes.forget(s, user_id, kind, value)
        return tastes.list_tastes(s, user_id)


# ---------- live updates ----------


def _channels(ctx, caller: Caller) -> list[str]:
    if caller.via == "token":
        return [caller.user_id]
    with ctx.db.read() as s:
        found = roles.roles_of(ctx, s, caller.user_id)
    return [caller.user_id] + [f"restaurant:{r['restaurant_id']}" for r in found["restaurants"]] + (["admin"] if found["is_admin"] else [])


@router.get("/events")
async def events(ctx: Ctx, caller: Annotated[Caller, Depends(current_caller)], request: Request):
    """Server-sent events for the caller's cart, orders and groups. One stream per tab.

    Restaurants, riders and admins are also told when to load their screen again. Those events carry no
    data, so what someone may see is always decided by the request that follows.
    """
    # The website's host keeps the line to us open after a tab has gone, so the oldest streams are most likely nobody's.
    ctx.events.make_room(caller.user_id, MAX_STREAMS)
    channels = await run_in_threadpool(_channels, ctx, caller)

    async def allowed() -> bool:
        """Still signed in, and with the same roles? Asked before something is sent, so an idle stream leaves the database asleep."""
        try:
            now = await run_in_threadpool(current_caller, request, ctx)
            return now == caller and await run_in_threadpool(_channels, ctx, caller) == channels
        except TwiggyError:
            return False

    async def stream():
        with ctx.events.subscribe(*channels) as queue:
            yield "retry: 3000\n\n"
            seq, started = 0, time.monotonic()
            checked = started
            while time.monotonic() - started < LONGEST_S and not await request.is_disconnected():
                try:
                    event = await asyncio.wait_for(queue.get(), HEARTBEAT_S)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                if event is None:
                    return
                if time.monotonic() - checked > CHECK_EVERY_S:
                    if not await allowed():
                        return  # the browser connects again, with what it may see now
                    checked = time.monotonic()
                seq += 1
                yield f"id: {seq}\nevent: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                if event["type"] == "roles.changed":
                    return

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"cache-control": "no-cache, no-transform", "x-accel-buffering": "no"})
