from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta
from threading import Barrier

import httpx
import pytest
from sqlalchemy import update

from twiggy.db import Confirmation
from twiggy.http.commerce import MAX_STREAMS
from twiggy.util import utcnow


def expire(ctx, confirmation_id: str) -> None:
    with ctx.db.tx() as s:
        s.execute(update(Confirmation).where(Confirmation.id == confirmation_id).values(expires_at=utcnow() - timedelta(seconds=1)))


@pytest.fixture
def plain_dish(find_dish):
    """An open, veg, allergen-free dish in a city."""
    return lambda city, low=0, high=400: find_dish(
        lambda d, r: r.city == city and r.is_open and d.veg_type == "veg" and not d.allergens and low < d.price <= high
    )


@pytest.fixture
def with_cart(eval_user, plain_dish):
    def make(city="Bengaluru", quantity=1):
        u, d = eval_user(diet="veg", city=city, budget=5000), plain_dish(city)  # room in the budget, so that only the total decides
        u.call("POST", "/api/cart/items", {"dish_id": d.id, "quantity": quantity})
        return u, d

    return make


def preview(u) -> dict:
    return u.call("POST", "/api/checkout/preview")


def place(u, confirmation_id: str, status: int = 201, **kw) -> dict:
    return u.call("POST", "/api/checkout/place", {"confirmation_id": confirmation_id, **kw}, status)


# ---------- what a cart refuses ----------


def test_rejects_a_dish_outside_the_diet_even_sent_directly(eval_user):
    u = eval_user(diet="veg", city="Bengaluru")
    for constraints in ({}, {"diet": "nonveg"}):  # a session diet can't loosen the saved one
        assert u.call("POST", "/api/cart/items", {"dish_id": "D0002", "constraints": constraints}, 422)["error"] == "DIET_VIOLATION"
    assert u.call("GET", "/api/cart")["items"] == []


def test_rejects_allergens_including_egg_in_egg_dishes(eval_user, find_dish):
    here = lambda r: r.is_open and r.city == "Bengaluru"
    u = eval_user(diet="nonveg", allergens=["peanut", "egg"], city="Bengaluru")
    peanut = find_dish(lambda d, r: here(r) and "peanut" in d.allergens)
    egg = find_dish(lambda d, r: here(r) and d.veg_type == "egg" and "peanut" not in d.allergens)
    for d in (peanut, egg):
        assert u.call("POST", "/api/cart/items", {"dish_id": d.id}, 422)["error"] == "ALLERGEN_VIOLATION"


def test_rejects_veg_that_is_not_jain(eval_user, find_dish):
    d = find_dish(lambda d, r: r.is_open and r.city == "Mumbai" and d.veg_type == "veg" and not d.jain_friendly)
    assert eval_user(diet="jain", city="Mumbai").call("POST", "/api/cart/items", {"dish_id": d.id}, 422)["error"] == "DIET_VIOLATION"


def test_rejects_closed_restaurants_and_other_cities(ctx, eval_user, find_dish):
    closed = find_dish(lambda d, r: not r.is_open and d.veg_type == "veg" and not d.allergens)
    city = ctx.catalog.restaurants[closed.restaurant_id].city
    far = find_dish(lambda d, r: r.is_open and r.city != city)
    u = eval_user(diet="nonveg", city=city)
    assert u.call("POST", "/api/cart/items", {"dish_id": closed.id}, 422)["error"] == "RESTAURANT_CLOSED"
    assert u.call("POST", "/api/cart/items", {"dish_id": far.id}, 422)["error"] == "OTHER_CITY"


# ---------- cart edits ----------


def test_keeps_one_serving_when_doubling_breaks_the_cap(eval_user, plain_dish):
    d, cap = plain_dish("Bengaluru", 150, 300), {"max_total_inr": 300}
    u = eval_user(diet="veg", city="Bengaluru")
    assert u.call("POST", "/api/cart/items", {"dish_id": d.id, "constraints": cap})["cart_version"] == 1
    assert u.call("PATCH", f"/api/cart/items/{d.id}", {"quantity": 2, "constraints": cap}, 422)["error"] == "OVER_LIMIT"
    cart = u.call("GET", "/api/cart")
    assert (cart["items"][0]["quantity"], cart["cart_version"]) == (1, 1)
    cart = u.call("PATCH", f"/api/cart/items/{d.id}", {"quantity": 2})
    assert (cart["total_inr"], cart["cart_version"]) == (d.price * 2, 2)


