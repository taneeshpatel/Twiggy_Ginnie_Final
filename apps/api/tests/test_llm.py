"""Genie on a language model. The models are scripted, but they answer over real HTTP in the format Gemini and Groq use."""

import json
import re
import time

import openai
import pytest

from twiggy.agent.llm import NULLABLE_SPECS, RULES, Turn, language, tighten
from twiggy.agent.models import FOREIGN_SIGNATURE, Reply, chain_line, describe_error, model_chain
from twiggy.config import Config
from twiggy.schemas import SessionConstraints

from .conftest import Chat, base_name, start_server
from .fake_models import Call, Fail, FakeModels, Hang, last_result, orders

GROQ, SECOND, GEMINI, BACKUP = "openai/gpt-oss-120b", "openai/gpt-oss-20b", "gemini-3.5-flash-lite", "gemini-3.6-flash"


@pytest.fixture(scope="module")
def provider():
    fake = FakeModels()
    server, fake.url = start_server(fake.app)
    yield fake
    server.should_exit = True


@pytest.fixture
def fake(provider) -> FakeModels:
    for model in (GROQ, SECOND, GEMINI, BACKUP):
        provider.on(model, Fail(500))
    return provider


def keys(fake: FakeModels, groq=True, gemini=True, groq_models=GROQ, **more) -> Config:
    """Most tests script Groq, so it goes first here."""
    return Config(**{"genie_providers": "groq,gemini"} | more,
        groq_api_key="g" if groq else "", groq_models=groq_models, google_generative_ai_api_key="k" if gemini else "", genie_backup_models=BACKUP,
        groq_base_url=fake.url, gemini_base_url=fake.url,
    )


class LlmChat(Chat):
    def __init__(self, ctx, user_id, config: Config, **settings):
        super().__init__(ctx, user_id)
        self.config, self.settings = config, settings

    def turn(self, mcp):
        # Clients belong to one event loop, and every turn in these tests has its own.
        return Turn(mcp, model_chain(self.config), **self.settings)


@pytest.fixture
def llm(ctx, new_user, fake):
    def make(groq=True, gemini=True, settings=None, **profile) -> LlmChat:
        return LlmChat(ctx, new_user(**{"diet": "veg", "city": "Bengaluru", "budget": 2000, **profile}), keys(fake, groq, gemini), **(settings or {}))

    return make


# ---------- ordering ----------


def test_the_model_never_gets_the_tools_that_spend_or_cancel(llm, fake):
    fake.on(GROQ, "Hi!")
    llm(allergens=["peanut"]).say("what is good here")
    sent = fake.requests[GROQ][0]
    names = {t["function"]["name"] for t in sent["tools"]}
    assert {"order_food", "change_cart", "request_cancel"} <= names
    assert not names & {"place_order", "cancel_order"}
    assert "Vegetarian" in sent["messages"][-1]["content"] and "Peanut" in sent["messages"][-1]["content"]


def test_only_the_users_yes_places_the_order_without_asking_the_model(llm, fake):
    fake.on(GROQ, orders("paneer"))
    c = llm(allergens=["peanut"])
    t = c.wish("paneer for dinner")
    assert t.tools == ["search_restaurants", "view_cart", "add_to_cart", "preview_order"]
    assert t.first("preview") and not t.first("order")
    assert c.state.pending.kind == "preview"
    assert len(fake.requests[GROQ]) == 1 and c.last.usage.input_tokens == 0  # nor about the pick

    t = c.say("yes")
    assert len(fake.requests[GROQ]) == 1  # the model was not asked about the yes
    assert t.first("order")["order"]["status"] == "PLACED"
    assert c.state.pending is None
    assert "place_order" not in c.say("yes").tools
    assert len(c.orders) == 1


def test_two_dishes_take_one_request_and_an_edit_one_more(llm, fake):
    fake.on(GROQ, Call("order_food", {"items": [{"query": "paneer butter masala"}, {"query": "jeera rice", "quantity": 2}]}))
    c = llm()
    t = c.say("Paneer Butter Masala with two jeera rice")
    assert t.tools == ["search_restaurants", "search_restaurants", "add_to_cart", "add_to_cart", "preview_order"]
    cart = t.first("preview")["preview"]["cart"]
    assert [(base_name(i["name"]), i["quantity"]) for i in cart["items"]] == [("Paneer Butter Masala", 1), ("Jeera Rice", 2)]
    assert cart["restaurant"]["name"] in t.said and t.said.endswith("Shall I place it?")

    old, side = c.state.pending.preview.confirmation_id, cart["items"][1]["dish_id"]
    fake.on(GROQ, Call("change_cart", {"changes": [{"dish_id": side, "quantity": 3}]}))
    t = c.say("make the rice three")
    assert t.tools == ["update_cart_item", "preview_order"] and len(fake.requests[GROQ]) == 1
    assert side in fake.requests[GROQ][0]["messages"][-1]["content"]  # it is told what is in the cart
    assert c.state.pending.preview.confirmation_id != old
    assert [i["quantity"] for i in c.say("yes").first("order")["order"]["items"]] == [1, 3]


def test_a_dish_the_restaurant_lacks_is_named(llm, fake):
    fake.on(GROQ, Call("order_food", {"items": [{"query": "masala dosa"}, {"query": "lobster"}]}))
    c = llm()
    t = c.say("masala dosa and lobster")
    assert len(c.cart["items"]) == 1 and "has no lobster that fits, so I left it out" in t.said and t.first("preview")


def test_the_stated_total_holds_for_all_dishes_together(llm, fake):
    fake.on(GROQ, Call("order_food", {"items": [{"cuisine": "North Indian"}, {"query": "rice", "quantity": 2}]}))
    c = llm()
    t = c.say("something north indian and two rice under 700")
    assert len(c.cart["items"]) == 2 and c.cart["total_inr"] <= 700 and t.first("preview")


def test_a_swap_is_compared_with_the_dish_in_the_cart(llm, fake):
    fake.on(GROQ, Call("order_food", {"items": [{"min_spice": 4}]}))
    c = llm()
    c.wish("something very spicy")
    before = c.cart["items"][0]
    fake.on(GROQ, Call("change_cart", {"changes": [{"dish_id": before["dish_id"], "swap_to_be": "milder"}]}))
    t = c.say("that sounds too much for my kids, a gentler dish please")
    after = c.cart["items"][0]
    assert after["spice_level"] < before["spice_level"] and t.said.startswith(f"Swapped {before['name']} for {after['name']}.")
    assert len(fake.requests[GROQ]) == 1 and c.state.pending.kind == "preview"


