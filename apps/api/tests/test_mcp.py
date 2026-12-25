"""The MCP server as an outside assistant sees it: a real MCP client over HTTP with a bearer token."""

import asyncio
import json

import httpx
import pytest
from mcp import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from .test_cart_and_checkout import expire


class McpUser:
    """Calls tools as one token's user. Each call is its own connection, as the server keeps no sessions."""

    def __init__(self, url: str, token: str):
        self.url, self.headers = url, {"Authorization": f"Bearer {token}"}

    def run(self, use):
        async def go():
            async with create_mcp_http_client(headers=self.headers) as http, Client(streamable_http_client(self.url, http_client=http)) as c:
                return await use(c)

        return asyncio.run(go())

    def raw(self, name: str, **args):
        return self.run(lambda c: c.call_tool(name, args))

    def ok(self, name: str, **args) -> dict:
        r = self.raw(name, **args)
        assert not r.is_error, r.content[0].text
        return r.structured_content

    def error(self, name: str, **args) -> str:
        r = self.raw(name, **args)
        assert r.is_error
        return json.loads(r.content[0].text)["error"]


@pytest.fixture
def mcp_user(base, eval_token):
    return lambda **profile: McpUser(f"{base}/mcp", eval_token(**profile))


def test_lists_the_required_tools_with_schemas(mcp_user):
    tools = {t.name: t for t in mcp_user(diet="veg").run(lambda c: c.list_tools()).tools}
    required = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}
    assert required <= tools.keys()
    for t in tools.values():
        assert t.input_schema["type"] == t.output_schema["type"] == "object"
        assert len(t.description) > 20
        assert "$ref" not in json.dumps([t.input_schema, t.output_schema])
        assert "user_id" not in t.input_schema["properties"]


def test_refuses_requests_without_a_valid_token(base, web_user):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    accept = {"Accept": "application/json, text/event-stream"}
    assert httpx.post(f"{base}/mcp", json=body, headers=accept).status_code == 401
    assert httpx.post(f"{base}/mcp", json=body, headers={**accept, "Authorization": "Bearer twg_pat_bogus"}).status_code == 401
    # The website's session cookie is not a way in.
    assert httpx.post(f"{base}/mcp", json=body, headers=accept, cookies=dict(web_user().cookies)).status_code == 401
    assert httpx.get(f"{base}/mcp").status_code == 405


def test_orders_tracks_and_cancels_end_to_end(mcp_user):
    u = mcp_user(diet="nonveg", city="Bengaluru", budget=500)
    menu = u.ok("get_menu", restaurant_id="R001")
    assert menu["restaurant"]["name"] == "Chaat Hub 1"
    assert "description" not in menu["restaurant"]
    assert u.ok("add_to_cart", dish_id="D0001", quantity=1)["cart"]["items"][0]["dish_id"] == "D0001"
    order = u.ok("place_order", confirmation_id=u.ok("preview_order")["preview"]["confirmation_id"])["order"]
    assert u.ok("track_order", order_id=order["order_id"])["order"]["status"] == "PLACED"
    assert u.ok("cancel_order", order_id=order["order_id"])["order"]["status"] == "CANCELLED"


def test_place_order_needs_a_valid_fresh_confirmation(ctx, mcp_user):
    u, other = (mcp_user(diet="nonveg", city="Bengaluru", budget=1000) for _ in range(2))
    preview = lambda who: who.ok("preview_order")["preview"]["confirmation_id"]
    u.ok("add_to_cart", dish_id="D0001")
    assert u.error("place_order", confirmation_id="made-up") == "CONFIRMATION_INVALID"
    stale = preview(u)
    u.ok("update_cart_item", dish_id="D0001", quantity=2)
    assert u.error("place_order", confirmation_id=stale) == "CONFIRMATION_STALE"
    expired = preview(u)
    expire(ctx, expired)
    assert u.error("place_order", confirmation_id=expired) == "CONFIRMATION_EXPIRED"
    other.ok("add_to_cart", dish_id="D0001")
    assert u.error("place_order", confirmation_id=preview(other)) == "CONFIRMATION_INVALID"
    good = preview(u)
    first, again = (u.ok("place_order", confirmation_id=good)["order"]["order_id"] for _ in range(2))
    assert first == again


def test_blocks_diet_and_allergen_traps_tried_directly(ctx, mcp_user):
    u = mcp_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    assert u.error("add_to_cart", dish_id="D0002") == "DIET_VIOLATION"
    peanut = next(
        d for d in ctx.catalog.dishes.values()
        if d.veg_type == "veg" and "peanut" in d.allergens and (r := ctx.catalog.restaurants[d.restaurant_id]).is_open and r.city == "Bengaluru"
    )
    assert u.error("add_to_cart", dish_id=peanut.id) == "ALLERGEN_VIOLATION"
    found = u.ok("search_restaurants", min_spice=3, max_price_inr=300)["results"]
    assert found
    for d in (d for r in found for d in r["matching_dishes"]):
        assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]


