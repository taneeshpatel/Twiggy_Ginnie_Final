"""Which user a Google account signs in as."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import GoogleAccount, User
from ..errors import TwiggyError
from .users import create_user, get_user


def sign_in(s: Session, sub: str, email: str, name: str) -> User:
    """The user linked to this Google account, or a new one.

    An existing password account with the same email is not taken over. Its email was never verified, so whoever made it
    may not own the address; its owner can sign in with the password and link Google in Settings.
    """
    if linked := s.get(GoogleAccount, sub):
        return get_user(s, linked.user_id)
    user = create_user(s, name=name[:60] or email.split("@")[0], email=email, password=None)  # EMAIL_TAKEN if it exists
    s.add(GoogleAccount(sub=sub, user_id=user.id, email=email))
    return user


def link(s: Session, user_id: str, sub: str, email: str) -> None:
    get_user(s, user_id)
    account = s.get(GoogleAccount, sub)
    if account and account.user_id != user_id:
        raise TwiggyError("EMAIL_TAKEN", "That Google account already belongs to another Twiggy account.")
    if account:
        return
    if old := s.scalar(select(GoogleAccount).where(GoogleAccount.user_id == user_id)):
        s.delete(old)
        s.flush()
    s.add(GoogleAccount(sub=sub, user_id=user_id, email=email))


def linked_email(s: Session, user_id: str) -> str | None:
    return s.scalar(select(GoogleAccount.email).where(GoogleAccount.user_id == user_id))
