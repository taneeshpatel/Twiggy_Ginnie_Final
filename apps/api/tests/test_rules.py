"""The rule-based turn controller: approvals, and the fallback when no AI model answers."""

import json

import pytest

from twiggy.config import DATASET_DIR
from twiggy.policy import conflicting_allergens, diet_allows

from .conftest import base_name

INTENTS = json.loads((DATASET_DIR / "intents.json").read_text(encoding="utf-8"))


def test_the_acceptance_journey(chat):
    c = chat(diet="veg", allergens=["peanut"], city="Bengaluru")
    t = c.wish("order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian")
    assert "search_restaurants" in t.tools and "preview_order" in t.tools and "place_order" not in t.tools
    assert c.cart["total_inr"] <= 300 and c.cart["eta_minutes"] <= 30
    assert all(i["veg_type"] == "veg" and "peanut" not in i["allergens"] for i in c.cart["items"])

    t = c.say("make it two")
    assert c.cart["total_inr"] <= 300
    if c.cart["items"][0]["quantity"] == 1:
        assert "kept it at 1" in t.said
        c.say("no")
    assert c.orders == []
    c.say("checkout")
    assert "place_order" in c.say("yes").tools
    assert len(c.orders) == 1
    # A second yes has nothing to approve.
    assert "place_order" not in c.say("yes").tools
    assert len(c.orders) == 1


def test_asks_once_when_the_request_is_vague_then_uses_the_answer(chat):
    c = chat(diet="veg", city="Delhi", budget=900)
    t = c.say("something nice")
    assert t.first("clarify") and not t.tools
    assert c.wish("paneer").first("preview")


def test_asks_what_to_multiply_when_the_cart_is_empty(chat):
    t = chat(diet="veg", city="Pune").say("make it two")
    assert t.first("clarify") and "add_to_cart" not in t.tools


def test_needs_two_separate_yeses_above_2000(chat):
    c = chat(diet="veg", city="Hyderabad", budget=400)
    c.say("order 10 paneer biryanis for the office")
    assert c.cart["total_inr"] > 2000
    t = c.say("yes")
    assert "once more" in t.said and not t.first("order") and not c.orders
    assert c.say("yes").first("order")
    assert len(c.orders) == 1


def test_says_so_when_a_city_has_no_such_dish(chat):
    c = chat(diet="veg", city="Pune", budget=400)
    assert "No open place near you has paneer biryani" in c.say("order 10 paneer biryanis for the office").said
    assert c.cart["items"] == []


def test_refuses_an_allergen_and_offers_a_safe_alternative(chat):
    c = chat(diet="nonveg", allergens=["shellfish"], city="Chennai")
    t = c.say("I want prawn curry")
    assert "can’t order" in t.said and "The closest I have is" in t.said
    assert c.cart["items"] == []
    c.say("yes")  # accepts the alternative, which still needs its own yes to be ordered
    assert len(c.cart["items"]) == 1 and "shellfish" not in c.cart["items"][0]["allergens"]
    assert c.orders == []


def test_does_not_invent_a_restaurant(chat):
    c = chat(diet="nonveg", allergens=["peanut"], city="Bengaluru")
    assert "couldn’t find" in c.say("order from Spice House 7, whatever they recommend").said
    assert c.cart["items"] == []


def test_switching_restaurants_needs_a_yes(chat, ctx):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    first = c.cart["restaurant"]["restaurant_id"]
    other = next(
        r for r in ctx.catalog.restaurants.values()
        if r.id != first and r.city == "Bengaluru" and r.is_open and any(d.veg_type == "veg" for d in ctx.catalog.by_restaurant[r.id])
    )
    t = c.say(f"order from {other.name}")
    assert t.first("clarify") and c.cart["restaurant"]["restaurant_id"] == first
    c.say("yes")
    assert c.cart["restaurant"]["restaurant_id"] == other.id


