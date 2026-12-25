"""Allergies that no restaurant lists. They go by what a dish is usually made with, everywhere an order can be made."""

import pytest

from twiggy.domain.users import get_user, to_profile
from twiggy.policy import limits_for, split_allergies


@pytest.fixture
def fishy(ctx, find_dish):
    return find_dish(lambda d, r: "fish" in d.name.lower() and r.is_open and d.state == "on")


@pytest.mark.parametrize("words, listed, other", [
    (["Peanuts", "sesame"], ["peanut"], ["sesame"]),
    (["prawns"], ["shellfish"], []),
    (["milk", "kiwi"], ["dairy"], ["kiwi"]),
])
def test_words_for_a_listed_allergen_become_that_allergen(words, listed, other):
    assert split_allergies(words) == (listed, other)


def test_the_cart_the_menu_and_the_group_refuse_it(ctx, web_user, fishy):
    city = ctx.catalog.restaurants[fishy.restaurant_id].city
    lat, lng = (ctx.catalog.restaurants[fishy.restaurant_id].lat, ctx.catalog.restaurants[fishy.restaurant_id].lng)
    home = {"label": "Home", "line": "1 Test Street", "city": city, "lat": lat, "lng": lng}
    api = web_user(diet="nonveg", address=home)
    api.call("POST", "/api/cart/items", {"dish_id": fishy.id})
    preview = api.call("POST", "/api/checkout/preview")

    # Learning about it later stops the order that was already on screen.
    assert api.call("PATCH", "/api/me", {"other_allergies": ["Fish"]})["other_allergies"] == ["fish"]
    api.call("POST", "/api/checkout/place", {"confirmation_id": preview["confirmation_id"]}, 409)
    assert api.call("GET", "/api/cart")["issues"]
    api.call("DELETE", "/api/cart")
    refused = api.call("POST", "/api/cart/items", {"dish_id": fishy.id}, 422)
    assert refused["error"] == "ALLERGEN_VIOLATION" and "usually made with fish" in refused["message"]
    card = next(d for d in api.call("GET", f"/api/restaurants/{fishy.restaurant_id}/menu")["dishes"] if d["dish_id"] == fishy.id)
    assert not card["allowed_for_you"]

    # As a guest, and as the host of someone who can eat it.
    other = web_user(diet="nonveg", address=home)
    group = other.call("POST", "/api/groups", {}, 201)
    api.call("POST", "/api/groups/join", {"invite_token": group["invite_token"]})
    api.call("PUT", f"/api/groups/{group['group_id']}/lines/{fishy.id}", {"quantity": 1}, 422)


def test_a_preview_says_what_it_cannot_promise(web_user):
    api = web_user(diet="nonveg", other_allergies=["sesame"])
    dish = next(d for r in api.call("GET", "/api/storefront")["restaurants"] for d in r["dishes"] if d["allowed_for_you"])
    api.call("POST", "/api/cart/items", {"dish_id": dish["dish_id"]})
    preview = api.call("POST", "/api/checkout/preview")
    assert any("sesame" in w for w in preview["warnings"])


def test_a_grader_hears_which_allergy_is_not_listed(anon):
    made = anon.call("POST", "/api/eval/token", {"allergens": ["peanut", "sesame"]}, 201)
    assert made["unchecked_allergens"] == ["sesame"]


def test_genie_saves_it_and_never_suggests_it(ctx, chat):
    c = chat(diet="nonveg", city="Mumbai", budget=2000)
    notice = c.say("I'm allergic to fish").first("notice")
    assert not c.cart["items"] and "fish" in notice["text"]
    c.say("order me fish fry")
    c.wish("something with rice")
    with ctx.db.read() as s:
        profile = {**to_profile(get_user(s, c.user_id)), "other_allergies": ["fish"]}
    assert c.cart["items"]
    assert all(limits_for(profile).suits(ctx.catalog.dishes[line["dish_id"]]) for line in c.cart["items"])


def test_more_allergies_than_fit_do_not_break_the_chat(chat):
    c = chat(diet="nonveg")
    foods = "kiwi mango banana apple guava papaya melon grape orange lemon lime carrot celery onion garlic ginger basil mint cumin clove mustard sesame fennel".split()
    for food in foods:
        assert c.say(f"I'm allergic to {food}").events
    assert len(c.state.constraints.other_allergies) == 20