def test_needs_agreement_before_switching_restaurants(ctx, eval_user):
    a, b = [r for r in ctx.catalog.restaurants.values() if r.city == "Delhi" and r.is_open][:2]
    first, second = (next(d for d in ctx.catalog.by_restaurant[r.id] if d.veg_type == "veg") for r in (a, b))
    u = eval_user(diet="nonveg", city="Delhi")
    u.call("POST", "/api/cart/items", {"dish_id": first.id})
    assert u.call("POST", "/api/cart/items", {"dish_id": second.id}, 409)["error"] == "CART_CONFLICT"
    cart = u.call("POST", "/api/cart/items", {"dish_id": second.id, "replace_restaurant": True})
    assert (cart["restaurant"]["restaurant_id"], len(cart["items"])) == (b.id, 1)


def test_a_rejected_swap_leaves_the_cart_unchanged(ctx, eval_user, find_dish):
    unsafe = find_dish(lambda d, r: r.city == "Chennai" and r.is_open and "dairy" in d.allergens)
    safe = next(d for d in ctx.catalog.by_restaurant[unsafe.restaurant_id] if "dairy" not in d.allergens and d.veg_type != "egg")
    u = eval_user(diet="nonveg", allergens=["dairy"], city="Chennai")
    before = u.call("POST", "/api/cart/items", {"dish_id": safe.id, "quantity": 2})
    u.call("POST", "/api/cart/replace", {"old_dish_id": safe.id, "new_dish_id": unsafe.id}, 422)
    assert u.call("GET", "/api/cart") == before


def test_carts_are_isolated_between_users(with_cart, eval_user):
    with_cart("Pune")
    assert eval_user(diet="veg", city="Pune").call("GET", "/api/cart")["items"] == []


def test_flags_items_that_no_longer_fit_after_a_profile_change(eval_user, find_dish):
    d = find_dish(lambda d, r: r.is_open and r.city == "Hyderabad" and d.veg_type == "veg" and "gluten" in d.allergens)
    u = eval_user(diet="veg", city="Hyderabad")
    u.call("POST", "/api/cart/items", {"dish_id": d.id})
    u.call("PATCH", "/api/me", {"allergens": ["gluten"]})
    assert "ALLERGEN_VIOLATION" in [i["code"] for i in u.call("GET", "/api/cart")["issues"]]


# ---------- checkout ----------


def test_the_simulator_rests_until_an_order_is_placed(ctx, with_cart, advance):
    advance(5)
    assert not ctx.fulfilment.moving
    u, _ = with_cart()
    place(u, preview(u)["confirmation_id"])
    assert ctx.fulfilment.moving
    advance(1)
    assert ctx.fulfilment.moving
    advance(4)
    assert not ctx.fulfilment.moving


def test_an_order_from_preview_to_delivered(with_cart, advance):
    u, d = with_cart()
    p = preview(u)
    assert p["confirmation_id"].startswith("cnf_")
    assert p["cart"]["total_inr"] == d.price
    assert datetime.fromisoformat(p["expires_at"]) - utcnow() > timedelta(minutes=4)
    o = place(u, p["confirmation_id"])
    assert o["status"] == "PLACED"
    assert u.call("GET", "/api/cart")["items"] == []
    advance(4)
    o = u.call("GET", f"/api/orders/{o['order_id']}")
    assert [e["status"] for e in o["events"]] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def test_never_places_without_a_confirmation_from_this_users_preview(with_cart):
    (a, _), (b, _) = with_cart(), with_cart()
    assert place(a, "cnf_FAKEFAKEFAKEFAKEFAKEFAKE", 409)["error"] == "CONFIRMATION_INVALID"
    a.call("POST", "/api/checkout/place", {}, 400)
    assert place(b, preview(a)["confirmation_id"], 409)["error"] == "CONFIRMATION_INVALID"
    assert a.call("GET", "/api/orders") == b.call("GET", "/api/orders") == []


