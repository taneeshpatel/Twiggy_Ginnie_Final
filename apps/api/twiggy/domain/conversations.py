"""Saved chats with Genie. What the model remembers of them is in the graph's own state (agent/graph.py)."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import ChatTurn, Conversation, Database
from ..errors import TwiggyError
from ..util import iso, random_id, utcnow

MAX_KEPT = 50
SHOWN_TURNS = 60
TITLE = 60


def _card(c: Conversation) -> dict:
    return {"id": c.id, "title": c.title, "updated_at": iso(c.updated_at)}


def _own(s: Session, user_id: str, conversation_id: str) -> Conversation:
    c = s.get(Conversation, conversation_id)
    if not c or c.user_id != user_id:
        raise TwiggyError("NOT_FOUND", "That chat no longer exists.")
    return c


def open_conversation(db: Database, user_id: str, conversation_id: str | None, text: str) -> dict:
    """The conversation a message belongs to. Without an id, the message starts a new one and names it."""
    if conversation_id:
        with db.read() as s:
            return _card(_own(s, user_id, conversation_id))
    with db.tx() as s:
        old = s.scalars(select(Conversation.id).where(Conversation.user_id == user_id).order_by(Conversation.updated_at.desc()).offset(MAX_KEPT - 1)).all()
        if old:
            s.execute(delete(Conversation).where(Conversation.id.in_(old)))
        c = Conversation(id=random_id("cht_", 16), user_id=user_id, title=text if len(text) <= TITLE else f"{text[:TITLE - 1].rstrip()}…")
        s.add(c)
        s.flush()
        return _card(c)


def save_turn(db: Database, conversation_id: str, text: str, events: list[dict]) -> None:
    with db.tx() as s:
        c = s.get(Conversation, conversation_id)
        if c:  # it may have been deleted while Genie was answering
            c.updated_at = utcnow()
            s.add(ChatTurn(conversation_id=conversation_id, text=text, events=events))


def list_conversations(db: Database, user_id: str) -> list[dict]:
    with db.read() as s:
        return [_card(c) for c in s.scalars(select(Conversation).where(Conversation.user_id == user_id).order_by(Conversation.updated_at.desc()).limit(MAX_KEPT))]


def read_conversation(db: Database, user_id: str, conversation_id: str) -> dict:
    with db.read() as s:
        c = _own(s, user_id, conversation_id)
        turns = s.scalars(select(ChatTurn).where(ChatTurn.conversation_id == c.id).order_by(ChatTurn.id.desc()).limit(SHOWN_TURNS)).all()
        return {**_card(c), "turns": [{"text": t.text, "events": t.events, "at": iso(t.at)} for t in reversed(turns)]}


def delete_conversations(db: Database, user_id: str, conversation_id: str | None = None) -> None:
    """One chat, or all of them."""
    with db.tx() as s:
        if conversation_id:
            s.delete(_own(s, user_id, conversation_id))
        else:
            s.execute(delete(Conversation).where(Conversation.user_id == user_id))