def test_a_plain_new_quantity_costs_no_request(llm, fake):
    fake.on(GROQ, orders("masala dosa"))
    c = llm()
    c.say("masala dosa")
    t = c.say("make it two")
    assert len(fake.requests[GROQ]) == 1 and c.cart["items"][0]["quantity"] == 2 and t.first("preview")
    fake.on(GROQ, "Two of what?")
    llm().say("make it two")  # with nothing on the table, the model has to ask
    assert len(fake.requests[GROQ]) == 1


def test_when_nothing_fits_the_model_reads_the_closest_dishes_and_decides(llm, fake):
    def script(messages, n):
        if n == 0:
            return Call("order_food", {"items": [{"query": "soup"}]})
        return Call("order_food", {"items": [{"dish_id": last_result(messages)["closest"][0].split()[0]}]})

    fake.on(GROQ, script)
    c = llm(allergens=["dairy"])
    assert c.say("a vegetarian dinner for my aunt without dairy under 350").first("preview")
    answer = last_result(fake.requests[GROQ][1]["messages"])
    assert "No open restaurant" in answer["why"] and len(fake.requests[GROQ]) == 2
    assert c.cart["total_inr"] <= 350 and "dairy" not in str(c.cart["items"][0].get("allergens", []))

    fake.on(GROQ, orders("prawn curry"))
    c = llm(diet="nonveg", allergens=["shellfish"], city="Chennai")
    t = c.say("prawn curry for my aunt")
    assert last_result(fake.requests[GROQ][1]["messages"])["hidden"]["allergen"]
    assert t.first("dishes")["title"] == "Closest that fit you" and c.cart["items"] == []


def test_a_made_up_dish_id_never_reaches_the_cart(llm, fake):
    fake.on(GROQ, lambda _m, n: Call("order_food", {"items": [{"dish_id": "D0001"}]}) if n == 0 else "Which dish?")
    c = llm()
    c.say("surprise my aunt with something")
    assert c.cart["items"] == []


def test_another_restaurant_needs_a_yes_first(llm, fake):
    fake.on(GROQ, Call("order_food", {"items": [{"query": "masala dosa"}]}))
    c = llm()
    c.say("masala dosa")
    first = c.cart["restaurant"]["restaurant_id"]
    fake.on(GROQ, Call("order_food", {"items": [{"cuisine": "Desserts"}]}))
    t = c.wish("a dessert")
    assert "Shall I clear it" in t.said and c.cart["restaurant"]["restaurant_id"] == first
    t = c.say("yes")
    assert c.cart["restaurant"]["restaurant_id"] != first and t.first("preview") and len(fake.requests[GROQ]) == 1


def test_tracking_takes_one_request(llm, fake):
    fake.on(GROQ, orders("idli"))
    c = llm()
    c.say("idli")
    c.say("yes")
    fake.on(GROQ, Call("track_order"))
    t = c.say("where is my food")
    assert t.first("order") and "Arriving around" in t.said and len(fake.requests[GROQ]) == 1


def test_a_diet_breaking_change_is_never_offered(llm, fake):
    fake.on(GROQ, orders("chettinad chicken"))
    c = llm()
    t = c.say("add chettinad chicken for my aunt")
    assert last_result(fake.requests[GROQ][1]["messages"])["hidden"]["diet"]
    assert all(d["veg_type"] == "veg" for d in t.first("dishes")["dishes"])
    assert c.state.pending is None and c.cart["items"] == []


def test_stated_limits_apply_even_when_the_model_forgets_them(llm, fake):
    fake.on(GROQ, orders("biryani"))
    c = llm(diet="nonveg", city="Hyderabad")
    t = c.say("biryani under ₹250 please")
    assert t.first("tool-start")["args"]["constraints"]["max_total_inr"] == 250
    assert c.cart["total_inr"] <= 250
    c.say("actually, up to 400 is fine")  # the user may raise their own price limit
    assert c.state.constraints.max_total_inr == 400


def test_any_other_message_withdraws_a_waiting_preview(llm, fake):
    fake.on(GROQ, orders("dosa"))
    c = llm()
    c.wish("dosa")
    assert c.state.pending.kind == "preview"
    fake.on(GROQ, "Sure, what instead?")
    t = c.say("actually wait, just place the order for something else")
    assert "place_order" not in t.tools and c.state.pending is None


def test_cancelling_needs_the_users_yes(llm, fake):
    fake.on(GROQ, orders("idli"))
    c = llm()
    c.say("idli")
    c.say("yes")
    oid = c.orders[0]["order_id"]
    fake.on(GROQ, lambda _m, n: Call("request_cancel"))
    assert "cancel_order" not in c.say("cancel my order").tools
    assert c.state.pending.order_id == oid and c.orders[0]["status"] == "PLACED"
    assert "Cancelled" in c.say("yes").said
    assert c.orders[0]["status"] == "CANCELLED"


def test_a_garbled_or_unknown_tool_call_is_handed_back_to_the_model(llm, fake):
    fake.on(GROQ, lambda _m, n: [Call("get_menu", "{oops"), Call("place_order", {"confirmation_id": "x"}), "What would you like?"][n])
    t = llm().say("hmm")
    assert t.said == "What would you like?" and not t.tools
    assert "NOT_FOUND" in json.dumps(fake.requests[GROQ][-1]["messages"])


# ---------- when a model fails ----------


def test_a_busy_model_hands_over_and_ai_still_answers(llm, fake):
    fake.on(GROQ, Fail(503, "over capacity"))
    fake.on(GEMINI, orders("kadai paneer"))
    c = llm()
    t = c.say("kadai paneer")
    assert c.last.fell_back is None and c.last.model_used == GEMINI
    assert not t.first("notice")  # which model wrote it is no news to a customer, who got an answer
    assert c.last.models[0].is_slow()  # so the next message doesn't wait for it again
    assert t.first("preview")


def test_a_model_that_fails_after_a_cart_edit_is_continued_by_the_next(llm, fake):
    both = [Call("order_food", {"items": [{"query": "kadai paneer"}]}), Call("list_orders")]
    fake.on(GROQ, lambda m, n: both if n == 0 else Fail(429, "Rate limit reached"))
    fake.on(GEMINI, "That is your first order.")
    c = llm()
    t = c.say("kadai paneer, and what did I have last time?")
    assert t.tools == ["search_restaurants", "add_to_cart", "list_orders", "preview_order"]  # nothing was done twice
    assert t.said.startswith("That is your first order.\n\nKadai Paneer") and t.said.endswith("Shall I place it?")
    assert [i["quantity"] for i in c.cart["items"]] == [1]
    # Gemini wants a signature on the first call it didn't make, and Groq must never see that field.
    taken_over = [m for m in fake.requests[GEMINI][0]["messages"] if m.get("tool_calls")]
    assert [m["tool_calls"][0]["extra_content"] for m in taken_over] == [FOREIGN_SIGNATURE]
    assert "extra_content" not in json.dumps(fake.requests[GROQ])