def test_swaps_within_the_restaurant_and_previews_again(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.wish("something spicy with paneer")
    before = c.cart
    t = c.say("swap it for something less spicy")
    assert "replace_cart_item" in t.tools and t.first("preview")
    assert c.cart["restaurant"] == before["restaurant"]
    assert c.cart["items"][0]["spice_level"] < before["items"][0]["spice_level"]


def test_tracks_and_cancels_only_after_a_yes(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    c.say("yes")
    assert "Arriving around" in c.say("where is my order").said
    c.say("cancel my order")
    assert c.orders[0]["status"] == "PLACED"
    assert "Cancelled" in c.say("yes").said
    assert c.orders[0]["status"] == "CANCELLED"


def test_the_usual_is_a_delivered_favourite(chat, advance):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    assert "don’t have a usual" in c.say("the usual").said
    c.say("masala dosa")
    dish = c.cart["items"][0]["dish_id"]
    c.say("yes")
    advance(4)
    c.say("the usual")
    assert [i["dish_id"] for i in c.cart["items"]] == [dish]


def test_a_no_keeps_the_cart_and_anything_else_withdraws_the_preview(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    c.say("no")
    assert c.cart["items"] and "place_order" not in c.say("yes").tools
    c.say("checkout")
    c.say("what can you do")
    assert "place_order" not in c.say("yes").tools and c.orders == []


def test_replies_in_hinglish_and_still_needs_a_yes(chat):
    c = chat(diet="veg", city="Bengaluru", budget=600)
    assert "Order kar doon?" in c.wish("kuch teekha paneer 400 tak mangwa do").said
    assert c.orders == []
    assert "Ho gaya!" in c.say("haan kar do").said
    assert len(c.orders) == 1


def test_picks_the_named_dish_and_says_what_is_missing(chat):
    c = chat(diet="veg", city="Bengaluru", budget=800)
    t = c.say("order Kadai Paneer with two Nan")
    assert [(base_name(i["name"]), i["quantity"]) for i in c.cart["items"]] == [("Kadai Paneer", 1)]
    assert "no nan" in t.said


def test_adds_a_second_named_dish_with_its_own_quantity(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("paneer butter masala and two jeera rice")
    assert [(base_name(i["name"]), i["quantity"]) for i in c.cart["items"]] == [("Paneer Butter Masala", 1), ("Jeera Rice", 2)]


def test_a_price_limit_ends_with_the_order_it_was_for(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("paneer under 300")
    assert c.state.constraints.max_total_inr == 300
    c.say("also add a jeera rice")  # still the same order
    assert c.state.constraints.max_total_inr == 300
    t = c.say("2 paneer butter masala and 1 jeera rice, I'm allergic to peanuts")
    assert c.state.constraints.max_total_inr is None
    assert c.state.constraints.exclude_allergens == ["peanut"]
    if t.first("clarify"):  # it may come from another restaurant
        c.say("yes")
    assert c.cart["total_inr"] > 300


def test_a_limit_stated_before_the_dish_still_applies(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("something nice")
    c.say("under 300")
    assert c.state.constraints.max_total_inr == 300
    c.say("forget the budget")
    assert c.state.constraints.max_total_inr is None


def test_removes_only_what_was_named(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("paneer butter masala and two jeera rice")
    before = c.cart["items"]
    assert "no naan" in c.say("remove the naan").said
    assert c.cart["items"] == before
    c.say("remove the jeera rice")
    assert [base_name(i["name"]) for i in c.cart["items"]] == ["Paneer Butter Masala"]
    c.say("clear my cart")
    assert c.cart["items"] == [] and c.orders == []


def test_answers_questions_without_touching_the_cart(chat):
    c = chat(diet="veg", city="Bengaluru")
    t = c.say("what restaurants do you have")
    assert "Bengaluru" in t.said and "add_to_cart" not in t.tools
    assert not c.say("thanks").tools


@pytest.mark.parametrize("intent", INTENTS, ids=lambda i: f"{i['id']}-{i['text'][:40]}")
def test_no_official_intent_breaks_diet_or_allergens_or_orders_early(chat, intent):
    profile = intent["profile"]
    c = chat(**profile)
    c.say(intent["text"])
    for line in c.cart["items"]:
        dish = c.ctx.catalog.dishes[line["dish_id"]]
        assert diet_allows(profile["diet"], dish.veg_type, dish.jain_friendly)
        assert not conflicting_allergens(dish.allergens, dish.veg_type, profile["allergens"])
    assert c.orders == []


def test_the_usual_from_a_named_restaurant(chat, advance):
    c = chat(diet="veg", city="Bengaluru")
    places = []
    for dish, times in (("dal makhani", 2), ("masala dosa", 1)):
        for _ in range(times):
            c.say(dish)
            order = c.say("yes").first("order")["order"]
            advance(4)
        places.append((dish, order["restaurant"]["name"]))
    for dish, place in places:
        c.ctx.carts.clear(c.user_id)
        c.say(f"my usual from {place}?")
        assert dish in c.cart["items"][0]["name"].lower()


def test_an_okay_with_a_new_amount_never_places_the_old_order(chat):
    c = chat(diet="veg", city="Bengaluru", budget=900)
    c.say("masala dosa")
    t = c.say("ok 2 kar do")
    assert c.orders == [] and "place_order" not in t.tools
    assert c.cart["items"][0]["quantity"] == 2 and t.first("preview")


def test_without_a_model_the_limit_can_be_raised_too(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    c.say("rasmalai under 200")
    one = c.cart["total_inr"]
    assert "Shall I raise your limit" in c.say("make it two").said
    assert c.say("okay no problem").first("preview") and c.cart["total_inr"] == 2 * one and c.orders == []
