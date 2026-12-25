"""Sign in with Google, against a stand-in for Google's token endpoint."""

import base64
import hashlib
import json
import time
import uuid
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from twiggy.config import Config

from .conftest import Api, start_server

SITE = "http://localhost:3000"


class FakeGoogle:
    def __init__(self):
        self.person: dict = {}
        self.claims: dict = {}  # overrides, for tokens that must be refused
        self.challenge = self.nonce = None
        self.app = FastAPI()
        self.app.post("/token")(self._token)

    async def _token(self, request: Request):
        form = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
        challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        if form["code"] != "good-code" or form["client_secret"] != "client-secret" or challenge != self.challenge:
            return JSONResponse({"error": "invalid_grant"}, 400)
        claims = {
            "iss": "https://accounts.google.com", "aud": "client-id", "exp": int(time.time()) + 3600, "nonce": self.nonce, "email_verified": True,
            **self.person, **self.claims,
        }
        return {"id_token": jwt.encode(claims, "x" * 32, algorithm="HS256")}


@pytest.fixture(scope="module")
def google_server():
    fake = FakeGoogle()
    server, url = start_server(fake.app)
    fake.token_url = f"{url}/token"
    yield fake
    server.should_exit = True


@pytest.fixture
def google(ctx, google_server, monkeypatch) -> FakeGoogle:
    for name, value in {"google_client_id": "client-id", "google_client_secret": "client-secret", "google_token_url": google_server.token_url}.items():
        monkeypatch.setattr(ctx.config, name, value)
    google_server.claims = {}
    google_server.person = {"sub": uuid.uuid4().hex, "email": f"{uuid.uuid4().hex}@gmail.com", "name": "Asha Rao", "given_name": "Asha"}
    return google_server


def begin(browser: Api, google: FakeGoogle, **params) -> str:
    """Presses the button and returns the state that Google would send back."""
    r = browser.get("/api/auth/google/start", params=params)
    assert r.status_code == 303
    url = urlparse(r.headers["location"])
    sent = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert url.netloc == "accounts.google.com"
    assert sent["redirect_uri"] == f"{SITE}/core/api/auth/google/callback"
    google.challenge, google.nonce = sent["code_challenge"], sent["nonce"]
    return sent["state"]


def finish(browser: Api, state: str, code: str = "good-code", **params) -> str:
    """Comes back from Google and returns the page the user lands on."""
    r = browser.get("/api/auth/google/callback", params={"code": code, "state": state, **params})
    assert r.status_code == 303 and r.headers["location"].startswith(SITE + "/")
    return r.headers["location"].removeprefix(SITE)


def test_hidden_until_configured(anon):
    assert anon.call("GET", "/api/auth/google") == {"enabled": False, "needs_setup": True, "email": None}
    assert anon.get("/api/auth/google/start").headers["location"] == f"{SITE}/login?error=google_off"


def test_values_pasted_with_spaces_still_work():
    config = Config(google_client_id=" id.apps.googleusercontent.com\n", google_client_secret="s3cret ")
    assert (config.google_client_id, config.google_client_secret) == ("id.apps.googleusercontent.com", "s3cret")


def test_a_new_person_gets_an_account_and_comes_back_to_it(base, google):
    first, second = Api(base_url=base), Api(base_url=base)
    assert finish(first, begin(first, google, next="/orders")) == "/onboarding"
    me = first.call("GET", "/api/me")
    assert (me["name"], me["email"]) == ("Asha", google.person["email"])
    assert first.call("GET", "/api/auth/google") == {"enabled": True, "needs_setup": False, "email": google.person["email"]}
    first.call("PATCH", "/api/me", {"onboarded": True})
    # Another browser, after the Google address changed: still the same person.
    google.person["email"] = f"{uuid.uuid4().hex}@gmail.com"
    assert finish(second, begin(second, google, next="/orders")) == "/orders"
    assert second.call("GET", "/api/me")["user_id"] == me["user_id"]


def test_never_takes_over_a_password_account_but_its_owner_can_link_google(web_user, base, google):
    owner, stranger = web_user(onboarded=True), Api(base_url=base)
    google.person["email"] = owner.email.upper()
    assert finish(stranger, begin(stranger, google)) == "/login?error=google_email_taken"
    stranger.call("GET", "/api/me", status=401)

    assert finish(owner, begin(owner, google, link=True)) == "/settings"
    assert finish(stranger, begin(stranger, google)) == "/"
    assert stranger.call("GET", "/api/me")["user_id"] == owner.call("GET", "/api/me")["user_id"]
    # The password still works, and the same Google account can't be linked twice.
    stranger.call("POST", "/api/auth/login", {"email": owner.email, "password": "correct horse battery"})
    other = web_user()
    assert finish(other, begin(other, google, link=True)) == "/settings?error=google_email_taken"


def test_linking_needs_a_signed_in_user_who_stays_the_same(web_user, anon, google):
    assert anon.get("/api/auth/google/start", params={"link": True}).headers["location"] == f"{SITE}/login?next=/settings"
    u = web_user()
    state = begin(u, google, link=True)
    u.call("POST", "/api/auth/login", {"email": web_user().email, "password": "correct horse battery"})
    assert finish(u, state) == "/login?error=google_expired"


def test_answers_that_do_not_belong_to_this_browser_are_refused(base, google):
    victim, attacker = Api(base_url=base), Api(base_url=base)
    attackers_state = begin(attacker, google)
    assert finish(victim, attackers_state) == "/login?error=google_expired"
    begin(victim, google)
    assert finish(victim, attackers_state) == "/login?error=google_expired"
    victim.call("GET", "/api/me", status=401)


def test_a_cancelled_sign_in_goes_back_quietly(anon, google):
    assert finish(anon, begin(anon, google), code="", error="access_denied") == "/login"


@pytest.mark.parametrize("claims, page", [
    ({"aud": "someone-else"}, "google_failed"),
    ({"iss": "https://evil.example"}, "google_failed"),
    ({"exp": 1}, "google_failed"),
    ({"nonce": "replayed"}, "google_failed"),
    ({"email_verified": False}, "google_unverified"),
])
def test_bad_identities_are_refused(anon, google, claims, page):
    google.claims = claims
    assert finish(anon, begin(anon, google)) == f"/login?error={page}"
    anon.call("GET", "/api/me", status=401)


def test_a_wrong_code_fails_cleanly_and_the_flow_cookie_is_not_a_session(anon, google):
    state = begin(anon, google)
    anon.call("GET", "/api/me", status=401, headers={"Cookie": f"twg_session={anon.cookies['twg_google']}"})
    assert finish(anon, state, code="bad-code") == "/login?error=google_failed"


@pytest.mark.parametrize("target", ["https://evil.example", "//evil.example", "/\\evil.example", "chat", "/a\nb"])
def test_only_returns_to_our_own_pages(base, google, target):
    browser = Api(base_url=base)
    finish(browser, begin(browser, google))
    browser.call("PATCH", "/api/me", {"onboarded": True})
    assert finish(browser, begin(browser, google, next=target)) == "/"


def test_the_secret_never_reaches_the_browser(anon, google):
    r = anon.get("/api/auth/google/start")
    assert "client-secret" not in json.dumps([*r.headers.items()]) + r.text
