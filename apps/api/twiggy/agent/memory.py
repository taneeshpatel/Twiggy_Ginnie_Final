"""What Genie already knows when a message arrives, gathered before the model is asked.

Everything is loaded with one round of parallel reads and sent as a few short
lines (llm.situation), so the model doesn't spend a request on looking it up:
profile, cart, usual dishes, the last order, tastes from earlier chats and the
dishes on the screen (ThreadState.shown).

Only a user's own words get into the lasting part. A model may ask to remember
something, but each word has to be in the message it answers.
"""

import asyncio
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from mcp import Client

from .. import food
from ..food import base_name
from ..injection import scan_description
from ..weather import Weather
from .tools import call_tool

SPICE = ("mild", "medium", "hot")
MAX_WORDS, MAX_CHARS = 3, 30


def _stem(word: str) -> str:
    return word.removesuffix("s")


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.lower())


@dataclass(frozen=True)
class Heart:
    """A favourite dish, or a favourite restaurant when `dish` is empty."""

    restaurant_id: str
    restaurant: str
    dish: str = ""


@dataclass
class Tastes:
    """Likes, dislikes and how spicy. Without the callbacks they last only as long as this object, as in the evals."""

    items: list[dict] = field(default_factory=list)
    save: Callable[[str, str], None] | None = None
    forget: Callable[[str, str], None] | None = None
    # Adds allergies to the profile, where every page and every order checks them: the listed ones, then the others.
    save_allergies: Callable[[list[str], list[str]], None] | None = None
    # Not a taste, but it speaks for a dish in the same way when the user leaves the choice open.
    weather: Weather | None = None
    # Saved with a heart on the website: dishes by name and restaurant, since all sizes share a heart, and restaurants. The latest first.
    hearts: list[Heart] = field(default_factory=list)
    places: list[Heart] = field(default_factory=list)
    # For a dish that no menu in the user's city has: the name of the city.
    missing_from: Callable[[str], str | None] | None = None

    def of(self, kind: str) -> list[str]:
        return [t["value"] for t in self.items if t["kind"] == kind]

    @property
    def spice(self) -> str | None:
        return next(iter(self.of("spice")), None)

    def ruled_out(self, apart: Iterable[str], usuals: Iterable[dict], here: Iterable[str]) -> list[str]:
        """The names behind "apart from my favourites" and the like, as a search leaves them out."""
        dishes, places = [h.dish for h in self.hearts], [h.restaurant for h in self.places]
        names = {"favourites": dishes or places, "places": places, "usual": [base_name(u["name"]) for u in usuals], "here": list(here)}
        return list(dict.fromkeys(name.lower() for what in apart for name in names[what]))

    async def remember(self, kind: str, value: str, said: str) -> str | None:
        """Keeps one taste and returns it as it was kept, or nothing when the user didn't say it."""
        value = " ".join(_words(value))
        if kind == "spice":
            if value not in SPICE:
                return None
        else:
            spoken = {_stem(w) for w in _words(said)}
            if not value or len(value) > MAX_CHARS or len(value.split()) > MAX_WORDS or scan_description(value)[1]:
                return None
            if not all(_stem(w) in spoken for w in value.split()):
                return None
        self.items = [t for t in self.items if not (t["kind"] == "spice" if kind == "spice" else t["kind"] != "spice" and t["value"] == value)]
        self.items.append({"kind": kind, "value": value})
        if self.save:
            await asyncio.to_thread(self.save, kind, value)
        return value

    async def drop(self, value: str) -> str | None:
        """Forgets a like or dislike."""
        value = " ".join(_words(value))
        gone = [t for t in self.items if t["value"] == value]
        self.items = [t for t in self.items if t["value"] != value]
        for t in gone:
            if self.forget:
                await asyncio.to_thread(self.forget, t["kind"], value)
        return value if gone else None

    def disliked(self, dish_name: str) -> bool:
        return any(_names(value, dish_name) for value in self.of("dislike"))

    def liked(self, dish_name: str) -> bool:
        return any(_names(value, dish_name) for value in self.of("like"))

    def hearted(self, dish: dict) -> bool:
        """Whether this dish, in any size, is one of the user's favourites."""
        return any(h.restaurant_id == dish["restaurant_id"] and h.dish == food.base_name(dish["name"]) for h in self.hearts)


def _names(value: str, dish_name: str) -> bool:
    words = {_stem(w) for w in _words(dish_name)}
    return all(_stem(w) in words for w in value.split()) or bool(food.asked_for(value)[0]) and food.match(value, dish_name) > 0


@dataclass
class Recall:
    profile: dict
    cart: dict
    usuals: list[dict] = field(default_factory=list)
    last_order: dict | None = None


async def recall(mcp: Client) -> Recall:
    """Reads what is known about the user. The past is a help, not a must: without it the chat goes on."""
    profile, cart, usuals, orders = await asyncio.gather(
        call_tool(mcp, "get_profile"), call_tool(mcp, "view_cart"), call_tool(mcp, "get_usuals"), call_tool(mcp, "list_orders", {"limit": 1}),
        return_exceptions=True,
    )
    for needed in (profile, cart):
        if isinstance(needed, BaseException):
            raise needed
    return Recall(
        profile["profile"], cart["cart"],
        [] if isinstance(usuals, BaseException) else usuals["usuals"],
        None if isinstance(orders, BaseException) else next(iter(orders["orders"]), None),
    )
