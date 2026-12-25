"""The chats Taneesh reported on 2026-12-22 and 2026-12-23, and what went wrong in them."""

import re
from pathlib import Path

import pytest

from twiggy.agent.guard import Speech
from twiggy.agent.memory import Tastes
from twiggy.agent.parse import orders_it, parse, parse_answer, stray_number
from twiggy.agent.rules import NOT_A_MEAL
from twiggy.agent.talk import SPICE
from twiggy.food import is_sweet
from twiggy.http.chat import tastes_of
from twiggy.weather import Weather

from .conftest import base_name
from .fake_models import Call, Fail, orders
from .test_llm import GROQ, LlmChat, fake, limited, llm, provider  # noqa: F401


@pytest.mark.parametrize("text", [
    "okay order", "order", "Order karo", "ok order kar do", "place order", "place my order", "please place it", "yes order it now", "haan order kardo", "confirm order", "let's order it",
])
def test_ways_to_approve(text):
    assert parse_answer(text, "preview", 409).kind == "confirm"


@pytest.mark.parametrize("text", [
    "ok, show me desserts", "order one more", "order a dosa", "order status", "is my order placed?", "place my order?", "cancel my order", "don't order it", "order this and a dosa", "not my order",
])
def test_ways_not_to(text):
    assert parse_answer(text, "preview", 409).kind != "confirm" and not orders_it(text)


def test_the_whole_chat_ends_in_an_order(llm, fake):  # noqa: F811
    c = llm()
    asks = "Kya aap thoda aur specify kar sakte hain, jaise cuisine?"
    fake.on(GROQ, asks)
    t = c.wish("A light dinner under ₹350")
    assert t.first("preview") and c.cart["total_inr"] <= 350
    assert base_name(c.cart["items"][0]["name"]).lower() not in NOT_A_MEAL
    c.ctx.carts.clear(c.user_id)

    # A model that searches and then asks which cuisine, though both dishes were named.
    fake.on(GROQ, lambda m, n: Call("search_restaurants", {"query": "paneer butter masala"}) if n == 0 else asks)
    t = c.say("Ek Gulab Jamun and Paneer Butter Masala")
    assert asks not in t.said and t.said
    c.ctx.carts.clear(c.user_id)

    fake.on(GROQ, Call("order_food", {"items": [{"query": "paneer butter masala"}]}))
    c.say("Mujhe Paneer Butter Masala khana hai")
    fake.on(GROQ, limited("50"))
    t = c.say("Ek Paneer Butter Masala aur ek Chhole Bhature order karo")
    if c.state.pending.kind == "switch":
        assert "Chole Bhature" in t.said
        t = c.say("Yes, switch to " + c.state.pending.dish.restaurant_name)
    assert sorted((base_name(i["name"]), i["quantity"]) for i in c.cart["items"]) == [("Chole Bhature", 1), ("Paneer Butter Masala", 1)]

    fake.on(GROQ, Fail(500))
    assert c.say("Checkout").first("preview") and fake.requests[GROQ] == []  # the button needs no AI
    t = c.say("okay order")
    assert t.first("order")["order"]["status"] == "PLACED" and len(c.orders) == 1


def test_ordering_without_an_order_check_shows_one_first(llm, fake):  # noqa: F811
    fake.on(GROQ, orders("idli"))
    c = llm()
    c.say("idli")
    c.say("no, not yet")  # nothing waits for a yes any more
    t = c.say("order karo")
    assert t.first("preview") and c.orders == [] and len(fake.requests[GROQ]) == 1
    assert c.say("order karo").first("order")


def test_a_model_that_asks_for_the_yes_itself_gets_an_order_check(llm, fake):  # noqa: F811
    fake.on(GROQ, orders("idli"))
    c = llm()
    c.say("idli")
    fake.on(GROQ, "It is steamed. Shall I place it for you?")
    t = c.say("how is it made?")
    assert t.first("preview") and t.said.count("Shall I place it") == 1
    assert c.say("okay").first("order")


