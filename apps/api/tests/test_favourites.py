"""What Taneesh reported on 2026-12-24: Genie knew nothing of the favourites, and typing mistakes stopped it."""

import json

import pytest

from twiggy import food
from twiggy.domain import personal
from twiggy.http.chat import tastes_of

from .conftest import Chat, base_name
from .fake_models import Call
from .test_llm import GROQ, fake, llm, provider  # noqa: F401

PLACE = "Spice Junction 105"  # in Delhi, as in the screenshots
HEARTS = ("Dal Makhani", "Rogan Josh", "Butter Chicken")


def heart(c: Chat, *names: str, place: str = PLACE) -> None:
    menus = c.ctx.live
    r = next(r for r in menus.restaurants.values() if r.name == place)
    with c.ctx.db.tx() as s:
        for name in names:
            personal.set_favourite_dish(s, c.user_id, next(d.id for d in menus.by_restaurant[r.id] if base_name(d.name) == name), True)
        if not names:
            personal.set_favourite(s, c.user_id, r.id, True)


def known(c: Chat) -> Chat:
    """As in the app, where every turn starts with what is saved."""
    make = c.turn

    def turn(mcp):
        t = make(mcp)
        t.tastes = tastes_of(c.ctx, c.user_id)
        return t

    c.turn = turn
    return c


@pytest.fixture
def fan(chat):
    def make(*names, **profile) -> Chat:
        c = known(chat(**{"diet": "nonveg", "city": "Delhi", "budget": 2000, **profile}))
        if names:
            heart(c, *names)
        return c

    return make


def cards(t) -> list[dict]:
    return [d for e in t.all("dishes") for d in e["dishes"]]


@pytest.mark.parametrize("text", [
    "order my favourite items", "can you order something from my favourite dishes", "sugest something from my favrites", "what are my favourites?", "show my liked dishes",
    "suggest from my favorites", "order something from the dishes i liked", "mera favourite khana mangwa do", "my favs please", "order my favourites again",
])
def test_favourites_are_the_dishes_with_a_heart(fan, text):
    c = fan(*HEARTS)
    t = c.say(text)
    assert {(base_name(d["name"]), d["restaurant_name"]) for d in cards(t)} == {(n, PLACE) for n in HEARTS}
    assert c.state.pending.kind == "choose" and c.cart["items"] == []


@pytest.mark.parametrize("text", ["what's a crowd favourite here", "my sister's favourite is dosa", "what is your favourite dish", "my favourite is paneer"])
def test_other_favourites_are_not_the_hearts(fan, text):
    assert not {base_name(d["name"]) for d in cards(fan("Rogan Josh").say(text))} == {"Rogan Josh"}


def test_all_of_them_go_into_one_order(fan):
    c = fan(*HEARTS)
    c.say("order my favourite items")
    t = c.say("all of them")
    assert sorted(base_name(i["name"]) for i in c.cart["items"]) == sorted(HEARTS) and all(i["quantity"] == 1 for i in c.cart["items"])
    assert t.first("preview") and c.orders == []  # it still needs a yes
    c.say("order my favourite items")
    c.say("yes, all of them")
    assert all(i["quantity"] == 1 for i in c.cart["items"])  # what is in the cart isn't added again
    c.say("yes")
    assert len(c.orders) == 1


def test_favourites_of_two_restaurants_are_a_choice(fan):
    c = fan(*HEARTS)
    heart(c, "Rasmalai", place="Tiffin Darbar 63")
    assert "one restaurant" in c.say("order all my favourites").said
    t = c.say("all of them")
    assert "different restaurants" in t.said and c.cart["items"] == [] and c.state.pending.kind == "choose"
    c.say("the rasmalai")
    assert [base_name(i["name"]) for i in c.cart["items"]] == ["Rasmalai"]


def test_favourites_keep_to_the_wish_and_the_profile(fan):
    spicy = fan(*HEARTS).say("something spicy from my favourites")
    assert [base_name(d["name"]) for d in cards(spicy)] == ["Rogan Josh"]
    assert all(d["price_inr"] <= 250 for d in cards(fan(*HEARTS).say("my favourites under 250")))
    veg = fan(*HEARTS, diet="veg")
    t = veg.say("order my favourites")
    assert [base_name(i["name"]) for i in veg.cart["items"]] == ["Dal Makhani"] and "not in your diet" in t.said and t.first("preview")


def test_no_favourite_that_can_come_is_said_and_others_are_shown(fan):
    t = fan(*HEARTS, city="Mumbai").say("order my favourite items")
    assert "None of your favourites" in t.said and "not in your city" in t.said and cards(t)
    t = fan().say("order my favourite dish")
    assert "haven’t saved a favourite dish" in t.said and "heart" in t.said and cards(t)


