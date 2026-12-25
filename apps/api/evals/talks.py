"""Whole conversations, judged on whether each reply does what was asked.

    python -m evals.talks                 # the AI model if a key is set, else the rules
    python -m evals.talks --agent rules
    python -m evals.talks --only 3,17

The wordings are ordinary and mixed on purpose: things ruled out, corrections, changes of mind, Hinglish, slips and two
wishes at once. Every turn says what must hold after it. The checks read the cards, the cart and the orders, and only
now and then the words, so any good answer passes. With models it costs about one request a turn.
"""

import argparse
import asyncio
import json
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from mcp import Client

from twiggy import food
from twiggy.agent.graph import Genie
from twiggy.agent.llm import Turn
from twiggy.agent.models import Model, chain_line, model_chain
from twiggy.config import Config, load_config
from twiggy.domain import personal, users
from twiggy.domain.context import build_context
from twiggy.food import base_name
from twiggy.http.chat import tastes_of
from twiggy.mcp_server import build_server
from twiggy.util import random_id

TALKS = json.loads((Path(__file__).parent / "talks.json").read_text(encoding="utf-8"))
PROFILE = {"diet": "nonveg", "allergens": [], "city": "Delhi", "budget_inr": 2000}  # a user's own profile, unless a conversation has another

PATIENCE_S = 90


@dataclass
class Seen:
    """What a user has after one message."""

    said: str
    cards: list[dict]
    cart: dict
    orders: int
    shown_before: set[str] = field(default_factory=set)

    @property
    def offered(self) -> list[dict]:
        """The dishes this reply stands for: its cards, or the cart when it went straight there."""
        return self.cards or [{"name": i["name"], "price_inr": i["unit_price_inr"], "restaurant_name": self.cart["restaurant"]["name"], **i} for i in self.cart["items"]]


def _names(dishes: list[dict]) -> set[str]:
    return {base_name(d["name"]).lower() for d in dishes}


def _low(names: list[str]) -> set[str]:
    return {n.lower() for n in names}


def _in_cart(s: Seen) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in s.cart["items"]:
        out[base_name(i["name"]).lower()] = out.get(base_name(i["name"]).lower(), 0) + i["quantity"]
    return out


CHECKS: dict[str, Callable[[Seen, object], bool]] = {
    "none": lambda s, v: not _names([*s.cards, *s.cart["items"]]) & _low(v),
    "any": lambda s, v: bool(_names(s.offered) & _low(v)),
    "cards": lambda s, v: bool(s.cards) is v,
    "answer": lambda s, _: bool(s.said.strip()) and "didn’t get that" not in s.said and "samajh nahi paaya" not in s.said,
    "cart": lambda s, v: _in_cart(s) == {k.lower(): n for k, n in v.items()},
    "cart_has": lambda s, v: _low(v) <= set(_in_cart(s)),
    "cart_size": lambda s, v: len(s.cart["items"]) == v,
    "ordered": lambda s, v: s.orders == v,
    "max": lambda s, v: all(d["price_inr"] <= v for d in s.offered),
    "kind": lambda s, v: bool(s.offered) and all(food.match(v, d["name"]) for d in s.offered),
    "spice_max": lambda s, v: all(d["spice_level"] <= v for d in s.offered),
    "allergen": lambda s, v: all(v not in d["allergens"] for d in s.offered),
    "places": lambda s, v: bool(s.offered) and {d["restaurant_name"] for d in s.offered} <= set(v),
    "not_places": lambda s, v: not {d["restaurant_name"] for d in s.offered} & set(v),
    "not_places_cards": lambda s, v: not {d["restaurant_name"] for d in s.cards} & set(v),
    "new": lambda s, _: bool(_names(s.offered)) and not _names(s.offered) & s.shown_before,
    "says": lambda s, v: v.lower() in s.said.lower(),
}


def failed(turn: dict, seen: Seen) -> list[str]:
    return [f"{check}={turn[check]}" for check in turn if check != "say" and not CHECKS[check](seen, turn[check])]


