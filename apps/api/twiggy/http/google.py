"""Sign in with Google: the OpenID Connect authorization code flow, with PKCE.

The website links to /start, Google sends the browser back to /callback, and the
user ends up with the same session cookie as after a password sign-in.
"""

import base64
import hashlib
import logging
import re
import secrets
from datetime import timedelta
from typing import Annotated
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from ..config import Config
from ..domain import google_accounts
from ..errors import TwiggyError
from ..util import utcnow
from .auth import Ctx, RateLimit, issue_session, session_user

log = logging.getLogger("twiggy")
router = APIRouter(prefix="/api/auth/google", tags=["account"], dependencies=[Depends(RateLimit(60))])

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
FLOW_COOKIE = "twg_google"
FLOW_AGE = timedelta(minutes=10)


class GoogleStatus(BaseModel):
    enabled: bool
    # While developing, the sign-in page says that Google still has to be set up, instead of hiding the button.
    needs_setup: bool
    # The Google account linked to the signed-in user.
    email: str | None


def _enabled(config: Config) -> bool:
    return bool(config.google_client_id and config.google_client_secret)


def redirect_uri(config: Config) -> str:
    """Must be listed, character for character, in the Google OAuth client."""
    return f"{config.public_origin}/core/api/auth/google/callback"


def _site(config: Config, path: str) -> RedirectResponse:
    response = RedirectResponse(config.public_origin + path, 303)
    response.delete_cookie(FLOW_COOKIE, path="/")
    return response


def _safe_path(path: str | None) -> str:
    """Only a page of our own site: no scheme, host, backslash or control character."""
    return path if path and re.fullmatch(r"/(?![/\\])[\w\-./?=&%~]*", path, re.ASCII) else "/"


@router.get("", response_model=GoogleStatus)
def status(request: Request, ctx: Ctx):
    user_id = session_user(request, ctx)
    enabled, email = _enabled(ctx.config), None
    if enabled and user_id:
        with ctx.db.read() as s:
            email = google_accounts.linked_email(s, user_id)
    return {"enabled": enabled, "needs_setup": not enabled and not ctx.config.production, "email": email}


@router.get("/start", include_in_schema=False)
def start(request: Request, ctx: Ctx, next: str | None = None, link: bool = False):
    """Sends the browser to Google. With `link`, connects Google to the account that is signed in now."""
    config = ctx.config
    if not _enabled(config):
        return _site(config, "/login?error=google_off")
    user_id = session_user(request, ctx) if link else None
    if link and not user_id:
        return _site(config, "/login?next=/settings")
    flow = {"state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24), "verifier": secrets.token_urlsafe(48), "next": _safe_path(next), "link": user_id}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(flow["verifier"].encode()).digest()).rstrip(b"=").decode()
    response = RedirectResponse(AUTHORIZE_URL + "?" + urlencode({
        "client_id": config.google_client_id, "redirect_uri": redirect_uri(config), "response_type": "code", "scope": "openid email profile",
        "state": flow["state"], "nonce": flow["nonce"], "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
    }), 303)
    # Signed, and for its own audience, so it can never pass as a session.
    cookie = jwt.encode({**flow, "aud": FLOW_COOKIE, "exp": utcnow() + FLOW_AGE}, config.jwt_secret, algorithm="HS256")
    response.set_cookie(FLOW_COOKIE, cookie, max_age=int(FLOW_AGE.total_seconds()), httponly=True, samesite="lax", secure=config.production, path="/")
    return response


@router.get("/callback", include_in_schema=False)
def callback(request: Request, ctx: Ctx, code: str | None = None, state: str | None = None, error: Annotated[str | None, Query(max_length=200)] = None):
    config = ctx.config
    try:
        flow = jwt.decode(request.cookies.get(FLOW_COOKIE, ""), config.jwt_secret, algorithms=["HS256"], audience=FLOW_COOKIE, options={"require": ["exp"]})
    except jwt.InvalidTokenError:
        return _site(config, "/login?error=google_expired")
    # The state proves this answer belongs to the sign-in that this browser started.
    if not state or not secrets.compare_digest(state.encode(), flow["state"].encode()):
        return _site(config, "/login?error=google_expired")
    linking = flow["link"]
    failed = "/settings?error=" if linking else "/login?error="
    if error or not code:  # the user pressed Cancel
        return _site(config, "/settings" if linking else "/login")
    try:
        who = _identity(config, code, flow)
    except (httpx.HTTPError, jwt.InvalidTokenError, ValueError) as e:
        log.warning("Google sign-in failed: %s", e)
        return _site(config, failed + "google_failed")
    if who.get("email_verified") is not True or not who.get("email"):
        return _site(config, failed + "google_unverified")

    if linking and session_user(request, ctx) != linking:
        return _site(config, "/login?error=google_expired")
    try:
        with ctx.db.tx() as s:
            if linking:
                google_accounts.link(s, linking, who["sub"], who["email"])
                return _site(config, "/settings")
            user = google_accounts.sign_in(s, who["sub"], who["email"], who.get("given_name") or who.get("name") or "")
            user_id, email, onboarded = user.id, user.email, user.onboarded
    except TwiggyError:
        return _site(config, failed + "google_email_taken")
    response = _site(config, flow["next"] if onboarded else "/onboarding")
    issue_session(ctx, response, user_id, email)
    return response


def _identity(config: Config, code: str, flow: dict) -> dict:
    """Exchanges the one-time code for the user's id token and checks who it was issued to."""
    r = httpx.post(config.google_token_url, timeout=10, data={
        "code": code, "client_id": config.google_client_id, "client_secret": config.google_client_secret,
        "redirect_uri": redirect_uri(config), "grant_type": "authorization_code", "code_verifier": flow["verifier"],
    })
    if r.status_code != 200:
        # Google's short error code, such as invalid_client or redirect_uri_mismatch. Never the code or the secret.
        reason = r.json().get("error") if r.headers.get("content-type", "").startswith("application/json") else None
        raise ValueError(f"token endpoint answered {r.status_code} ({reason})")
    # The token came straight from Google over TLS, so its signature needs no second check (OpenID Connect Core, 3.1.3.7).
    claims = jwt.decode(r.json().get("id_token", ""), options={
        "verify_signature": False, "verify_exp": True, "verify_aud": True, "verify_iss": True, "require": ["sub", "aud", "iss", "exp"],
    }, audience=config.google_client_id, issuer=ISSUERS, leeway=30)
    if not secrets.compare_digest(str(claims.get("nonce", "")).encode(), flow["nonce"].encode()):
        raise ValueError("wrong nonce")
    return claims