def test_gemini_gets_its_own_signatures_back(llm, fake):
    fake.on(GEMINI, lambda _m, n: [Call("list_orders", signature="abc"), Call("search_restaurants")] if n == 0 else "Nothing yet.")
    llm(groq=False).say("what’s going on")
    calls = fake.requests[GEMINI][1]["messages"][-3]["tool_calls"]
    assert calls[0]["extra_content"] == {"google": {"thought_signature": "abc"}}
    assert "extra_content" not in calls[1]


def test_a_refused_key_skips_all_of_that_providers_models(llm, fake):
    # Google answers a bad key with a 400 and a list.
    refused = [{"error": {"code": 400, "message": "Please pass a valid API key", "status": "INVALID_ARGUMENT"}}]
    fake.on(GEMINI, Fail(400, body=refused))
    c = llm(groq=False)
    t = c.say("kadai paneer")
    assert fake.requests[BACKUP] == []
    assert c.last.fell_back == "the Gemini API key was rejected"
    assert t.first("preview")


def test_when_every_model_fails_the_rules_answer_and_say_why(llm, fake):
    c = llm()
    t = c.say("kadai paneer")
    assert c.last.fell_back == "Gemini is having problems"
    assert "built-in ordering rules" in t.first("notice")["text"]
    assert t.first("preview") and c.orders == []


def test_a_failure_after_an_edit_never_starts_over(llm, fake):
    both = [Call("order_food", {"items": [{"query": "kadai paneer"}]}), Call("list_orders")]
    fake.on(GROQ, lambda m, n: both if n == 0 else Fail(500))
    c = llm(gemini=False)
    t = c.say("kadai paneer, and what did I have last time?")
    assert "your cart shows what I added so far" in t.said
    assert t.tools == ["search_restaurants", "add_to_cart", "list_orders"] and len(c.cart["items"]) == 1


def test_a_silent_model_is_cut_off(llm, fake):
    fake.on(GROQ, Hang())
    start = time.monotonic()
    t = llm(gemini=False, settings={"idle_s": 0.3}).wish("spicy paneer")
    assert time.monotonic() - start < 5
    assert "took too long" in t.first("notice")["text"]
    assert t.first("preview")


def test_a_short_rate_limit_is_waited_out_when_there_is_no_other_model(llm, fake):
    answer = orders("kadai paneer")
    fake.on(GROQ, lambda m, n: Fail(429, headers={"retry-after": "0.2"}) if n == 0 else answer(m, n))
    c = llm(gemini=False)
    assert c.say("kadai paneer").first("preview")
    assert c.last.fell_back is None


def limited(wait: str, per: str = "tokens per minute (TPM)") -> Fail:
    return Fail(429, f"Rate limit reached on {per}", headers={"retry-after": wait})


def two_groq_models(ctx, new_user, fake, **settings) -> LlmChat:
    return LlmChat(ctx, new_user(diet="veg", city="Bengaluru", budget=2000), keys(fake, gemini=False, groq_models=f"{GROQ},{SECOND}"), **settings)


def test_a_moments_wait_keeps_the_first_model_and_a_longer_one_goes_to_the_second(ctx, new_user, fake):
    answer = orders("kadai paneer")
    fake.on(GROQ, lambda m, n: limited("0.1") if n == 0 else answer(m, n))
    fake.on(SECOND, answer)
    c = two_groq_models(ctx, new_user, fake)
    c.say("kadai paneer")
    assert c.last.models_used == [GROQ] and not c.last.shut_out

    fake.on(GROQ, limited("16"))
    c = two_groq_models(ctx, new_user, fake)
    start = time.monotonic()
    assert c.say("kadai paneer").first("preview")
    assert c.last.models_used == [SECOND] and time.monotonic() - start < 5


def test_a_patient_turn_waits_for_the_first_model_without_using_its_budget(ctx, new_user, fake):
    answer = orders("kadai paneer")
    fake.on(GROQ, lambda m, n: limited("2.5") if n == 0 else answer(m, n))
    c = two_groq_models(ctx, new_user, fake, patience_s=90, budget_s=5)
    assert c.say("kadai paneer").first("preview")
    assert c.last.models_used == [GROQ] and 2.5 < c.last.waited_s < 3


def test_a_used_up_day_is_told_apart_from_a_failing_model(ctx, new_user, fake):
    fake.on(GROQ, limited("3000", "tokens per day (TPD)"))
    fake.on(SECOND, limited("3000", "requests per day (RPD)"))
    c = two_groq_models(ctx, new_user, fake, patience_s=90)
    c.say("kadai paneer")
    assert c.last.shut_out and c.last.fell_back == "Groq’s limit for today is reached"
    fake.on(SECOND, Fail(500))
    c = two_groq_models(ctx, new_user, fake)
    c.say("kadai paneer")
    assert c.last.fell_back and not c.last.shut_out


def test_groq_may_get_null_for_what_the_user_did_not_say(llm, fake):
    nothing = {"cuisine": None, "min_spice": None, "quantity": None, "prefer": None, "dish_id": None}
    fake.on(GROQ, Call("order_food", {"items": [{"query": "paneer", **nothing}], "restaurant": None, "constraints": {"diet": None}, "start_new_cart": None}))
    assert llm().wish("paneer").first("preview")
    tools = {t["function"]["name"]: t["function"]["parameters"] for t in fake.requests[GROQ][0]["tools"]}
    cuisine = tools["order_food"]["properties"]["items"]["items"]["properties"]["cuisine"]
    assert "null" in cuisine["type"] and "Desserts" in cuisine["description"]
    assert tools["change_cart"]["properties"]["changes"]["items"]["properties"]["dish_id"]["type"] == "string"  # required, so never null


def test_a_question_is_answered_without_touching_the_cart(llm, fake):
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {"query": "biryani"}) if n == 0 else "Two places have it.")
    c = llm()
    t = c.say("which places have biryani?")
    assert t.first("dishes") and t.said == "Two places have it." and c.cart["items"] == [] and not t.first("preview")


def test_a_model_that_repeats_a_call_is_stopped(llm, fake):
    fake.on(GROQ, lambda _m, _n: Call("get_menu", {"restaurant_id": "R001"}))
    t = llm().say("what do they have at chaat hub?")
    assert t.tools == ["get_menu"] and len(fake.requests[GROQ]) == 2 and t.said


def test_a_question_about_a_waiting_order_leaves_it_waiting(llm, fake):
    fake.on(GROQ, orders("masala dosa"))
    c = llm()
    c.say("masala dosa")
    before = c.cart["items"]
    fake.on(GROQ, "It is a crisp rice crepe with a potato filling.")
    t = c.say("what is it like?")
    assert t.first("preview") and t.said.startswith("It is a crisp") and t.said.endswith("Shall I place it?")
    assert not c.orders and c.cart["items"] == before
    assert c.say("yes").first("order") and len(c.orders) == 1