def test_an_edit_or_a_newer_preview_makes_the_old_id_stale(with_cart):
    u, d = with_cart()
    first = preview(u)
    u.call("PATCH", f"/api/cart/items/{d.id}", {"quantity": 2})
    assert place(u, first["confirmation_id"], 409)["error"] == "CONFIRMATION_STALE"
    second, third = preview(u), preview(u)
    assert place(u, second["confirmation_id"], 409)["error"] == "CONFIRMATION_STALE"
    place(u, third["confirmation_id"])


def test_expired_ids_are_refused(ctx, with_cart):
    u, _ = with_cart()
    p = preview(u)
    expire(ctx, p["confirmation_id"])
    assert place(u, p["confirmation_id"], 410)["error"] == "CONFIRMATION_EXPIRED"


def test_a_new_address_after_the_preview_blocks_the_order(with_cart):
    u, _ = with_cart()
    p = preview(u)
    u.call("PATCH", "/api/me", {"address": {"label": "Work", "line": "MG Road", "city": "Bengaluru", "lat": 12.97, "lng": 77.6}})
    assert place(u, p["confirmation_id"], 409)["error"] == "CONFIRMATION_STALE"


def test_a_restaurant_that_closes_after_the_preview_cannot_take_the_order(ctx, with_cart, monkeypatch):
    u, d = with_cart("Mumbai")
    p = preview(u)
    monkeypatch.setattr(ctx.catalog.restaurants[d.restaurant_id], "is_open", False)
    assert place(u, p["confirmation_id"], 422)["error"] == "RESTAURANT_CLOSED"


def test_simultaneous_retries_create_exactly_one_order(with_cart):
    u, _ = with_cart()
    body = {"confirmation_id": preview(u)["confirmation_id"]}
    with ThreadPoolExecutor(5) as pool:
        got = list(pool.map(lambda _: u.request("POST", "/api/checkout/place", json=body), range(5)))
    assert {r.status_code for r in got} == {201}
    assert len({r.json()["order_id"] for r in got}) == 1
    assert len(u.call("GET", "/api/orders")) == 1


def test_simultaneous_edits_and_previews_all_finish(with_cart):
    u, d = with_cart()

    def step(i: int) -> int:
        if i % 2:
            return u.request("POST", "/api/checkout/preview").status_code
        return u.request("PATCH", f"/api/cart/items/{d.id}", json={"quantity": 1 + i % 4}).status_code

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(step, range(16))) == {200}
    place(u, preview(u)["confirmation_id"])


def test_above_2000_needs_the_exact_total_acknowledged(with_cart):
    u, _ = with_cart(quantity=10)
    p = preview(u)
    total = p["cart"]["total_inr"]
    assert total > 2000 and p["approvals_required"] == 2
    assert place(u, p["confirmation_id"], 428)["error"] == "SECOND_APPROVAL_REQUIRED"
    place(u, p["confirmation_id"], 428, acknowledge_total_inr=total - 1)
    place(u, p["confirmation_id"], acknowledge_total_inr=total)


def test_2000_exactly_needs_one_approval(eval_user, find_dish, monkeypatch):
    d = find_dish(lambda d, r: r.city == "Bengaluru" and r.is_open and d.veg_type == "veg" and not d.allergens)
    monkeypatch.setattr(d, "price", 200)
    u = eval_user(diet="veg", city="Bengaluru", budget=5000)
    u.call("POST", "/api/cart/items", {"dish_id": d.id, "quantity": 10})
    p = preview(u)
    assert (p["cart"]["total_inr"], p["approvals_required"]) == (2000, 1)
    monkeypatch.setattr(d, "price", 201)
    u.call("PATCH", f"/api/cart/items/{d.id}", {"quantity": 10})
    assert preview(u)["approvals_required"] == 2


