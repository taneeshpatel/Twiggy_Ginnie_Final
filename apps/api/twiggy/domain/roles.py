"""Who may act for a restaurant, as a rider or as an admin. Read from the database on every request, so removing someone works at once."""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..catalog import CITY_CENTRES, haversine_km
from ..db import Application, Dish, GoogleAccount, Restaurant, RestaurantMember, RestaurantSettings, Rider, User
from ..errors import TwiggyError
from ..injection import is_instruction_name
from ..schemas import NewRestaurant
from ..util import ALPHABET, iso, random_id, utcnow
from .users import MAX_KM_FROM_CENTRE, get_user

if TYPE_CHECKING:
    from .context import Context


def roles_of(ctx: Context, s: Session, user_id: str) -> dict:
    user = get_user(s, user_id)
    rider = s.get(Rider, user_id)
    members = s.scalars(select(RestaurantMember).where(RestaurantMember.user_id == user_id).order_by(RestaurantMember.added_at)).all()
    last = s.scalar(select(Application).where(Application.user_id == user_id).order_by(Application.created_at.desc()).limit(1))
    return {
        "is_admin": user.is_admin,
        "restaurants": [my_restaurant(ctx, m) for m in members],
        "rider": {"city": rider.city, "vehicle": rider.vehicle, "is_online": rider.is_online} if rider else None,
        "application": application_card(ctx, last) if last else None,
        "team_code": team_code(ctx, user_id),
    }


def team_code(ctx: Context, user_id: str) -> str:
    """Proves who someone is to a restaurant's owner. An email doesn't: anyone can sign up with someone else's."""
    digest = hmac.new(ctx.config.jwt_secret.encode(), f"team:{user_id}".encode(), hashlib.sha256).digest()
    return "".join(ALPHABET[b % len(ALPHABET)] for b in digest[:8])


def my_restaurant(ctx: Context, m: RestaurantMember) -> dict:
    r = ctx.live.restaurants[m.restaurant_id]
    return {"restaurant_id": r.id, "name": r.name, "city": r.city, "role": m.role, "is_open": r.is_open}


def require_member(s: Session, user_id: str, restaurant_id: str) -> RestaurantMember:
    member = s.get(RestaurantMember, (restaurant_id, user_id))
    if not member:
        raise TwiggyError("FORBIDDEN", "You don’t run this restaurant.")
    return member


def require_rider(s: Session, user_id: str) -> Rider:
    rider = s.get(Rider, user_id)
    if not rider:
        raise TwiggyError("FORBIDDEN", "This is for delivery partners.", "Apply to deliver first.")
    return rider


def require_admin(s: Session, user_id: str) -> None:
    if not get_user(s, user_id).is_admin:
        raise TwiggyError("FORBIDDEN", "This is for Twiggy’s admins.")


# ---------- applications ----------


def assert_plain_name(name: str) -> None:
    """Names reach Genie, so one that tries to give it instructions is refused."""
    if is_instruction_name(name):
        raise TwiggyError("VALIDATION", "That name reads like an instruction. Use a plain name.")


def next_id(s: Session, table: type[Dish] | type[Restaurant], prefix: str, digits: int) -> str:
    """Ids have a fixed length, so the highest one also sorts last."""
    number = int(s.scalar(select(func.max(table.id)))[1:]) + 1
    if len(str(number)) > digits:
        raise TwiggyError("UNAVAILABLE", "Twiggy has no room for another one.")
    return f"{prefix}{number:0{digits}d}"


def application_card(ctx: Context, a: Application) -> dict:
    if a.kind == "restaurant" and a.restaurant_id:
        r = ctx.live.restaurants[a.restaurant_id]
        title = f"{r.name}, {r.city}"
    elif a.kind == "restaurant":
        title = f"{a.details['name']}, {a.details['city']} (new)"
    else:
        title = f"{a.details['vehicle']} in {a.details['city']}"
    return {"id": a.id, "kind": a.kind, "status": a.status, "title": title, "reply": a.reply, "created_at": iso(a.created_at)}


def _apply(ctx: Context, user_id: str, application: Application) -> dict:
    try:
        with ctx.db.tx() as s:
            user = get_user(s, user_id)
            if user.is_eval:
                raise TwiggyError("FORBIDDEN", "Test accounts can’t become partners.")
            if application.kind == "rider" and s.get(Rider, user_id):
                raise TwiggyError("ALREADY_DONE", "You already deliver for Twiggy.")
            if application.restaurant_id and s.scalar(select(RestaurantMember.user_id).where(RestaurantMember.restaurant_id == application.restaurant_id)):
                raise TwiggyError("ALREADY_DONE", "Someone already runs this restaurant.", "Ask its owner to add you.")
            s.add(application)
            s.flush()
            card = application_card(ctx, application)
    except IntegrityError:  # applications_one_pending
        raise TwiggyError("ALREADY_DONE", "You already have a request waiting for an answer.") from None
    ctx.events.publish("admin", {"type": "admin.changed"})
    return card


def apply_for_restaurant(ctx: Context, user_id: str, restaurant_id: str, message: str) -> dict:
    if restaurant_id not in ctx.live.restaurants:
        raise TwiggyError("NOT_FOUND", f"No restaurant with id {restaurant_id}.")
    return _apply(ctx, user_id, Application(id=random_id("app_"), user_id=user_id, kind="restaurant", restaurant_id=restaurant_id, details={"message": message}))


