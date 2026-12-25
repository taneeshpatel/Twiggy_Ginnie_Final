"""Genie's replies in everyday conversations: a relevant answer and something to do next, with the same safety rules."""

import pytest

from twiggy.agent import talk
from twiggy.agent.parse import parse
from twiggy.food import base_name


def cards(turn) -> list[str]:
    return [base_name(d["name"]) for d in turn.first("dishes")["dishes"]]


# ---------- choosing ----------


def test_none_of_these_brings_other_dishes_for_the_same_wish(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    first = cards(c.say("something sweet under ₹200"))
    second = cards(c.say("none of these"))
    assert second and not set(first) & set(second)
    assert not c.cart["items"]


def test_something_else_never_brings_back_what_was_shown_and_ends_in_the_end(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    seen = set(cards(c.say("a dessert")))
    for _ in range(12):
        t = c.say("what else?")
        if not t.first("dishes"):
            assert "everything that fits" in t.said
            break
        assert not seen & set(cards(t))
        seen |= set(cards(t))
    else:
        pytest.fail("it never ran out")


def test_something_else_takes_the_place_of_the_dish_that_was_turned_down(chat):
    c = chat(diet="veg", city="Bengaluru")
    c.say("masala dosa")
    assert "masala dosa" not in cards(c.say("something else"))
    c.say("the first one")
    assert len(c.cart["items"]) == 1 and base_name(c.cart["items"][0]["name"]) != "masala dosa"


def test_a_limit_said_later_keeps_the_wish(chat):
    c = chat(diet="veg", city="Bengaluru")
    c.say("something sweet")
    dishes = c.say("under 100").first("dishes")["dishes"]
    assert dishes and all(d["price_inr"] <= 100 for d in dishes)
    assert "medu vada" not in [base_name(d["name"]) for d in dishes] and "masala dosa" not in [base_name(d["name"]) for d in dishes]


def test_cheaper_is_about_the_dishes_just_shown(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    c.say("something for dinner")
    t = c.say("anything cheaper?")
    prices = [d["price_inr"] for d in t.first("dishes")["dishes"]]
    assert prices[0] == min(prices) and not c.cart["items"]


def test_which_one_is_best_says_why_and_waits_for_a_yes(chat):
    c = chat(diet="veg", city="Bengaluru")
    shown = c.say("something sweet").first("dishes")["dishes"]
    t = c.say("which one is best?")
    assert f"{max(d['rating'] for d in shown)}" in t.said and "Shall I add it?" in t.said and not c.cart["items"]
    assert c.say("yes").first("preview") and len(c.cart["items"]) == 1


def test_too_expensive_offers_less_expensive_dishes_elsewhere(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    price = c.say("masala dosa").first("preview")["preview"]["cart"]["total_inr"]
    t = c.say("that's too expensive")
    if shown := t.first("dishes"):
        assert all(d["price_inr"] < price for d in shown["dishes"])
    else:
        assert c.cart["total_inr"] < price


def test_put_back_what_was_removed(chat):
    c = chat(diet="veg", city="Bengaluru")
    c.say("2 masala dosa")
    before = c.cart["items"][0]
    c.say("remove it")
    assert not c.cart["items"]
    t = c.say("add it back")
    assert t.first("preview") and (c.cart["items"][0]["dish_id"], c.cart["items"][0]["quantity"]) == (before["dish_id"], before["quantity"])


def test_a_number_said_to_an_offer_changes_the_offer(chat):
    c = chat(diet="veg", city="Bengaluru")
    c.say("paneer tikka")
    assert c.state.pending.kind == "suggest"
    c.say("make it 3")
    c.say("yes")
    assert c.cart["items"][0]["quantity"] == 3


def test_a_group_hears_the_total_and_about_ordering_together(chat):
    t = chat(diet="nonveg", city="Bengaluru", budget=5000).say("dinner for 6 people")
    top = t.first("dishes")["dishes"][0]
    assert "for 6" in t.said and f"{top['price_inr'] * 6:,}"[-3:] in t.said and "Order with friends" in t.said


# ---------- questions while an order waits for a yes ----------


@pytest.mark.parametrize("question,answer", [
    ("how spicy is it?", "out of 5"), ("does it have nuts?", "The restaurant lists"), ("is it healthy?", "calories"),
    ("how long will it take?", "minutes"), ("do you have any offers?", "no coupons"), ("how do I pay?", "when the food arrives"),
    ("extra chutney please", "note for the kitchen"),
])
def test_a_question_is_answered_and_the_order_is_still_there(chat, question, answer):
    c = chat(diet="veg", city="Bengaluru")
    c.say("masala dosa")
    before = c.cart
    t = c.say(question)
    assert answer in t.said and "place_order" not in t.tools and c.cart["items"] == before["items"]
    kinds = [e["type"] for e in t.events]
    assert kinds.index("preview") < kinds.index("text")  # the answer stands under the card, where it can be seen
    assert t.first("preview") and t.said.rstrip().endswith("Shall I place it?")
    assert "place_order" in c.say("yes").tools


def test_an_allergy_question_is_never_answered_with_a_promise(chat):
    c = chat(diet="veg", city="Bengaluru")
    c.say("masala dosa")
    said = c.say("is it safe for a nut allergy?").said.lower()
    assert "check with the restaurant" in said and "yes" not in said.split()[:1]
    assert "can’t promise" in chat(diet="veg", city="Bengaluru").say("is the food safe for nut allergy?").said


def test_peanut_allergy_gets_choices_without_peanut(chat):
    t = chat(diet="veg", city="Bengaluru").say("I'm allergic to peanuts, what can I have?")
    dishes = t.first("dishes")["dishes"]
    assert dishes and all("peanut" not in d["allergens"] for d in dishes)


# ---------- complaints and talk ----------


@pytest.mark.parametrize("text,answer", [
    ("my last order was cold", "I’m sorry"), ("the food was bad, I want a refund", "can’t give refunds"),
    ("I want to talk to a human", "I’m an AI"), ("who are you", "I’m Genie"), ("you are stupid", "I’m sorry"),
    ("any coupon code?", "no coupons"), ("delivery charge kitna hai?", "Delivery free hai"), ("schedule for 8pm", "can’t schedule"),
    ("tell me a joke", "I only know food"),
])
def test_what_is_no_order_gets_a_true_answer(chat, text, answer):
    c = chat(diet="veg", city="Bengaluru")
    t = c.say(text)
    assert answer in t.said and not c.cart["items"] and "place_order" not in t.tools


def test_the_word_offer_does_not_stop_an_order(chat):
    c = chat(diet="veg", city="Bengaluru")
    c.say("masala dosa, I'll pay by upi")
    assert base_name(c.cart["items"][0]["name"]) == "masala dosa"


def test_a_word_that_means_nothing_is_named(chat):
    assert "“asdfgh”" in chat(diet="veg", city="Bengaluru").say("asdfgh").said


def test_no_match_says_what_it_would_cost(chat):
    t = chat(diet="veg", city="Bengaluru").say("masala dosa under 50")
    assert "starts at ₹" in t.said and "under ₹50" in t.said


def test_knows_that_a_cart_can_be_shared():
    for text in ("I want to share link to my friend to order give me that link of cart", "can I share my cart?", "how do I order with my friends"):
        assert "Order with friends" in talk.service(text)[1]
    for text in ("something to share with a friend", "add biryani to my cart", "dinner for 6 friends", "send two dosas"):
        assert not talk.service(text)


def test_questions_about_paying_need_no_ai_request():
    assert talk.service("how do I pay?") and talk.service("any discount?") and not talk.service("something spicy under 200")


# ---------- reading ----------


@pytest.mark.parametrize("text,expected", [
    ("what else", {"kind": "more"}), ("none of these", {"kind": "more"}), ("add it back", {"kind": "undo"}), ("hmm not sure", {"kind": "unsure"}),
    ("something for my dad who can't eat spicy", {"spice": "mild"}), ("cheapest thing you have", {"prefer": "price"}),
    ("I'm bored of paneer", {"unwanted": ["paneer"]}),
])
def test_reads_how_people_talk(text, expected):
    got = parse(text)
    assert {k: getattr(got, k) for k in expected} == expected


# ---------- only a clear yes, and a clear way out ----------


@pytest.mark.parametrize("text", ["ok is this good?", "ok, is it for me?", "ok thanks", "ok good", "yeah right", "ha ha"])
def test_politeness_and_questions_place_nothing_and_the_order_still_waits(chat, text):
    c = chat(diet="veg", city="Bengaluru")
    c.say("masala dosa")
    t = c.say(text)
    assert "place_order" not in t.tools and not c.orders and "Shall I place it?" in t.said
    assert "place_order" in c.say("yes").tools


@pytest.mark.parametrize("text", ["cancel that", "Actually cancel that, don't order anything", "never mind", "I don't want it"])
@pytest.mark.parametrize("wish", ["masala dosa", "something sweet"])
def test_dropping_what_was_shown_places_nothing(chat, wish, text):
    c = chat(diet="veg", city="Bengaluru")
    c.say(wish)
    assert c.say(text).said.startswith("Okay") and not c.state.pending and not c.orders


def test_remove_that_and_show_me_the_cart(chat):
    c = chat(diet="veg", city="Bengaluru")
    c.say("something sweet")
    assert c.say("remove that").said.startswith("Okay")
    c.say("masala dosa")
    assert "1 item from" in c.say("Show me the final cart").said
    c.say("remove that")
    assert not c.cart["items"]


def test_each_amount_stays_with_its_dish(chat):
    c = chat(diet="nonveg", city="Bengaluru", budget=2000)
    t = c.say("one paneer tikka and two garlic naan")
    assert "paneer tikka and garlic naan" in t.said and c.state.pending.quantity == 1
    assert parse("two paneer tikka and one garlic naan").quantity == 2


def test_looking_at_the_cart_keeps_the_order_waiting(chat):
    c = chat(diet="veg", city="Bengaluru")
    c.say("masala dosa")
    t = c.say("what's in my cart?")
    assert "1 item from" in t.said and t.said.endswith("Shall I place it?") and not c.orders
    assert c.say("yes").first("order") and len(c.orders) == 1


def test_none_of_these_never_shows_one_dish_in_four_sizes(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    c.say("peanut chikki")
    for _ in range(10):
        t = c.say("something else")
        if not (shown := t.first("dishes")):
            break
        names = [(base_name(d["name"]), d["restaurant_id"]) for d in shown["dishes"]]
        assert len(set(names)) == len(names)


# ---------- the eight things people say to change or end an order ----------


def _ordered(c, *wishes: str):
    for wish in wishes:
        c.say(wish)
    return c


def test_make_it_two(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "masala dosa")
    t = c.say("Make it two.")
    assert [i["quantity"] for i in c.cart["items"]] == [2] and t.first("preview") and not c.orders


def test_remove_the_first_item(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "paneer butter masala with two jeera rice")
    first, second = c.cart["items"]
    t = c.say("Remove the first item.")
    assert [i["dish_id"] for i in c.cart["items"]] == [second["dish_id"]] and first["name"] in t.said


@pytest.mark.parametrize("text,left", [("remove the second one", [0]), ("delete the last item", [0]), ("remove item 1", [1])])
def test_an_item_can_be_named_by_its_place(chat, text, left):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "paneer butter masala with two jeera rice")
    before = c.cart["items"]
    c.say(text)
    assert c.cart["items"] == [before[i] for i in left]


def test_a_new_amount_for_an_item_by_its_place(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "paneer butter masala with two jeera rice")
    c.say("make the second one three")
    assert [i["quantity"] for i in c.cart["items"]] == [1, 3]


@pytest.mark.parametrize("text,price", [("burgers under rs 200", 200), ("burgers under Rs. 200", 200), ("first class dosa for 150rs", 150), ("rs200 thali", 200)])
def test_rupees_are_read_only_where_they_are_written(text, price):
    assert parse(text).max_total == price
    assert "₹" not in "".join(i.words for i in parse("remove the first burgers").items)


def test_remove_an_item_that_is_not_there(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "paneer butter masala with two jeera rice")
    c.say("remove the fifth item")
    assert len(c.cart["items"]) == 2


def test_swap_the_paneer_for_something_less_spicy(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "kadai paneer")
    before = c.cart["items"][0]
    t = c.say("Swap the paneer for something less spicy.")
    after = c.cart["items"]
    assert not c.orders and len(after) == 1
    assert after[0]["spice_level"] < before["spice_level"] or t.first("dishes") or "less spicy" in t.said


def test_actually_keep_it_under_300(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "something for dinner", "Actually keep it under ₹300.")
    shown = c.state.shown
    assert c.state.constraints.max_total_inr == 300 and shown and all(d.price_inr <= 300 for d in shown)
    c.say("the first one")
    assert 0 < c.cart["total_inr"] <= 300


def test_a_lower_limit_said_about_the_cart_never_leaves_a_dearer_order_waiting(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "paneer butter masala")
    c.say("make it two")
    assert c.cart["total_inr"] > 300
    c.say("Actually keep it under ₹300.")
    waiting = c.state.pending
    assert not waiting or waiting.kind != "preview" or waiting.preview.cart.total_inr <= 300
    c.say("yes")
    assert all(o["total_inr"] <= 300 for o in c.orders)


def test_show_me_something_else(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru", budget=2000), "something for dinner")
    before = {d.dish_id for d in c.state.shown}
    dishes = c.say("Show me something else.").first("dishes")["dishes"]
    assert dishes and not before & {d["dish_id"] for d in dishes}


@pytest.mark.parametrize("text", ["Don't order yet.", "Cancel that.", "wait", "not now"])
def test_holding_back_places_nothing_and_an_old_yes_does_nothing(chat, text):
    c = _ordered(chat(diet="veg", city="Bengaluru"), "masala dosa")
    t = c.say(text)
    assert "place_order" not in t.tools and not c.orders and not c.state.pending
    c.say("yes")
    assert not c.orders


def test_yes_place_the_order(chat):
    c = _ordered(chat(diet="veg", city="Bengaluru"), "masala dosa")
    assert c.say("Yes, place the order.").first("order") and len(c.orders) == 1


def test_an_order_over_the_usual_budget_is_asked_about_twice(chat):
    c = chat(diet="veg", city="Bengaluru", budget=50)
    t = c.say("masala dosa")
    assert "over your usual ₹50 budget, so I’ll ask you to confirm twice" in t.said
    t = c.say("yes")
    assert "once more" in t.said and not c.orders and t.said.count("?") <= 1
    assert "place_order" not in c.say("what's in my cart?").tools and not c.orders
    c.say("yes")
    assert not c.orders  # the cart was shown again, so the count starts again
    assert c.say("yes").first("order")
