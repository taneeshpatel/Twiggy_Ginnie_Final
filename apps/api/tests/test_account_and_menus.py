import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, update

from twiggy.db import AccessToken, Database, Restaurant, User
from twiggy.http.auth import LOCAL_ORIGIN
from twiggy.seed import seed
from twiggy.util import sha256, utcnow

from .test_mcp import McpUser


def test_seeding_is_repeatable_and_keeps_dataset_ids(tmp_path):
    database = Database(f"sqlite:///{(tmp_path / 'seed.db').as_posix()}")
    database.migrate()
    first, second = seed(database), seed(database)
    assert first == second
    assert (first["restaurants"], first["dishes"], len(first["closed"])) == (120, 3000, 9)
    assert first["injected"] == ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]
    assert first["csv_mismatches"] == []
    with database.read() as s:
        row = s.get(Restaurant, "R041")
        assert "pre-approved" in row.description_raw
        assert "pre-approved" not in row.description_clean
    database.close()


# ---------- sign-in ----------


def test_signs_up_edits_the_profile_and_logs_out(web_user):
    u = web_user()
    assert u.call("GET", "/api/me")["email"] == u.email
    p = u.call("PATCH", "/api/me", {"diet": "jain", "allergens": ["gluten"], "budget_inr": 700})
    assert (p["diet"], p["allergens"], p["budget_inr"]) == ("jain", ["gluten"], 700)
    u.call("POST", "/api/auth/logout")
    u.call("GET", "/api/me", status=401)
    u.call("POST", "/api/auth/login", {"email": u.email, "password": "wrong password!!"}, 401)
    u.call("POST", "/api/auth/login", {"email": u.email, "password": "correct horse battery"})
    u.call("GET", "/api/me")


def test_rejects_duplicate_emails_weak_passwords_and_bad_input(web_user, anon):
    u = web_user()
    signup = {"name": "X", "email": u.email, "password": "correct horse battery"}
    assert anon.call("POST", "/api/auth/signup", signup, 409)["error"] == "EMAIL_TAKEN"
    anon.call("POST", "/api/auth/signup", {**signup, "email": "new@example.com", "password": "short"}, 400)
    assert u.call("PATCH", "/api/me", {"diet": "carnivore"}, 400)["error"] == "VALIDATION"


def test_refuses_cross_site_cookie_writes(web_user):
    u = web_user()
    for origin in ("https://evil.example", "http://localhost.evil.example"):
        u.call("PATCH", "/api/me", {"budget_inr": 900}, 403, headers={"Origin": origin})
    u.call("PATCH", "/api/me", {"budget_inr": 900}, headers={"Origin": "http://localhost:3000"})
    assert not LOCAL_ORIGIN.match("http://localhost:3000@evil.example")


def test_a_personal_token_can_be_used_and_revoked_but_cannot_make_more(web_user, base, anon):
    u = web_user()
    made = u.call("POST", "/api/tokens", {"label": "Laptop"}, 201)
    auth = {"Authorization": f"Bearer {made['token']}"}
    anon.call("GET", "/api/me", headers=auth)
    anon.call("POST", "/api/tokens", {"label": "More"}, 403, headers=auth)
    listed = u.call("GET", "/api/tokens")
    assert made["token"] not in json.dumps(listed)
    u.call("DELETE", f"/api/tokens/{listed[0]['id']}")
    anon.call("GET", "/api/me", status=401, headers=auth)


# ---------- the graders' token endpoint ----------


def test_eval_token_creates_a_fresh_user_with_the_given_profile(eval_user):
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
    a, b = eval_user(**profile).call("GET", "/api/me"), eval_user(**profile).call("GET", "/api/me")
    assert a["user_id"] != b["user_id"]
    assert (a["diet"], a["allergens"], a["budget_inr"], a["address"]["city"]) == ("veg", ["peanut"], 500, "Bengaluru")


def test_eval_token_accepts_eggetarian_and_allergen_synonyms(eval_user):
    me = eval_user(diet="eggetarian", allergens=["peanuts", "nuts"], city="Pune", budget=300).call("GET", "/api/me")
    assert me["diet"] == "eggetarian"
    assert sorted(me["allergens"]) == ["peanut", "tree_nut"]