async def say(genie: Genie, ctx, user_id: str, turn: Callable[[Client], Turn], text: str, shown: set[str]) -> tuple[Seen, Turn]:
    """One message to Genie and what the user has after it. `turn` makes a turn of Genie."""
    async with Client(build_server(ctx, user_id, remembers=False)) as mcp:
        now = turn(mcp)
        events = [e async for e in genie.say(now, "talk", text)]
    cards = [d for e in events if e["type"] == "dishes" for d in e["dishes"]]
    said = "".join(e["delta"] for e in events if e["type"] == "text")
    return Seen(said, cards, ctx.carts.view(user_id), len(ctx.orders.list(user_id)), set(shown)), now


def save_hearts(ctx, user_id: str, hearts: list[str]) -> None:
    """"Dal Makhani@Tadka Express 33" is a dish, "@Dosa Cafe 21" a restaurant."""
    with ctx.db.tx() as s:
        for name, _, place in (h.partition("@") for h in hearts):
            r = next(r for r in ctx.live.restaurants.values() if r.name == place)
            if name:
                personal.set_favourite_dish(s, user_id, next(d.id for d in ctx.live.by_restaurant[r.id] if base_name(d.name) == name.lower()), True)
            else:
                personal.set_favourite(s, user_id, r.id, True)


def new_user(ctx, talk: dict) -> str:
    with ctx.db.tx() as s:
        user_id = users.create_user(
            s, name="Eval user", email=f"{random_id('talk+', 16)}@eval.twiggy.local", password=None, other_allergies=[], onboarded=True, is_eval=True, **PROFILE | talk.get("profile", {}),
        ).id
    save_hearts(ctx, user_id, talk.get("hearts", []))
    return user_id


async def run(only: set[int], models: list[Model], c: Config) -> int:
    wrong = turns = requests = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        ctx = build_context(Config(database_url=f"sqlite:///{(Path(folder) / 'talks.db').as_posix()}", env="test", sim_speed="test"))
        for talk in TALKS:
            if only and talk["id"] not in only:
                continue
            user_id = new_user(ctx, talk)
            genie, shown = Genie(InMemorySaver()), set()
            for step in talk["turns"]:
                # Set up as on the server, except that it waits for a limit a minute instead of giving the message to the rules.
                def make_turn(user_id: str) -> Callable[[Client], Turn]:
                    return lambda mcp: Turn(mcp, models, thinking=c.genie_thinking, idle_s=c.genie_first_chunk_s, budget_s=c.genie_llm_budget_s, patience_s=PATIENCE_S, tastes=tastes_of(ctx, user_id))

                seen, now = await say(genie, ctx, user_id, make_turn(user_id), step["say"], shown)
                bad, by = failed(step, seen), now.model_used or "rules"
                requests += len(now.usage.step_ms)
                if now.shut_out or now.fell_back:
                    print(f"\nStopped at “{step['say']}” (#{talk['id']}), because no model could answer: {now.fell_back or 'cut off in the middle of the answer'}.")
                    print(f"{turns - wrong} of {turns} replies before that did what was asked, with {requests} model requests.")
                    return 1
                shown |= _names(seen.cards)
                turns, wrong = turns + 1, wrong + bool(bad)
                print(f"{'FAIL' if bad else 'ok  '} #{talk['id']:<2} [{by}] {step['say']}")
                if bad:
                    cards = ", ".join(f"{d['name']} @{d['restaurant_name']} ₹{d['price_inr']}" for d in seen.cards) or "-"
                    print(f"       {'; '.join(bad)}\n       said: {seen.said[:260]}\n       cards: {cards}\n       cart: {_in_cart(seen) or '-'}, orders: {seen.orders}")
    print(f"\n{turns - wrong} of {turns} replies did what was asked, with {requests} model requests.")
    return wrong


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent", choices=["auto", "rules"], default="auto")
    parser.add_argument("--only", default="", help="ids of conversations, such as 3,17")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles may not default to it
    config = load_config()
    models = [] if args.agent == "rules" else model_chain(config)
    print(f"Answered by: {chain_line(config) if models else 'built-in rules, no AI model'}")
    asyncio.run(run({int(i) for i in args.only.split(",") if i}, models, config))


if __name__ == "__main__":
    main()
