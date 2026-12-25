"""Limits the user told an outside assistant ("under ₹300"), kept with the cart until the order is placed.

An assistant should send them with every call, and some forget. Then the server
still holds them: a cart built under a limit can't grow past it by leaving the
limit out. Genie remembers its own conversations and doesn't use this.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from ..db import Cart, Confirmation
from ..policy import stricter_diet
from ..schemas import MAX_OTHER_ALLERGIES, SessionConstraints
from ..util import iso, utcnow
from .cart import lock_cart
from .users import withdraw_confirmations

if TYPE_CHECKING:
    from .context import Context

# A limit from this morning says nothing about tonight's dinner.
KEEP = timedelta(hours=3)


def _still_valid(stated: dict | None) -> SessionConstraints:
    if not stated or datetime.fromisoformat(stated["at"]) < utcnow() - KEEP:
        return SessionConstraints()
    return SessionConstraints.model_validate(stated["limits"])


def merge(before: SessionConstraints, now: SessionConstraints) -> SessionConstraints:
    """A newer price or time replaces the old one. Diet and allergies only get stricter."""
    union = lambda a, b: list(dict.fromkeys([*(a or []), *(b or [])])) or None
    return SessionConstraints(
        diet=stricter_diet(before.diet, now.diet) if before.diet else now.diet,
        exclude_allergens=union(before.exclude_allergens, now.exclude_allergens),
        other_allergies=(union(before.other_allergies, now.other_allergies) or [])[:MAX_OTHER_ALLERGIES] or None,
        max_total_inr=now.max_total_inr or before.max_total_inr,
        max_eta_minutes=now.max_eta_minutes or before.max_eta_minutes,
    )


def in_force(ctx: Context, user_id: str, now: SessionConstraints | None) -> tuple[SessionConstraints, bool]:
    """What the user has stated for the open cart together with what this call adds, and whether it adds anything."""
    with ctx.db.read() as s:
        before = _still_valid(s.scalar(select(Cart.stated).where(Cart.user_id == user_id, Cart.status == "open")))
    limits = merge(before, now or SessionConstraints())
    return limits, limits != before


def keep(ctx: Context, user_id: str, limits: SessionConstraints, withdraw: bool) -> None:
    """Also called when the tool was refused: a limit is what the user said, so it can't depend on what became of one dish."""
    with ctx.db.tx() as s:
        _user, cart, _shared = lock_cart(s, user_id)
        limits = merge(_still_valid(cart.stated), limits)
        cart.stated = {"at": iso(utcnow()), "limits": limits.model_dump(exclude_none=True)}
        if withdraw:
            # A preview shown before this limit was stated can't be approved any more.
            withdraw_confirmations(s, Confirmation.cart_id == cart.id)