@pytest.mark.parametrize("trouble", [Fail(503), Hang()])
def test_an_overloaded_or_silent_google_is_left_for_groq_at_once(llm, fake, trouble):
    """Seen live: four Google models were tried in turn, and the answers took 12 and 25 seconds."""
    fake.on(GEMINI, trouble)
    fake.on(BACKUP, Hang())
    fake.on(GROQ, orders("masala dosa"))
    c = llm()
    c.config = c.config.model_copy(update={"genie_providers": "gemini,groq"})
    slow_until: dict[str, float] = {}  # the server keeps its models between messages; a test needs new clients for each

    def turn(mcp):
        models = model_chain(c.config)
        for m in models:
            m.slow_until = slow_until.get(m.id, 0)
        return Turn(mcp, models, idle_s=0.5)

    def say(text):
        out = c.say(text)
        slow_until.update({m.id: m.slow_until for m in c.last.models})
        return out

    c.turn = turn
    assert say("masala dosa").first("preview") and c.last.models_used == [GROQ]
    assert len(fake.requests[GEMINI]) == 1 and not fake.requests[BACKUP]
    say("what is it like?")
    assert len(fake.requests[GEMINI]) == 1 and not fake.requests[BACKUP]  # the next message doesn't try Google first either
    slow_until.clear()
    fake.on(GEMINI, "It is a crisp rice crepe.")
    say("what is it like?")
    assert c.last.models_used == [GEMINI]  # and then Google is first again


def test_the_other_google_models_still_help_when_groq_cannot(llm, fake):
    fake.on(GEMINI, Fail(503))
    fake.on(BACKUP, orders("masala dosa"))
    c = llm()
    c.config = c.config.model_copy(update={"genie_providers": "gemini,groq"})
    assert c.say("masala dosa").first("preview") and c.last.models_used == [BACKUP]


def test_dishes_made_up_without_a_search_are_replaced_by_real_ones(llm, fake):
    """Seen live: the invented prices were left out, and only "Both are vegetarian" reached the user."""
    fake.on(GROQ, "How about a Paneer Khichdi for ₹287 or a Curd Bowl for ₹261? Both are vegetarian and fit under your ₹300 limit. Let me know which one you’d like to add!")
    t = llm().say("I had a long day and want something comforting but not too heavy, under 300")
    assert "Both are" not in t.said and t.first("dishes")
    assert all(d["price_inr"] <= 300 for d in t.first("dishes")["dishes"]) and "add_to_cart" not in t.tools


def test_an_answer_without_invented_dishes_is_left_alone(llm, fake):
    fake.on(GROQ, "Sure! Do you feel like a curry, a dosa or a snack?")
    t = llm().say("I had a long day and want something comforting but not too heavy, under 300")
    assert t.said == "Sure! Do you feel like a curry, a dosa or a snack?"


@pytest.mark.parametrize("reply", [
    "Sure! Would you like something spicy, or a light meal under ₹437?", "Would you like a curry for about ₹437?", "Sure! Dishes here cost about ₹437.",
    "Happy to help. Shall I bring it in 7 min?",
])
@pytest.mark.parametrize("text", ["something nice", "im hungry"])
def test_a_question_that_was_left_out_is_asked_by_code(llm, fake, text, reply):
    """Seen in the evals: an invented price sat in the question, so only "Sure!" was left of the reply."""
    fake.on(GROQ, reply)
    c = llm()
    t = c.say(text)
    assert c.last.left_out and "437" not in t.said and "7 min" not in t.said
    assert t.first("clarify")["options"] and t.said.count("What are you in the mood for?") == 1 and not c.cart["items"]


def test_a_usual_is_only_offered_to_someone_who_has_one(llm, fake):
    """Seen live: "Would you like to go with your usual?", said to someone who had never ordered."""
    fake.on(GROQ, "Would you like to go with your usual or try something special today?")
    c = llm()
    t = c.say("something nice")
    assert "usual" not in t.said and t.first("clarify") and "What are you in the mood for?" in t.said
    assert "no usual" in fake.requests[GROQ][0]["messages"][-1]["content"]
    fake.on(GROQ, "You don’t have a usual yet. Is something within your usual budget fine?")
    assert c.say("im hungry").said == "You don’t have a usual yet. Is something within your usual budget fine?"


def test_a_real_usual_may_be_offered(llm, fake):
    fake.on(GROQ, orders("masala dosa"))
    c = llm()
    c.say("masala dosa")
    c.say("yes")
    assert len(c.orders) == 1
    fake.on(GROQ, "Would you like your usual, or something new?")
    assert c.say("im hungry").said == "Would you like your usual, or something new?"


def test_a_question_that_is_still_there_is_not_asked_twice(llm, fake):
    fake.on(GROQ, "Most dishes cost ₹437. Do you feel like a curry or a snack?")
    t = llm().say("something nice")
    assert t.said == "Do you feel like a curry or a snack?" and not t.first("clarify")


def test_a_question_left_out_fits_what_the_user_is_looking_at(llm, fake):
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {"query": "paneer"}) if n == 0 else "These are popular. Want the one for ₹437?")
    c = llm()
    t = c.say("which paneer dishes are popular?")
    assert t.said == "These are popular. \n\nWhich one would you like?" and t.first("dishes") and not t.first("clarify")
    fake.on(GROQ, orders("masala dosa"))
    c.say("masala dosa")
    c.say("no")
    fake.on(GROQ, "Dosa is crisp. Want a second for ₹437?")
    t = c.say("what is a dosa like?")
    assert "437" not in t.said and t.said.rstrip().endswith("?") and "in the mood" not in t.said and len(c.cart["items"]) == 1


@pytest.mark.parametrize("reply,adds", [
    ("Two {name} would go over your limit. I can add a single {name} for you, or suggest a lighter option. Which would you prefer?", True),
    ("{name} is a creamy curry. Which one would you like?", False),
    ("I can add {name} or {other}. Which would you like?", False),
])
def test_a_yes_to_a_dish_offered_in_words_adds_it_and_asks(llm, fake, reply, adds):
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {"query": "paneer", "just_show": True}) if n == 0 else "Here you go.")
    c = llm()
    c.say("show me paneer dishes")
    first, other = c.state.shown[0].name, next(d.name for d in c.state.shown if base_name(d.name) != base_name(c.state.shown[0].name))
    fake.on(GROQ, reply.format(name=base_name(first).title(), other=base_name(other).title()))
    c.say("tell me about the first one")
    assert not c.cart["items"]
    fake.on(GROQ, "Which one would you like?")
    t = c.say("yes")
    assert bool(t.first("preview")) == adds and [i["quantity"] for i in c.cart["items"]] == [1] * adds
    assert not c.orders