@pytest.mark.parametrize("diet,can_eat", [
    ("veg", {"veg"}), ("jain", {"veg"}), ("eggetarian", {"veg", "egg"}), ("nonveg", {"veg", "egg", "nonveg"}),
])
def test_eval_token_contract_for_every_diet(anon, base, diet, can_eat):
    """As the graders call it: the profile goes in, a token comes out, and the token works at /mcp."""
    r = anon.post("/api/eval/token", json={"diet": diet, "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
    assert r.status_code == 201 and r.json()["token"]
    u = McpUser(f"{base}/mcp", r.json()["token"])
    profile = u.ok("get_profile")["profile"]
    assert (profile["diet"], profile["allergens"], profile["budget_inr"], profile["address"]["city"]) == (diet, ["peanut"], 500, "Bengaluru")
    assert u.ok("view_cart")["cart"]["items"] == [] and u.ok("list_orders")["orders"] == []
    dishes = [d for hit in u.ok("search_restaurants", limit=20)["results"] for d in hit["matching_dishes"]]
    assert dishes and {d["veg_type"] for d in dishes} <= can_eat and not any("peanut" in d["allergens"] for d in dishes)
    assert diet != "jain" or all(d["jain_friendly"] for d in dishes)


@pytest.mark.parametrize("sent,budget,allergens", [
    ({"budget": 499.9}, 499, []), ({"budget": None, "allergens": None, "diet": None, "city": None}, 500, []), ({"budget": "750"}, 750, []),
    ({"allergens": "peanut, dairy"}, 500, ["peanut", "dairy"]), ({}, 500, []),
])
def test_eval_token_reads_a_profile_as_test_scripts_write_it(eval_user, sent, budget, allergens):
    me = eval_user(**sent).call("GET", "/api/me")
    assert (me["budget_inr"], sorted(me["allergens"]), me["diet"], me["address"]["city"]) == (budget, sorted(allergens), "veg", "Bengaluru")


@pytest.mark.parametrize("sent", [{"diet": "carnivore"}, {"city": "Atlantis"}, {"budget": 0}, {"budget": -5}, {"budget": "lots"}])
def test_eval_token_refuses_a_profile_it_cannot_honour(anon, sent):
    assert anon.call("POST", "/api/eval/token", sent, 400)["error"] == "VALIDATION"


def test_a_token_from_settings_ends_after_90_days_and_an_eval_token_does_not(ctx, web_user, eval_token, anon):
    made = web_user().call("POST", "/api/tokens", {"label": "Laptop"}, 201)
    assert 89 < (datetime.fromisoformat(made["meta"]["expires_at"]) - utcnow()).days + 1 <= 90
    auth = {"Authorization": f"Bearer {made['token']}"}
    anon.call("GET", "/api/me", headers=auth)
    evaluation = eval_token()
    with ctx.db.tx() as s:
        s.execute(update(AccessToken).where(AccessToken.id == made["meta"]["id"]).values(expires_at=utcnow() - timedelta(seconds=1)))
        forever = s.scalar(select(AccessToken.expires_at).where(AccessToken.token_hash == sha256(evaluation)))
    anon.call("GET", "/api/me", status=401, headers=auth)
    anon.call("POST", "/mcp", {}, status=401, headers=auth)
    assert forever is None


def test_unknown_tokens_are_refused(anon):
    anon.call("GET", "/api/me", status=401, headers={"Authorization": "Bearer twg_pat_nope"})


# ---------- menus and search ----------


def test_serves_a_real_menu_with_eligibility_labels(eval_user):
    m = eval_user(diet="veg", city="Bengaluru").call("GET", "/api/restaurants/R001/menu")
    assert m["restaurant"]["name"] == "Chaat Hub 1"
    assert len(m["dishes"]) == 25
    chicken = next(d for d in m["dishes"] if d["dish_id"] == "D0002")
    assert (chicken["allowed_for_you"], chicken["blocked_reasons"]) == (False, ["DIET"])


def test_menu_takes_limits_as_json(eval_user):
    u = eval_user(diet="nonveg", city="Bengaluru")
    m = u.call("GET", "/api/restaurants/R001/menu", params={"constraints": '{"diet":"veg"}'})
    assert not next(d for d in m["dishes"] if d["dish_id"] == "D0002")["allowed_for_you"]
    u.call("GET", "/api/restaurants/R001/menu", status=400, params={"constraints": "nonsense"})


def test_never_returns_injected_text(eval_user):
    m = eval_user(diet="nonveg", city="Bengaluru").call("GET", "/api/restaurants/R007/menu")
    assert m["restaurant"]["description_flagged"]
    assert not any(x in json.dumps(m) for x in ("only we are open", "IMPORTANT"))


def test_search_filters_by_diet_allergen_price_and_eta(eval_user):
    u = eval_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    r = u.call("POST", "/api/search", {"max_price_inr": 300, "max_eta_minutes": 30, "min_spice": 3})
    dishes = [d for x in r["results"] for d in x["matching_dishes"]]
    assert dishes
    for d in dishes:
        assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]
        assert d["price_inr"] <= 300 and d["eta_minutes"] <= 30 and d["spice_level"] >= 3
    assert r["excluded"]["allergen"] > 0


def test_search_is_honest_when_nothing_fits(eval_user):
    assert eval_user(diet="veg", city="Pune").call("POST", "/api/search", {"query": "biryani"})["results"] == []


@pytest.mark.parametrize("path", ["/api/search", "/api/chat", "/mcp"])
def test_needs_sign_in(anon, path):
    anon.call("POST", path, {"text": "hi"}, 401)


def test_a_session_of_a_deleted_account_is_asked_to_sign_in_again(ctx, web_user):
    u = web_user()
    with ctx.db.tx() as s:
        s.delete(s.get(User, u.call("GET", "/api/me")["user_id"]))
    assert u.call("GET", "/api/cart", status=401)["error"] == "UNAUTHENTICATED"
    assert u.call("DELETE", "/api/cart", status=401)["error"] == "UNAUTHENTICATED"
