"""A fault in a model's turn never ends in "Something went wrong": the model gets it back, or the rules answer."""

import pytest

from twiggy.agent import llm as llm_module

from .fake_models import Call
from .test_llm import GROQ, fake, llm, provider  # noqa: F401


@pytest.mark.parametrize("query", [7, ["paneer"], {"dish": "paneer"}, True])
def test_a_query_that_is_no_text_goes_back_to_the_model(llm, fake, query):  # noqa: F811
    fake.on(GROQ, lambda _m, n: "That is a tough one. Creamy or crunchy tonight?" if n else Call("search_restaurants", {"query": query}))
    chat = llm()
    assert "Creamy or crunchy" in chat.say("my uncle visits and brags about his cook all evening").said
    assert "has to be text" in fake.requests[GROQ][1]["messages"][-1]["content"]


def test_a_fault_in_a_tool_goes_back_to_the_model(llm, fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(llm_module, "spice_range", lambda *_: 1 / 0)
    fake.on(GROQ, lambda _m, n: "That is a tough one. Creamy or crunchy tonight?" if n else Call("search_restaurants", {"query": "paneer"}))
    assert "Creamy or crunchy" in llm().say("my uncle visits and brags about his cook all evening").said


def test_the_rules_take_over_when_the_turn_breaks(llm, fake, monkeypatch):  # noqa: F811
    async def broken(_self):
        raise RuntimeError

    chat = llm(gemini=False)
    fake.on(GROQ, Call("search_restaurants", {"query": "paneer"}))
    monkeypatch.setattr(llm_module.Turn, "act", broken)
    turn = chat.say("a mild paneer dish that my uncle would brag about")
    assert "paneer" in turn.said.lower() and chat.state.pending


@pytest.mark.parametrize("how", ["cheaper", "milder", "spicier", "faster"])
def test_a_model_can_swap_for_each_comparison(llm, fake, how):  # noqa: F811
    chat = llm(gemini=False)
    chat.say("paneer butter masala")
    before = chat.cart["items"][0]
    fake.on(GROQ, lambda _m, n: "Nothing here fits that." if n else Call("change_cart", {"changes": [{"dish_id": before["dish_id"], "swap_to_be": how}]}))
    turn = chat.say("ugh my cousin is at the door already, sort this one out")
    after = chat.cart["items"][0]
    answers = [m["content"] for r in fake.requests[GROQ] for m in r["messages"] if m["role"] == "tool"]
    assert not any("INTERNAL" in a for a in answers)
    assert after["dish_id"] != before["dish_id"] or any("has no such dish" in a or "outside" in a for a in answers), turn.said


def dinner(chat):
    chat.say("paneer butter masala")
    chat.say("make it two")
    chat.say("kuch meetha dikhao 200 tak")
    return chat.say("checkout")


def test_a_limit_for_a_dessert_doesnt_block_the_dinner(llm):  # noqa: F811
    chat = llm(groq=False, gemini=False)
    asked = dinner(chat)
    assert "₹200" in asked.said and chat.state.pending.kind == "raise"
    total = chat.state.pending.total_inr
    shown = chat.say("yes")  # the new limit. The order itself still waits for its own yes.
    assert chat.state.pending.kind == "preview" and chat.state.constraints.max_total_inr == total, shown.said


def test_keeping_that_limit_places_nothing(llm):  # noqa: F811
    chat = llm(groq=False, gemini=False)
    dinner(chat)
    said = chat.say("no").said
    assert "stays at ₹200" in said or "₹200 hi rahegi" in said
    assert chat.state.pending is None


def test_a_hinglish_wish_gets_a_hinglish_list(llm, fake):  # noqa: F811
    fake.on(GROQ, Call("search_restaurants", {"query": "sweet", "just_show": True}))
    assert "Kaunsa chahiye?" in llm(gemini=False).say("kuch meetha dikhao 200 tak, dil khush kar do").said


@pytest.mark.parametrize("reply", ["I've made it two for you!", "I've updated your order to two portions.", "Sure, two it is.", "Your cart is currently empty."])
def test_an_amount_of_nothing_is_asked_about(llm, fake, reply):  # noqa: F811
    """Nothing is in the cart, so nothing was doubled, and the user is asked what they would like."""
    fake.on(GROQ, reply)
    turn = llm().say("make it two")
    assert "made it" not in turn.said and "updated" not in turn.said
    assert turn.first("clarify") and "?" in turn.said


@pytest.mark.parametrize("reply", ["Sure!", "Nothing fits, sorry.", "Please tell me what you'd like."])
@pytest.mark.parametrize("text", ["something spicy under 300 that arrives in 30 minutes, I am vegetarian", "chinese food, I am allergic to soy"])
def test_a_clear_wish_gets_dishes_whatever_the_model_says(llm, fake, text, reply):  # noqa: F811
    fake.on(GROQ, reply)
    turn = llm().say(text)
    assert turn.first("preview") or turn.first("dishes")


@pytest.mark.parametrize("call", [
    Call("clear_cart"), Call("preview_order"), Call("track_order"), Call("order_usual"), Call("change_cart", {"changes": []}),
    Call("order_food", {"items": []}), Call("remember", {"likes": ["spicy"]}),
])
def test_a_clear_wish_gets_dishes_whatever_tool_the_model_picks(llm, fake, call):  # noqa: F811
    fake.on(GROQ, lambda messages, _n: "Which one would you like?" if messages[-1]["role"] == "tool" else call)
    turn = llm().say("something spicy under 300")
    assert turn.first("preview") or turn.first("dishes")


@pytest.mark.parametrize("text", ["something nice", "make it two"])
def test_nothing_is_ordered_for_a_message_that_leaves_everything_open(llm, fake, text):  # noqa: F811
    fake.on(GROQ, Call("order_food", {"items": [{"query": "masala dosa"}]}))
    chat = llm()
    turn = chat.say(text)
    assert turn.first("clarify") and "?" in turn.said and not chat.cart["items"]


def test_an_open_message_later_in_the_chat_is_for_the_model(llm, fake):  # noqa: F811
    """It can be about something that was said before."""
    fake.on(GROQ, "I dream of masala dosa, every single night.")
    chat = llm()
    chat.say("genie what do you dream about when you sleep")
    fake.on(GROQ, Call("order_food", {"items": [{"query": "masala dosa", "quantity": 2}]}))
    chat.say("make it two")
    assert chat.cart["items"][0]["quantity"] == 2