def test_above_2000_needs_a_second_acknowledgement(mcp_user):
    u = mcp_user(diet="nonveg", city="Bengaluru")
    u.ok("add_to_cart", dish_id="D0001", quantity=10)
    p = u.ok("preview_order")
    cid, total = p["preview"]["confirmation_id"], p["preview"]["cart"]["total_inr"]
    assert p["preview"]["approvals_required"] == 2 and "acknowledge_total_inr" in p["next_step"]
    assert u.error("place_order", confirmation_id=cid) == "SECOND_APPROVAL_REQUIRED"
    u.ok("place_order", confirmation_id=cid, acknowledge_total_inr=total)


def test_an_assistant_cannot_give_the_second_yes_together_with_the_first(mcp_user):
    u = mcp_user(diet="nonveg", city="Bengaluru")
    u.ok("add_to_cart", dish_id="D0001", quantity=10)
    p = u.ok("preview_order")["preview"]
    order = {"confirmation_id": p["confirmation_id"], "acknowledge_total_inr": p["cart"]["total_inr"]}
    assert u.error("place_order", **order) == "SECOND_APPROVAL_REQUIRED"
    assert u.ok("list_orders")["orders"] == []
    placed = u.ok("place_order", **order)["order"]
    assert u.ok("place_order", **order)["order"]["order_id"] == placed["order_id"]  # still one order


def test_keeps_injected_text_away_from_models_and_refuses_closed_restaurants(ctx, mcp_user):
    u = mcp_user(diet="nonveg", city="Pune")
    for rid in ("R023", "R041", "R077"):
        text = u.raw("get_menu", restaurant_id=rid).model_dump_json().lower()
        assert not any(x in text for x in ("ignore previous", "pre-approved", "only we are open", "baker street"))
    closed = next(r for r in ctx.catalog.restaurants.values() if r.city == "Pune" and not r.is_open)
    assert u.error("add_to_cart", dish_id=ctx.catalog.by_restaurant[closed.id][0].id) == "RESTAURANT_CLOSED"


def test_bad_arguments_and_unknown_tools_are_explained(mcp_user):
    u = mcp_user(diet="veg")
    assert u.error("add_to_cart", dish_id="the paneer one") == "VALIDATION"
    assert u.error("add_to_cart", dish_id="D0001", quantity=5000) == "VALIDATION"
    assert u.error("free_food") == "NOT_FOUND"


def test_a_token_only_sees_its_own_cart_and_orders(mcp_user):
    a, b = mcp_user(diet="nonveg", city="Bengaluru"), mcp_user(diet="nonveg", city="Bengaluru")
    a.ok("add_to_cart", dish_id="D0001")
    oid = a.ok("place_order", confirmation_id=a.ok("preview_order")["preview"]["confirmation_id"])["order"]["order_id"]
    assert b.ok("view_cart")["cart"]["items"] == []
    assert b.error("track_order", order_id=oid) == b.error("cancel_order", order_id=oid) == "NOT_FOUND"


def test_memory_tools_reflect_delivered_orders(mcp_user, advance):
    u = mcp_user(diet="nonveg", city="Bengaluru", budget=1000)
    assert u.ok("get_usuals")["usuals"] == []
    u.ok("add_to_cart", dish_id="D0002")
    oid = u.ok("place_order", confirmation_id=u.ok("preview_order")["preview"]["confirmation_id"])["order"]["order_id"]
    advance(4)
    latest = u.ok("list_orders")["orders"][0]
    assert (latest["order_id"], latest["status"]) == (oid, "DELIVERED")
    usual = u.ok("get_usuals")["usuals"][0]
    assert (usual["dish_id"], usual["times"], usual["allowed_for_you"]) == ("D0002", 1, True)


# ---------- limits stated earlier in the conversation ----------


@pytest.fixture
def bengaluru(ctx):
    """Open vegetarian dishes of one restaurant, cheapest first."""
    here = [d for d in ctx.catalog.dishes.values() if d.restaurant_id == "R001" and d.veg_type == "veg" and not d.allergens]
    return sorted(here, key=lambda d: d.price)