def test_the_model_cannot_claim_a_cart_change(llm, fake):  # noqa: F811
    for lie in ("Sure! I’ll clear the current cart first.", "Paneer Butter Masala added for ₹409.", "I’ve added it to your cart.", "Your cart has been cleared."):
        assert Speech("₹409").feed(lie + " ") in ("", "Sure! "), lie
        assert Speech("₹409", cart_changed=True).feed(lie + " "), lie
    for fine in ("Shall I add it to your cart?", "Tell me the dish and I’ll add it.", "I can’t add that to your cart.", "It comes with added spice."):
        assert Speech("").feed(fine + " "), fine


def test_naming_a_dish_again_is_not_a_second_one(llm, fake):  # noqa: F811
    fake.on(GROQ, orders("paneer butter masala"))
    c = llm()
    c.say("paneer butter masala")
    c.say("order one paneer butter masala")
    assert [i["quantity"] for i in c.cart["items"]] == [1]
    c.say("another paneer butter masala")
    assert sum(i["quantity"] for i in c.cart["items"]) == 2


def test_talk_about_food_is_not_an_order(llm, fake):  # noqa: F811
    for text in ("the paneer was cold last time", "is masala dosa spicy?", "which rice is good"):
        fake.on(GROQ, "Really?")
        c = llm()
        assert c.say(text).said == "Really?" and c.cart["items"] == []


# ---------- the chat Taneesh reported on 2026-12-23 ----------


@pytest.fixture
def cool_day(monkeypatch):
    """20° and dry, as it was. The weather comes with the tastes."""
    monkeypatch.setattr(LlmChat, "turn", with_weather(LlmChat.turn))


def with_weather(make):
    def turn(chat, mcp):
        t = make(chat, mcp)
        t.tastes = Tastes(weather=Weather("Bengaluru", 20, False))
        return t

    return turn


WEATHER_WISHES = ["So what do you suggest to eat in this weather? Under 500.", "I said, suggest me according to this weather.", "Suggest me something according to weather."]


def test_a_wish_for_the_weather_hears_the_weather_and_a_reason(llm, fake, cool_day):  # noqa: F811
    fake.on(GROQ, "A Rasmalai is perfect for this weather.")
    c = llm()
    t = c.say("So I want to eat something light and sweet according to this weather.")
    assert "20° and dry in Bengaluru" in t.said and "nice warm" in t.said and "couldn’t" not in t.said
    assert all(is_sweet(d["name"]) for d in t.first("dishes")["dishes"])
    for text in WEATHER_WISHES:
        t = c.say(text)
        dishes = t.first("dishes")["dishes"]
        assert "20° and dry in Bengaluru" in t.said and "something warm" in t.said
        assert not any(is_sweet(d["name"]) for d in dishes) and all(d["price_inr"] <= 500 for d in dishes)
        assert t.said.endswith("Which one would you like?") and c.state.pending.kind == "choose"
    assert fake.requests[GROQ] == []


def test_without_weather_genie_says_so(chat):
    assert "can’t see the weather" in chat(diet="veg", city="Bengaluru").say("suggest something for this weather").said


def test_a_model_is_told_the_weather_and_that_it_was_asked(llm, fake, cool_day):  # noqa: F811
    fake.on(GROQ, "Hm.")
    c = llm()
    c.say("something my grandmother would like in this weather")
    told = fake.requests[GROQ][0]["messages"][-1]["content"]
    assert "Weather in Bengaluru now: 20°, dry" in told and "say what it is now and why" in told


def test_a_model_that_does_not_know_the_weather_cannot_use_it():
    assert Speech("₹148").feed("Rasmalai is perfect for this weather. ") == ""
    assert Speech("Weather in Pune now: 20°, dry.").feed("Something warm suits this weather. ")
    assert Speech("₹148").feed("I can’t see the weather. ")


@pytest.mark.parametrize("query", ["light sweet", "savory", "not sweet", "savoury snack", "vegetarian dinner"])
def test_describing_words_do_not_hide_what_fits(llm, fake, query):  # noqa: F811
    """A search for "light sweet" found nothing, so Genie said so above a list of sweets."""
    fake.on(GROQ, lambda m, n: Call("order_food", {"items": [{"query": query}]}) if n == 0 else "I couldn’t find anything like that.")
    c = llm()
    t = c.say("could you find my aunt something other than sweet" if "sweet" not in query or "not" in query else "could you find my aunt something light and sweet")
    assert "couldn’t find" not in t.said and t.first("dishes")["title"] == "Pick one" and len(fake.requests[GROQ]) == 1
    assert {is_sweet(d["name"]) for d in t.first("dishes")["dishes"]} == {query == "light sweet"}


