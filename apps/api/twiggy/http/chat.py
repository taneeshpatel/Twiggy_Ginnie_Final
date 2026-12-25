"""Genie's chat turn, streamed as one JSON object per line (M1), and the saved chats."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from mcp import Client
from pydantic import BaseModel, Field, StringConstraints

from ..agent import voice
from ..agent.graph import Genie
from ..agent.guard import redact
from ..agent.llm import Turn
from ..agent.memory import Heart, Tastes
from ..agent.models import Model
from ..agent.parse import parse
from ..agent.state import DONE, Event, ThreadState, notice, say
from ..domain import conversations, personal, tastes, users
from ..domain.context import Context
from ..errors import TwiggyError
from ..food import base_name
from ..mcp_server import build_server
from ..schemas import MAX_OTHER_ALLERGIES, ProfilePatch
from .auth import DAY, Ctx, RateLimit, WebUserId

log = logging.getLogger("twiggy.genie")
router = APIRouter(prefix="/api", tags=["genie"])
HEARTBEAT_S = 5
messages_limit = RateLimit(0)
MESSAGES_A_DAY = 100
daily_ai = RateLimit(MESSAGES_A_DAY, window=DAY)
answering: set[str] = set()  # users whose last message is still being answered
turns: dict[str, asyncio.Task] = {}  # by conversation, until the turn is saved
SAVING_S = 2
NO_KEY = "No AI model is connected, so Genie is using its built-in rules. Set GOOGLE_GENERATIVE_AI_API_KEY or GROQ_API_KEY in apps/api/.env and restart to use AI."


class ChatRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    # Left out to start a new chat. The first event of the answer names it.
    conversation_id: str | None = Field(None, max_length=40)


@router.post("/chat")
async def chat(body: ChatRequest, request: Request, ctx: Ctx, user_id: WebUserId):
    messages_limit.count(ctx.config, user_id, ctx.config.genie_messages_per_minute, "That’s a lot of messages at once. Give me a minute, then try again.")
    if user_id in answering:
        # Two turns at once could both change the cart, and the second would answer an old question.
        raise TwiggyError("RATE_LIMITED", "I’m still on your last message. Give me a moment, then ask again.")
    models, why = request.app.state.models, NO_KEY
    if models and ctx.config.env != "test" and not daily_ai.allow(user_id, MESSAGES_A_DAY):
        models, why = [], f"You’ve sent {MESSAGES_A_DAY} messages today. The free AI is shared by everyone, so until tomorrow Genie answers you with simple built-in rules."
    # Before anything is saved or sent to an AI provider, which may keep what it gets on a free plan.
    text, hidden = redact(body.text)
    conversation = await run_in_threadpool(conversations.open_conversation, ctx.db, user_id, body.conversation_id, text)
    lines = stream_turn(ctx, request.app.state.genie, models, user_id, conversation, text, hidden, why)
    # no-transform keeps proxies from compressing the stream, which would hold it back.
    return StreamingResponse(lines, media_type="application/x-ndjson", headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"})


MAX_AUDIO = 5_000_000  # two and a half minutes


@router.get("/voice")
def voice_ready(request: Request, ctx: Ctx, _user_id: WebUserId):
    """Whether the server can listen. If not, the browser's own speech recognition has to do."""
    return {"ready": bool(voice.listeners(ctx.config, request.app.state.models))}


@router.post("/voice", max_body_size=2 * MAX_AUDIO)
async def hear(request: Request, ctx: Ctx, user_id: WebUserId):
    """A recording (WAV) in, its words out. The recording is not kept."""
    messages_limit.count(ctx.config, f"voice {user_id}", ctx.config.genie_messages_per_minute, "That’s a lot at once. Give me a minute, then try again.")
    audio = bytearray()
    async for part in request.stream():
        audio += part
        if len(audio) > MAX_AUDIO:
            raise TwiggyError("VALIDATION", "That was too long. Keep it under two minutes.")
    if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise TwiggyError("VALIDATION", "That isn’t a WAV recording.")
    return {"text": (await voice.transcribe(ctx.config, request.app.state.models, bytes(audio)))[:1000]}


@router.get("/conversations")
def all_conversations(ctx: Ctx, user_id: WebUserId):
    return conversations.list_conversations(ctx.db, user_id)


@router.get("/conversations/{conversation_id}")
async def one_conversation(conversation_id: str, request: Request, ctx: Ctx, user_id: WebUserId):
    if turn := turns.get(conversation_id):
        # A page that was reloaded can be back before the turn it left is saved.
        await asyncio.wait({turn}, timeout=SAVING_S)
    found = await run_in_threadpool(conversations.read_conversation, ctx.db, user_id, conversation_id)
    return {**found, "state": page_state(await request.app.state.genie.memory(conversation_id))}


@router.delete("/conversations")
def forget_all(ctx: Ctx, user_id: WebUserId):
    conversations.delete_conversations(ctx.db, user_id)
    return []


@router.delete("/conversations/{conversation_id}")
def forget_one(conversation_id: str, ctx: Ctx, user_id: WebUserId):
    conversations.delete_conversations(ctx.db, user_id, conversation_id)
    return conversations.list_conversations(ctx.db, user_id)


def page_state(state: ThreadState) -> dict:
    """The part of Genie's memory that the page draws: the limits it applies and what waits for a yes."""
    saved = state.dump()
    return {"constraints": saved["constraints"], "pending": saved["pending"]}


