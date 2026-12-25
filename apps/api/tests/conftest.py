"""One seeded database and one running server for the whole run. Tests talk to it over real HTTP.

Set TEST_DATABASE_URL to run the same tests on Postgres.
"""

import asyncio
import os
import re
import threading
import time
import uuid
from collections.abc import Callable
from datetime import timedelta

import httpx
import pytest
import uvicorn

from langgraph.checkpoint.memory import InMemorySaver

from twiggy.agent.graph import Genie
from twiggy.agent.llm import Turn as GenieTurn
from twiggy.agent.state import Event, ThreadState
from twiggy.catalog import Dish, Restaurant
from twiggy.config import Config
from twiggy.domain.context import Context, build_context
from twiggy.domain.tokens import user_for_token
from twiggy.http.app import create_app
from twiggy.mcp_server import build_server
from twiggy.util import utcnow
from mcp import Client


def start_server(app) -> tuple[uvicorn.Server, str]:
    """Runs an app on a free port in a background thread."""
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning", timeout_graceful_shutdown=1))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    return server, f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"


@pytest.fixture(scope="session")
def ctx(tmp_path_factory) -> Context:
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path_factory.mktemp('db') / 'test.db').as_posix()}"
    return build_context(Config(database_url=url, env="test", sim_speed="test"))


@pytest.fixture(scope="session")
def base(ctx) -> str:
    server, url = start_server(create_app(ctx=ctx))
    yield url
    server.should_exit = True


class Api(httpx.Client):
    """An HTTP client that checks the status of every call."""

    def call(self, method: str, path: str, body: dict | None = None, status: int = 200, **kw):
        r = self.request(method, path, json=body, **kw)
        assert r.status_code == status, f"{method} {path} gave {r.status_code}: {r.text}"
        return r.json()


@pytest.fixture
def anon(base) -> Api:
    with Api(base_url=base) as api:
        yield api


@pytest.fixture
def eval_token(anon) -> Callable[..., str]:
    """A fresh evaluation user, created exactly as the graders do it."""
    return lambda **profile: anon.call("POST", "/api/eval/token", profile, 201)["token"]


@pytest.fixture
def eval_user(base, eval_token) -> Callable[..., Api]:
    return lambda **profile: Api(base_url=base, headers={"Authorization": f"Bearer {eval_token(**profile)}"})


@pytest.fixture
def web_user(base) -> Callable[..., Api]:
    """A signed-in browser session."""

    def make(**profile) -> Api:
        api = Api(base_url=base)
        api.email = f"u{uuid.uuid4().hex}@example.com"
        api.call("POST", "/api/auth/signup", {"name": "Test", "email": api.email, "password": "correct horse battery"}, 201)
        if profile:
            api.call("PATCH", "/api/me", profile)
        return api

    return make


@pytest.fixture
def find_dish(ctx) -> Callable[..., Dish]:
    def find(test: Callable[[Dish, Restaurant], bool]) -> Dish:
        return next(d for d in ctx.catalog.dishes.values() if test(d, ctx.catalog.restaurants[d.restaurant_id]))

    return find


@pytest.fixture
def advance(ctx) -> Callable[[int], None]:
    """Moves every order on by a number of stages."""

    def run(stages: int) -> None:
        for i in range(1, stages + 1):
            ctx.fulfilment.tick(utcnow() + timedelta(hours=2 * i))

    return run


class Turn:
    def __init__(self, events: list[Event]):
        self.events = events
        self.said = "".join(e["delta"] for e in events if e["type"] == "text")
        self.tools = [e["name"] for e in events if e["type"] == "tool-start"]

    def all(self, kind: str) -> list[Event]:
        return [e for e in self.events if e["type"] == kind]

    def first(self, kind: str) -> Event | None:
        return next(iter(self.all(kind)), None)


class Chat:
    """One user's conversation with Genie. Without models, the built-in rules answer."""

    def __init__(self, ctx: Context, user_id: str):
        self.ctx, self.user_id = ctx, user_id
        self.genie = Genie(InMemorySaver())
        self.last: GenieTurn | None = None

    def turn(self, mcp: Client) -> GenieTurn:
        return GenieTurn(mcp, [])

    @property
    def state(self) -> ThreadState:
        """What the graph has saved."""
        return asyncio.run(self.genie.memory("chat"))

    def say(self, text: str) -> Turn:
        async def run() -> list[Event]:
            async with Client(build_server(self.ctx, self.user_id, remembers=False)) as mcp:
                self.last = self.turn(mcp)
                return [e async for e in self.genie.say(self.last, "chat", text)]

        return Turn(asyncio.run(run()))

    def wish(self, text: str) -> Turn:
        """Says something open, like "a dessert", and takes the first of the dishes that Genie shows for it."""
        shown = self.say(text)
        assert self.state.pending.kind == "choose" and "add_to_cart" not in shown.tools
        return Turn([*shown.events, *self.say("the first one").events])

    @property
    def cart(self) -> dict:
        return self.ctx.carts.view(self.user_id)

    @property
    def orders(self) -> list[dict]:
        return self.ctx.orders.list(self.user_id)


@pytest.fixture
def new_user(ctx, eval_token) -> Callable[..., str]:
    return lambda **profile: user_for_token(ctx.db, eval_token(**profile))


@pytest.fixture
def chat(ctx, new_user) -> Callable[..., Chat]:
    return lambda **profile: Chat(ctx, new_user(**profile))


def base_name(name: str) -> str:
    return re.sub(r"\s*\(.*\)", "", name)
