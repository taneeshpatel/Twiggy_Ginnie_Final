"""What Shruti reported on 2026-12-24: "suggest something else apart from my favourites" brought the favourites, twice."""

import pytest

from twiggy import food
from twiggy.agent.parse import left_out, parse

from .conftest import Chat, base_name
from .fake_models import Call
from .test_favourites import cards, fan, heart, known  # noqa: F401
from .test_llm import GROQ, fake, llm, provider  # noqa: F401

PLACE = "Tadka Express 33"  # in Delhi, as in the pasted chat
HEARTS = ("Dal Makhani", "Paneer Butter Masala", "Kadai Paneer", "Jeera Rice")


@pytest.fixture
def shruti(fan) -> Chat:  # noqa: F811
    c = fan(diet="veg")
    heart(c, *HEARTS, place=PLACE)
    return c


def names(t) -> set[str]:
    return {base_name(d["name"]) for d in cards(t)}


def places(t) -> set[str]:
    return {d["restaurant_name"] for d in cards(t)}


def test_the_reported_chat(shruti):
    assert names(shruti.say("sugest somethin from my favourite")) == set(HEARTS)
    assert not names(shruti.say("something else")) & set(HEARTS)
    first = shruti.say("suggest something else aprat from my favourite")
    assert names(first) and not names(first) & set(HEARTS)
    second = shruti.say("I said apart from my favourite")
    assert names(second) and not names(second) & {*HEARTS, *names(first)}  # a correction doesn't get the same answer again
    assert "got that wrong" in second.said and "These are your favourites" not in second.said


@pytest.mark.parametrize("text", [
    "not my favourites", "something not in my favourites", "anything except my favourites", "favourite ke alawa kuch dikhao", "suggest something other than my favourites under 200",
    "i dont want my favourites", "not my favourite again", "dont show my favourites", "no more favourites", "besides my favourites what is good", "skip my favourites",
    "mujhe favourite nahi chahiye kuch aur dikhao", "anything but my favourite dishes",
])
def test_other_ways_to_rule_the_favourites_out(shruti, text):
    t = shruti.say(text)
    found = names(t) | {base_name(i["name"]) for i in shruti.cart["items"]}
    assert found and not found & set(HEARTS)


@pytest.mark.parametrize("text", ["my favourites", "why not my favourites", "no, my favourites", "dont forget my favourites"])
def test_these_still_ask_for_them(shruti, text):
    assert names(shruti.say(text)) == set(HEARTS)


def test_favourites_without_one_of_them(shruti):
    assert names(shruti.say("my favourites except dal makhani")) == set(HEARTS) - {"Dal Makhani"}


def test_ruled_out_favourites_can_be_asked_for_later(shruti):
    shruti.say("something apart from my favourites")
    assert names(shruti.say("show my favourites")) == set(HEARTS)
    shruti.say("something apart from my favourites")
    shruti.say("dal makhani")
    assert [i["name"] for i in shruti.cart["items"]] == ["Dal Makhani"]


def test_the_wish_before_it_still_holds(shruti):
    shruti.say("something sweet")
    t = shruti.say("not from my favourites")
    assert cards(t) and all(food.is_sweet(d["name"]) for d in cards(t))


@pytest.mark.parametrize("text", ["not from Tadka Express 33", "something other than Tadka Express", "suggest something not from tadka express 33"])
def test_a_restaurant_is_left_out(shruti, text):
    assert places(t := shruti.say(text)) and PLACE not in places(t)


def test_not_from_here(shruti):
    assert places(shruti.say("something from Tadka Express 33")) == {PLACE} or shruti.cart["restaurant"]["name"] == PLACE
    t = shruti.say("something not from here")
    assert places(t) and PLACE not in places(t)


@pytest.mark.parametrize("text, gone", [
    ("anything but dal makhani", "Dal Makhani"), ("something new apart from pani puri", "Pani Puri"), ("i dont want pav bhaji suggest something", "Pav Bhaji"),
    ("kuch bhi, dal makhani ke alawa", "Dal Makhani"),
])
def test_a_dish_is_left_out(shruti, text, gone):
    t = shruti.say(text)
    found = names(t) | {base_name(i["name"]) for i in shruti.cart["items"]}
    assert found and gone not in found


def test_one_dish_instead_of_another(shruti):
    shruti.say("i want jeera rice not dal makhani")
    assert [base_name(i["name"]) for i in shruti.cart["items"]] == ["Jeera Rice"]


def test_the_usual_is_left_out(shruti, advance):
    shruti.say("order pani puri")
    shruti.say("yes")
    advance(10)
    assert "Pani Puri" in names(shruti.say("suggest something"))
    t = shruti.say("something other than my usual")
    assert "Without your usual" in t.said and names(t) and "Pani Puri" not in names(t)


def test_i_said_yes_places_no_order(shruti):
    shruti.say("add dal makhani")
    shruti.say("I said apart from my favourites")
    assert shruti.orders == []
    shruti.say("add dal makhani")
    shruti.say("I said yes, but not my favourites")
    assert shruti.orders == []


@pytest.mark.parametrize("text", ["not under 200", "something not more than 300 rupees", "not too spicy", "why not", "nothing but dosa", "no onion"])
def test_limits_are_not_names(text):
    assert not any(left_out(text)[:2])


def test_a_restaurants_number_is_no_amount(shruti):
    """"Dal makhani from Tadka Express 33" put 33 of them into the cart."""
    assert parse("dal makhani 2").quantity == 2
    for text in ("dal makhani from Tadka Express 33", "dal makhani from tadka express 33"):
        shruti.say("clear my cart")
        shruti.say(text)
        assert [(i["name"], i["quantity"]) for i in shruti.cart["items"]] == [("Dal Makhani", 1)] and shruti.cart["restaurant"]["name"] == PLACE


def test_a_model_cannot_offer_what_was_ruled_out(llm, fake):  # noqa: F811
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {}) if n == 0 else "Which one would you like?")
    c = known(llm(diet="veg", city="Delhi", budget=2000))
    heart(c, *HEARTS, place=PLACE)
    t = c.say("hmm my uncle is visiting, what would he enjoy apart from my favourites?")
    assert fake.requests[GROQ] and names(t) and not names(t) & set(HEARTS)
