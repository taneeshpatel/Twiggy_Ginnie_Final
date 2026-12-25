"""Becoming a partner, and the restaurant's side. Website sessions only: access tokens never carry these powers."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from ..domain import kitchen, roles
from ..schemas import (
    City, DetailsEdit, DishEdit, DishId, KitchenBoard, KitchenDetails, KitchenDish, KitchenOrder, MyApplication, MyRestaurant, NewDish, NewRestaurant,
    RejectReason, RestaurantId, Roles, Vehicle,
)
from .auth import Ctx, RateLimit, WebUserId

router = APIRouter(prefix="/api", tags=["partners"])
OK = {"ok": True}
team_tries = RateLimit(10)
Message = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class RestaurantRequest(BaseModel):
    restaurant_id: RestaurantId
    message: Message = ""


class NewRestaurantRequest(NewRestaurant):
    message: Message = ""


class Staff(BaseModel):
    email: str = Field(max_length=200)
    code: str = Field(max_length=20)  # their team code, which only they can see


class RiderRequest(BaseModel):
    city: City
    vehicle: Vehicle
    message: Message = ""


class Switch(BaseModel):
    on: bool


class Accept(BaseModel):
    cook_minutes: int = Field(ge=5, le=90)


class Reject(BaseModel):
    reason: RejectReason


@router.get("/roles", response_model=Roles)
def my_roles(ctx: Ctx, user_id: WebUserId):
    with ctx.db.read() as s:
        return roles.roles_of(ctx, s, user_id)


@router.post("/applications/restaurant", status_code=201, response_model=MyApplication)
def apply_for_restaurant(body: RestaurantRequest, ctx: Ctx, user_id: WebUserId):
    return roles.apply_for_restaurant(ctx, user_id, body.restaurant_id, body.message)


@router.post("/applications/new-restaurant", status_code=201, response_model=MyApplication)
def apply_with_new_restaurant(body: NewRestaurantRequest, ctx: Ctx, user_id: WebUserId):
    return roles.apply_with_new_restaurant(ctx, user_id, NewRestaurant(**body.model_dump(exclude={"message"})), body.message)


@router.post("/applications/rider", status_code=201, response_model=MyApplication)
def apply_to_deliver(body: RiderRequest, ctx: Ctx, user_id: WebUserId):
    return roles.apply_to_deliver(ctx, user_id, body.city, body.vehicle, body.message)


@router.get("/kitchen/{restaurant_id}", response_model=KitchenBoard)
def board(restaurant_id: str, ctx: Ctx, user_id: WebUserId):
    return kitchen.board(ctx, user_id, restaurant_id)


@router.put("/kitchen/{restaurant_id}/open", response_model=MyRestaurant)
def set_open(restaurant_id: str, body: Switch, ctx: Ctx, user_id: WebUserId):
    return kitchen.set_open(ctx, user_id, restaurant_id, body.on)


@router.get("/kitchen/{restaurant_id}/past", response_model=list[KitchenOrder])
def past_orders(restaurant_id: str, ctx: Ctx, user_id: WebUserId):
    return kitchen.past_orders(ctx, user_id, restaurant_id)


@router.get("/kitchen/{restaurant_id}/menu", response_model=list[KitchenDish])
def menu(restaurant_id: str, ctx: Ctx, user_id: WebUserId):
    return kitchen.menu(ctx, user_id, restaurant_id)


@router.post("/kitchen/{restaurant_id}/menu", status_code=201, response_model=list[KitchenDish])
def add_dish(restaurant_id: str, body: NewDish, ctx: Ctx, user_id: WebUserId):
    return kitchen.add_dish(ctx, user_id, restaurant_id, body)


@router.patch("/kitchen/{restaurant_id}/menu/{dish_id}", response_model=list[KitchenDish])
def edit_dish(restaurant_id: str, dish_id: DishId, body: DishEdit, ctx: Ctx, user_id: WebUserId):
    return kitchen.edit_dish(ctx, user_id, restaurant_id, dish_id, body)


@router.delete("/kitchen/{restaurant_id}/menu/{dish_id}", response_model=list[KitchenDish])
def remove_dish(restaurant_id: str, dish_id: DishId, ctx: Ctx, user_id: WebUserId):
    return kitchen.remove_dish(ctx, user_id, restaurant_id, dish_id)


@router.get("/kitchen/{restaurant_id}/details", response_model=KitchenDetails)
def details(restaurant_id: str, ctx: Ctx, user_id: WebUserId):
    return kitchen.details(ctx, user_id, restaurant_id)


@router.patch("/kitchen/{restaurant_id}/details", response_model=KitchenDetails)
def edit_details(restaurant_id: str, body: DetailsEdit, ctx: Ctx, user_id: WebUserId):
    return kitchen.edit_details(ctx, user_id, restaurant_id, body)


@router.post("/kitchen/{restaurant_id}/team", response_model=KitchenDetails)
def add_staff(restaurant_id: str, body: Staff, ctx: Ctx, user_id: WebUserId):
    team_tries.count(ctx.config, user_id, team_tries.limit)
    return kitchen.add_staff(ctx, user_id, restaurant_id, body.email, body.code)


@router.delete("/kitchen/{restaurant_id}/team/{staff_id}", response_model=KitchenDetails)
def remove_staff(restaurant_id: str, staff_id: str, ctx: Ctx, user_id: WebUserId):
    return kitchen.remove_staff(ctx, user_id, restaurant_id, staff_id)


@router.post("/kitchen/orders/{order_id}/accept")
def accept(order_id: str, body: Accept, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.accept(user_id, order_id, body.cook_minutes)
    return OK


@router.post("/kitchen/orders/{order_id}/start")
def start_cooking(order_id: str, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.start_cooking(user_id, order_id)
    return OK


@router.post("/kitchen/orders/{order_id}/ready")
def ready(order_id: str, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.ready(user_id, order_id)
    return OK


@router.post("/kitchen/orders/{order_id}/reject")
def reject(order_id: str, body: Reject, ctx: Ctx, user_id: WebUserId):
    ctx.fulfilment.reject(user_id, order_id, body.reason)
    return OK
