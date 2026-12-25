"""Everyday chats that once went wrong. Each was typed the way people type, and shows what is in the cart after it."""

import pytest

from twiggy.agent.parse import parse
from twiggy.food import base_name


def cart(c) -> dict[str, int]:
    return {base_name(i["name"]): i["quantity"] for i in c.cart["items"]}


DOSA, IDLI, VADA, DAL = "masala dosa", "idli sambar", "medu vada", "dal makhani"


# ---------- the cart holds what they asked for ----------


@pytest.mark.parametrize(("lines", "expected"), [
    # How many, in every place where people put the number.
    (["2 idly 1 wada"], {IDLI: 2, VADA: 1}),
    (["ek dosa ek idli"], {DOSA: 1, IDLI: 1}),
    (["jeera rice and dal, 2 each"], {"jeera rice": 2, DAL: 2}),
    (["can I get 3 masala dosas"], {DOSA: 3}),
    (["masala dosa 2"], {DOSA: 2}),
    (["masala dosa", "1 more"], {DOSA: 2}),
    (["masala dosa", "make it 3", "one less"], {DOSA: 2}),
    (["masala dosa", "make it 3", "no, 2"], {DOSA: 2}),
    (["2 masala dosa", "reduce to 1"], {DOSA: 1}),
    (["masala dosa", "2 dosas"], {DOSA: 2}),
    # A change to one dish leaves the other alone.
    (["masala dosa and medu vada", "2 dosas actually"], {DOSA: 2, VADA: 1}),
    (["masala dosa and medu vada", "actually no vada"], {DOSA: 1}),
    (["masala dosa and medu vada", "remove dosa"], {VADA: 1}),
    # Another dish instead of the first.
    (["idli", "make it vada"], {VADA: 1}),
    (["idli", "remove it and add dosa"], {DOSA: 1}),
    (["medu vada", "change it to idli"], {IDLI: 1}),
    (["dabeli", "actually make it vada pav"], {"vada pav": 1}),
    # What a dish is made with is no second dish.
    (["pav bhaji with extra pav"], {"pav bhaji": 1}),
    (["dabeli with extra peanuts"], {"dabeli": 1}),
    (["vada pav", "can I have it with cheese"], {"vada pav": 1}),
    (["masala dosa, no onion"], {DOSA: 1}),
    # Nothing to change, so nothing changes.
    (["masala dosa", "is it spicy?"], {DOSA: 1}),
    (["masala dosa", "blorp"], {DOSA: 1}),
    (["masala dosa", "jaldi"], {DOSA: 1}),
])
def test_the_cart_holds_what_they_asked_for(chat, lines, expected):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    for line in lines:
        t = c.say(line)
    assert cart(c) == expected and "Shall I place it?" in t.said and not t.first("order")


# ---------- a yes stays a yes, and nothing else becomes one ----------


@pytest.mark.parametrize("words", [
    "done", "fine", "cool", "that's it", "👍", "jaldi", "what's the spice level", "wait is it oily", "why this one", "is it from a good place", "sorry, what?", "any allergy info",
    "hmm", "let me think", "ok thanks", "ha ha", "ok but how much", "yes but add idli", "ok something cheaper", "okay i get it", "Ok, I get it.", "yes I get that", "ok so", "ok let's",
])
def test_the_order_waits_when_the_answer_is_no_clear_yes(chat, words):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    assert not c.say(words).first("order") and c.cart["items"]


@pytest.mark.parametrize("words", ["done", "fine", "okay i get it", "ok so", "what's the spice level", "wait is it oily", "jaldi"])
def test_after_such_an_answer_a_yes_places_the_same_order(chat, words):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    c.say(words)
    assert c.say("yes").first("order")


@pytest.mark.parametrize("words", ["yess", "yeahh do it", "k", "get it", "ok get it", "ok then", "yes so order it", "sounds good", "order karo", "haan de do", "ok done, order it"])
def test_the_ways_people_say_yes(chat, words):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    assert c.say(words).first("order")


# ---------- true answers ----------


def test_not_in_the_mood_for_spicy_is_no_wish_for_it(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    assert all(d["spice_level"] <= 2 for d in c.say("not in the mood for spicy").first("dishes")["dishes"])


def test_who_asked_for_no_peanuts_is_not_called_allergic(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    assert "allergic" not in c.say("kung pao chicken no peanuts").said


def test_an_allergy_is_still_called_one(chat):
    c = chat(diet="nonveg", city="Bengaluru", allergens=["peanut"])
    assert "you’re allergic to that" in c.say("kung pao chicken").said


def test_a_lower_price_first_looks_for_the_same_dish(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    before = c.say("rava upma").first("preview")["preview"]["cart"]["total_inr"]
    c.say(f"under {before - 40}")
    assert cart(c) == {"rava upma": 1} and c.cart["total_inr"] <= before - 40


def test_a_dish_that_is_not_on_the_way_is_not_changed_there(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    c.say("yes")
    assert "can’t be changed" in c.say("add idli to my order").said


@pytest.mark.parametrize(("text", "wish"), [
    ("my budget is 200", {"max_total": 200}),
    ("500 mein do logon ka khana", {"max_total": 500, "people": 2}),
    ("lunch for my team of 5", {"people": 5}),
    ("I am lactose intolerant", {"exclude": ["dairy"]}),
    ("just pick one", {"surprise": True}),
    ("gulab jamun char", {"quantity": 4}),
    ("something tasty and cheap", {"prefer": "price"}),
])
def test_what_everyday_words_mean(text, wish):
    assert parse(text).model_dump(include=set(wish)) == wish


@pytest.mark.parametrize(("text", "kind"), [
    ("suggest again", "order"), ("same as last time again", "usual"), ("fine leave it", "decline"), ("no only 2 total", "quantity"), ("make it 0", "remove"),
    ("huh", "pardon"), ("what else", "more"),
])
def test_what_kind_of_message_it_is(text, kind):
    assert parse(text).kind == kind