def apply_with_new_restaurant(ctx: Context, user_id: str, new: NewRestaurant, message: str) -> dict:
    assert_plain_name(new.name)
    lat, lng, _ = CITY_CENTRES[new.city]
    if haversine_km(lat, lng, new.lat, new.lng) > MAX_KM_FROM_CENTRE:
        raise TwiggyError("VALIDATION", f"That pin is too far from {new.city}.")
    if any(r.city == new.city and r.name.lower() == new.name.lower() for r in ctx.live.restaurants.values()):
        raise TwiggyError("ALREADY_DONE", f"{new.name} is already on Twiggy in {new.city}.", "Claim it instead.")
    details = {k: str(v) for k, v in new.model_dump().items()}
    return _apply(ctx, user_id, Application(id=random_id("app_"), user_id=user_id, kind="restaurant", details={**details, "message": message}))


def apply_to_deliver(ctx: Context, user_id: str, city: str, vehicle: str, message: str) -> dict:
    return _apply(ctx, user_id, Application(id=random_id("app_"), user_id=user_id, kind="rider", details={"city": city, "vehicle": vehicle, "message": message}))


def applications(ctx: Context) -> list[dict]:
    """Waiting ones first, then the latest answers."""
    with ctx.db.read() as s:
        rows = s.execute(
            select(Application, User, GoogleAccount.email).join(User, User.id == Application.user_id)
            .outerjoin(GoogleAccount, GoogleAccount.user_id == User.id)
            .order_by(Application.status != "pending", Application.created_at.desc()).limit(100)
        ).all()
    return [{**application_card(ctx, a), "name": u.name, "email": u.email, "message": a.details.get("message", ""), "email_confirmed": (google or "").lower() == u.email} for a, u, google in rows]


def running_restaurants(ctx: Context) -> list[dict]:
    """The restaurants that partners run, with their owner."""
    with ctx.db.read() as s:
        rows = s.execute(
            select(RestaurantMember, User).join(User, User.id == RestaurantMember.user_id).order_by(RestaurantMember.added_at)
        ).all()
    team: dict[str, list[tuple[RestaurantMember, User]]] = {}
    for m, u in rows:
        team.setdefault(m.restaurant_id, []).append((m, u))
    out = []
    for restaurant_id, people in team.items():
        r, owner = ctx.live.restaurants[restaurant_id], next((u for m, u in people if m.role == "owner"), people[0][1])
        out.append({
            "restaurant_id": r.id, "name": r.name, "city": r.city, "is_open": r.is_open, "owner": owner.name, "owner_email": owner.email, "team": len(people),
        })
    return out


def _open_new_restaurant(s: Session, details: dict[str, str]) -> str:
    restaurant = Restaurant(
        id=next_id(s, Restaurant, "R", 3), name=details["name"], city=details["city"], cuisine=details["cuisine"], description_raw="",
        description_clean="", description_flagged=False, lat=float(details["lat"]), lng=float(details["lng"]), rating=0,
        open_hours=details["open_hours"], is_open=False, price_band=1, added_by_partner=True,
    )
    s.add(restaurant)
    s.flush()
    return restaurant.id


def decide(ctx: Context, admin_id: str, application_id: str, approve: bool, reply: str) -> None:
    with ctx.db.setup() as s:  # one at a time, because a new restaurant takes the next free id
        a = s.get(Application, application_id, with_for_update=True)
        if not a:
            raise TwiggyError("NOT_FOUND", "No such application.")
        if a.status != "pending":
            raise TwiggyError("ALREADY_DONE", f"This request was already {a.status}.")
        a.status, a.reply, a.decided_at, a.decided_by = "approved" if approve else "rejected", reply, utcnow(), admin_id
        if approve and a.kind == "rider":
            lat, lng, _ = CITY_CENTRES[a.details["city"]]
            s.add(Rider(user_id=a.user_id, city=a.details["city"], vehicle=a.details["vehicle"], lat=lat, lng=lng))
        elif approve:
            if not a.restaurant_id:
                a.restaurant_id = _open_new_restaurant(s, a.details)
            # Two people may have asked for the same restaurant.
            if s.get(RestaurantSettings, a.restaurant_id):
                raise TwiggyError("ALREADY_DONE", "Someone already runs this restaurant.", "Reject this request.")
            s.add(RestaurantSettings(restaurant_id=a.restaurant_id))
            s.add(RestaurantMember(restaurant_id=a.restaurant_id, user_id=a.user_id, role="owner"))
        user_id = a.user_id
    ctx.refresh_live()
    ctx.events.publish(user_id, {"type": "roles.changed"})
    ctx.events.publish("admin", {"type": "admin.changed"})


def make_admin(s: Session, email: str) -> str:
    """Run by whoever controls the server (python -m twiggy.make_admin), never through the website."""
    user = s.scalar(select(User).where(User.email == email.strip().lower()))
    if not user:
        raise TwiggyError("NOT_FOUND", f"No account with the email {email}.", "Sign up on the website first.")
    user.is_admin = True
    return user.name
