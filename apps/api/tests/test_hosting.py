"""What changes when the server runs behind a host's proxy (docs/DEPLOYMENT.md)."""

from types import SimpleNamespace

import pytest
from starlette.requests import Request

from twiggy.config import Config
from twiggy.errors import TwiggyError
from twiggy.http import auth
from twiggy.http.app import create_app
from twiggy.http.auth import RateLimit, connection, visitor


def request(forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "headers": headers, "client": ("10.0.0.1", 1234)})


def test_visitors_are_told_apart_only_behind_a_trusted_proxy():
    behind_proxy, direct = Config(trust_proxy=True), Config()
    assert visitor(request("203.0.113.7, 10.1.1.1"), behind_proxy) == "203.0.113.7"
    assert visitor(request(), behind_proxy) == "10.0.0.1"
    assert visitor(request("203.0.113.7"), direct) == "10.0.0.1"


def test_password_guesses_are_limited_per_account(monkeypatch, ctx, anon):
    from twiggy.http import account

    monkeypatch.setattr(account, "password_tries", RateLimit(3))
    monkeypatch.setattr(ctx.config, "env", "development")
    guess = {"email": "Guessed@example.com", "password": "not the password"}
    for i in range(3):
        anon.call("POST", "/api/auth/login", guess, 401, headers={"x-forwarded-for": f"203.0.113.{i}"})
    assert anon.call("POST", "/api/auth/login", {**guess, "email": " guessed@example.com"}, 429)["error"] == "RATE_LIMITED"
    anon.call("POST", "/api/auth/login", {**guess, "email": "someone.else@example.com"}, 401)


def test_a_copied_website_address_may_end_in_a_slash():
    assert Config(public_origin="https://twiggy.example/ ").public_origin == "https://twiggy.example"


def test_production_refuses_the_development_secret(monkeypatch):
    from twiggy.config import load_config

    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        load_config(env="production", jwt_secret=Config().jwt_secret)


def hosted(claimed: str, real: str) -> Request:
    """A request as Render passes it on."""
    r = request(claimed)
    r.scope["headers"].append((b"cf-connecting-ip", real.encode()))
    r.scope["app"] = SimpleNamespace(state=SimpleNamespace(ctx=SimpleNamespace(config=Config(trust_proxy=True, env="development"))))
    return r


def test_one_person_cannot_use_up_the_days_new_accounts_for_everyone():
    limit = RateLimit(20, a_day=10)
    for i in range(5):
        limit(hosted(f"203.0.113.{i}", "198.51.100.9"))
    with pytest.raises(TwiggyError, match="tomorrow"):
        limit(hosted("203.0.113.99", "198.51.100.9"))
    limit(hosted("203.0.113.100", "198.51.100.10"))


def test_a_made_up_address_does_not_get_around_the_limits():
    """Anyone can write X-Forwarded-For. The host's own header says who really connected."""
    limit = RateLimit(2)

    def call(claimed: str):
        r = hosted(claimed, "198.51.100.9")
        assert connection(r, r.app.state.ctx.config) == "198.51.100.9"
        limit(r)

    for i in range(2 * RateLimit.SHARED):
        call(f"203.0.113.{i}")
    with pytest.raises(TwiggyError, match="Too many"):
        call("203.0.113.200")


def test_many_new_visitors_do_not_reset_the_count_of_a_busy_one(monkeypatch):
    monkeypatch.setattr(auth, "MAX_KEYS", 50)
    limit = RateLimit(3)
    for _ in range(3):
        assert limit.allow("guesser", 3)
    for i in range(49):
        limit.allow(f"old {i}", 3)
        if i % 5 == 0:
            assert not limit.allow("guesser", 3)
    assert len(limit.calls) <= 50


def test_a_stranger_guessing_does_not_lock_out_a_known_browser(monkeypatch, ctx, anon, web_user):
    from twiggy.http import account

    owner = web_user()
    monkeypatch.setattr(account, "password_tries", RateLimit(3))
    monkeypatch.setattr(ctx.config, "env", "development")
    for _ in range(3):
        anon.call("POST", "/api/auth/login", {"email": owner.email, "password": "not the password"}, 401)
    anon.call("POST", "/api/auth/login", {"email": owner.email, "password": "correct horse battery"}, 429)
    owner.call("POST", "/api/auth/login", {"email": owner.email, "password": "correct horse battery"})


def test_the_list_of_endpoints_is_hidden_in_production(tmp_path):
    config = {"database_url": f"sqlite:///{(tmp_path / 'p.db').as_posix()}"}
    assert create_app(Config(**config)).openapi_url
    hidden = create_app(Config(**config, env="production"))
    assert not (hidden.openapi_url or hidden.docs_url or hidden.redoc_url)


def test_a_body_sent_in_pieces_has_a_limit_too(anon):
    pieces = (b"x" * 65_536 for _ in range(64))
    r = anon.request("POST", "/api/auth/login", content=pieces, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_text_the_database_cannot_hold_is_refused_not_a_crash(web_user):
    api = web_user()
    assert api.request("PATCH", "/api/me", json={"name": "a\u0000b"}).status_code in (200, 400)


def test_an_uptime_monitor_that_asks_with_head_finds_the_server_up(anon):
    answer = anon.head("/healthz")
    assert answer.status_code == 200 and not answer.content
    assert anon.get("/healthz").json()["ok"]