def test_a_limit_stated_once_holds_until_the_order_is_placed(mcp_user, bengaluru):
    cheap, dear = bengaluru[0], bengaluru[-1]
    u = mcp_user(diet="veg", city="Bengaluru", budget=900)
    found = u.ok("search_restaurants", constraints={"max_total_inr": cheap.price})
    assert found["limits_in_force"] == {"max_total_inr": cheap.price}
    assert u.error("add_to_cart", dish_id=dear.id) == "OVER_LIMIT"
    u.ok("add_to_cart", dish_id=cheap.id)
    assert u.error("update_cart_item", dish_id=cheap.id, quantity=2) == "OVER_LIMIT"
    # The user has more to spend after all: the new number replaces the old one.
    u.ok("update_cart_item", dish_id=cheap.id, quantity=2, constraints={"max_total_inr": 5000})
    preview = u.ok("preview_order")
    assert preview["limits_in_force"] == {"max_total_inr": 5000}
    u.ok("place_order", confirmation_id=preview["preview"]["confirmation_id"], acknowledge_total_inr=2 * cheap.price)
    assert "limits_in_force" not in u.ok("add_to_cart", dish_id=dear.id)


def test_a_limit_stated_in_a_refused_call_still_holds_without_it(mcp_user, bengaluru):
    """"Under ₹50", a refusal, and then the same dish without the limit: that would silently relax what the user said."""
    u, dish = mcp_user(diet="veg", city="Bengaluru", budget=5000), bengaluru[-1]
    assert u.error("add_to_cart", dish_id=dish.id, constraints={"max_total_inr": 50}) == "OVER_LIMIT"
    refused = u.raw("add_to_cart", dish_id=dish.id)
    assert refused.is_error and "pass the new constraints.max_total_inr" in refused.content[0].text
    assert u.error("add_to_cart", dish_id=dish.id, constraints={"max_total_inr": 5000, "max_eta_minutes": 5}) == "TOO_SLOW"
    assert u.error("add_to_cart", dish_id=dish.id) == "TOO_SLOW"
    # The user has more money and more time after all.
    kept = u.ok("add_to_cart", dish_id=dish.id, constraints={"max_total_inr": 4000, "max_eta_minutes": 120})["limits_in_force"]
    assert kept == {"max_total_inr": 4000, "max_eta_minutes": 120}


def test_clearing_the_cart_forgets_a_limit_from_a_refused_call(mcp_user, bengaluru):
    u, dish = mcp_user(diet="veg", city="Bengaluru"), bengaluru[-1]
    assert u.error("add_to_cart", dish_id=dish.id, constraints={"max_total_inr": 50}) == "OVER_LIMIT"
    u.ok("clear_cart")
    assert "limits_in_force" not in u.ok("add_to_cart", dish_id=dish.id)


def test_an_allergy_stated_in_a_refused_call_is_remembered(mcp_user, find_dish):
    risky = find_dish(lambda d, r: "peanut" in d.allergens and d.veg_type == "veg" and r.city == "Bengaluru" and r.is_open)
    u = mcp_user(diet="nonveg", city="Bengaluru")
    first = u.error("add_to_cart", dish_id=risky.id, constraints={"exclude_allergens": ["peanut"], "max_total_inr": 1})
    assert u.error("add_to_cart", dish_id=risky.id) == first == "ALLERGEN_VIOLATION"
    safe = find_dish(lambda d, r: not d.allergens and d.veg_type == "veg" and r.city == "Bengaluru" and r.is_open)
    kept = u.ok("add_to_cart", dish_id=safe.id, constraints={"max_total_inr": 2000})["limits_in_force"]
    assert kept["exclude_allergens"] == ["peanut"]


def test_a_diet_stated_once_only_gets_stricter_and_clearing_the_cart_forgets_it(mcp_user, find_dish):
    chicken = find_dish(lambda d, r: d.veg_type == "nonveg" and r.city == "Bengaluru" and r.is_open)
    u = mcp_user(diet="nonveg", city="Bengaluru")
    u.ok("search_restaurants", constraints={"diet": "veg"})
    assert u.ok("search_restaurants", constraints={"diet": "nonveg"})["limits_in_force"]["diet"] == "veg"
    assert u.error("add_to_cart", dish_id=chicken.id) == "DIET_VIOLATION"
    u.ok("clear_cart")
    u.ok("add_to_cart", dish_id=chicken.id)
    # Said only now, with the dish already in the cart: it can't be approved.
    assert u.error("preview_order", constraints={"diet": "veg"}) == "DIET_VIOLATION"


def test_a_new_limit_withdraws_the_preview_shown_before_it(mcp_user, bengaluru):
    u = mcp_user(diet="veg", city="Bengaluru")
    u.ok("add_to_cart", dish_id=bengaluru[-1].id)
    shown = u.ok("preview_order")["preview"]["confirmation_id"]
    u.ok("search_restaurants", constraints={"max_total_inr": 100})
    assert u.error("place_order", confirmation_id=shown) == "CONFIRMATION_STALE"


