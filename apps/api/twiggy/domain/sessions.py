"""Browsers that are signed in. The cookie holds a random id; the database decides whether it still counts."""

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..db import WebSession
from ..util import sha256, utcnow

MAX_PER_USER = 20


def start(s: Session, session_id: str, user_id: str, age: timedelta) -> None:
    now = utcnow()
    mine = select(WebSession.id).where(WebSession.user_id == user_id)
    old = s.scalars(mine.where(WebSession.expires_at > now).order_by(WebSession.created_at.desc()).offset(MAX_PER_USER - 1)).all()
    s.execute(delete(WebSession).where(WebSession.user_id == user_id, (WebSession.expires_at <= now) | WebSession.id.in_(old)))
    s.add(WebSession(id=sha256(session_id), user_id=user_id, expires_at=now + age, created_at=now))


def user_of(s: Session, session_id: str) -> str | None:
    return s.scalar(select(WebSession.user_id).where(WebSession.id == sha256(session_id), WebSession.expires_at > utcnow()))


def end(s: Session, session_id: str) -> None:
    s.execute(delete(WebSession).where(WebSession.id == sha256(session_id)))


def end_all(s: Session, user_id: str, but: str | None = None) -> None:
    """Signs every browser out, except perhaps the one that asks."""
    gone = delete(WebSession).where(WebSession.user_id == user_id)
    s.execute(gone.where(WebSession.id != sha256(but)) if but else gone)


def count(s: Session, user_id: str) -> int:
    return s.scalar(select(func.count()).select_from(WebSession).where(WebSession.user_id == user_id, WebSession.expires_at > utcnow()))