def test_a_question_that_brings_other_dishes_withdraws_the_order(llm, fake):
    fake.on(GROQ, orders("masala dosa"))
    c = llm()
    c.say("masala dosa")
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {"query": "idli"}) if n == 0 else "There are a few idlis.")
    t = c.say("do they have idlis too?")
    assert t.first("dishes") and not t.first("preview") and c.state.pending is None
    assert "place_order" not in c.say("yes").tools


def test_a_failing_model_leaves_the_question_and_the_waiting_order_to_the_rules(llm, fake):
    fake.on(GROQ, orders("masala dosa"))
    c = llm()
    c.say("masala dosa")
    fake.on(GROQ, Fail(500))
    t = c.say("how spicy is it?")
    assert "out of 5" in t.said and t.first("preview") and t.said.endswith("Shall I place it?")


def test_a_used_up_model_is_skipped_until_its_limit_is_over(ctx, new_user, fake):
    """Every chat uses the same models, so only the first message finds out."""
    google = {"error": {"code": 429, "message": "Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier. Please retry in 0.1s."}}
    fake.on(GEMINI, Fail(429, body=[google]))
    fake.on(BACKUP, orders("masala dosa"))
    chain = model_chain(keys(fake, groq=False))

    class Shared(LlmChat):
        def turn(self, mcp):
            for shared, new in zip(chain, model_chain(self.config)):
                shared.client = new.client  # each turn in these tests has its own event loop
            return Turn(mcp, chain)

    for _ in range(2):
        c = Shared(ctx, new_user(diet="veg", city="Bengaluru", budget=2000), keys(fake, groq=False))
        t = c.say("masala dosa")
        assert c.last.model_used == BACKUP and t.first("preview")
    assert len(fake.requests[GEMINI]) == 1 and not t.first("notice")
    assert chain[0].used_up_for_today() and chain[0].rest_left() > 3000

    fake.on(BACKUP, Fail(429, body=[google]))
    c = Shared(ctx, new_user(diet="veg", city="Bengaluru", budget=2000), keys(fake, groq=False))
    assert "Today’s free AI requests are used up" in c.say("masala dosa").first("notice")["text"]


def test_a_used_up_gemini_hands_over_to_groq(ctx, new_user, fake):
    both = keys(fake, genie_providers="gemini,groq")
    a_minute = {"error": {"code": 429, "message": "Quota exceeded: GenerateRequestsPerMinutePerProjectPerModel-FreeTier. Please retry in 41.2s."}}
    for model in (GEMINI, BACKUP):
        fake.on(model, Fail(429, body=[a_minute]))
    fake.on(GROQ, orders("kadai paneer"))
    c = LlmChat(ctx, new_user(diet="veg", city="Bengaluru", budget=2000), both)
    start = time.monotonic()
    assert c.say("kadai paneer").first("preview")
    assert c.last.models_used == [GROQ] and time.monotonic() - start < 5

    fake.on(GROQ, limited("3000", "requests per day (RPD)"))
    c = LlmChat(ctx, new_user(diet="veg", city="Bengaluru", budget=2000), both)
    c.say("kadai paneer")
    assert c.last.models[-1].used_up_for_today() and c.last.fell_back


def test_says_when_the_ai_is_back(ctx, new_user, fake):
    fake.on(GROQ, limited("50"))
    fake.on(SECOND, limited("3000", "requests per day (RPD)"))
    c = two_groq_models(ctx, new_user, fake)
    t = c.say("kadai paneer")
    assert "AI is back around" in t.first("notice")["text"] and t.first("preview")


def test_the_fixed_part_of_the_prompt_is_the_same_for_everyone(llm, fake):
    """Groq doesn't count a repeated beginning towards its limits."""
    fake.on(GROQ, "Hi! What would you like?")
    llm(diet="jain").say("what is good here")
    llm(diet="nonveg", city="Pune").say("hey, what do you have")
    first, second = fake.requests[GROQ]
    assert first["messages"][0] == second["messages"][0] and first["tools"] == second["tools"]


def test_a_tool_call_groq_could_not_read_is_tried_again(llm, fake):
    garbled = {"error": {"message": "Failed to call a function.", "code": "tool_use_failed"}}
    answer = orders("kadai paneer")
    fake.on(GROQ, lambda m, n: Fail(400, body=garbled) if n == 0 else answer(m, n))
    c = llm(gemini=False)
    c.say("kadai paneer")
    assert c.last.fell_back is None and base_name(c.cart["items"][0]["name"]) == "Kadai Paneer"


def test_reasons_never_leak_provider_detail(fake):
    groq, gemini = model_chain(keys(fake))[:2]

    def error(status, message="secret detail"):
        import httpx

        return openai.APIStatusError(message, response=httpx.Response(status, request=httpx.Request("POST", "http://x")), body=None)

    assert describe_error(error(401), groq) == "the Groq API key was rejected"
    assert describe_error(error(429), groq) == "Groq quota or rate limit reached"
    assert describe_error(error(404), gemini) == f"model “{GEMINI}” isn’t available; set GENIE_MODEL"
    assert describe_error(error(500), gemini) == "Gemini is having problems"
    assert describe_error(TimeoutError(), gemini) == "Gemini took too long to answer"
    assert describe_error(ValueError("secret detail"), gemini) == "the model returned an error"


# ---------- settings ----------


def test_gemini_comes_first_and_only_providers_with_a_key_are_used():
    ids = lambda c: [f"{m.provider}:{m.id}" for m in model_chain(c)]
    gemini = ["Gemini:gemini-3.5-flash-lite", "Gemini:gemini-3.8-flash", "Gemini:gemma-4-31b-it", "Gemini:gemini-3.6-flash"]
    groq = ["Groq:openai/gpt-oss-120b", "Groq:openai/gpt-oss-20b"]
    every_key = {"groq_api_key": "g", "google_generative_ai_api_key": "k"}
    assert ids(Config(**every_key)) == gemini + groq
    assert ids(Config(**every_key, genie_providers="Groq, gemini")) == groq + gemini
    assert ids(Config(groq_api_key="g", groq_models="llama-3.3-70b-versatile")) == ["Groq:llama-3.3-70b-versatile"]
    assert ids(Config()) == []
    assert ids(Config(**every_key, genie_providers="gemini,groq,openrouter")) == gemini + groq  # a settings file from before
    with pytest.raises(ValueError, match="not claude"):
        Config(genie_providers="gemini,claude")