def tastes_of(ctx: Context, user_id: str, text: str = "") -> Tastes:
    """What the user told Genie in earlier chats, and how to keep more of it."""

    def add_allergies(listed: list[str], other: list[str]) -> None:
        with ctx.db.tx() as s:
            me = users.get_user(s, user_id)
            if set(listed) - set(me.allergens) or set(other) - set(me.other_allergies):
                patch = ProfilePatch(allergens=list(dict.fromkeys([*me.allergens, *listed])))
                patch.other_allergies = list(dict.fromkeys([*me.other_allergies, *other]))[:MAX_OTHER_ALLERGIES]
                users.update_profile(s, user_id, patch)

    def save(kind: str, value: str) -> None:
        with ctx.db.tx() as s:
            tastes.add_taste(s, user_id, kind, value)

    def forget(kind: str, value: str) -> None:
        with ctx.db.tx() as s:
            tastes.forget(s, user_id, kind, value)

    def missing_from(query: str) -> str | None:
        with ctx.db.read() as s:
            profile = users.to_profile(users.get_user(s, user_id))
        city = profile["address"]["city"]
        return None if ctx.catalog_for(profile).sells(city, query) else city

    with ctx.db.read() as s:
        city = users.get_user(s, user_id).city
        known = tastes.list_tastes(s, user_id)
        dish_ids, place_ids = personal.list_favourite_dishes(s, user_id), personal.list_favourites(s, user_id)
    menus = ctx.live
    dishes = [d for i in dish_ids if (d := menus.dishes.get(i)) and d.state != "removed"]
    hearts = [Heart(d.restaurant_id, menus.restaurants[d.restaurant_id].name, base_name(d.name)) for d in dishes]
    places = [Heart(r.id, r.name) for i in place_ids if (r := menus.restaurants.get(i))]
    # Only someone who asks about the weather waits for it.
    weather = ctx.weather.now(city) if parse(text).weather else ctx.weather.latest(city)
    return Tastes(known, save, forget, add_allergies, weather, hearts, places, missing_from)


async def run_turn(
    ctx: Context, genie: Genie, models: list[Model], user_id: str, conversation_id: str, text: str, hidden: list[str], no_ai: str = NO_KEY,
) -> AsyncIterator[Event]:
    """One turn: the agent's events, which are also saved, and then what waits for the user."""
    c = ctx.config
    shown: list[Event] = []
    # Genie uses the same MCP server and tools as an outside assistant, connected in memory instead of over HTTP.
    known = await run_in_threadpool(tastes_of, ctx, user_id, text)
    if hidden:
        shown.append(notice("info", f"I removed {' and '.join(hidden)} from your message. Twiggy never needs that in a chat."))
        yield shown[0]
    async with Client(build_server(ctx, user_id, remembers=False)) as mcp:
        turn = Turn(
            mcp, models, thinking=c.genie_thinking, idle_s=c.genie_first_chunk_s, budget_s=c.genie_llm_budget_s, no_ai_notice=no_ai, tastes=known,
        )
        try:
            async for event in genie.say(turn, conversation_id, text):
                shown.append(event)
                yield event
        finally:
            # Also when the turn was cut off: what it did to the cart should still be there after a reload.
            await asyncio.shield(run_in_threadpool(conversations.save_turn, ctx.db, conversation_id, text, _to_save(shown)))
    if models and not turn.fell_back:
        yield {"type": "agent", "kind": "llm", "model": turn.model_used or models[0].id}
    else:
        yield {"type": "agent", "kind": "rules"}
    yield {"type": "thread", "state": page_state(turn.state)}


def _to_save(events: list[Event]) -> list[Event]:
    """Text in one piece, and tool steps without their full results, which can be large."""
    out: list[Event] = []
    for e in events:
        e = {k: v for k, v in e.items() if k != "result"}
        if e["type"] == "text" and out and out[-1]["type"] == "text":
            out[-1] = say(out[-1]["delta"] + e["delta"])
        else:
            out.append(e)
    return out


async def stream_turn(
    ctx: Context, genie: Genie, models: list[Model], user_id: str, conversation: dict, text: str, hidden: list[str], no_ai: str = NO_KEY,
) -> AsyncIterator[str]:
    """Runs the turn against a deadline, so the chat always gets an ending. A blank line keeps a quiet connection open."""
    events: asyncio.Queue[Event | None] = asyncio.Queue()

    async def produce() -> None:
        try:
            async for event in run_turn(ctx, genie, models, user_id, conversation["id"], text, hidden, no_ai):
                events.put_nowait(event)
        except Exception:
            log.exception("turn failed")
            events.put_nowait(say("Something went wrong on my side. Please try again."))
        events.put_nowait(None)

    def line(event: Event) -> str:
        return json.dumps(event, ensure_ascii=False) + "\n"

    if user_id in answering:
        # Two turns at once could both change the cart, and the second would answer an old question.
        yield line({"type": "conversation", **conversation})
        yield line(say("I’m still on your last message. Give me a moment, then ask again."))
        yield line(DONE)
        return
    answering.add(user_id)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + ctx.config.genie_turn_deadline_s
    task = turns[conversation["id"]] = asyncio.create_task(produce())

    def finished(_: asyncio.Task) -> None:
        answering.discard(user_id)
        turns.pop(conversation["id"], None)

    task.add_done_callback(finished)
    try:
        yield line({"type": "conversation", **conversation})
        while (left := deadline - loop.time()) > 0:
            try:
                event = await asyncio.wait_for(events.get(), min(HEARTBEAT_S, left))
            except TimeoutError:
                yield "\n"
                continue
            if event is None:
                break
            yield line(event)
        else:
            log.error("turn hit the %.0fs deadline", ctx.config.genie_turn_deadline_s)
            yield line(notice("warn", "Genie took too long on that one."))
            yield line(say("\n\nThat took too long, so I stopped. Check your cart before you try again."))
        yield line(DONE)
    finally:
        task.cancel()  # also when the browser goes away; what it did is still saved