def test_other_than_sweet_shows_what_is_not_sweet(llm, fake):  # noqa: F811
    fake.on(GROQ, "How about a cucumber raita or a simple soup? Let me know, and I can find it for you.")  # no menu has them
    t = llm().say("Suggest me something other than sweet.")
    assert "raita" not in t.said and not any(is_sweet(d["name"]) for d in t.first("dishes")["dishes"])


def test_dishes_of_two_restaurants_are_not_offered_as_one_order():
    kitchens = {"gulab jamun": {"R1", "R4"}, "fruit custard": {"R1"}, "peanut chikki": {"R2"}}
    s = Speech("₹148 ₹124", kitchens=kitchens)
    out = s.feed("How about a sweet trio: a Gulab Jamun (₹148), a Fruit Custard (₹148) and a Peanut Chikki (₹124). Let me know if you’d like me to add these to your cart. ")
    assert out == "" and s.mixed
    assert Speech("", kitchens=kitchens).feed("Gulab Jamun and Fruit Custard go well together. ")  # one kitchen has both
    assert Speech("", kitchens=kitchens).feed("I’d pick Gulab Jamun or Peanut Chikki. ")  # a choice


def test_the_user_hears_why_a_trio_is_not_possible(llm, fake):  # noqa: F811
    c = llm()
    fake.on(GROQ, orders("sweet"))
    dishes = c.say("something sweet under ₹200").first("dishes")["dishes"]
    a, b = next((x, y) for x in dishes for y in dishes if x["restaurant_id"] != y["restaurant_id"])
    fake.on(GROQ, f"A duo of {base_name(a['name'])} and {base_name(b['name'])} would be lovely. Shall I add these?")
    t = c.say("what would go well for two people who both love dessert?")
    assert "duo" not in t.said and "different restaurants" in t.said


@pytest.mark.parametrize(("text", "number"), [
    ("Yes, order 240.", 240), ("order 240", 240), ("ok 240", 240), ("yes, order ₹240", 240), ("order 2", None), ("order for 240", None), ("yes", None), ("under 240", None), ("240", None), ("order 240 dosa", None),
])
def test_a_number_that_is_no_amount(text, number):
    assert stray_number(text) == number


def test_an_unclear_yes_is_asked_about(llm, fake):  # noqa: F811
    c = llm()
    fake.on(GROQ, orders("sweet"))
    dishes = c.say("something sweet under ₹200").first("dishes")["dishes"]
    fake.on(GROQ, Fail(500))
    t = c.say("Yes, order 199.")
    assert "You said 199, but none of these costs ₹199" in t.said and not c.cart["items"]
    price = next(d["price_inr"] for d in dishes if [x["price_inr"] for x in dishes].count(d["price_inr"]) == 1)
    assert c.say(f"Yes, order {price}.").first("preview")["preview"]["cart"]["total_inr"] == price
    t = c.say("Yes, order 240.")
    assert f"You said 240, but this order is ₹{price}" in t.said and t.first("preview") and not c.orders
    assert c.say(f"yes, order {price}").first("order")


def test_an_unclear_yes_to_a_dish_offered_in_words(llm, fake):  # noqa: F811
    c = llm()
    fake.on(GROQ, orders("sweet"))
    dish = c.say("something sweet under ₹200").first("dishes")["dishes"][0]
    fake.on(GROQ, f"Would you like me to add one {base_name(dish['name'])} for ₹{dish['price_inr']}?")
    c.say("tell me about the nicest one")
    t = c.say("Yes, order 240.")
    assert f"₹{dish['price_inr']}. Shall I add it?" in t.said and not c.cart["items"]
    assert c.say("yes").first("preview")


# ---------- only dishes that somebody near the user sells ----------

NOT_LOOKED = "It’s 20° and dry, so something warm is perfect. A classic aloo paratha would be soothing. Would you like me to add it to your cart?"
GRANDMOTHER = "what would my grandmother enjoy in this weather?"