def test_the_model_can_only_tighten_limits():
    def tightened(base: dict, extra) -> dict:
        return tighten(SessionConstraints(**base), extra).model_dump(exclude_none=True)

    assert tightened({"diet": "veg", "max_total_inr": 300}, {"diet": "nonveg", "max_total_inr": 900}) == {"diet": "veg", "max_total_inr": 300}
    assert sorted(tightened({"exclude_allergens": ["peanut"]}, {"exclude_allergens": ["nuts"]})["exclude_allergens"]) == ["peanut", "tree_nut"]
    assert tightened({"diet": "veg"}, {"diet": "jain", "max_eta_minutes": 30}) == {"diet": "jain", "max_eta_minutes": 30}
    assert tightened({"max_total_inr": 300}, "nonsense") == {"max_total_inr": 300}
    assert tightened({"max_total_inr": 300}, {"max_total_inr": 0, "diet": "carnivore"}) == {"max_total_inr": 300}


def test_tool_definitions_stay_small():
    """Groq's free tier allows 8,000 tokens a minute, and every step sends these again."""
    assert len(json.dumps(NULLABLE_SPECS)) + len(RULES) < 8450


# ---------- what a real model got wrong in the first full eval run ----------


def refused(args: dict, name="order_food") -> Fail:
    """How Groq turns a reply down when a value isn't in the tool's list."""
    message = "Tool call validation failed: parameters for tool order_food did not match schema: errors: [`/constraints/diet`: value must be one of 'veg', 'jain']"
    return Fail(400, body={"error": {"message": message, "code": "tool_use_failed", "failed_generation": json.dumps({"name": name, "arguments": args})}})


def test_groq_has_no_list_of_values_to_refuse_a_reply_over():
    assert '"enum"' not in json.dumps(NULLABLE_SPECS) and "jain" in json.dumps(NULLABLE_SPECS)


@pytest.mark.parametrize("word, diet", [("vegetarian", "veg"), ("Jain", "jain"), ("Non-Veg", "nonveg"), ("vegan", "veg"), ("keto", None)])
def test_a_diet_counts_however_the_model_writes_it(word, diet):
    limits = tighten(SessionConstraints(), {"diet": word})
    assert limits.diet == diet
    assert limits.exclude_allergens == (["dairy", "egg"] if word == "vegan" else None)


def test_a_cuisine_counts_however_the_model_writes_it(llm, fake):
    fake.on(GROQ, Call("order_food", {"items": [{"cuisine": "dessert"}]}))
    c = llm()
    c.wish("could I get something nice to finish the meal")
    assert base_name(c.cart["items"][0]["name"]) in ("Gulab Jamun", "Rasmalai", "Chocolate Brownie", "Fruit Custard")


def test_a_call_that_groq_refused_is_read_by_our_own_code(llm, fake):
    fake.on(GROQ, refused({"items": [{"query": "kadai paneer"}], "constraints": {"diet": "vegetarian"}}))
    c = llm(gemini=False)
    t = c.say("could you find me kadai paneer from somewhere good")
    assert t.first("preview") and base_name(c.cart["items"][0]["name"]) == "Kadai Paneer"
    assert len(fake.requests[GROQ]) == 1 and c.last.fell_back is None


def test_a_refused_call_can_still_not_spend(llm, fake):
    fake.on(GROQ, lambda _m, n: refused({"confirmation_id": "x"}, "place_order") if n == 0 else "What would you like?")
    c = llm(gemini=False)
    c.say("hmm")
    assert not c.orders and "NOT_FOUND" in json.dumps(fake.requests[GROQ][-1]["messages"])


# What a model may do with a wish that names no dish. Each of them once ended without anything in the cart.
DETOURS = [
    Call("order_food", {"items": [{"query": "the user's own words"}]}),
    Call("search_restaurants", {"just_show": True}),
    Call("search_restaurants", {}),
    "Sure! Tell me which cuisine you prefer.",
    "I’m sorry, nothing fits.",
]


@pytest.mark.parametrize("detour", DETOURS, ids=["odd-query", "list", "search", "asks", "gives-up"])
@pytest.mark.parametrize("text", ["jain food, gluten free", "vegan food please", "something under ₹250", "nut free lunch", "a dessert under 150", "mujhe jain khana chahiye"])
def test_a_plain_wish_ends_in_an_order_whatever_the_model_does(llm, fake, text, detour):
    if isinstance(detour, Call) and detour.name == "order_food":
        detour = Call("order_food", {"items": [{"query": text}]})
    fake.on(GROQ, detour)
    c = llm(gemini=False)
    t = c.wish(text)
    assert t.first("preview") and len(c.cart["items"]) == 1 and len(fake.requests[GROQ]) == 1
    assert t.said.count("Shall I place it?") + t.said.count("Order kar doon?") == 1


@pytest.mark.parametrize("text", ["I'm jain", "I am allergic to peanuts", "jain fondue", "tell my aunt about paneer", "show me jain food", "is there any gluten free food"])
def test_what_is_no_plain_wish_stays_with_the_model(llm, fake, text):
    fake.on(GROQ, "Noted, and good to know.")
    c = llm(gemini=False)
    assert "Noted, and good to know." in c.say(text).said and not c.cart["items"]


def test_with_something_in_the_cart_a_limit_alone_is_not_an_order(llm, fake):
    fake.on(GROQ, orders("kadai paneer"))
    c = llm(gemini=False)
    c.say("kadai paneer")
    fake.on(GROQ, "Your cart is already gluten free.")
    c.say("gluten free")
    assert len(c.cart["items"]) == 1


def test_a_wish_nothing_fits_ends_with_an_honest_offer(llm, fake):
    fake.on(GROQ, orders("biryani"))
    c = llm(city="Pune", diet="nonveg", gemini=False)
    t = c.say("chicken biryani for two")
    assert "No open place near you has chicken biryani" in t.said and not c.cart["items"] and c.state.pending.kind == "suggest" and len(fake.requests[GROQ]) == 1


# ---------- asking no faster than the free plan allows ----------


def test_requests_a_minute_are_spread_once_the_limit_is_known(fake):
    model = model_chain(keys(fake, gemini=False))[0]
    model.pace(Reply("Groq"))
    assert not model.rest_left()
    model.rest(rate_limit_error("requests per minute (RPM): Limit 10, Used 10, Requested 1", {"retry-after": "0"}))
    model.pace(Reply("Groq"))
    assert model.rest_left() > 5  # one every six seconds from here