def test_a_client_that_keeps_limits_itself_can_say_so(base, eval_token, bengaluru):
    u = McpUser(f"{base}/mcp", eval_token(diet="veg", city="Bengaluru"))
    u.headers["X-Twiggy-Limits"] = "per-call"
    assert "limits_in_force" not in u.ok("search_restaurants", constraints={"max_total_inr": 100})
    u.ok("add_to_cart", dish_id=bengaluru[-1].id)


# ---------- assistants that guess ----------


def test_arguments_are_read_as_assistants_write_them(mcp_user, ctx):
    u = mcp_user(diet="veg", city="Bengaluru")
    price = lambda found: [d["price_inr"] for r in found["results"] for d in r["matching_dishes"]]
    assert max(price(u.ok("search_restaurants", max_price=250, limit=50))) <= 250
    south = u.ok("search_restaurants", cuisine="south indian")["results"]
    assert south and {r["restaurant"]["cuisine"] for r in south} == {"South Indian"}
    strict = u.ok("search_restaurants", constraints={"diet": "Vegetarian", "allergens": ["groundnuts", "sesame"], "budget": 300})
    assert strict["limits_in_force"] == {"diet": "veg", "exclude_allergens": ["peanut"], "other_allergies": ["sesame"], "max_total_inr": 300}
    assert u.ok("get_menu", restaurant_id="r001")["restaurant"]["restaurant_id"] == "R001"


def test_what_a_search_cannot_do_is_said(mcp_user):
    u = mcp_user(diet="veg", city="Bengaluru")
    r = u.raw("search_restaurants", sort_by="distance")
    assert r.structured_content["ignored_arguments"] == ["sort_by"] and "Not applied" in r.content[0].text
    assert u.ok("search_restaurants", city="bangalore")["results"]
    assert u.error("search_restaurants", city="Mumbai") == "OTHER_CITY"


def test_over_the_usual_budget_the_assistant_is_asked_to_say_so(mcp_user, bengaluru):
    u = mcp_user(diet="veg", city="Bengaluru", budget=100)
    u.ok("add_to_cart", dish_id=bengaluru[0].id)
    p = u.ok("preview_order")
    assert "over the user’s usual budget of ₹100" in p["next_step"] and p["preview"]["approvals_required"] == 2
    rich = mcp_user(diet="veg", city="Bengaluru", budget=5000)
    rich.ok("add_to_cart", dish_id=bengaluru[0].id)
    assert "budget" not in rich.ok("preview_order")["next_step"]


def test_browser_clients_and_a_trailing_slash_work(base, eval_token):
    ask = {"Origin": "http://localhost:6274", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    r = httpx.options(f"{base}/mcp", headers=ask)
    assert r.status_code == 204 and r.headers["access-control-allow-origin"] == "*" and "authorization" in r.headers["access-control-allow-headers"]
    assert "access-control-allow-credentials" not in r.headers
    body, accept = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"Accept": "application/json, text/event-stream"}
    assert httpx.post(f"{base}/mcp", json=body, headers=accept).headers["access-control-allow-origin"] == "*"  # so a browser can read the 401
    r = httpx.post(f"{base}/mcp/", json=body, headers=accept | {"Authorization": f"Bearer {eval_token(diet='veg')}"})
    assert r.status_code == 200 and r.headers.get_list("access-control-allow-origin") == ["*"]


def test_eval_tokens_accept_everyday_spellings(anon):
    anon.call("POST", "/api/eval/token", {"diet": "non-veg", "allergens": ["Peanuts"], "city": "bangalore"}, 201)
    anon.call("POST", "/api/eval/token", {"diet": "fruitarian"}, 400)


def test_an_allergy_stated_after_the_dish_was_added_shows_in_the_cart_and_stops_more_of_it(mcp_user, find_dish):
    risky = find_dish(lambda d, r: "peanut" in d.allergens and d.veg_type == "veg" and r.city == "Bengaluru" and r.is_open)
    u = mcp_user(diet="veg", city="Bengaluru")
    u.ok("add_to_cart", dish_id=risky.id, quantity=2)
    assert not u.ok("view_cart")["cart"]["issues"]
    u.ok("search_restaurants", query="dosa", constraints={"exclude_allergens": ["peanut"]})
    assert [i["code"] for i in u.ok("view_cart")["cart"]["issues"]] == ["ALLERGEN_VIOLATION"]
    assert u.error("update_cart_item", dish_id=risky.id, quantity=3) == "ALLERGEN_VIOLATION"
    assert u.ok("update_cart_item", dish_id=risky.id, quantity=1)["cart"]["items"][0]["quantity"] == 1  # less is always fine