def test_a_model_that_names_a_dish_without_looking_has_to_look(llm, fake, cool_day):  # noqa: F811
    """Seen live: the aloo paratha came from the weather hint, not from a menu."""
    def script(messages, n):
        if n == 0:
            return NOT_LOOKED
        if n == 1:
            assert "no tool has shown" in messages[-1]["content"]
            return Call("search_restaurants", {"query": "dosa"})
        return "A Masala Dosa is soft and warm, so she may like it."

    fake.on(GROQ, script)
    c = llm()
    c.say("something sweet")  # with dishes on the screen, as it was live
    fake.on(GROQ, script)
    t = c.say(GRANDMOTHER)
    assert "paratha" not in t.said and t.said == "A Masala Dosa is soft and warm, so she may like it."
    assert "search_restaurants" in t.tools and t.first("dishes")


def test_a_model_that_will_not_look_is_replaced_by_a_search(llm, fake, cool_day):  # noqa: F811
    fake.on(GROQ, NOT_LOOKED)
    c = llm()
    t = c.say(GRANDMOTHER)
    assert "paratha" not in t.said and "20° and dry in Bengaluru" in t.said and t.first("dishes") and len(fake.requests[GROQ]) == 2


def test_with_a_cart_the_made_up_dish_is_left_out_too(llm, fake):  # noqa: F811
    c = llm()
    fake.on(GROQ, orders("masala dosa"))
    c.say("masala dosa")
    fake.on(GROQ, "A samosa goes well with that. Would you like me to add it?")
    t = c.say("what would you eat with this?")
    assert "samosa" not in t.said and "add it" not in t.said and t.said and len(c.cart["items"]) == 1


@pytest.mark.parametrize(("sentence", "ok"), [
    ("Mysore Masala Dosa is crisp. ", True), ("Masala Dosa is crisp. ", False), ("I couldn’t find an aloo paratha. ", True), ("Idli Sambar is steamed. ", True), ("How about a soup? ", False),
])
def test_only_dishes_from_the_facts_are_named(sentence, ok):
    s = Speech("Weather in Pune now: 20°, dry. Goes with it, if a search finds it: masala dosa.\nOn screen: 1. Mysore Masala Dosa (Large)", "tell me about idli sambar")
    assert bool(s.feed(sentence)) == ok and s.unseen != ok


# ---------- a dish that no restaurant in the city has, reported on 2026-12-24 ----------


@pytest.fixture
def city_chat(ctx, chat):
    """A chat that knows the menus of other cities, as on the site."""
    def make(**profile):
        c = chat(**{"diet": "veg", "budget": 2000, **profile})
        make_turn = c.turn
        def turn(mcp):
            t = make_turn(mcp)
            t.tastes.missing_from = tastes_of(ctx, c.user_id).missing_from
            return t
        c.turn = turn
        return c

    return make


@pytest.mark.parametrize("text", ["Idli sambar, quick", "idli sambar", "idli sambar under 300", "is there idli sambar?"])
def test_a_dish_the_city_does_not_have_leads_to_what_it_does_have(city_chat, text):
    c = city_chat(city="Delhi")
    t = c.say(text)
    assert t.said.startswith("Idli sambar isn’t available in Delhi, but you can have these:") and "right now" not in t.said
    dishes = t.first("dishes")["dishes"]
    assert len(dishes) > 1 and all(d["allowed_for_you"] for d in dishes) and not c.cart["items"]
    c.say("the second one")
    assert [i["dish_id"] for i in c.cart["items"]] == [dishes[1]["dish_id"]]


def test_a_dish_that_is_only_closed_or_out_of_reach_is_not_called_missing(ctx, city_chat, monkeypatch):
    c = city_chat(city="Bengaluru")
    assert "within 5 minutes" in c.say("idli sambar in 5 minutes").said
    for r in ctx.live.restaurants.values():
        if r.city == "Bengaluru":
            monkeypatch.setattr(r, "is_open", False)
    t = city_chat(city="Bengaluru").say("idli sambar")
    assert "closed" in t.said and "available in" not in t.said