def test_tokens_a_minute_are_waited_for_before_they_run_out(fake):
    model = model_chain(keys(fake, gemini=False))[0]
    headers = {"x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "5000"}
    model.pace(Reply("Groq", input_tokens=1500, headers=headers))
    assert not model.rest_left()
    model.pace(Reply("Groq", input_tokens=1500, headers=headers | {"x-ratelimit-remaining-tokens": "950"}))
    assert 7 < model.rest_left() < 8


def rate_limit_error(message: str, headers: dict) -> openai.APIStatusError:
    import httpx

    return openai.RateLimitError(message, response=httpx.Response(429, headers=headers, request=httpx.Request("POST", "http://x")), body=None)


def test_the_start_says_which_models_answer_and_why_one_does_not():
    line = lambda **c: chain_line(Config(**c))
    both = line(groq_api_key="g", google_generative_ai_api_key="k")
    assert both.index("gemini-3.5-flash-lite (Gemini)") < both.index("gpt-oss-120b (Groq)") and "left out" not in both
    assert "Gemini is left out: GOOGLE_GENERATIVE_AI_API_KEY is empty" in line(groq_api_key="g")
    assert "Gemini is left out: GENIE_PROVIDERS doesn’t name it" in line(groq_api_key="g", google_generative_ai_api_key="k", genie_providers="groq")


# ---------- limits, speed and amounts ----------


def test_a_swap_stays_within_the_limit(llm, fake, ctx):
    """The best rated milder dish cost too much, and the cart then stayed as it was although a cheaper one was there."""
    menu = [d for d in ctx.catalog.dishes.values() if d.restaurant_id == "R085" and d.veg_type == "veg"]
    hot = next(d for d in menu if d.price <= 300 and any(o.spice_level < d.spice_level and o.price <= 300 for o in menu))
    fake.on(GROQ, Call("order_food", {"items": [{"query": base_name(hot.name).lower()}], "restaurant": ctx.catalog.restaurants["R085"].name}))
    c = llm()
    c.say(f"{base_name(hot.name)} from {ctx.catalog.restaurants['R085'].name} under 300")
    line = c.cart["items"][0]
    fake.on(GROQ, Call("change_cart", {"changes": [{"dish_id": line["dish_id"], "swap_to_be": "milder"}]}))
    t = c.say("that is too much for my kids, a gentler dish please")
    if c.cart["items"][0]["dish_id"] != line["dish_id"]:
        assert c.cart["total_inr"] <= 300 and c.cart["items"][0]["spice_level"] < line["spice_level"]
    assert not [e for e in t.events if e.get("rule") == "OVER_LIMIT"]


def test_a_silent_model_is_not_waited_for_on_the_next_message(ctx, new_user, fake):
    fake.on(GROQ, Hang())
    fake.on(SECOND, "Hello!")
    chain = model_chain(keys(fake, gemini=False, groq_models=f"{GROQ},{SECOND}"))
    turn = Turn(None, chain, idle_s=0.2)
    chain[0].slow_until = time.monotonic() + 60
    turn._queue = list(chain)
    assert turn._pick().id == SECOND
    chain[1].rest_until = time.monotonic() + 60  # better a slow model than one at its limit
    assert turn._pick().id == GROQ


# ---------- raising your own limit ----------


def sweet_under_200(llm, fake):
    fake.on(GROQ, Call("order_food", {"items": [{"query": "sweet"}], "constraints": {"max_total_inr": 200}}))
    c = llm(diet="nonveg", city="Bengaluru")
    t = c.wish("Order something sweet under 200")
    assert t.first("preview") and c.cart["items"][0]["quantity"] == 1
    return c, t


def test_the_model_is_told_the_language():
    assert "in English" in language("something comforting, not too heavy, under 300") and "in Hinglish" in language("kuch teekha chahiye 200 ke andar")
    assert language("kuch spicy") == language("मसाला डोसा") == ""


def test_the_same_dish_isnt_suggested_three_times(llm, fake):
    _, t = sweet_under_200(llm, fake)
    names = [base_name(d["name"]) for d in t.first("dishes")["dishes"]]
    assert len(names) == len(set(names)) > 1


@pytest.mark.parametrize("answer", ["OKAY NO PROBLEM ORDER 2", "NO WORRIES ORDER 2", "yes", "order 2", "raise it"])
def test_the_user_can_raise_their_own_limit_after_hearing_the_total(llm, fake, answer):
    """Told that two would be ₹296, someone said "okay no problem, order 2" three times and was refused three times."""
    c, _ = sweet_under_200(llm, fake)
    asked = len(fake.requests[GROQ])
    unit = c.cart["total_inr"]
    t = c.say("ORDER 2")
    assert f"₹{unit * 2}" in t.said and "Shall I raise your limit" in t.said and not t.first("notice")
    assert c.cart["items"][0]["quantity"] == 1 and c.orders == []
    t = c.say(answer)
    assert c.cart["total_inr"] == unit * 2 and t.first("preview")["preview"]["cart"]["total_inr"] == unit * 2
    assert c.orders == []  # agreeing to the limit isn't ordering
    assert "place_order" in c.say("yes").tools and len(c.orders) == 1
    assert len(fake.requests[GROQ]) == asked  # none of this needs a model


def test_a_no_keeps_the_limit_and_shows_the_order_again(llm, fake):
    c, _ = sweet_under_200(llm, fake)
    c.say("order 2")
    t = c.say("No, keep it at 1")
    assert t.first("preview") and c.cart["items"][0]["quantity"] == 1 and c.state.constraints.max_total_inr == 200


def test_the_model_can_ask_for_more_but_never_raise_the_limit(llm, fake):
    c, _ = sweet_under_200(llm, fake)
    line = c.cart["items"][0]
    more = Call("change_cart", {"changes": [{"dish_id": line["dish_id"], "quantity": 2}], "constraints": {"max_total_inr": 5000}})
    fake.on(GROQ, more)
    before = len(fake.requests[GROQ])
    for _ in range(2):
        t = c.say("my friend is coming over so we need one for them")
        assert "Shall I raise your limit" in t.said
        assert c.cart["items"][0]["quantity"] == 1 and c.state.constraints.max_total_inr == 200
    assert len(fake.requests[GROQ]) == before + 2  # one request each: code asks the question
    # Another amount is a new question, about its own total.
    assert f"₹{line['unit_price_inr'] * 3}" in c.say("order 3").said and c.cart["items"][0]["quantity"] == 1


def test_adding_a_dish_over_the_limit_asks_and_a_yes_adds_it(llm, fake):
    c, _ = sweet_under_200(llm, fake)
    line, menu = c.cart["items"][0], c.ctx.catalog.dishes.values()
    here = c.cart["restaurant"]["restaurant_id"]
    more = next(d for d in menu if d.restaurant_id == here and d.price <= 200 and c.cart["total_inr"] + d.price > 200 and d.veg_type == "veg" and base_name(d.name) != base_name(line["name"]))
    fake.on(GROQ, Call("order_food", {"items": [{"query": base_name(more.name).lower()}], "constraints": {"max_total_inr": 200}}))
    t = c.say("and something more for later")
    assert "haven’t added it yet" in t.said and len(c.cart["items"]) == 1
    assert c.say("yes").first("preview") and len(c.cart["items"]) == 2 and c.orders == []


# ---------- choosing ----------


def test_an_open_wish_shows_dishes_and_leaves_the_cart_alone(llm, fake):
    """"Something sweet under 200" put a rasmalai into the cart that nobody had asked for."""
    fake.on(GROQ, Call("order_food", {"items": [{"query": "rasmalai"}], "constraints": {"max_total_inr": 200}}))  # the model decides for the user
    c = llm(diet="nonveg")
    t = c.say("order something sweet under 200")
    shown = t.first("dishes")["dishes"]
    assert len({base_name(d["name"]) for d in shown}) == len(shown) > 1 and all(d["price_inr"] <= 200 for d in shown)
    assert c.cart["items"] == [] and not t.first("preview") and t.said.endswith("Which one would you like?")
    second = base_name(shown[1]["name"])
    t = c.say(f"the {second.lower()} please")
    assert [base_name(i["name"]) for i in c.cart["items"]] == [second] and t.first("preview") and c.orders == []
    assert len(fake.requests[GROQ]) == 1  # picking needs no AI


@pytest.mark.parametrize("answer, place", [("the second one", 1), ("2", 1), ("order 2", 1), ("yes", 0), ("option 3", 2)])
def test_ways_to_pick(chat, answer, place):
    c = chat(diet="nonveg", city="Bengaluru", budget=900)
    shown = c.say("something sweet").first("dishes")["dishes"]
    c.say(answer)
    assert [i["dish_id"] for i in c.cart["items"]] == [shown[place]["dish_id"]] and c.cart["items"][0]["quantity"] == 1


def test_none_of_them_adds_nothing(chat):
    c = chat(diet="nonveg", city="Bengaluru")
    c.say("something sweet")
    c.say("no")
    assert c.cart["items"] == [] and c.state.pending is None


@pytest.mark.parametrize("text", ["masala dosa", "idli", "surprise me"])
def test_a_named_dish_or_a_free_hand_goes_straight_to_the_order_check(chat, text):
    assert chat(diet="veg", city="Bengaluru", budget=900).say(text).first("preview")


@pytest.mark.parametrize("text", ["hi", "Hello!", "namaste", "thanks", "ok thank you", "help"])
def test_small_talk_costs_no_request(llm, fake, text):
    fake.on(GROQ, "Hi there!")
    c = llm()
    t = c.say(text)
    assert t.said and fake.requests[GROQ] == [] and not t.first("notice")


# ---------- replies that need no request ----------


@pytest.mark.parametrize("text,answer", [("how do I pay?", "when the food arrives"), ("any coupon code?", "no coupons"), ("none of these", "Which one would you like?")])
def test_what_the_app_knows_for_certain_costs_no_request(llm, fake, text, answer):
    fake.on(GROQ, orders("dessert"))
    c = llm(gemini=False)
    c.say("something sweet")
    assert c.state.pending.kind == "choose"
    assert answer in c.say(text).said and c.state.pending.kind == "choose"
    assert len(fake.requests[GROQ]) == 1


def test_politeness_is_no_yes_with_a_model_either(llm, fake):
    fake.on(GROQ, orders("kadai paneer"))
    c = llm(gemini=False)
    c.say("kadai paneer")
    t = c.say("ok thanks")
    assert "place_order" not in t.tools and "Shall I place it?" in t.said and len(fake.requests[GROQ]) == 1
    fake.on(GROQ, "It is rated 4.5.")
    assert "place_order" not in c.say("ok is this good?").tools and not c.orders


# ---------- suggestions: from the cards, and new each time ----------


def test_the_model_reads_exactly_the_dishes_on_the_cards(llm, fake):
    """Seen live: six cards, and a reply that recommended two dishes that were on none of them."""
    read = []

    def script(messages, n):
        if n == 0:
            return Call("search_restaurants", {})
        read.append(messages[-1]["content"])
        return "Those are all good. Which one would you like?"

    fake.on(GROQ, script)
    t = llm().say("what would you eat if you were me, under 1000?")
    cards = t.first("dishes")["dishes"]
    assert cards and set(re.findall(r"\bD\d{4}\b", read[0])) == {d["dish_id"] for d in cards}


def test_a_dish_named_from_further_down_a_menu_gets_a_card(llm, fake):
    c = llm()
    menu = [d for d in c.ctx.catalog.by_restaurant["R085"] if d.state != "removed"]
    said = {}

    def script(messages, n):
        if n == 0:
            return Call("get_menu", {"restaurant_id": "R085"})
        lines = [re.match(r"(D\d+) (.+?), ₹(\d+)", x) for x in json.loads(messages[-1]["content"])["dishes"]]
        names = [base_name(m[2]) for m in lines]
        last = next(m for m in reversed(lines) if base_name(m[2]) not in names[:6])
        said["id"] = last[1]
        return f"I like the {last[2]} for ₹{last[3]}."

    fake.on(GROQ, script)
    t = c.say("tell me about the menu of Sweet Corner 85, what stands out?")
    assert menu and said["id"] in [d["dish_id"] for e in t.all("dishes") for d in e["dishes"]]


def test_something_else_is_new_after_what_a_model_showed(llm, fake):
    """Taneesh's chat: "no something else" and "suggest sumething else" brought back what had been on the cards before."""
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {}) if n == 0 else "How about one of these? Which one would you like?")
    c = llm()
    seen = {base_name(d["name"]) for d in c.say("what would you eat if you were me, under 1000?").first("dishes")["dishes"]}
    asked = len(fake.requests[GROQ])
    for text in ("no something else", "suggest sumething else", "i want something else", "dont want this suggest another"):
        t = c.say(text)
        new = {base_name(d["name"]) for d in t.first("dishes")["dishes"]}
        assert new and not new & seen, text
        seen |= new
    assert len(fake.requests[GROQ]) == asked  # code knows what was shown, so it needs no model


def test_a_model_that_is_asked_for_something_else_finds_only_new_dishes(llm, fake):
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {}) if n == 0 else "Which one would you like?")
    c = llm()
    seen = {base_name(d["name"]) for d in c.say("what would you eat if you were me, under 1000?").first("dishes")["dishes"]}
    fake.on(GROQ, lambda _m, n: Call("search_restaurants", {}) if n == 0 else "Which one would you like?")
    t = c.say("something else that my kids would enjoy at the cricket match")
    assert t.first("dishes") and not {base_name(d["name"]) for d in t.first("dishes")["dishes"]} & seen


def test_two_requests_in_one_message_are_both_done_without_a_model(llm, fake):
    fake.on(GROQ, "Sure!")
    c = llm()
    t = c.say("add idli to cart and suggest something new")
    assert [base_name(i["name"]) for i in c.cart["items"]] == ["Idli Sambar"] and not fake.requests[GROQ]
    assert t.said.startswith("Added Idli Sambar") and t.said.endswith("Which one would you like?") and not t.first("preview")
    assert t.first("dishes") and "Idli Sambar" not in {base_name(d["name"]) for d in t.first("dishes")["dishes"]}
