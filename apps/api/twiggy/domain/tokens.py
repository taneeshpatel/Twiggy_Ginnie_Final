"""Personal access tokens for MCP and API clients. Only a sha256 of each token is stored."""

from datetime import timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from ..db import AccessToken, Database
from ..errors import TwiggyError
from ..util import iso, random_id, sha256, utcnow

PREFIX = "twg_pat_"
# Tokens that people make in Settings. An evaluation user's token has no end: whoever holds it can't make a new one.
GOOD_FOR = timedelta(days=90)


def _meta(t: AccessToken) -> dict:
    return {
        "id": t.id, "label": t.label, "prefix": t.prefix, "created_at": iso(t.created_at),
        "last_used_at": iso(t.last_used_at) if t.last_used_at else None, "expires_at": iso(t.expires_at) if t.expires_at else None,
    }


def create_token(s: Session, user_id: str, label: str, good_for: timedelta | None = None) -> dict:
    token = random_id(PREFIX, 40)
    row = AccessToken(
        id=random_id("tok_", 10), user_id=user_id, label=label.strip()[:40] or "Untitled", prefix=token[:14], token_hash=sha256(token),
        expires_at=utcnow() + good_for if good_for else None,
    )
    s.add(row)
    s.flush()
    return {"token": token, "meta": _meta(row)}


def list_tokens(s: Session, user_id: str) -> list[dict]:
    rows = s.scalars(select(AccessToken).where(AccessToken.user_id == user_id, AccessToken.revoked_at.is_(None)).order_by(AccessToken.created_at))
    return [_meta(t) for t in rows]


def revoke_token(s: Session, user_id: str, token_id: str) -> None:
    s.execute(update(AccessToken).where(AccessToken.id == token_id, AccessToken.user_id == user_id).values(revoked_at=utcnow()))


def user_for_token(database: Database, token: str) -> str:
    with database.read() as s:
        row = s.scalar(select(AccessToken).where(
            AccessToken.token_hash == sha256(token), AccessToken.revoked_at.is_(None), or_(AccessToken.expires_at.is_(None), AccessToken.expires_at > utcnow()),
        ))
    if not row:
        raise TwiggyError("UNAUTHENTICATED", "Invalid, expired or revoked token.", "Create a new token in Settings, or POST /api/eval/token.")
    now = utcnow()
    # Once a minute is precise enough, and spares a write on every call.
    if not row.last_used_at or (now - row.last_used_at).total_seconds() > 60:
        with database.tx() as s:
            s.execute(update(AccessToken).where(AccessToken.id == row.id).values(last_used_at=now))
    return row.user_id