def test_a_favourite_restaurant(fan):
    c = fan()
    heart(c)
    t = c.say("order from my favourite restaurant")
    assert cards(t) and {d["restaurant_name"] for d in cards(t)} == {PLACE}


def test_a_heart_is_set_on_the_page_not_in_the_chat(fan):
    c = fan()
    for text in ("add this to my favourites", "add rasmalai to my favourites", "remove dal makhani from my favourites"):
        t = c.say(text)
        assert "Tap the heart" in t.said and c.cart["items"] == [], text


def test_open_wishes_think_of_the_favourites_first(fan):
    assert "Rogan Josh" in base_name(cards(fan("Rogan Josh").say("suggest something under 1000"))[0]["name"])
    names = lambda c: {(base_name(d["name"]), d["restaurant_name"]) for d in cards(c.say("suggest something north indian"))}
    assert ("Dal Makhani", PLACE) in names(fan("Dal Makhani"))


def test_a_model_is_not_asked_about_favourites(llm, fake):  # noqa: F811
    """The live site showed the order that was in the cart, a Rasmalai that wasn't meant at all."""
    fake.on(GROQ, Call("preview_order"))
    c = known(llm(city="Delhi", diet="nonveg"))
    heart(c, *HEARTS)
    t = c.say("order my favourite items")
    assert {base_name(d["name"]) for d in cards(t)} == set(HEARTS) and not fake.requests[GROQ]
    c.say("all of them")
    assert len(c.cart["items"]) == 3 and not fake.requests[GROQ]


def test_the_usual_asked_for_twice_is_not_two(fan, advance):
    c = fan()
    c.say("order a rasmalai")
    c.say("yes")
    advance(10)
    for _ in range(3):
        c.say("my usual please")
    assert [i["quantity"] for i in c.cart["items"]] == [1]


def test_hearts_reach_the_chat_and_a_search_from_outside(web_user, eval_user, ctx):
    u = web_user(diet="nonveg", address={"label": "Home", "line": "1 Road", "city": "Delhi", "lat": 28.62, "lng": 77.21})
    r = next(r for r in ctx.live.restaurants.values() if r.name == PLACE)
    dish = next(d for d in ctx.live.by_restaurant[r.id] if base_name(d.name) == "Rogan Josh")
    u.call("PUT", f"/api/favourite-dishes/{dish.id}")
    answer = u.post("/api/chat", json={"text": "order my favourite items"}).text
    events = [json.loads(line) for line in answer.splitlines() if line]
    assert any(e["type"] == "preview" and base_name(e["preview"]["cart"]["items"][0]["name"]) == "Rogan Josh" for e in events)


# ---------- typing mistakes ----------


@pytest.mark.parametrize("typed, meant", [
    ("and i woud liek to have some dessserrt", "and i would like to have some dessert"), ("Sugest somthing spicey undr 200", "suggest something spicy under 200"),
    ("chiken biriyani", "chicken biryani"), ("masla dosaa", "masala dosa"), ("panneer buter masala", "paneer butter masala"), ("gulab jamun, noodels", "gulab jamun, noodles"),
    ("vegitarian brekfast", "vegetarian breakfast"), ("chepest resturant", "cheapest restaurant"), ("cancle it", "cancel it"), ("alergic to penuts", "allergic to peanuts"),
])
def test_slips_are_put_right(typed, meant):
    assert food.usual_spelling(typed) == meant


def test_real_words_and_names_stay(ctx):
    for text in ("what is better for dinner than this", "both came in the cold weather", "a matter of choice, i want to pass", "my minute is up, come on", "chota bhai ko bhejo", "Meghana's Kitchen"):
        assert food.respell(text) == text
    for name in {x.name for x in [*ctx.catalog.restaurants.values(), *ctx.catalog.dishes.values()]}:
        assert food.respell(name) == name


