"""Saved addresses, favourite restaurants and dishes, and order ratings."""

from fastapi import APIRouter
from pydantic import BaseModel

from ..domain import personal
from ..domain.users import get_user
from ..errors import TwiggyError
from ..schemas import DishId, NewAddress, NewRating, Rating, RestaurantId, SavedAddress
from .auth import Ctx, UserId

router = APIRouter(prefix="/api", tags=["personal"])


class WeatherNow(BaseModel):
    """`kind` is null on an ordinary day, or when nobody knows."""

    city: str
    kind: str | None = None
    degrees: int | None = None


@router.get("/weather", response_model=WeatherNow)
def weather(ctx: Ctx, user_id: UserId):
    with ctx.db.read() as s:
        city = get_user(s, user_id).city
    now = ctx.weather.now(city)
    return {"city": city, "kind": now.kind, "degrees": now.degrees} if now else {"city": city}


@router.get("/addresses", response_model=list[SavedAddress])
def addresses(ctx: Ctx, user_id: UserId):
    with ctx.db.read() as s:
        return personal.list_addresses(s, user_id)


@router.post("/addresses", status_code=201, response_model=list[SavedAddress])
def add_address(body: NewAddress, ctx: Ctx, user_id: UserId):
    with ctx.db.tx() as s:
        return personal.add_address(s, user_id, body)


@router.post("/addresses/{address_id}/use", response_model=list[SavedAddress])
def use_address(address_id: str, ctx: Ctx, user_id: UserId):
    with ctx.db.tx() as s:
        return personal.use_address(s, user_id, address_id)


@router.delete("/addresses/{address_id}", response_model=list[SavedAddress])
def remove_address(address_id: str, ctx: Ctx, user_id: UserId):
    with ctx.db.tx() as s:
        return personal.remove_address(s, user_id, address_id)


@router.get("/favourites", response_model=list[str])
def favourites(ctx: Ctx, user_id: UserId):
    with ctx.db.read() as s:
        return personal.list_favourites(s, user_id)


def _set_favourite(ctx: Ctx, user_id: str, restaurant_id: str, on: bool) -> list[str]:
    if restaurant_id not in ctx.live.restaurants:
        raise TwiggyError("NOT_FOUND", f"No restaurant with id {restaurant_id}.")
    with ctx.db.tx() as s:
        return personal.set_favourite(s, user_id, restaurant_id, on)


@router.put("/favourites/{restaurant_id}", response_model=list[str])
def add_favourite(restaurant_id: RestaurantId, ctx: Ctx, user_id: UserId):
    return _set_favourite(ctx, user_id, restaurant_id, True)


@router.delete("/favourites/{restaurant_id}", response_model=list[str])
def remove_favourite(restaurant_id: RestaurantId, ctx: Ctx, user_id: UserId):
    return _set_favourite(ctx, user_id, restaurant_id, False)


def _on_a_menu(ctx: Ctx, dish_id: str) -> bool:
    dish = ctx.live.dishes.get(dish_id)
    return dish is not None and dish.state != "removed"


@router.get("/favourite-dishes", response_model=list[str])
def favourite_dishes(ctx: Ctx, user_id: UserId):
    with ctx.db.read() as s:
        # A dish that its restaurant took off the menu can't be shown, so it isn't counted either.
        return [d for d in personal.list_favourite_dishes(s, user_id) if _on_a_menu(ctx, d)]


@router.put("/favourite-dishes/{dish_id}", response_model=list[str])
def add_favourite_dish(dish_id: DishId, ctx: Ctx, user_id: UserId):
    if not _on_a_menu(ctx, dish_id):
        raise TwiggyError("NOT_FOUND", f"No dish with id {dish_id}.")
    with ctx.db.tx() as s:
        personal.set_favourite_dish(s, user_id, dish_id, True)
    return favourite_dishes(ctx, user_id)


@router.delete("/favourite-dishes/{dish_id}", response_model=list[str])
def remove_favourite_dish(dish_id: DishId, ctx: Ctx, user_id: UserId):
    with ctx.db.tx() as s:
        personal.set_favourite_dish(s, user_id, dish_id, False)
    return favourite_dishes(ctx, user_id)


@router.get("/ratings", response_model=list[Rating])
def ratings(ctx: Ctx, user_id: UserId):
    with ctx.db.read() as s:
        return personal.list_ratings(s, user_id)


@router.put("/orders/{order_id}/rating", response_model=Rating)
def rate_order(order_id: str, body: NewRating, ctx: Ctx, user_id: UserId):
    with ctx.db.tx() as s:
        return personal.rate_order(s, user_id, order_id, body)