def test_a_second_approval_never_counts_as_the_first(with_cart):
    u, _ = with_cart(quantity=10)
    p = preview(u)
    total = p["cart"]["total_inr"]
    refusal = place(u, p["confirmation_id"], 428, acknowledge_total_inr=total)
    assert refusal["error"] == "SECOND_APPROVAL_REQUIRED" and u.call("GET", "/api/orders") == []
    place(u, p["confirmation_id"], acknowledge_total_inr=total)
    # A new preview starts from the first approval again.
    u, _ = with_cart(quantity=10)
    first = preview(u)
    place(u, first["confirmation_id"], 428)
    place(u, preview(u)["confirmation_id"], 428, acknowledge_total_inr=total)


def test_impatient_calls_sent_together_cannot_give_both_approvals(with_cart):
    u, _ = with_cart(quantity=10)
    p = preview(u)
    body = {"confirmation_id": p["confirmation_id"], "acknowledge_total_inr": p["cart"]["total_inr"]}
    gate = Barrier(4)

    def send(_):
        gate.wait()
        return u.request("POST", "/api/checkout/place", json=body).status_code

    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(send, range(4)))
    assert got.count(428) >= 1 and len(u.call("GET", "/api/orders")) <= 1


def test_an_order_over_the_profile_budget_needs_a_second_approval(eval_user, plain_dish):
    d = plain_dish("Bengaluru", low=150)
    u = eval_user(diet="veg", city="Bengaluru", budget=100)
    u.call("POST", "/api/cart/items", {"dish_id": d.id})
    p = preview(u)
    assert p["over_budget"] and p["approvals_required"] == 2
    refusal = place(u, p["confirmation_id"], 428)
    assert refusal["error"] == "SECOND_APPROVAL_REQUIRED" and "₹100" in refusal["message"]
    place(u, p["confirmation_id"], acknowledge_total_inr=d.price)


def test_a_budget_stated_for_this_order_counts_for_more_than_the_usual_one(eval_user, plain_dish):
    d = plain_dish("Bengaluru", low=150)
    u = eval_user(diet="veg", city="Bengaluru", budget=100)
    u.call("POST", "/api/cart/items", {"dish_id": d.id})
    p = u.call("POST", "/api/checkout/preview", {"constraints": {"max_total_inr": 1000}})
    assert p["over_budget"] and p["approvals_required"] == 1
    place(u, p["confirmation_id"])


def test_exactly_the_usual_budget_needs_one_approval(eval_user, plain_dish):
    d = plain_dish("Bengaluru", low=150)
    u = eval_user(diet="veg", city="Bengaluru", budget=d.price)
    u.call("POST", "/api/cart/items", {"dish_id": d.id})
    p = preview(u)
    assert not p["over_budget"] and p["approvals_required"] == 1
    place(u, p["confirmation_id"])


def test_a_stated_cap_blocks_the_preview(with_cart):
    u, _ = with_cart(quantity=3)
    assert u.call("POST", "/api/checkout/preview", {"constraints": {"max_total_inr": 100}}, 422)["error"] == "OVER_LIMIT"


def test_an_empty_cart_cannot_be_previewed(eval_user):
    assert eval_user(diet="veg", city="Delhi").call("POST", "/api/checkout/preview", status=422)["error"] == "CART_EMPTY"


# ---------- after placing ----------


def test_cancels_before_the_kitchen_starts_and_refuses_after(with_cart, advance):
    u, d = with_cart()
    o = place(u, preview(u)["confirmation_id"])
    assert u.call("POST", f"/api/orders/{o['order_id']}/cancel")["status"] == "CANCELLED"
    advance(4)
    assert u.call("GET", f"/api/orders/{o['order_id']}")["status"] == "CANCELLED"

    u.call("POST", "/api/cart/items", {"dish_id": d.id})
    o = place(u, preview(u)["confirmation_id"])
    advance(2)
    assert u.call("GET", f"/api/orders/{o['order_id']}")["status"] == "PREPARING"
    assert u.call("POST", f"/api/orders/{o['order_id']}/cancel", status=409)["error"] == "NOT_CANCELLABLE"


