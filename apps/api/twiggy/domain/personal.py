"""What a customer keeps on their account: saved addresses, favourite restaurants and dishes, and ratings of their own orders."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import Favourite, FavouriteDish, Order, OrderRating, SavedAddress, insert_into
from ..errors import TwiggyError
from ..schemas import Address, NewAddress, NewRating, ProfilePatch
from ..util import random_id, utcnow
from .users import assert_near_city, get_user, update_profile

MAX_ADDRESSES = 10


# ---------- addresses ----------


def _fields(a: SavedAddress) -> dict:
    return {"label": a.label, "line": a.line, "city": a.city, "lat": a.lat, "lng": a.lng}


def _rows(s: Session, user_id: str) -> list[SavedAddress]:
    return list(s.scalars(select(SavedAddress).where(SavedAddress.user_id == user_id).order_by(SavedAddress.created_at)))


def _in_use(s: Session, user_id: str) -> dict:
    u = get_user(s, user_id)
    return {"label": u.address_label, "line": u.address_line, "city": u.city, "lat": u.lat, "lng": u.lng}


def list_addresses(s: Session, user_id: str) -> list[dict]:
    """Saved addresses. The one in use comes first when it was never saved, for example the one from sign-up."""
    current = _in_use(s, user_id)
    out = [{"id": a.id, **_fields(a), "current": _fields(a) == current} for a in _rows(s, user_id)]
    return out if any(a["current"] for a in out) else [{"id": "current", **current, "current": True}, *out]


def _keep_current(s: Session, user_id: str) -> None:
    """Saves the address in use before another replaces it, so it isn't lost."""
    current = _in_use(s, user_id)
    if not any(_fields(a) == current for a in _rows(s, user_id)):
        s.add(SavedAddress(id=random_id("adr_", 12), user_id=user_id, **current))
        s.flush()


def add_address(s: Session, user_id: str, address: NewAddress) -> list[dict]:
    """Saves an address and starts using it."""
    assert_near_city(address.model_dump())
    if len(_rows(s, user_id)) >= MAX_ADDRESSES:
        raise TwiggyError("VALIDATION", f"You can save up to {MAX_ADDRESSES} addresses.", "Delete one first.")
    _keep_current(s, user_id)
    s.add(SavedAddress(id=random_id("adr_", 12), user_id=user_id, **address.model_dump()))
    s.flush()
    update_profile(s, user_id, ProfilePatch(address=Address(**address.model_dump())))
    return list_addresses(s, user_id)


def _own_address(s: Session, user_id: str, address_id: str) -> SavedAddress:
    row = s.get(SavedAddress, address_id)
    if not row or row.user_id != user_id:
        raise TwiggyError("NOT_FOUND", "No such address on this account.")
    return row


def use_address(s: Session, user_id: str, address_id: str) -> list[dict]:
    row = _own_address(s, user_id, address_id)
    _keep_current(s, user_id)
    if _fields(row) != _in_use(s, user_id):
        update_profile(s, user_id, ProfilePatch(address=Address(**_fields(row))))
    return list_addresses(s, user_id)


def remove_address(s: Session, user_id: str, address_id: str) -> list[dict]:
    row = _own_address(s, user_id, address_id)
    if _fields(row) == _in_use(s, user_id):
        raise TwiggyError("VALIDATION", "This is your delivery address right now.", "Switch to another address first.")
    s.delete(row)
    s.flush()
    return list_addresses(s, user_id)


# ---------- favourites ----------


def list_favourites(s: Session, user_id: str) -> list[str]:
    return list(s.scalars(select(Favourite.restaurant_id).where(Favourite.user_id == user_id).order_by(Favourite.created_at.desc())))


def set_favourite(s: Session, user_id: str, restaurant_id: str, on: bool) -> list[str]:
    if not on:
        s.execute(delete(Favourite).where(Favourite.user_id == user_id, Favourite.restaurant_id == restaurant_id))
    else:  # does nothing when it is there already, also when two taps arrive at once
        s.execute(insert_into(s, Favourite).values(user_id=user_id, restaurant_id=restaurant_id, created_at=utcnow()).on_conflict_do_nothing())
    s.flush()
    return list_favourites(s, user_id)


def list_favourite_dishes(s: Session, user_id: str) -> list[str]:
    return list(s.scalars(select(FavouriteDish.dish_id).where(FavouriteDish.user_id == user_id).order_by(FavouriteDish.created_at.desc())))


def set_favourite_dish(s: Session, user_id: str, dish_id: str, on: bool) -> None:
    if not on:
        s.execute(delete(FavouriteDish).where(FavouriteDish.user_id == user_id, FavouriteDish.dish_id == dish_id))
    else:
        s.execute(insert_into(s, FavouriteDish).values(user_id=user_id, dish_id=dish_id, created_at=utcnow()).on_conflict_do_nothing())
    s.flush()


# ---------- ratings ----------


def _rating(r: OrderRating) -> dict:
    return {"order_id": r.order_id, "stars": r.stars, "comment": r.comment}


def list_ratings(s: Session, user_id: str) -> list[dict]:
    return [_rating(r) for r in s.scalars(select(OrderRating).where(OrderRating.user_id == user_id))]


def rate_order(s: Session, user_id: str, order_id: str, rating: NewRating) -> dict:
    order = s.get(Order, order_id)
    if not order or order.user_id != user_id:
        raise TwiggyError("NOT_FOUND", f"No order {order_id} on this account.")
    if order.status != "DELIVERED":
        raise TwiggyError("VALIDATION", "You can rate an order once it’s delivered.")
    row = s.get(OrderRating, order_id) or OrderRating(order_id=order_id, user_id=user_id)
    row.stars, row.comment, row.rated_at = rating.stars, rating.comment, utcnow()
    s.add(row)
    s.flush()
    return _rating(row)
