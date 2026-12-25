"""Who is calling: a session cookie for the web app, or a bearer token for API and MCP clients."""

import re
import secrets
import time
from collections import deque
from datetime import timedelta
from threading import Lock
from typing import Annotated, Literal

import jwt
from fastapi import Depends, Request, Response
from pydantic import BaseModel

from ..config import Config
from ..domain import sessions
from ..domain.context import Context
from ..domain.tokens import user_for_token
from ..errors import TwiggyError
from ..util import sha256, utcnow

SESSION_COOKIE = "twg_session"
SESSION_AGE = timedelta(days=7)
DEVICE_COOKIE = "twg_device"
DEVICE_AGE = timedelta(days=365)
LOCAL_ORIGIN = re.compile(r"^http://(localhost|127\.0\.0\.1)(:\d+)?$")


class Caller(BaseModel):
    user_id: str
    via: Literal["cookie", "token"]


def get_context(request: Request) -> Context:
    return request.app.state.ctx


Ctx = Annotated[Context, Depends(get_context)]


def _set_cookie(config: Config, response: Response, name: str, claims: dict, age: timedelta) -> None:
    token = jwt.encode({**claims, "exp": utcnow() + age}, config.jwt_secret, algorithm="HS256")
    response.set_cookie(name, token, max_age=int(age.total_seconds()), httponly=True, samesite="lax", secure=config.production, path="/")


def _claims(config: Config, request: Request, name: str, **options) -> dict | None:
    try:
        return jwt.decode(request.cookies.get(name, ""), config.jwt_secret, algorithms=["HS256"], options={"require": ["exp"]}, **options)
    except jwt.InvalidTokenError:
        return None


def issue_session(ctx: Context, response: Response, user_id: str, email: str) -> None:
    """Signs this browser in, and remembers it as one that this account has used before."""
    session_id = secrets.token_urlsafe(24)
    with ctx.db.tx() as s:
        sessions.start(s, session_id, user_id, SESSION_AGE)
    _set_cookie(ctx.config, response, SESSION_COOKIE, {"sub": user_id, "sid": session_id}, SESSION_AGE)
    _set_cookie(ctx.config, response, DEVICE_COOKIE, {"aud": DEVICE_COOKIE, "id": secrets.token_urlsafe(12), "who": sha256(email)}, DEVICE_AGE)


def known_device(request: Request, config: Config, email: str) -> str | None:
    """A browser that has signed in to this account before. Its tries are counted apart, so a stranger can't lock the owner out."""
    claims = _claims(config, request, DEVICE_COOKIE, audience=DEVICE_COOKIE)
    return claims["id"] if claims and claims["who"] == sha256(email) else None


def bearer(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else None


def _own_origin(config: Config, origin: str) -> bool:
    return origin == config.public_origin or (not config.production and bool(LOCAL_ORIGIN.match(origin)))


def session_id(request: Request, config: Config) -> str | None:
    claims = _claims(config, request, SESSION_COOKIE)
    return claims.get("sid") if claims else None


def session_user(request: Request, ctx: Context) -> str | None:
    """The user this browser is signed in as. Looked up each time, so signing out works at once and everywhere."""
    sid = session_id(request, ctx.config)
    if not sid:
        return None
    with ctx.db.read() as s:
        return sessions.user_of(s, sid)


def current_caller(request: Request, ctx: Ctx) -> Caller:
    if token := bearer(request):
        return Caller(user_id=user_for_token(ctx.db, token), via="token")
    user_id = session_user(request, ctx)
    if not user_id:
        raise TwiggyError("UNAUTHENTICATED", "Please sign in.", "API clients send Authorization: Bearer <token>.")
    # Cookie writes must come from our own site (CSRF defence on top of SameSite=Lax).
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and not _own_origin(ctx.config, origin):
        raise TwiggyError("FORBIDDEN", f"This page’s address ({origin}) isn’t the one Twiggy is set up for.", "Set PUBLIC_ORIGIN in apps/api/.env to the address you open the website at.")
    return Caller(user_id=user_id, via="cookie")


def current_user(caller: Annotated[Caller, Depends(current_caller)]) -> str:
    return caller.user_id


def web_user(caller: Annotated[Caller, Depends(current_caller)]) -> str:
    """Only the signed-in website: a token can't create more tokens."""
    if caller.via != "cookie":
        raise TwiggyError("FORBIDDEN", "Do this from the Twiggy website.")
    return caller.user_id


UserId = Annotated[str, Depends(current_user)]
WebUserId = Annotated[str, Depends(web_user)]


def visitor(request: Request, config: Config) -> str:
    """The address the caller says it has. Behind a host's proxy every connection comes from the proxy, which passes the address on.

    The website's own calls come through Vercel, so only this header tells its visitors apart. But a caller can make it up:
    see `connection`.
    """
    if config.trust_proxy and (forwarded := request.headers.get("x-forwarded-for", "").split(",")[0].strip()):
        return forwarded[:64]
    return request.client.host if request.client else ""


def connection(request: Request, config: Config) -> str:
    """The address that connected to the host, which the caller can't choose. For the website that is Vercel, shared by many."""
    if config.trust_proxy:
        # Render sits behind Cloudflare, which always writes this header itself.
        seen = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[-1]
        if seen.strip():
            return seen.strip()[:64]
    return request.client.host if request.client else ""


MINUTE, DAY = 60, 86_400
MAX_KEYS = 10_000


class RateLimit:
    """At most `limit` calls a minute per visitor, or per whatever `count` is given, kept in memory.

    `a_day` is for all visitors together. It bounds what one person with many addresses can fill the free database with.
    """

    SHARED = 10  # one connection may carry this many visitors' worth of calls

    def __init__(self, limit: int, a_day: int | None = None, window: int = MINUTE):
        self.limit = limit
        self.window = window
        self.all_day = RateLimit(a_day, window=DAY) if a_day else None
        self.calls: dict[str, deque[float]] = {}
        self._lock = Lock()

    def __call__(self, request: Request) -> None:
        config = request.app.state.ctx.config
        self.count(config, visitor(request, config), self.limit)
        via = f"via {connection(request, config)}"
        self.count(config, via, self.limit * self.SHARED)
        if self.all_day:
            full = "Twiggy has had too many new accounts today. Please try again tomorrow."
            self.all_day.count(config, via, self.all_day.limit // 2, full)  # so nobody can use up the day for everyone alone
            self.all_day.count(config, "everyone", self.all_day.limit, full)

    def count(self, config: Config, who: str, limit: int, message: str = "Too many attempts. Wait a minute and try again.") -> None:
        if config.env != "test" and not self.allow(who, limit):
            raise TwiggyError("RATE_LIMITED", message)

    def allow(self, who: str, limit: int) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self.calls) >= MAX_KEYS and who not in self.calls:
                self._forget_the_quiet(now)
            recent = self.calls.setdefault(who, deque())
            while recent and now - recent[0] > self.window:
                recent.popleft()
            if len(recent) >= limit:
                return False
            recent.append(now)
            return True

    def _forget_the_quiet(self, now: float) -> None:
        """Those with nothing left to count, and if that isn't enough, the ones that have been quiet for longest."""
        self.calls = {who: c for who, c in self.calls.items() if c and now - c[-1] <= self.window}
        if len(self.calls) >= MAX_KEYS:
            newest = sorted(self.calls.items(), key=lambda item: item[1][-1])
            self.calls = dict(newest[len(newest) // 2:])