def test_other_users_cannot_see_or_cancel_an_order(with_cart, eval_user):
    a, _ = with_cart()
    o = place(a, preview(a)["confirmation_id"])
    b = eval_user(diet="veg", city="Bengaluru")
    b.call("GET", f"/api/orders/{o['order_id']}", status=404)
    b.call("POST", f"/api/orders/{o['order_id']}/cancel", status=404)
    assert b.call("GET", "/api/orders") == []


def test_remembers_delivered_favourites_and_checks_them_against_todays_profile(eval_user, find_dish, advance):
    d = find_dish(lambda d, r: r.city == "Pune" and r.is_open and d.veg_type == "veg" and "dairy" in d.allergens)
    u = eval_user(diet="veg", city="Pune", budget=2000)
    u.call("POST", "/api/cart/items", {"dish_id": d.id})
    place(u, preview(u)["confirmation_id"])
    assert u.call("GET", "/api/memory/usuals") == []
    advance(4)
    usual = u.call("GET", "/api/memory/usuals")[0]
    assert (usual["dish_id"], usual["times"], usual["allowed_for_you"]) == (d.id, 1, True)
    u.call("PATCH", "/api/me", {"allergens": ["dairy"]})
    assert not u.call("GET", "/api/memory/usuals")[0]["allowed_for_you"]
    u.call("DELETE", "/api/memory/usuals")
    assert u.call("GET", "/api/memory/usuals") == []


def test_live_updates_reach_only_their_own_user(with_cart, eval_user):
    def listen(u, until: str) -> str:
        got = ""
        try:
            with u.stream("GET", "/api/events", timeout=httpx.Timeout(5, read=2)) as r:
                opened.append(u)
                for text in r.iter_text():
                    got += text
                    if until in got:
                        break
        except httpx.ReadTimeout:
            pass
        return got

    (u, d), other, opened = with_cart("Chennai"), eval_user(diet="veg", city="Chennai"), []
    with ThreadPoolExecutor(2) as pool:
        mine, theirs = pool.submit(listen, u, "order.status_changed"), pool.submit(listen, other, "never")
        while len(opened) < 2:
            pass
        u.call("PATCH", f"/api/cart/items/{d.id}", {"quantity": 2})
        place(u, preview(u)["confirmation_id"])
    assert "event: cart.updated" in mine.result()
    assert "event: order.status_changed" in mine.result()
    assert "cart.updated" not in theirs.result() and "order.status_changed" not in theirs.result()


def test_reloading_the_page_often_never_ends_live_updates(with_cart):
    """The website's host keeps a closed tab's line open, so 20 page loads used to be the last ones with live updates."""
    u, d = with_cart("Chennai")
    with ExitStack() as tabs:
        streams = []
        for _ in range(MAX_STREAMS + 3):
            r = tabs.enter_context(u.stream("GET", "/api/events", timeout=5))
            assert r.status_code == 200
            streams.append(r.iter_text())
            next(streams[-1])
        for oldest in streams[:3]:
            assert "event:" not in "".join(oldest)  # it ends, and a browser that is still there connects again
        u.call("PATCH", f"/api/cart/items/{d.id}", {"quantity": 2})
        assert any("cart.updated" in text for text in streams[-1])


def test_swapping_for_a_dish_already_in_the_cart_keeps_both_quantities(web_user):
    api = web_user()
    place = next(r for r in api.call("GET", "/api/storefront")["restaurants"] if sum(d["allowed_for_you"] for d in r["dishes"]) > 1)
    old, new = [d["dish_id"] for d in place["dishes"] if d["allowed_for_you"]][:2]
    api.call("POST", "/api/cart/items", {"dish_id": old, "quantity": 2})
    api.call("POST", "/api/cart/items", {"dish_id": new, "quantity": 3})
    cart = api.call("POST", "/api/cart/replace", {"old_dish_id": old, "new_dish_id": new})
    assert [(i["dish_id"], i["quantity"]) for i in cart["items"]] == [(new, 5)]


def test_an_address_must_be_near_its_city(web_user):
    api = web_user()
    far = {"label": "Home", "line": "1 Test Street", "city": "Pune", "lat": 28.6, "lng": 77.2}
    api.call("PATCH", "/api/me", {"address": far}, 400)
    api.call("POST", "/api/addresses", far, 400)