def test_the_model_reads_that_the_city_does_not_have_it(llm, fake, ctx):  # noqa: F811
    fake.on(GROQ, lambda m, n: Call("order_food", {"items": [{"query": "idli sambar"}]}) if n == 0 else "Idli sambar isn’t available in Delhi. You can have a Veg Thali.")
    c = llm(city="Delhi")
    make_turn = c.turn
    def turn(mcp):
        t = make_turn(mcp)
        t.tastes = tastes_of(ctx, c.user_id)
        return t
    c.turn = turn
    said = c.say("my kid was hoping for idli sambar tonight, does anyone around us make it the way her granny does?").said
    told = str(fake.requests[GROQ][-1]["messages"])
    assert "No menu in Delhi has idli sambar" in told and "isn’t available in Delhi" in said


def test_the_model_reads_that_an_allergy_is_the_reason(llm, fake):  # noqa: F811
    fake.on(GROQ, lambda m, n: Call("search_restaurants", {"query": "dabeli"}) if n == 0 else "Dabeli lists peanut, which you’re allergic to.")
    t = llm(allergens=["peanut"]).say("dabeli with extra onions, the way they make it near the station")
    told = str(fake.requests[GROQ][-1]["messages"])
    assert "sold near the user, but it lists something this user is allergic to" in told and "allergic" in t.said


# ---------- the last check before submission: replies of the real models on 2026-12-24 ----------


@pytest.mark.parametrize("words", ["swap the paneer for something less spicy", "Something less spicy"])
def test_less_spicy_is_never_the_same_dish_from_somewhere_else(llm, fake, words):  # noqa: F811
    """The model offered another Paneer Butter Masala, as spicy as the first, from another restaurant."""
    fake.on(GROQ, orders("paneer butter masala"))
    c = llm()
    c.say("paneer butter masala")
    before = c.cart["items"][0]
    fake.on(GROQ, Call("order_food", {"items": [{"query": "paneer", "max_spice": 2}]}))
    t = c.say(words)
    after = c.cart["items"][0]
    assert not fake.requests[GROQ] and not t.first("clarify")
    assert after["spice_level"] < before["spice_level"] and base_name(after["name"]) != base_name(before["name"])
    assert "Swapped" in t.said and t.first("preview") and not c.orders


def test_the_button_that_keeps_the_cart_is_a_no(llm, fake):  # noqa: F811
    """The words went to a model, which answered with a price limit."""
    fake.on(GROQ, orders("paneer butter masala"))
    c = llm()
    c.say("paneer butter masala")
    before = c.cart
    fake.on(GROQ, orders("pani puri"))
    button = c.say("pani puri").first("clarify")["options"][1]
    fake.on(GROQ, "Hm.")
    assert c.say(button).said == "Okay, I’ve kept your current cart." and not fake.requests[GROQ]
    assert c.cart["items"] == before["items"] and not c.state.pending


@pytest.mark.parametrize(("text", "waiting", "kind"), [
    ("No, keep my order", "cancel", "decline"), ("keep it", "cancel", "decline"), ("keep my limit", "raise", "decline"), ("No, keep my cart", "preview", "preview"),
    ("yes, cancel it", "cancel", "confirm"),
])
def test_keeping_something_is_a_no(text, waiting, kind):
    assert parse_answer(text, waiting).kind == kind


