"""What a user told Genie about their taste, kept across chats. They can see and delete it in Settings."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import Taste, User
from ..util import utcnow

MAX_PER_KIND = 20
OPPOSITE = {"like": "dislike", "dislike": "like"}


def list_tastes(s: Session, user_id: str) -> list[dict]:
    return [{"kind": t.kind, "value": t.value} for t in s.scalars(select(Taste).where(Taste.user_id == user_id).order_by(Taste.kind, Taste.at))]


def add_taste(s: Session, user_id: str, kind: str, value: str) -> None:
    """The newest word counts: "I love paneer" ends "I don't like paneer", and there is one spice level."""
    s.get(User, user_id, with_for_update=True)  # two messages at once must not both add the same one
    mine = delete(Taste).where(Taste.user_id == user_id)
    s.execute(mine.where(Taste.kind == "spice") if kind == "spice" else mine.where(Taste.value == value, Taste.kind.in_(OPPOSITE)))
    kept = list(s.scalars(select(Taste).where(Taste.user_id == user_id, Taste.kind == kind).order_by(Taste.at.desc())))
    for old in kept[MAX_PER_KIND - 1:]:
        s.delete(old)
    s.add(Taste(user_id=user_id, kind=kind, value=value, at=utcnow()))
    s.flush()


def forget(s: Session, user_id: str, kind: str | None = None, value: str | None = None) -> None:
    """One taste, or all of them."""
    gone = delete(Taste).where(Taste.user_id == user_id)
    if kind:
        gone = gone.where(Taste.kind == kind)
    if value:
        gone = gone.where(Taste.value == value)
    s.execute(gone)
