"""Made-up conversations (evals/talks.json). What code answers while a model is there to ask, it has to answer right."""

import asyncio

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from evals import talks
from twiggy.agent.graph import Genie
from twiggy.agent.llm import Turn
from twiggy.agent.models import model_chain
from twiggy.agent.parse import parse
from twiggy.config import Config
from twiggy.http.chat import tastes_of

from .fake_models import Call, Fail
from .test_llm import GROQ, LlmChat, fake, keys, provider  # noqa: F401


@pytest.mark.parametrize("talk", talks.TALKS, ids=lambda t: t["turns"][0]["say"][:40])
def test_code_answers_only_what_it_reads_right(ctx, fake, talk):  # noqa: F811
    """Every message comes after the same talk held by the rules alone, so each is judged for itself."""
    fake.on(GROQ, lambda _m, n: Call("preview_order") if n % 2 else "Let me think about that.")
    for last in range(len(talk["turns"])):
        user_id, genie, shown = talks.new_user(ctx, talk), Genie(InMemorySaver()), set()
        for i, step in enumerate(talk["turns"][:last + 1]):
            models = model_chain(keys(fake, gemini=False)) if i == last else []
            asked = len(fake.requests[GROQ])
            seen, _ = asyncio.run(talks.say(genie, ctx, user_id, lambda mcp, models=models, user_id=user_id: Turn(mcp, models, tastes=tastes_of(ctx, user_id)), step["say"], shown))
            shown |= talks._names(seen.cards)
            if i < last and talks.failed(step, seen):
                return  # the rules went wrong before this message, so what follows says nothing
        if len(fake.requests[GROQ]) == asked:
            assert not talks.failed(step, seen), (step["say"], seen.said, [d["name"] for d in seen.cards], talks._in_cart(seen))


@pytest.mark.parametrize(("text", "exclude"), [
    ("i dont eat dairy, whats there for me", ["dairy"]), ("i can't have milk, suggest something", ["dairy"]), ("main dairy nahi khata", ["dairy"]),
    ("my son can't tolerate gluten or eggs, so something for him", ["gluten", "egg"]), ("i can't have nuts but milk is fine", ["peanut", "tree_nut"]),
    ("can i have milk", []), ("why don't you have milk", []),
])
def test_what_they_cant_eat_is_a_limit(text, exclude):
    intent = parse(text)
    assert sorted(intent.exclude) == sorted(exclude)
    assert not exclude or intent.food in ("", "milk") and (intent.food != "milk" or "is fine" in text)


def with_hearts(ctx, fake) -> LlmChat:  # noqa: F811
    user_id = talks.new_user(ctx, {"hearts": ["Dal Makhani@Tadka Express 33"]})
    return LlmChat(ctx, user_id, keys(fake, gemini=False), tastes=tastes_of(ctx, user_id))


@pytest.mark.parametrize("text", [
    "my favourites are getting boring, what else is good", "paneer again? no way", "i've had enough of my usual", "yes but not that one, the other",
    "if it isn't too oily add another", "not the cheapest, the best", "take the other one",
])
def test_a_message_that_code_knows_only_in_part_goes_to_the_model(ctx, fake, text):  # noqa: F811
    fake.on(GROQ, lambda _m, n: "Let me think about that.")
    chat = with_hearts(ctx, fake)
    chat.say("show me paneer")
    asked = len(fake.requests[GROQ])
    chat.say(text)
    assert len(fake.requests[GROQ]) > asked


@pytest.mark.parametrize("text", ["my favourites", "none of these", "something else", "haan", "nahi", "thanks"])
def test_a_plain_message_costs_no_request(ctx, fake, text):  # noqa: F811
    chat = with_hearts(ctx, fake)
    fake.on(GROQ, lambda _m, n: "Let me think about that.")
    chat.say("show me my favourites")
    asked = len(fake.requests[GROQ])
    chat.say(text)
    assert len(fake.requests[GROQ]) == asked


@pytest.mark.parametrize(("without", "gone"), [(["favourites"], "dal makhani"), (["paneer"], "paneer"), (["dairy"], "paneer")])
def test_what_the_model_understood_as_unwanted_is_left_out(ctx, fake, without, gone):  # noqa: F811
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {"query": "curry", "without": without, "just_show": True}) if n == 0 else "Here you go.")
    chat = with_hearts(ctx, fake)
    turn = chat.say("honestly that stuff puts me to sleep, a curry with some life in it")
    cards = [d["name"].lower() for e in turn.events if e["type"] == "dishes" for d in e["dishes"]]
    assert cards and not [c for c in cards if gone in c]
    if without == ["dairy"]:
        assert "dairy" in chat.state.constraints.exclude_allergens


def test_a_run_stops_when_no_model_can_answer(ctx, fake, capsys):  # noqa: F811
    """Otherwise the rules' replies would count as the model's."""
    config = keys(fake, gemini=False)
    fake.on(GROQ, lambda _m, n: "What would you like to eat?" if n < 2 else Fail(401))
    asyncio.run(talks.run({5, 6}, model_chain(config), config))
    out = capsys.readouterr().out
    assert "Stopped at “somthing swet undr 150” (#6)" in out and "of 2 replies before that" in out and "with 2 model requests" in out


def told(ctx, fake, hearts, script) -> LlmChat:  # noqa: F811
    """A chat with a model that gives these replies one after the other, as gpt-oss-120b did in the run of 24 December."""
    fake.on(GROQ, lambda _m, n: script[min(n, len(script) - 1)])
    user_id = talks.new_user(ctx, {"hearts": hearts})
    return LlmChat(ctx, user_id, keys(fake, gemini=False), tastes=tastes_of(ctx, user_id))


