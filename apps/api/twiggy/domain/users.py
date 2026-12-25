import unicodedata
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from sqlalchemy import and_, select, update
from sqlalchemy.orm import Session

from ..catalog import CITY_CENTRES, haversine_km
from ..db import Cart, Confirmation, User
from ..errors import TwiggyError
from ..policy import DIET_RANK, split_allergies
from ..schemas import ProfilePatch
from ..util import random_id, utcnow

# OWASP's minimum for argon2id.
HASHER = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
# Checked when the account doesn't exist, so timing doesn't reveal who has one.
DUMMY_HASH = HASHER.hash("no such account")


MAX_KM_FROM_CENTRE = 40
MAX_FIRST_NAME = 20


# Each check takes 19 MB, and the free server has 512.
_HASHING = BoundedSemaphore(4)


def _hash(password: str) -> str:
    with _HASHING:
        return HASHER.hash(password)


def _matches(password_hash: str | None, password: str) -> bool:
    try:
        with _HASHING:
            HASHER.verify(password_hash or DUMMY_HASH, password)
    except (Argon2Error, InvalidHashError):
        return False
    return password_hash is not None


def first_name(name: str) -> str:
    """All that other people on an order see of someone. Their assistants read it too, so it is one word and nothing but a name."""
    word = "".join(c for c in (name.split() or [""])[0] if unicodedata.category(c)[0] in "LMN" or c in "'’-.")
    return word[:MAX_FIRST_NAME] or "Someone"


def to_profile(u: User) -> dict:
    return {
        "user_id": u.id, "name": u.name, "email": u.email, "diet": u.diet, "allergens": list(u.allergens),
        "other_allergies": list(u.other_allergies), "budget_inr": u.budget_inr,
        "address": {"label": u.address_label, "line": u.address_line, "city": u.city, "lat": u.lat, "lng": u.lng},
        "onboarded": u.onboarded,
        "is_eval": u.is_eval,  # which menus apply (Context.catalog_for); never sent to a client
    }


def assert_near_city(address: dict) -> None:
    lat, lng, _ = CITY_CENTRES[address["city"]]
    if haversine_km(lat, lng, address["lat"], address["lng"]) > MAX_KM_FROM_CENTRE:
        raise TwiggyError("VALIDATION", f"That pin is too far from {address['city']}.")


def get_user(s: Session, user_id: str) -> User:
    user = s.get(User, user_id)
    if not user:
        raise TwiggyError("UNAUTHENTICATED", "Please sign in again.")
    return user


def create_user(
    s: Session, *, name: str, email: str, password: str | None, diet: str = "veg", allergens: list[str] | None = None, other_allergies: list[str] | None = None,
    city: str = "Bengaluru", budget_inr: int = 500, onboarded: bool = False, is_eval: bool = False,
) -> User:
    email = email.strip().lower()
    if s.scalar(select(User.id).where(User.email == email)):
        raise TwiggyError("EMAIL_TAKEN", "An account with this email already exists.", "Sign in instead.")
    lat, lng, area = CITY_CENTRES[city]
    user = User(
        id=random_id("usr_", 14), email=email, password_hash=_hash(password) if password else None, name=name.strip(),
        diet=diet, allergens=allergens or [], other_allergies=other_allergies or [], budget_inr=budget_inr, address_label="Home", address_line=f"{area}, {city}",
        city=city, lat=lat, lng=lng, onboarded=onboarded, is_eval=is_eval,
    )
    s.add(user)
    s.flush()
    return user


def check_password(s: Session, email: str, password: str) -> User:
    user = s.scalar(select(User).where(User.email == email.strip().lower()))
    if not _matches(user.password_hash if user else None, password):
        raise TwiggyError("BAD_CREDENTIALS", "That email and password don’t match.")
    return user


def confirm_password(user: User, password: str) -> None:
    """Before something that a passer-by at an open laptop shouldn't be able to do. An account that only uses Google has none to ask for."""
    if user.password_hash and not _matches(user.password_hash, password):
        raise TwiggyError("BAD_CREDENTIALS", "That isn’t your current password.")


def change_password(s: Session, user_id: str, current: str, new: str) -> None:
    user = get_user(s, user_id)
    confirm_password(user, current)
    user.password_hash = _hash(new)


def assert_no_looser(user: User, patch: ProfilePatch) -> None:
    """An assistant with a token may add an allergy or a stricter diet. Taking one away is for the person, on the website."""
    looser = (
        patch.diet and DIET_RANK[patch.diet] > DIET_RANK[user.diet]
        or patch.allergens is not None and set(user.allergens) - set(patch.allergens)
        or patch.other_allergies is not None and set(user.other_allergies) - set(patch.other_allergies)
    )
    if looser:
        raise TwiggyError("FORBIDDEN", "Allergies and diet can only be loosened on the Twiggy website.", "Ask the user to change it in Settings.")


def update_profile(s: Session, user_id: str, patch: ProfilePatch) -> User:
    """Any profile edit bumps profile_version and withdraws outstanding previews."""
    user = s.get(User, user_id, with_for_update=True)
    if not user:
        raise TwiggyError("UNAUTHENTICATED", "Please sign in again.")
    changes = patch.model_dump(exclude_none=True)
    address = changes.pop("address", None)
    if address:
        assert_near_city(address)
        if address["city"] != user.city:
            # A cart can't follow the user to another city.
            s.execute(update(Cart).where(Cart.user_id == user_id, Cart.status == "open").values(status="closed"))
        changes |= {"address_label": address["label"], "address_line": address["line"], "city": address["city"], "lat": address["lat"], "lng": address["lng"]}
    if "other_allergies" in changes:  # "milk" is one that restaurants do list
        listed, changes["other_allergies"] = split_allergies(changes["other_allergies"])
        changes["allergens"] = list(dict.fromkeys([*changes.get("allergens", user.allergens), *listed]))
    for name, value in changes.items():
        setattr(user, name, value)
    user.profile_version += 1
    withdraw_confirmations(s, Confirmation.user_id == user_id)
    s.flush()
    return user


def outstanding():
    """A confirmation that could still place an order."""
    return and_(Confirmation.consumed_at.is_(None), Confirmation.superseded_at.is_(None))


def withdraw_confirmations(s: Session, where) -> None:
    s.execute(update(Confirmation).where(where, outstanding()).values(superseded_at=utcnow()))