def test_a_slip_never_becomes_a_yes(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("order masala dosa")
    for text in ("conferm", "plce it", "yess it isnt what i want"):
        c.say(text)
        assert c.orders == [], text


def test_a_mistyped_dessert_is_a_dessert(fan):
    t = fan().say("and i woud liek to have some dessserrt")
    assert cards(t) and all(food.is_sweet(d["name"]) for d in cards(t))
    t = fan(city="Mumbai").say("and i woud liek to have some dessserrt")
    assert "isn’t available in Mumbai" in t.said  # true: no menu there has one


def test_a_mistyped_allergy_is_kept(fan):
    c = fan()
    c.say("i am alergic to penuts, show me snacks")
    assert "peanut" in tastes_profile(c)["allergens"]


def tastes_profile(c: Chat) -> dict:
    from twiggy.domain.users import get_user, to_profile

    with c.ctx.db.read() as s:
        return to_profile(get_user(s, c.user_id))


def test_a_model_searches_for_what_was_meant_and_reads_what_was_typed(llm, fake):  # noqa: F811
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {"query": "dessserrt"}) if n == 0 else "Which one would you like?")
    c = llm(city="Delhi")
    t = c.say("hmm my uncle woud liek some dessserrt i guess")
    assert cards(t) and all(food.is_sweet(d["name"]) for d in cards(t))
    if fake.requests[GROQ]:
        assert "woud liek some dessserrt" in fake.requests[GROQ][0]["messages"][-1]["content"]


def test_a_search_from_outside_understands_a_slip(ctx, new_user):
    from twiggy.domain.users import get_user, to_profile
    from twiggy.schemas import SearchFilters

    user = new_user(diet="nonveg", city="Delhi")
    with ctx.db.read() as s:
        profile = to_profile(get_user(s, user))
    found = ctx.catalog.search(profile, SearchFilters(query="dessserrt"))["results"]
    assert found and all(food.is_sweet(d["name"]) for r in found for d in r["matching_dishes"])


@pytest.mark.parametrize("text, dish, city", [
    ("pavbhaji", "Pav Bhaji", "Delhi"), ("masaladosa", "Masala Dosa", "Bengaluru"), ("pani poori", "Pani Puri", "Delhi"), ("vadapav pls", "Vada Pav", "Delhi"),
])
def test_a_dish_written_as_one_word(fan, text, dish, city):
    c = fan(city=city)
    t = c.say(text)
    assert dish in {base_name(d["name"]) for d in cards(t)} | {base_name(i["name"]) for i in c.cart["items"]}


def test_other_everyday_slips(fan):
    c = fan(diet="veg", city="Bengaluru")
    assert "Momos aren’t available in Bengaluru" in c.say("momoes").said
    c = fan(diet="veg", city="Bengaluru")
    c.say("order masala dosa")
    c.say("add another one")
    assert [i["quantity"] for i in c.cart["items"]] == [2]
    assert c.say("chekout").first("preview") and c.orders == []


def Taneesh(fan) -> Chat:
    """The hearts and the cart in the second screenshot."""
    c = fan()
    heart(c, "Fruit Custard", place="Tiffin Darbar 63")
    heart(c, place="Dosa Cafe 21")
    c.say("add 3 chocolate brownie from tiffin darbar 63")
    assert c.cart["restaurant"]["name"] == "Tiffin Darbar 63" and c.cart["items"][0]["quantity"] == 3
    return c


def test_a_favourite_dish_joins_a_cart_from_the_same_restaurant(fan):
    c = Taneesh(fan)
    t = c.say("order my favourite dish")
    assert [(base_name(i["name"]), i["quantity"]) for i in c.cart["items"]] == [("Chocolate Brownie", 3), ("Fruit Custard", 1)]
    assert "usual" not in t.said and t.first("preview") and c.orders == []


def test_a_favourite_restaurant_is_asked_about_when_the_cart_is_from_another(fan):
    c = Taneesh(fan)
    t = c.say("order from my favourite restaurant")
    assert {d["restaurant_name"] for d in cards(t)} == {"Dosa Cafe 21"} and "usual" not in t.said
    c.say("the first one")
    assert c.state.pending.kind == "switch" and c.cart["restaurant"]["name"] == "Tiffin Darbar 63"
    c.say("yes")
    assert c.cart["restaurant"]["name"] == "Dosa Cafe 21" and c.orders == []


@pytest.mark.parametrize("text", ["which of my favourites is the cheapest?", "cheapest of my favourites"])
def test_a_question_about_the_favourites(fan, text):
    shown = cards(fan(*HEARTS).say(text))
    assert {base_name(d["name"]) for d in shown} == set(HEARTS)
    assert shown[0]["price_inr"] == min(d["price_inr"] for d in shown)


# ---------- the order card ----------


def test_the_diet_is_checked_only_when_there_is_one(chat):
    """A green "Non-veg" under a vegetarian Rasmalai read as a label of the dish."""
    labels = lambda **p: [x["label"] for x in chat(budget=2000, city="Delhi", **p).say("order a rasmalai").first("preview")["preview"]["checks"]]
    assert labels(diet="nonveg") == [] and labels(diet="veg") == ["Vegetarian"]