def names(turn) -> list[str]:
    return [d["name"].split(" (")[0] for e in turn.events if e["type"] == "dishes" for d in e["dishes"]]


HEARTS = ["Dal Makhani@Tadka Express 33", "Kadai Paneer@Spice Junction 105"]


@pytest.mark.parametrize(("text", "never"), [
    ("bored of my favourites, show me other stuff", {"Dal Makhani", "Kadai Paneer"}),
    ("yaar roz roz paneer paneer, kuch aur khilao", {"Kadai Paneer", "Paneer Butter Masala", "Chilli Paneer"}),
    ("no wait my wife is veg, something she can eat instead", {"Butter Chicken", "Rogan Josh", "Chicken Kathi Roll"}),
])
def test_a_wish_to_be_shown_something_gets_dishes_and_no_question(ctx, fake, text, never):  # noqa: F811
    chat = told(ctx, fake, HEARTS, ["I understand you’re looking for something new. What kind of flavours are you in the mood for today?"])
    shown = names(chat.say(text))
    if "paneer" not in text:
        assert shown and not never & set(shown)
    else:  # code can't be sure what they are tired of, so it doesn't search for paneer
        assert shown and not set(shown) <= never


@pytest.mark.parametrize("text", ["what is in dal makhani, is it heavy for my father?", "honestly not sure what i feel like today"])
def test_a_model_may_still_ask_when_nothing_was_asked_for(ctx, fake, text):  # noqa: F811
    turn = told(ctx, fake, HEARTS, ["That is hard to say. Creamy or crunchy tonight?"]).say(text)
    assert "Creamy or crunchy" in turn.said and not names(turn)


def test_paneer_they_are_tired_of_is_not_searched_for(ctx, fake):  # noqa: F811
    turn = told(ctx, fake, HEARTS, [Call("search_restaurants", {"just_show": True})]).say("yaar paneer se pet bhar gaya, kuch aur khilao")
    assert names(turn) and not [n for n in names(turn) if "Paneer" in n]


def test_favourites_count_again_when_they_want_them_after_all(ctx, fake):  # noqa: F811
    look = Call("search_restaurants", {"query": "Kadai Paneer", "just_show": True})
    chat = told(ctx, fake, HEARTS, [Call("search_restaurants", {"without": ["favourites"], "just_show": True}), look])
    assert not {"Dal Makhani", "Kadai Paneer"} & set(names(chat.say("bored of my favourites, show me other stuff")))
    assert "Kadai Paneer" in names(chat.say("ok leave it. i do want my favourites now"))


def alone(ctx, hearts=()) -> LlmChat:
    """A chat without a model, as when the AI limits are used up."""
    user_id = talks.new_user(ctx, {"hearts": list(hearts)})
    return LlmChat(ctx, user_id, Config(), tastes=tastes_of(ctx, user_id))


@pytest.mark.parametrize("text", ["do not show me paneer", "please don't suggest paneer", "do not send paneer, something else"])
def test_what_they_dont_want_to_see_is_not_shown(ctx, text):
    shown = names(alone(ctx).say(text))
    assert shown and not [n for n in shown if "Paneer" in n]


def test_a_dish_they_dont_want_says_nothing_about_a_restaurant_of_that_name(ctx):
    turn = alone(ctx, ["@Dosa Cafe 21"]).say("can you order from my favourite restaurant but not dosa")
    assert {d["restaurant_name"] for e in turn.events if e["type"] == "dishes" for d in e["dishes"]} == {"Dosa Cafe 21"}


@pytest.mark.parametrize("dish", ["paneer tikka salad", "chole bhature"])
def test_a_quicker_swap_is_quicker_and_stays_vegetarian(ctx, dish):
    chat = alone(ctx)
    chat.say(dish)
    before = chat.state.pending.preview.cart
    chat.say("swap it for something quicker")
    after = chat.state.pending.preview.cart
    assert after.eta_minutes < before.eta_minutes and after.items[0].veg_type == "veg"


def test_an_order_that_doesnt_exist_is_not_placed_in_words(ctx, fake):  # noqa: F811
    turn = told(ctx, fake, [], [Call("list_orders"), "Your order is placed."]).say("hmm so what happened with it now")
    assert "is placed" not in turn.said


@pytest.mark.parametrize("text", ["dont cancel it", "wait dont cancel", "don't remove it", "no i said yes", "cancel mat karo"])
def test_a_no_to_a_no_is_no_refusal_and_no_yes(ctx, text):
    """It was taken for "don't place it". Nothing is ordered by it either: the order is shown again for a clear yes."""
    chat = alone(ctx)
    chat.say("dal makhani")
    turn = chat.say(text)
    assert "won’t place" not in turn.said and chat.state.pending.kind == "preview"
    assert "₹" not in chat.say("yes").said and not chat.cart["items"]  # placed, so the cart is empty


def test_praise_for_the_cards_picks_none(ctx):
    chat = alone(ctx)
    chat.say("show me snacks")
    assert "Which one would you like?" in chat.say("nice").said
    assert chat.say("the first one").first("preview")


def test_an_allergy_told_late_names_the_dish_in_the_cart(ctx):
    chat = alone(ctx)
    chat.say("peanut chikki")
    said = chat.say("i'm allergic to nuts").said
    assert "Peanut Chikki lists Peanut" in said and "in your cart" in said
    chat.say("remove it")
    assert not chat.cart["items"]
