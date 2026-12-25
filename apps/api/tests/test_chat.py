"""POST /api/chat, as the browser uses it."""

import json
import time

import pytest

from twiggy.agent.models import model_chain
from twiggy.config import Config
from twiggy.db import GraphState
from twiggy.domain import conversations
from twiggy.http.app import create_app

from .conftest import Api, start_server
from .fake_models import FakeModels, Hang, orders


def send(user: Api, text: str, chat: str | None = None, status: int = 200) -> list[dict]:
    r = user.post("/api/chat", json={"text": text, "conversation_id": chat}, headers={"Origin": "http://localhost:3000"})
    assert r.status_code == status, r.text
    if status != 200:
        return []
    assert r.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in r.text.splitlines() if line.strip()]


def state(lines: list[dict]) -> dict:
    return next(x["state"] for x in lines if x["type"] == "thread")


def test_an_order_by_chat_alone(web_user):
    u = web_user(diet="veg", budget_inr=900)
    first = send(u, "masala dosa")
    chat = first[0]["id"]
    assert first[0]["title"] == "masala dosa"
    assert "No AI model is connected" in first[1]["text"]  # never silent about running on rules
    assert first[-1] == {"type": "done"}
    assert {"type": "agent", "kind": "rules"} in first
    assert state(first)["pending"]["kind"] == "preview"
    second = send(u, "yes", chat)
    assert not any(x["type"] == "notice" for x in second)  # said once per conversation
    assert next(x for x in second if x["type"] == "order")["order"]["status"] == "PLACED"
    assert len(u.call("GET", "/api/orders")) == 1


def test_a_waiting_question_survives_a_restart_of_the_server(ctx, web_user):
    u = web_user(diet="veg")
    chat = send(u, "masala dosa")[0]["id"]
    server, url = start_server(create_app(ctx=ctx))  # another server on the same database
    u.base_url = url
    try:
        saved = u.call("GET", f"/api/conversations/{chat}")
        assert saved["state"]["pending"]["kind"] == "preview"
        assert [t["text"] for t in saved["turns"]] == ["masala dosa"]
        assert {"text", "tool-start", "tool-end", "preview"} <= {e["type"] for e in saved["turns"][0]["events"]}
        assert any(x["type"] == "order" for x in send(u, "yes", chat))
    finally:
        server.should_exit = True


def test_a_chat_belongs_to_one_person(web_user):
    a, b = web_user(diet="veg"), web_user(diet="veg")
    chat = send(a, "masala dosa")[0]["id"]
    send(b, "yes", chat, status=404)
    b.call("GET", f"/api/conversations/{chat}", status=404)
    b.call("DELETE", f"/api/conversations/{chat}", status=404)
    assert b.call("GET", "/api/conversations") == []
    # Nothing waits in b's own new chat, whatever a's is waiting for.
    assert not any(x["type"] == "order" for x in send(b, "yes"))
    assert a.call("GET", "/api/orders") == b.call("GET", "/api/orders") == []


def test_chats_are_listed_newest_first_and_can_be_deleted(ctx, web_user):
    u = web_user()
    old, new = send(u, "hello")[0]["id"], send(u, "what restaurants do you have " + "x" * 80)[0]
    send(u, "thanks", old)
    listed = u.call("GET", "/api/conversations")
    assert [c["id"] for c in listed] == [old, new["id"]] and len(new["title"]) <= 60
    assert [c["id"] for c in u.call("DELETE", f"/api/conversations/{old}")] == [new["id"]]
    assert u.call("DELETE", "/api/conversations") == u.call("GET", "/api/conversations") == []
    send(u, "hello", old, status=404)
    with ctx.db.read() as s:
        assert not s.get(GraphState, old)  # what the model remembered goes too


def test_refuses_empty_messages_and_access_tokens(web_user, eval_user):
    send(web_user(), "   ", status=400)
    send(eval_user(diet="veg"), "hello", status=403)


@pytest.fixture
def with_model(ctx, base):
    """The same app with one scripted model connected."""
    fake = FakeModels()
    model_server, url = start_server(fake.app)
    app = create_app(ctx=ctx)
    server, api_url = start_server(app)
    app.state.models = model_chain(Config(groq_api_key="g", groq_base_url=url))
    yield fake, api_url
    server.should_exit = model_server.should_exit = True


def test_says_which_model_answered(web_user, with_model):
    fake, api_url = with_model
    fake.on("openai/gpt-oss-120b", orders("masala dosa"))
    u = web_user(diet="veg")
    u.base_url = api_url
    lines = send(u, "masala dosa")
    assert {"type": "agent", "kind": "llm", "model": "openai/gpt-oss-120b"} in lines
    assert "".join(x["delta"] for x in lines if x["type"] == "text") .endswith("Shall I place it?")


def test_a_stuck_turn_still_gets_an_ending(ctx, web_user, with_model, monkeypatch):
    fake, api_url = with_model
    fake.on("openai/gpt-oss-120b", Hang())
    monkeypatch.setattr(ctx.config, "genie_turn_deadline_s", 0.5)
    u = web_user(diet="veg")
    u.base_url = api_url
    lines = send(u, "masala dosa")
    assert "took too long" in lines[1]["text"] and lines[-1] == {"type": "done"}


def test_genie_says_what_the_restaurant_and_rider_are_doing(ctx, web_user, advance):
    u = web_user(diet="veg")
    chat = send(u, "masala dosa")[0]["id"]
    order = next(x["order"] for x in send(u, "yes", chat) if x["type"] == "order")
    said = lambda: "".join(x["delta"] for x in send(u, "where is my order", chat) if x["type"] == "text")
    assert f"Waiting for {order['restaurant']['name']} to accept it. Arriving around" in said()
    u.call("POST", f"/api/orders/{order['order_id']}/cancel")
    assert "You cancelled this order." in said()


def test_a_reload_right_after_the_order_still_shows_it(web_user, monkeypatch):
    """The page can come back before the turn it left is saved."""
    u = web_user(diet="veg", budget_inr=900)
    chat = send(u, "masala dosa")[0]["id"]
    save = conversations.save_turn
    monkeypatch.setattr(conversations, "save_turn", lambda *a: (time.sleep(0.5), save(*a)))
    with u.stream("POST", "/api/chat", json={"text": "yes", "conversation_id": chat}, headers={"Origin": "http://localhost:3000"}) as r:
        assert any('"type": "order"' in line for line in r.iter_lines())  # any() stops at the order, and the page goes away
    turns = u.call("GET", f"/api/conversations/{chat}")["turns"]
    assert "order" in {e["type"] for e in turns[-1]["events"]}