def test_not_yet_is_a_no(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    assert "I won’t place it" in c.say("not yet").said and not c.orders and c.cart["items"]


def test_another_wish_in_a_swap_still_goes_to_the_model(llm, fake):  # noqa: F811
    fake.on(GROQ, orders("paneer butter masala"))
    c = llm()
    c.say("paneer butter masala")
    fake.on(GROQ, "Let me see.")
    c.say("swap the paneer for something less spicy with mushroom")
    assert fake.requests[GROQ]


@pytest.mark.parametrize("call", [Call("order_food", {"items": [{}]}), Call("search_restaurants", {"just_show": True})])
def test_teekha_counts_when_the_model_leaves_it_out(llm, fake, call):  # noqa: F811
    """A Masala Dosa, marked Mild, came first for "kuch teekha"."""
    fake.on(GROQ, call)
    c = llm()
    dishes = c.say("mujhe kuch teekha chahiye 300 tak").first("dishes")["dishes"]
    assert dishes and all(d["spice_level"] >= 3 and d["price_inr"] <= 300 for d in dishes)


def test_make_it_two_is_about_the_dish_that_waits_for_a_new_cart(llm, fake):  # noqa: F811
    """The model answered with two of a sweet from an earlier list."""
    fake.on(GROQ, orders("paneer butter masala"))
    c = llm()
    c.say("paneer butter masala")
    here = c.cart["restaurant"]["restaurant_id"]
    fake.on(GROQ, orders("pani puri"))
    c.say("pani puri")
    waiting = c.state.pending
    assert waiting.kind == "switch"
    t = c.say("make it two")
    assert t.said.startswith(f"2 × {waiting.dish.name}") and len(fake.requests[GROQ]) == 1
    assert c.cart["restaurant"]["restaurant_id"] == here and c.state.pending.quantity == 2
    t = c.say(t.first("clarify")["options"][0])
    assert [(i["dish_id"], i["quantity"]) for i in c.cart["items"]] == [(waiting.dish.dish_id, 2)] and t.first("preview") and not c.orders


def test_a_sentence_and_a_dish_card_use_the_same_word_for_spice(ctx, chat):
    card = Path(__file__).parents[2] / "genie/components/ui/marks.tsx"
    words = re.findall(r"'([^']*)'", re.search(r"const HEAT = \[(.*?)\]", card.read_text())[1])
    assert [w.lower() for w in words[1:]] == list(SPICE[1:])
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    t = c.say("paneer butter masala")
    assert c.cart["items"][0]["spice_level"] == 2 and "mild spice" in t.said


# ---------- "something else", and two requests in one message ----------


def names(t) -> set[str]:
    return {base_name(d["name"]) for e in t.all("dishes") for d in e["dishes"]}


def test_every_something_else_is_new_until_nothing_is_left(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    seen = names(c.say("suggest something under 1000"))
    for text in ("no something else", "suggest sumething else", "kuch aur suggest karo", "another suggestion please", "something diffrent"):
        new = names(c.say(text))
        assert new and not new & seen, text
        seen |= new
    for _ in range(5):
        t = c.say("something else")
        if not t.first("dishes"):
            break
        assert not names(t) & seen
        seen |= names(t)
    assert "everything that fits" in t.said
    assert names(c.say("something else"))  # and then it starts again


@pytest.mark.parametrize("text", ["something else but spicy", "suggest something else spicy", "another spicy dish"])
def test_something_else_keeps_the_rest_of_the_wish(chat, text):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    seen = names(c.say("something spicy"))
    t = c.say(text)
    assert names(t) and not names(t) & seen and all(d["spice_level"] >= 3 for d in t.first("dishes")["dishes"])


@pytest.mark.parametrize(("text", "kind"), [
    ("nothing else", "thanks"), ("i don't want anything else", "thanks"), ("another masala dosa", "order"), ("suggest something else", "more"), ("sugest me somthing else pls", "more"),
])
def test_what_asks_for_something_else(text, kind):
    assert parse(text).kind == kind


@pytest.mark.parametrize("text", [
    "add idli to cart and suggest something new", "suggest something new and add idli to my cart", "add idli, then show me something else", "order idli and what else is good with it",
    "idli add karo aur kuch naya suggest karo",
])
def test_the_cart_is_changed_and_new_dishes_are_suggested(chat, text):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    t = c.say(text)
    assert [(base_name(i["name"]), i["quantity"]) for i in c.cart["items"]] == [("Idli Sambar", 1)]
    dishes = t.first("dishes")["dishes"]
    assert "Idli Sambar" not in names(t) and {d["restaurant_id"] for d in dishes} == {c.cart["restaurant"]["restaurant_id"]}
    assert not t.first("preview") and not c.orders
    assert len(c.say("the first one").first("preview")["preview"]["cart"]["items"]) == 2  # both in one order


def test_other_changes_go_with_a_suggestion_too(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    t = c.say("make it two and show me desserts")
    assert c.cart["items"][0]["quantity"] == 2 and "separate order" in t.said and t.first("dishes")
    t = c.say("remove the dosa and suggest something else")
    assert not c.cart["items"] and "Removed" in t.said and "Masala Dosa" not in names(t)


def test_a_yes_to_an_order_never_hides_in_a_longer_message(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    c.say("yes and suggest something else")
    assert not c.orders and len(c.cart["items"]) == 1


def test_something_else_too_keeps_the_dish_in_the_cart(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    c.say("masala dosa")
    c.say("suggest something else too")
    c.say("the first one")
    assert len(c.cart["items"]) == 2
