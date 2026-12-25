"""Asking for food by what is in it or what it is like. The dataset only has names, so twiggy/food.py knows the usual recipes."""

import json

import pytest

from twiggy.agent.parse import parse
from twiggy.config import DATASET_DIR
from twiggy.food import RECIPES, WORDS, base_name, closest, match, recipe

from .conftest import base_name as base
from .fake_models import Call
from .test_llm import GROQ, fake, llm, provider  # noqa: F401

NAMES = {base_name(d["name"]) for d in json.loads((DATASET_DIR / "dishes.json").read_text(encoding="utf-8"))}
POTATO = {"aloo paratha", "vada pav", "pav bhaji", "masala dosa", "mysore masala dosa", "dabeli"}


def found(query):
    return {n for n in NAMES if match(query, n) >= 3}


def test_every_dish_has_a_recipe_in_known_words():
    assert NAMES == set(RECIPES)
    assert {w for r in RECIPES.values() for w in r.replace("|", " ").split()} <= set(WORDS)


def test_recipes_agree_with_what_the_restaurants_declare():
    """The dataset lists allergens per dish, so where a recipe names one, the kitchens should too."""
    declared = {}
    for d in json.loads((DATASET_DIR / "dishes.json").read_text(encoding="utf-8")):
        declared.setdefault(base_name(d["name"]), set()).update(d["allergens"], [d["veg_type"]])
    for name, allergens in declared.items():
        mainly, also = recipe(name)
        assert not mainly & {"chicken", "mutton", "fish", "prawn", "crab"} or "nonveg" in allergens, name
        assert ("paneer" in mainly) <= ("dairy" in allergens), name
        assert ("prawn" in mainly or "crab" in mainly) <= ("shellfish" in allergens), name


@pytest.mark.parametrize("query, dishes", [
    ("something made of potato", POTATO), ("aloo", POTATO), ("batata", POTATO),
    ("jhinga curry", {"prawn curry"}), ("chickpeas", {"chole bhature"}), ("gosht", {"mutton biryani", "rogan josh"}),
    ("fried rice", {"egg fried rice", "schezwan fried rice"}), ("chocolate", {"chocolate brownie"}), ("samosa", set()), ("Dosa Co 25", set()),
    ("chicken curry", {"butter chicken", "chettinad chicken"}), ("potato snack", {"vada pav", "dabeli", "pav bhaji"}),
    ("crab or prawns", {"crab masala", "prawn curry"}),
])
def test_what_a_search_finds(query, dishes):
    assert found(query) == dishes


def test_a_restaurant_is_not_a_dish():
    # Dosa Co 25 sells paneer too. Searching for a dosa must not find that, searching for the place must.
    assert not match("dosa", "Kadai Paneer", "North Indian", "Dosa Co 25") and match("Dosa Co 25", "Kadai Paneer", "North Indian", "Dosa Co 25")


def test_a_new_dish_is_understood_by_its_name():
    assert match("potato", "Aloo Gobi (Regular)") and match("cauliflower", "Aloo Gobi") and not match("paneer", "Aloo Gobi")


def test_something_near_for_what_nobody_sells():
    assert closest("samosa")[0] == "potato snack" and closest("spicy potato pizza")[0] == "potato"


@pytest.mark.parametrize("text, food, unwanted", [
    ("something without panner", "", ["paneer"]),
    ("paneer mat dena, chicken do", "chicken", ["paneer"]),
    ("no onion no garlic", "", ["onion", "garlic"]),
    ("I don't want rice or noodles", "", ["rice", "noodles"]),
    ("something other than biryani", "", ["biryani"]),
    ("no, paneer please", "paneer", []),
    ("a snack with my tea", "snack", []),
    ("chiken biriyani", "chicken biryani", []),
    ("a better lunch for my friend", "", []),
])
def test_wanted_and_unwanted(text, food, unwanted):
    intent = parse(text)
    assert (intent.food, intent.unwanted) == (food, unwanted)


# ---------- in the chat ----------


def names(event):
    return {base(d["name"]).lower() for d in event["dishes"]}


def test_the_reported_potato_chat(llm, fake):  # noqa: F811
    """Genie had asked "any veggie?", got "potato", and showed rasmalai, and kadai paneer although paneer was ruled out."""
    c = llm()
    fake.on(GROQ, "Sure! Any particular veggie you’re craving?")
    t = c.wish("order something without panner")
    assert t.first("preview") and "paneer" not in c.cart["items"][0]["name"].lower()
    c.ctx.carts.clear(c.user_id)
    # The model browses without saying what for, which is what happened.
    fake.on(GROQ, Call("search_restaurants", {"just_show": True}))
    t = c.say("potato")
    assert names(t.first("dishes")) <= {n for n in NAMES if match("potato", n)}
    # Or it asks for something else altogether.
    fake.on(GROQ, Call("order_food", {"items": [{"query": "rasmalai", "cuisine": "Desserts"}]}))
    t = c.wish("I want something mage out of potato")
    assert base(c.cart["items"][0]["name"]).lower() in POTATO and t.first("preview")


def test_what_was_ruled_out_stays_out_until_it_is_asked_for(llm, fake):  # noqa: F811
    c = llm()
    fake.on(GROQ, Call("search_restaurants", {"cuisine": "North Indian", "just_show": True}))
    c.say("show me options without paneer")
    t = c.say("show me North Indian")
    assert t.first("dishes") and not any("paneer" in n for n in names(t.first("dishes")))
    fake.on(GROQ, Call("search_restaurants", {"query": "paneer", "just_show": True}))
    t = c.say("ok, show me paneer after all")
    assert all("paneer" in n for n in names(t.first("dishes")))


def test_nothing_unrelated_is_offered_as_a_match(llm, fake):  # noqa: F811
    c = llm()
    fake.on(GROQ, lambda m, n: Call("order_food", {"items": [{"query": "samosa"}]}) if n == 0 else "No samosa near you, sorry.")
    t = c.say("samosa for my aunt")
    assert t.first("dishes")["title"] == "Closest that fit you" and not c.cart["items"]
    assert not names(t.first("dishes")) & {"rasmalai", "gulab jamun", "fruit custard"}


@pytest.mark.parametrize("text, words", [("aloo ka kuch dikhao", POTATO | {"pani puri", "bhel puri"}), ("something crunchy", {"pani puri", "bhel puri", "medu vada", "peanut chikki"})])
def test_the_rules_understand_ingredients_too(chat, text, words):
    c = chat(diet="veg", city="Bengaluru")
    assert names(c.say(text).first("dishes")) <= words
    assert c.cart["items"] == []  # the user picks


def test_genies_own_pick_makes_room_for_what_the_user_then_asks_for(chat):
    c = chat(diet="veg", city="Bengaluru")
    first = c.say("surprise me").first("preview")["preview"]["cart"]["items"][0]["name"]
    t = c.wish("potato")
    assert t.first("preview") and [i["name"] for i in c.cart["items"]] != [first] and len(c.cart["items"]) == 1
    # A dinner isn't dropped for the dessert after it, nor a dish the user named or changed.
    c.wish("something sweet")
    assert c.state.pending.kind == "switch"
    c = chat(diet="veg", city="Bengaluru")
    c.say("kadai paneer")
    c.say("chilli paneer")
    assert c.state.pending.kind == "switch"
