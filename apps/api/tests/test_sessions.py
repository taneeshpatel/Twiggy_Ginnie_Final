"""Signing in and out, passwords, deleting an account, and what an assistant's token may change."""

import httpx
import pytest

from twiggy.db import Order, User, WebSession
from twiggy.http.account import TEST_LOGIN

OLD, NEW = "correct horse battery", "a better horse battery"


@pytest.fixture
def another(base):
    """The same account in one more browser."""

    def sign_in(api, password=OLD, status=200):
        client = type(api)(base_url=base)
        client.call("POST", "/api/auth/login", {"email": api.email, "password": password}, status)
        return client

    return sign_in


def test_a_copied_cookie_is_worthless_after_signing_out(web_user, base):
    api = web_user()
    copied = httpx.Client(base_url=base, cookies=dict(api.cookies))
    assert copied.get("/api/me").status_code == 200
    api.call("POST", "/api/auth/logout")
    assert copied.get("/api/me").status_code == 401


def test_a_new_password_signs_the_other_browsers_out(web_user, another):
    api = web_user()
    other = another(api)
    assert api.call("GET", "/api/me/security") == {"has_password": True, "browsers": 2}
    api.call("PUT", "/api/me/password", {"current": "not the password", "new": NEW}, 401)
    api.call("PUT", "/api/me/password", {"current": OLD, "new": "short"}, 400)
    api.call("PUT", "/api/me/password", {"current": OLD, "new": NEW})
    api.call("GET", "/api/me")
    other.call("GET", "/api/me", status=401)
    another(api, OLD, 401)
    third = another(api, NEW)
    api.call("POST", "/api/me/sign-out-others")
    third.call("GET", "/api/me", status=401)
    assert api.call("GET", "/api/me/security")["browsers"] == 1


def test_a_deleted_account_leaves_no_name_or_address_behind(ctx, web_user, another, advance):
    api = web_user()
    me = api.call("GET", "/api/me")
    token = api.call("POST", "/api/tokens", {"label": "Laptop"}, 201)["token"]
    dish = next(d for r in api.call("GET", "/api/storefront")["restaurants"] for d in r["dishes"] if d["allowed_for_you"])
    api.call("POST", "/api/cart/items", {"dish_id": dish["dish_id"], "quantity": 1})
    order = api.call("POST", "/api/checkout/place", {"confirmation_id": api.call("POST", "/api/checkout/preview")["confirmation_id"], "kitchen_note": "Ring twice"}, 201)
    api.call("DELETE", "/api/me", {"password": "not the password"}, 401)
    assert "order on its way" in api.call("DELETE", "/api/me", {"password": OLD}, 409)["message"]
    advance(6)
    api.call("DELETE", "/api/me", {"password": OLD})

    api.call("GET", "/api/me", status=401)
    another(api, OLD, 401)
    assert httpx.get(f"{api.base_url}/api/cart", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    with ctx.db.read() as s:
        user, placed = s.get(User, me["user_id"]), s.get(Order, order["order_id"])
        assert api.email not in (user.email, user.name) and user.password_hash is None
        assert (placed.address_line, placed.kitchen_note) == ("Removed", "")
        assert not s.query(WebSession).filter_by(user_id=user.id).count()
    web_user().call("POST", "/api/auth/signup", {"name": "Again", "email": api.email, "password": NEW}, 201)


def test_a_token_can_make_a_profile_stricter_but_never_looser(eval_user):
    api = eval_user(diet="veg", allergens=["peanut"])
    assert set(api.call("PATCH", "/api/me", {"allergens": ["peanut", "soy"]})["allergens"]) == {"peanut", "soy"}
    api.call("PATCH", "/api/me", {"diet": "nonveg"}, 403)
    api.call("PATCH", "/api/me", {"allergens": []}, 403)
    me = api.call("GET", "/api/me")
    assert me["diet"] == "veg" and set(me["allergens"]) == {"peanut", "soy"}
    api.call("GET", "/api/tokens", status=403)


def test_nobody_can_take_the_shared_test_login_away(anon):
    login = {"email": TEST_LOGIN, "password": OLD}
    anon.call("POST", "/api/auth/signup", {"name": "Demo", **login}, 201)
    anon.call("PUT", "/api/me/password", {"current": OLD, "new": NEW}, 403)
    anon.call("DELETE", "/api/me", {"password": OLD}, 403)
    anon.call("POST", "/api/auth/login", login)
