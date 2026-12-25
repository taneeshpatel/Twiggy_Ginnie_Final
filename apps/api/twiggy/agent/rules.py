"""The deterministic turn controller.

Three jobs:
 1. Approvals. A yes or no to a pending preview, cancellation or switch always
    runs here, never through the model. This is the only code in the agent that
    calls place_order and cancel_order.
 2. Closing lines. When a model has understood the message, the preview, order
    status and similar facts are stated from here, without another request.
 3. Emergency fallback. When no AI model answers, it takes the whole turn with
    simple rules over the same MCP tools.

Diet, allergen, cap and closed-restaurant rules are enforced by the server
behind those tools on every write, not by this file.
"""

import asyncio
import re
from collections.abc import AsyncIterator
from datetime import datetime

from mcp import Client

from .. import food
from . import talk
from ..errors import TwiggyError
from ..food import base_name
from ..policy import ALLERGEN_LABEL, DIET_LABEL, HIGH_VALUE_INR, STATUS_LABEL
from ..schemas import DishCard, SessionConstraints
from ..weather import LEFT_OPEN
from ..util import IST, clock, format_inr, utcnow
from .parse import MAX_QUANTITY, PLACES, Intent, NamedItem, all_of_them, as_number, half_yes, match_dish_name, normalise, orders_it, parse, parse_answer, raises_limit, understood, usual_name
from .memory import Heart, Tastes
from .state import DONE, Event, PendingCancel, PendingChoose, PendingPreview, PendingRaise, PendingSuggest, PendingSwitch, ThreadState, notice, say
from .tools import ToolRunner, call_tool, order_progress

Events = AsyncIterator[Event]
BLOCKING = ("ALLERGEN_VIOLATION", "DIET_VIOLATION", "RESTAURANT_CLOSED", "DISH_UNAVAILABLE", "OVER_LIMIT", "TOO_SLOW")


CLOSEST = "Closest that fit you"  # the title above dishes that aren't what was asked for

# Not a meal by themselves. Nobody who asks for "a light dinner" or "something North Indian" means a sweet or a bowl of plain rice.
NOT_A_MEAL = ("jeera rice", "gulab jamun", "rasmalai", "chocolate brownie", "fruit custard", "peanut chikki")


HEARTED = 3  # what a favourite is worth when the user leaves the choice open: more than a better rating or a shorter wait
_ORDERS = re.compile(r"\b(?:order|get|add|bring|send|mangwa\w*|manga\w*|bhej\w*|kar do|de do)\b", re.I)
_EVERY_ONE = re.compile(r"\b(?:all|every|everything|sab|saare|sabhi)\b", re.I)
# Why a favourite isn't offered.
_NOT_NOW = {
    "OTHER_CITY": "not in your city", "DIET": "not in your diet", "ALLERGEN": "with something you avoid", "RESTAURANT_CLOSED": "closed right now", "SOLD_OUT": "sold out",
}


NO_WEATHER = "I can’t see the weather right now, so I went by rating and time."


_BESIDE_IT = re.compile(r"\b(?:also|too|as well|bhi|with (?:it|this|that))\b", re.I)
# "Another" and "also" keep what is in the cart.
MORE = re.compile(r"\b(another|more|extra|again|additional|add|also|too|second|aur ek aur)\b", re.I)


# "The second one", "ok give me the first one please": a dish on the screen, by its place.
_PICK = re.compile(rf"\s*(?:(?:ok|okay|yes|theek hai|haan|i'?ll (?:take|have)|give me|get me|get|take|add|order|i want|no|wait|actually|sorry|fine|sure|then|just|only)[\s,]+)*(?P<many>\d{{1,2}}\s+(?:of\s+)?)?(?:the\s+)?(?P<place>{'|'.join(PLACES)}|last)(?:\s+(?:one|wala|wali|option|dish|item))?(?:\s+(?:please|de do|dedo|dena|do|chahiye|bhej do|kar do|bhai))*\s*[.!]?\s*$", re.I)
_NUMBERED = re.compile(r"\s*(?:(?:the|ok|okay|order|option|number|no\.?|#|add|i want|give me)\s*)*([1-6])\s*(?:please)?\s*[.!]?\s*$", re.I)


def place_of(text: str) -> int | None:
    m = _PICK.match(text)
    return PLACES.get(m["place"].lower(), -1) if m else None


def amount_at(text: str) -> int:
    """"Two of the first one" and the like: how many."""
    m = _PICK.match(text)
    return max(1, min(int(re.sub(r"\D", "", m["many"])), MAX_QUANTITY)) if m and m["many"] else 1


# The half of a message that asks for ideas: "add idli and suggest something new".
_ASKS_FOR_IDEAS = re.compile(
    r"(?:(?:then|also|please|pls|can you|could you|and|aur|phir|now|but|genie)\s+)*(?:(?:suggest|recommend|show|find|dikhao)\b|(?:what|anything|something) (?:else|other|new|different|goes|would go)\b"
    r"|give me (?:some(?:thing)?|any(?:thing)?|other|another|a few) (?:else|other|new|different|suggestions?|options?|ideas?)\b|(?:any|another|some) (?:other )?(?:suggestions?|ideas?)\b|kuch (?:aur|naya|alag)\b|aur (?:kuch|dikhao)\b)", re.I,
)
_BETWEEN = re.compile(r"\s*(?:[,;.&+]|\b(?:and|then|also|aur|phir|plus)\b)(?:\s*(?:[,;.&+]|\b(?:and|then|also|aur|phir|plus)\b))*\s*", re.I)
_DOES = re.compile(r"\W*(?:(?:please|pls|then|also|just|ok|okay)\s+)*(?:add|order|get|take|put|remove|delete|drop|cancel|clear|empty|make|swap|replace|change)\b", re.I)


def two_requests(state: ThreadState, text: str) -> tuple[str, str] | None:
    """What to do with the cart, and what to suggest after it, when one message asks for both. Nothing when code can't tell them apart."""
    for gap in _BETWEEN.finditer(text):
        before, after = _spelled_out(text[:gap.start()].strip()), _spelled_out(text[gap.end():].strip())
        if before and after and _ASKS_FOR_IDEAS.match(after) and _is_change(state, before) and _is_question_for_food(after):
            return before, after
        if before and after and _ASKS_FOR_IDEAS.match(before) and _DOES.match(after) and _is_change(state, after) and _is_question_for_food(before):
            return after, before
    return None


def _spelled_out(text: str) -> str:
    """"Add idli" next to another request means the idli there is, so it is no reason to ask which one."""
    intent = parse(text)
    alone = intent.kind == "order" and len(intent.terms) == 1 and not intent.items and not _ASKS_FOR_IDEAS.match(text)
    name = usual_name(normalise(text)) if alone else None
    return re.sub(rf"\b{re.escape(intent.terms[0])}\b", name, normalise(text), count=1) if name else text


def _is_change(state: ThreadState, text: str) -> bool:
    intent = answer_to(state, text)
    if intent.kind == "confirm":  # a yes to a dish, never to an order: that needs a message of its own
        return isinstance(state.pending, PendingChoose | PendingSuggest)
    if intent.kind in ("remove", "quantity", "swap", "clear", "cart", "track"):
        return True
    named = bool(intent.items) and all(i.name for i in intent.items) and understood(text)
    return intent.kind == "order" and (named or place_of(text) is not None and bool(state.shown)) and "?" not in text


def _is_question_for_food(text: str) -> bool:
    i = parse(text)
    return i.kind == "more" or i.kind == "order" and bool(i.favourite or i.other or i.recommend or i.same_place or i.terms or i.items or i.cuisine or i.meal or i.spice or i.light)


def is_open(text: str, query: str | None = None) -> bool:
    """"Something sweet under 200" leaves the dish open, so the user chooses it. "Masala dosa" doesn't, and "surprise me" hands the choice to Genie.

    `query` is the dish a model read out of the conversation. It counts when the message itself says nothing about food ("yes, that one").
    """
    intent = parse(text)
    names_it = len(intent.items) > 1 or any(i.name for i in intent.items)
    if names_it or intent.surprise:
        return False
    says_food = intent.recommend or intent.prefer or intent.terms or intent.cuisine or intent.meal or intent.light or intent.spice or intent.unwanted
    return bool(says_food) or not match_dish_name((query or "").lower())


def chosen_from(state: ThreadState, text: str) -> tuple[DishCard, int] | None:
    """The dish on the screen that answers "which one would you like?", and how many of it."""
    if not isinstance(state.pending, PendingChoose) or not state.shown:
        return None
    shown, quantity, intent = state.shown, state.pending.quantity, parse(text)
    place = place_of(text)
    if place is None and (m := _NUMBERED.match(text)):
        place = int(m[1]) - 1
    if place is not None:
        return (shown[place], max(quantity, amount_at(text))) if place < len(shown) else None
    if intent.look or intent.unwanted or intent.exclude or intent.max_total or intent.max_eta or intent.kind not in ("order", "quantity", "confirm", "cheaper"):
        return None
    if len(intent.items) == 1 and intent.items[0].name:
        same = [d for d in shown if base_name(d.name) == intent.items[0].name and d.restaurant_name.lower().startswith((intent.restaurant or "").lower())]
        return (same[0], intent.items[0].quantity or intent.quantity or quantity) if same else None
    if (m := re.fullmatch(r"\W*(?:(?:ok|okay|the|yes|i want|give me|get me)\s+)*(regular|large|combo|special|small|medium)(?:\s+(?:one|size|wala))?\W*", text, re.I)) and (
        sized := [d for d in shown if f"({m[1].lower()})" in d.name.lower()]
    ):
        return sized[0], quantity
    if re.search(r"\bnot (?:the )?(?:cheap|fast|quick)", text, re.I):
        return None
    if re.search(r"\b(cheapest|sabse sasta|(?:cheap|cheaper) one)\b", text, re.I):
        return min(shown, key=lambda d: d.price_inr), quantity
    if re.search(r"\b(fastest|quickest)\b", text, re.I):
        return min(shown, key=lambda d: d.eta_minutes), quantity
    there = [d for d in shown if d.restaurant_name.lower() in text.lower()]
    if len(there) == 1:
        return there[0], intent.quantity or quantity
    return (shown[0], quantity) if parse_answer(text, "choose").kind == "confirm" else None


def answer_to(state: ThreadState, text: str) -> Intent:
    pending = state.pending
    if isinstance(pending, PendingRaise) and raises_limit(text, pending.quantity, pending.total_inr):
        return Intent(kind="confirm", max_total=parse(text).max_total)
    if chosen_from(state, text):
        return Intent(kind="confirm")
    if isinstance(pending, PendingPreview) and len(pending.preview.cart.items) == 2:
        text = re.sub(r"\bboth\b", "", text, flags=re.I) if re.search(r"\b(yes|haan|order|place|confirm)\b", text, re.I) else text
    return parse_answer(text, pending and pending.kind, pending.preview.cart.total_inr if isinstance(pending, PendingPreview) else None)


def text_of(intent: Intent) -> str:
    return " ".join([*(i.name or i.words for i in intent.items), *intent.terms])


def is_settled(dishes: list[dict], query: str | None) -> bool:
    """"Idli" names a dish as well as "idli sambar" does, when that is the only idli there is."""
    return bool(query) and len({base_name(d["name"]) for d in dishes}) == 1 and food.match(query, dishes[0]["name"]) == food.NAMED


def varied(dishes: list[dict], query: str | None = None, most: int = 4) -> list[dict]:
    """The best few, each dish once, so four cards are a real choice. Who named a dish gets it from several restaurants."""
    names = {base_name(d["name"]) for d in dishes}
    named = (query or "").strip().lower() in names
    # One kind of dish is left: then the choice is between restaurants, not between the sizes at one of them.
    by = "restaurant_id" if named or len(names) < 2 else "name"
    once: dict[str, dict] = {}
    for d in dishes:
        once.setdefault(base_name(d[by]) if by == "name" else d[by], d)
    # Who named the dish and finds it at one restaurant only does get the sizes to choose from.
    return (dishes if named and len(once) < 2 else list(once.values()))[:most]


def _all_dishes(found: dict) -> list[dict]:
    return [d for r in found.get("results", []) for d in r["matching_dishes"] if d["allowed_for_you"]]


def _arrival(order: dict) -> str:
    return clock(datetime.fromisoformat(order["arrives_by"]))


def untouched_guess(state: ThreadState, cart: dict, text: str) -> dict | None:
    """The cart's only line, if it is Genie's own pick and the new message asks for something else.

    "Something without paneer", then "potato": the first pick makes room without a question. A dish the user named, agreed
    to or changed stays, and so does a dinner when a dessert is asked for next.
    """
    intent, lines = parse(text), cart["items"]
    if not state.guess or len(lines) != 1 or (lines[0]["dish_id"], lines[0]["quantity"]) != tuple(state.guess):
        return None
    if intent.kind != "order" or not intent.food or intent.adds or MORE.search(text) or food.wants_sweet(intent.food) != food.is_sweet(lines[0]["name"]):
        return None
    return lines[0]


def _at(cart: dict, place: int) -> list[dict]:
    """The cart line at a place, as a list of one, or of none when there are fewer."""
    lines = cart["items"]
    return lines[-1:] if place < 0 else lines[place:place + 1]


def here(state: ThreadState, cart: dict) -> list[str]:
    """The restaurant that "not from here" is about: the one on the screen, or the cart's."""
    shown = {d.restaurant_name for d in state.shown}
    return list(shown) if len(shown) == 1 else [cart["restaurant"]["name"]] if cart["items"] else []


def compares(intent: Intent) -> bool:
    """"Anything cheaper?" or "something less spicy", said about the dishes that were just shown."""
    faster = intent.prefer == "speed" and not intent.max_eta
    return intent.kind == "cheaper" or (intent.less_spicy or faster) and not (intent.items or intent.terms or intent.cuisine)


def refines(intent: Intent, wish: str) -> bool:
    """"Under 100" or "less spicy", after a few sweets were shown, still means sweets."""
    if intent.weather:
        return False  # a wish of its own
    says_limit = intent.max_total or intent.max_eta or intent.spice or intent.light or intent.diet or intent.exclude or intent.unwanted or intent.prefer
    other_food = intent.items or intent.terms or intent.cuisine or intent.meal or intent.restaurant or intent.look or intent.favourite
    return intent.kind == "order" and bool(wish and says_limit) and not other_food and not (intent.spice == "hot" and food.wants_sweet(parse(wish).food))


_KNOWN_TALK = set("hungry bhook bhookh lagi starving help order food something anything nice good tasty new comforting comfort want need like please feel".split())


def unknown_word(text: str) -> str | None:
    """The whole message, when it is one word that means nothing here, such as a dish we have never heard of."""
    words = re.findall(r"[^\W\d_]+", text)
    return words[0][:30] if len(words) == 1 and words[0].lower() not in _KNOWN_TALK and not understood(text) else None


def is_guess(text: str) -> bool:
    """Whether a message leaves the choice of the dish to Genie."""
    return not parse(text).items


def options_line(dishes: list[dict], hinglish: bool = False, quantity: int = 1) -> str:
    """The cards show the rest, so the words stay few."""
    top = dishes[0]
    price = format_inr(top["price_inr"]) + (f" each, {format_inr(top['price_inr'] * quantity)} for {quantity}" if quantity > 1 else "")
    if hinglish:
        first = f"{top['name']}, {top['restaurant_name']} se, {price}, {top['eta_minutes']} min, rating {top['rating']}"
        return f"Mujhe ye sabse accha laga: {first}. Kaunsa chahiye?" if len(dishes) > 1 else f"Ek mila: {first}. Add kar doon?"
    if len(dishes) == 1:
        return f"I found one that fits you: {top['name']} from {top['restaurant_name']}, {price}, {top['eta_minutes']} min, rated {top['rating']}. Shall I add it?"
    return f"I’d go for {top['name']} from {top['restaurant_name']}: {price}, {top['eta_minutes']} min, rated {top['rating']}. {other_reason(dishes)}Which one would you like?"


def other_reason(dishes: list[dict]) -> str:
    """What speaks for another card than the first: a clearly lower price, or else a clearly shorter wait."""
    top = dishes[0]
    cheap, quick = min(dishes, key=lambda d: d["price_inr"]), min(dishes, key=lambda d: d["eta_minutes"])
    if cheap["price_inr"] <= 0.8 * top["price_inr"]:
        return f"{cheap['name']} costs less, {format_inr(cheap['price_inr'])}. "
    if quick["eta_minutes"] <= top["eta_minutes"] - 8:
        return f"{quick['name']} is quicker, {quick['eta_minutes']} min. "
    return ""


class RulesAgent:
    def __init__(self, mcp: Client, state: ThreadState, tools: ToolRunner | None = None, tastes: Tastes | None = None):
        self.mcp = mcp
        self.state = state
        self.tools = tools or ToolRunner(mcp)
        self.tastes = tastes or Tastes()
        self.profile: dict = {}
        self.text = ""

    async def turn(self, text: str) -> Events:
        text = food.respell(text)
        intent, self.text = answer_to(self.state, text), text
        # A short yes or no keeps the language of the conversation; a full message sets it.
        if intent.kind not in ("confirm", "decline"):
            self.state.hinglish = intent.hinglish
        elif intent.hinglish:
            self.state.hinglish = True
        try:
            self.profile = (await call_tool(self.mcp, "get_profile"))["profile"]
        except TwiggyError:
            yield say("Please sign in again to keep ordering.")
            yield DONE
            return

        if intent.apart:
            usuals = (await call_tool(self.mcp, "get_usuals"))["usuals"] if "usual" in intent.apart else []
            intent.unwanted += self.tastes.ruled_out(intent.apart, usuals, here(self.state, (await call_tool(self.mcp, "view_cart"))["cart"]))
        self.state.asks_again(intent, text)

        # A pending approval accepts a yes, a no or an edit. Anything else
        # withdraws it, so an old "yes" can never approve a different cart.
        pending, chosen, instead = self.state.pending, chosen_from(self.state, text), False
        self.state.pending = None
        if pending and not chosen and intent.kind == "order" and half_yes(text):
            steps = self._ask_again(pending)
        elif isinstance(pending, PendingChoose) and all_of_them(text):
            steps = self._take_all(pending)
        elif not chosen and not intent.favourite and (steps := await self._talk(text, intent, pending)):
            pass
        elif chosen:
            self.text = pending.wish  # what the dish is for, as when it is chosen without a question
            steps = self.pick(*chosen, replace=pending.fresh)
        elif isinstance(pending, PendingSuggest | PendingChoose | PendingSwitch) and intent.kind == "quantity" and intent.quantity and not intent.items:
            if isinstance(pending, PendingSuggest) and re.match(r"\W*(ok|okay|yes|sure|fine|get|add|order|take|i'?ll take|haan)\b", text, re.I):
                pending.quantity = intent.quantity
                steps = self._confirm(pending)  # "ok get one": into the cart, where the order gets its own question
            else:
                steps = self._how_many(pending, intent.quantity)
        elif isinstance(pending, PendingChoose) and compares(intent):
            wish, self.text = parse(pending.wish), pending.wish
            if intent.kind == "cheaper" or intent.prefer == "speed":
                wish.prefer = intent.prefer or "price"
            else:
                wish.spice = "mild"
            wish.signals += 1
            steps = self._order(wish)
        elif isinstance(pending, PendingPreview) and (change := self._about_one_line(intent, pending)):
            steps = self._with_intent(change)
        elif isinstance(pending, PendingPreview) and self._not_in_it(intent, pending):
            steps = self._answer(self._not_in_it(intent, pending), pending)
        elif isinstance(pending, PendingSuggest | PendingChoose) and self._only_without(intent) and set(intent.unwanted) & {food.meaning_of(w) for w in parse(self.state.wish).terms} and (
            (await call_tool(self.mcp, "view_cart"))["cart"]["items"]
        ):
            steps = self.preview(self._hi_text("Theek hai. ", "Okay, without it. "))  # "no drink then"
        elif pending and intent.kind == "order" and not intent.signals and not (intent.less_spicy or intent.size or intent.same_place) and not intent.items and place_of(text) is None:
            steps = self._ask_again(pending, unclear=True)  # what is on offer stays on offer
        elif isinstance(pending, PendingPreview) and intent.kind == "order" and (at := place_of(text)) is not None and self.state.shown and at < len(self.state.shown):
            dish, lines = self.state.shown[at], pending.preview.cart.items
            if any(i.dish_id == dish.dish_id for i in lines) and not MORE.search(text):
                steps = self.preview()  # that is the one in the cart
            else:
                steps = self.pick(dish, amount_at(text), replace=len(lines) == 1 and not re.search(r"\b(add|also|too|bhi)\b", text, re.I))
        elif isinstance(pending, PendingPreview) and (same := await self._same_within(intent, pending)):
            steps = same  # "rava upma", then "under 300": there may be a cheaper one of the same dish
        elif intent.size and not intent.terms and isinstance(pending, PendingPreview) and len(pending.preview.cart.items) == 1:
            steps = self._resize(intent)
        elif isinstance(pending, PendingPreview) and self._names_it_again(intent, pending):
            steps = self.preview()  # "ok, the manchurian": it is in the cart already
        elif (pending is None or isinstance(pending, PendingSuggest)) and (at := place_of(text)) is not None and self.state.shown and at < len(self.state.shown):
            steps = self.pick(self.state.shown[at], amount_at(text))  # a question came in between
        elif pending is None and orders_it(text):
            steps = self.preview()  # nothing is waiting for a yes, so it is shown first
        elif intent.kind == "confirm" and not intent.with_edit:
            steps = self._raise(pending, intent.max_total) if isinstance(pending, PendingRaise) else self._confirm(pending)
        elif intent.kind == "decline" and isinstance(pending, PendingPreview) and self.state.shown and (at := place_of(text)) is not None and at < len(self.state.shown):
            alone = len(pending.preview.cart.items) == 1  # "no wait, the first one": it takes the place of the only dish
            steps = self.pick(self.state.shown[at], amount_at(text), replace=alone)
        elif intent.kind == "decline":
            steps = self._decline(pending)
        elif intent.kind == "thanks" and isinstance(pending, PendingPreview) and not re.search(r"\b(bye|night)\b", text, re.I):
            steps = self._ask_again(pending)  # "done" may mean yes, so it is asked and not guessed
        else:
            if isinstance(pending, PendingChoose) and refines(intent, pending.wish):
                self.state.clarifying, self.text = parse(pending.wish), pending.wish  # "something sweet", then "under 100"
            instead = isinstance(pending, PendingPreview) and len(pending.preview.cart.items) == 1 and (
                self._only_without(intent) or bool(intent.max_total) or bool(re.search(r"\b(too (?=\w)|(?:instead|lighter|rather)\b)", text, re.I))
            )
            steps = {
                "confirm": self._cheaper, "cheaper": self._cheaper, "track": self.track, "cancel": self.ask_cancel, "cart": lambda: self._show_cart(pending),
                "preview": self.preview, "usual": self.usual, "greeting": self._greet, "help": self._help, "clear": self.clear,
                "thanks": self._thanks, "limits": self._drop_limits, "undo": self._undo, "unsure": self._unsure, "pardon": lambda: self._pardon(pending),
                "more": lambda: self.more(pending),
            }.get(intent.kind, lambda: self._with_intent(intent, isinstance(pending, PendingPreview)))()
        async for event in steps:
            yield event
        if instead and isinstance(self.state.pending, PendingChoose):
            self.state.pending.fresh = True  # "can I get it without potato": what they pick takes the place of the dish with potato
        yield DONE

    def _names_it_again(self, intent: Intent, pending: PendingPreview) -> bool:
        alone = intent.kind == "order" and len(intent.items) == 1 and not intent.quantity and not intent.adds and not MORE.search(self.text)
        return alone and any(base_name(i.name) == intent.items[0].name for i in pending.preview.cart.items) and "?" not in self.text

    def _about_one_line(self, intent: Intent, pending: PendingPreview) -> Intent | None:
        """"No vada" takes the vada out of an order for a dosa and a vada, and "2 dosas actually" is a new amount."""
        lines = pending.preview.cart.items
        if len(lines) > 1 and self._only_without(intent):
            out = [i for i in lines if any(food.match(w, i.name) == food.NAMED for w in intent.unwanted)]
            return Intent(kind="remove", items=[NamedItem(name=base_name(out[0].name), words=out[0].name)]) if len(out) == 1 else None
        words = [w.removesuffix("s") for w in intent.terms]
        if intent.kind != "order" or not intent.quantity or not words or intent.adds or intent.max_total or len(intent.items) > 1 or MORE.search(self.text):
            return None
        same = [i for i in lines if all(w in i.name.lower().split() for w in words)]
        return Intent(kind="quantity", quantity=intent.quantity, terms=[same[0].name.lower()]) if len(same) == 1 else None

    @staticmethod
    def _only_without(intent: Intent) -> bool:
        return bool(intent.unwanted) and not intent.apart and intent.signals <= 1 and not (intent.terms or intent.items) and intent.kind == "order"

    def _not_in_it(self, intent: Intent, pending: PendingPreview) -> str:
        """An answer to "no naan? ok fine" about an order without naan, or to "no onion" about a dish that only has a little."""
        if not self._only_without(intent) or set(intent.unwanted) & set(food.KITCHENS):
            return ""
        if set(intent.unwanted) <= {"onion", "garlic"} and all(i.jain_friendly for i in pending.preview.cart.items):
            return self._hi_text("Restaurant ise Jain batata hai, yaani bina pyaaz aur lehsun ke.", "The restaurant marks it as Jain, which means no onion and no garlic.")
        words, levels = " or ".join(intent.unwanted), [food.match(w, i.name) for i in pending.preview.cart.items for w in intent.unwanted]
        if not any(levels):
            return self._hi_text(f"Ismein {words} nahi hota.", f"There’s usually no {words} in it.")
        if max(levels) > food.HAS_SOME:
            return ""  # "not paneer" about a paneer dish asks for another one
        return f"{self._hi_text(f'Ismein aam taur par {words} hota hai.', f'It’s usually made with some {words}.')} {self._pick_words(talk.KITCHEN_NOTE)}"

    def _with_intent(self, intent: Intent, previewed: bool = False) -> Events:
        if intent.kind == "quantity":
            return self.quantity(intent)
        if intent.kind == "swap":
            return self._swap(intent)
        if intent.kind == "remove":
            return self._remove(intent)
        if intent.kind == "restaurants":
            return self._restaurants(intent)
        if intent.less_spicy and intent.signals <= 1 and (previewed or re.search(r"\b(it|this|that|isko|ise)\b", self.text, re.I)):
            return self._swap(intent)  # "can you make it less spicy"
        if (intent.items or intent.terms) and re.search(r"\b(?:to|in|into) (?:my|the|that) (?:last |current )?order\b", self.text, re.I):
            return self._order_on_its_way(intent)
        return self._order(intent)

    async def _order_on_its_way(self, intent: Intent) -> Events:
        """"Add idli to my order", when that order is with the kitchen: this is another one, and they should know."""
        if not (await call_tool(self.mcp, "view_cart"))["cart"]["items"] and await self._on_its_way():
            yield say("The order you placed can’t be changed, so this is a new one. ")
        async for event in self._order(intent):
            yield event

    # ---------- questions and small talk ----------

    async def _talk(self, text: str, intent: Intent, pending) -> Events | None:
        """Steps for a message that asks or tells something instead of ordering. Nothing when it is about food to order."""
        if isinstance(pending, PendingPreview) and intent.kind == "order" and talk.topped(text):
            return self._answer(self._pick_words(talk.KITCHEN_NOTE), pending)
        if intent.kind in ("confirm", "decline", "quantity", "swap", "cancel") or intent.items and not text.rstrip().endswith("?") and not talk.asks_about(text) and not talk.usual_recipe(text, intent.items[0].name):
            return None
        plain_talk = not intent.terms and not intent.items and not intent.cuisine
        if plain_talk and (words := talk.service(text)):
            return self._answer(self._pick_words(words), pending)
        if intent.weather and intent.kind == "order":
            return None
        if talk.MISTAKE.search(text.lower()) and await self._on_its_way():
            return self.ask_cancel()
        if talk.is_complaint(text) and not (plain_talk and intent.kind == "more"):
            return self._complaint(text)
        if talk.LATE.search(text.lower()) and plain_talk:
            return self.track("Sorry for the wait. ")
        if plain_talk and not intent.meal and (words := talk.chat(text)):
            if isinstance(pending, PendingChoose | PendingSuggest):
                self.state.pending = pending  # the dishes are still on offer
            return self._say(self._pick_words(words))
        if talk.for_kitchen(text) and not ((rest := parse(talk.without_kitchen(text))).terms or rest.items or rest.cuisine) or talk.made_to_order(text) and not intent.items:
            return self._answer(self._pick_words(talk.KITCHEN_NOTE), pending)
        shown = [d.model_dump() for d in self.state.shown]
        cart = (await call_tool(self.mcp, "view_cart"))["cart"]
        if talk.OTHER_PLACE.search(text.lower()) and not intent.items and not intent.terms and not intent.restaurant and (now := cart["items"] or shown):
            here = cart["restaurant"]["restaurant_id"] if cart["items"] else shown[0]["restaurant_id"]
            return self._elsewhere(base_name(now[0]["name"]), here, now[0].get("quantity", 1), len(cart["items"]) == 1, pending)
        if intent.same_place and not intent.restaurant and (place := pending.preview.cart.restaurant.name if isinstance(pending, PendingPreview) and pending.preview.cart.restaurant else shown and shown[0]["restaurant_name"]):
            return self._from_restaurant(place, 1, choose=True)
        if (best := talk.which_one(text, shown)) and not isinstance(pending, PendingPreview):
            return self._recommend(best, pending)
        lines = cart["items"]
        if len(intent.items) == 1 and (name := intent.items[0].name) and (talk.asks_about(text) or talk.usual_recipe(text, name)) and not any(base_name(i["name"]) == name for i in lines):
            return self._about(name, text)
        if not lines and not shown:
            return None
        about = next((d for d in [*lines, *shown] if intent.terms and any(w in d["name"].lower() for w in intent.terms)), None) or (lines or shown)[0]
        about = {**next((d for d in shown if d["dish_id"] == about["dish_id"]), {}), **about}  # a line of the cart has no rating
        if answer := talk.about_dish(text, about):
            return self._answer(answer, pending)
        if not lines and talk.asks_price(text):
            prices = ", ".join(f"{d['name']} {format_inr(d['price_inr'])}" for d in shown[:4])
            return self._answer(f"{prices}. Delivery is free.", pending)
        if lines and talk.asks_price(text):
            return self._answer(f"{format_inr(cart['total_inr'])} in all, and delivery is free.", pending)
        if lines and talk.asks_time(text) and not await self._on_its_way():
            return self._answer(f"About {cart['eta_minutes']} minutes from {cart['restaurant']['name']}, once you order.", pending)
        return None

    def _pick_words(self, words: talk.Words) -> str:
        return words[0] if self.state.hinglish else words[1]

    async def _say(self, text: str) -> Events:
        yield say(text)

    async def _answer(self, text: str, pending) -> Events:
        """Answers, and then takes up again what was waiting for the user. An order gets a new check of its own."""
        if isinstance(pending, PendingPreview):
            # Under the card: above it, the answer would be scrolled out of sight on a phone.
            async for event in self.preview(text + " ", brief=True):
                yield event
            return
        yield say(text)
        if isinstance(pending, PendingChoose | PendingSuggest):
            self.state.pending = pending
            yield self._hi(" Kaunsa chahiye?", " Which one would you like?") if isinstance(pending, PendingChoose) else self._hi(" Add kar doon?", " Shall I add it?")

    async def _about(self, name: str, text: str) -> Events:
        """A question about a dish that isn't in the cart puts nothing there. It is offered, and a yes adds it."""
        sink: dict = {}
        async for event in self.tools.run("search_restaurants", {"query": name, "constraints": self._limits(), "limit": 8}, sink):
            yield event
        found = [d for d in self._ranked(sink, parse(name)) if base_name(d["name"]) == name]
        if not found and await self._not_in_this_city(parse(name)):
            async for event in self._no_match(parse(name), {}, 1):
                yield event
            return
        if not found:
            yield say(await self._why_nothing(parse(name), sink.get("result", {}).get("excluded", {"allergen": 0, "diet": 0, "closed": 0}), 1))
            yield self._hi("Kuch aur dhoond doon?", "What else would you like?")
            return
        self.state.pending = PendingSuggest(dish=found[0], quantity=1)
        yield say(talk.about_named(text, name, found[0]))
        yield self._hi(" Add kar doon?", " Shall I add it?")

    async def _same_within(self, intent: Intent, pending: PendingPreview) -> Events | None:
        """The dish that waits for a yes, from somewhere that keeps to a price named only now."""
        lines, cap = pending.preview.cart.items, intent.max_total
        if len(lines) != 1 or intent.kind != "order" or not cap or intent.signals != 1 or pending.preview.cart.total_inr <= cap:
            return None
        name, quantity = base_name(lines[0].name), lines[0].quantity
        filters = {"query": name, "limit": 8, "constraints": {**self._limits(), "max_total_inr": cap}, "max_price_inr": max(1, cap // quantity)}
        found = [d for d in _all_dishes(await call_tool(self.mcp, "search_restaurants", filters)) if base_name(d["name"]) == name]
        if not found:
            return None
        self.state.absorb(intent, self.profile["diet"])
        return self.pick(DishCard.model_validate(max(found, key=lambda d: d["rating"])), quantity, replace=True)

    async def _resize(self, intent: Intent) -> Events:
        """"Make it combo": the same dish from the same restaurant in another size, or else what sizes there are."""
        cart = (await call_tool(self.mcp, "view_cart"))["cart"]
        line, sink = cart["items"][0], {}
        async for event in self._menu_options(cart["restaurant"]["restaurant_id"], sink):
            yield event
        if f"({intent.size})" in line["name"].lower() and not intent.quantity:
            async for event in self.preview(f"{line['name']} is the {intent.size} one already. ", brief=True):
                yield event
            return
        same = [d for d in sink["options"] if base_name(d["name"]) == base_name(line["name"]) and d["dish_id"] != line["dish_id"]]
        fits = [d for d in same if f"({intent.size})" in d["name"].lower()]
        if not fits:
            others = " or ".join(dict.fromkeys(f"{d['name']} for {format_inr(d['price_inr'])}" for d in same))
            lead = f"{cart['restaurant']['name']} has no {intent.size} {base_name(line['name'])}{f', but it has {others}' if others else ''}. "
            async for event in self.preview(lead, brief=True):
                yield event
            return
        if intent.quantity and intent.quantity != line["quantity"]:
            async for event in self.tools.run("update_cart_item", {"dish_id": line["dish_id"], "quantity": intent.quantity, "constraints": self._limits()}, sink := {}):
                yield event
            if "error" in sink:
                for event in self._explain(sink["error"]):
                    yield event
                return
        async for event in self._replace(line, fits[0], "Changed the size. "):
            yield event

    async def _elsewhere(self, name: str, here: str, quantity: int, fresh: bool, pending) -> Events:
        """"Not this restaurant": the same dish from others, or else other dishes."""
        async for event in self.tools.run("search_restaurants", {"query": name, "constraints": self._limits(), "limit": 8}, sink := {}):
            yield event
        found = [d for d in self._ranked(sink, parse(name)) if base_name(d["name"]) == name and d["restaurant_id"] != here]
        if found:
            self.text = name
            for event in self.offer_choice(varied(found, name), quantity, "", fresh):
                yield event
            return
        yield self._hi(f"{name.capitalize()} abhi kisi aur jagah nahi mil raha. ", f"No other open place near you has {name}. ")
        async for event in self.more(pending):
            yield event

    async def _pardon(self, pending) -> Events:
        """"Say that again": what is waiting for an answer is asked again."""
        if pending:
            async for event in self._ask_again(pending):
                yield event
            return
        yield self._hi("Koi dish, cuisine ya budget batao, main dhoond deta hoon. Order aapke haan ke baad hi hoga.", "Tell me a dish, a cuisine or a budget, and I’ll find food that fits. I only order after your yes.")

    async def _ask_again(self, pending, unclear: bool = False) -> Events:
        """"Ok thanks" or "ok is this good?" while something waits for a yes: nothing happens until the yes is clear."""
        if isinstance(pending, PendingPreview):
            cart = pending.preview.cart  # an "ok" may follow, so they hear what it would order
            what = f"{', '.join(f'{i.quantity} × {i.name}' for i in cart.items)}, {format_inr(cart.total_inr)}. "
            lead = self._hi_text(f"Ye main samajh nahi paaya, isliye kuch nahi badla: {what}", f"I didn’t get that, so nothing has changed: {what}") if unclear else self._hi_text("Abhi order nahi hua. ", "It isn’t ordered yet. ")
            async for event in self.preview(lead, brief=True):
                yield event
            return
        self.state.pending = pending
        if unclear:
            yield self._hi("Ye main samajh nahi paaya. ", "I didn’t get that. ")
        if isinstance(pending, PendingSuggest):
            yield self._hi(f"{pending.dish.name} add kar doon, haan ya nahi?", f"Shall I add {pending.dish.name}, yes or no?")
            return
        if isinstance(pending, PendingChoose):
            yield self._hi("Kaunsa chahiye? Naam bolo, ya “pehla wala”.", "Which one would you like? Say its name, or “the first one”.")
            return
        yield self._hi("Pakka? “Haan” ya “nahi” bolo.", "Just to be sure: is that a yes or a no?")

    async def odd_number(self, number: int, offered: DishCard | None) -> Events:
        """"Yes, order 240", when nothing costs that: the user hears what it does cost, and is asked again."""
        said, pending, shown = format_inr(number), self.state.pending, self.state.shown
        if isinstance(pending, PendingPreview):
            total = format_inr(pending.preview.cart.total_inr)
            async for event in self.preview(self._hi_text(f"Aapne {number} bola, lekin ye order {total} ka hai. ", f"You said {number}, but this order is {total}. "), brief=True):
                yield event
            return
        cap, wish = self.state.constraints.max_total_inr, parse(self.state.wish)
        if cap and wish.max_total == cap and number > cap and not re.search(r"\b(order|yes|haan)\b", self.text, re.I):
            # "Dosa under 100" had no answer, so "ok 300 then" is a new limit for the same wish.
            self.state.pending, self.text = None, self.state.wish.replace(str(cap), str(number))
            async for event in self._order(parse(self.text)):
                yield event
            return
        if offered and not pending:
            pending = PendingSuggest(dish=offered, quantity=1)
        if isinstance(pending, PendingSuggest):
            self.state.pending, dish = pending, pending.dish
            price = format_inr(dish.price_inr * pending.quantity)
            yield self._hi(f"Aapne {number} bola, lekin {dish.name} {price} ka hai. Add kar doon?", f"You said {number}, but {dish.name} is {price}. Shall I add it?")
        elif shown and (not pending or isinstance(pending, PendingChoose)):
            self.state.pending = pending or PendingChoose()
            yield self._hi(f"Inmein se koi {said} ka nahi hai. Kaunsa chahiye?", f"You said {number}, but none of these costs {said}. Which one would you like?")
        else:
            yield self._hi(f"{number} se kya matlab hai? Budget hai toh “{number} tak” bolo, ya dish ka naam batao.", f"I’m not sure what {number} means. If it’s your budget, say “under {number}”, or tell me a dish.")

    async def _how_many(self, pending, quantity: int) -> Events:
        """"Make it 3" about a dish that is offered and not in the cart yet."""
        pending.quantity = quantity
        self.state.pending = pending
        if isinstance(pending, PendingChoose):
            yield self._hi(f"Theek hai, {quantity}. Kaunsa chahiye?", f"Okay, {quantity} of them. Which one would you like?")
            return
        dish = pending.dish.model_dump() if hasattr(pending.dish, "model_dump") else pending.dish
        if isinstance(pending, PendingSwitch):
            yield {"type": "clarify", "question": "Start a new cart?", "options": [f"Yes, switch to {dish['restaurant_name']}", "No, keep my cart"]}
            yield say(f"{quantity} × {dish['name']}: {format_inr(dish['price_inr'] * quantity)}. Shall I clear your cart and start with {'it' if quantity == 1 else 'them'} from {dish['restaurant_name']}?")
            return
        total = f"{quantity} × {dish['name']}: {format_inr(dish['price_inr'] * quantity)}"
        yield self._hi(f"{total}. Add kar doon?", f"{total}. Shall I add {'it' if quantity == 1 else 'them'}?")

    async def _recommend(self, best: tuple[dict, str], pending) -> Events:
        dish, why = best
        self.state.pending = PendingSuggest(dish=dish, quantity=pending.quantity if isinstance(pending, PendingChoose) else 1)
        yield say(f"{dish['name']} from {dish['restaurant_name']} {why}. {format_inr(dish['price_inr'])}, {dish['eta_minutes']} min. {'Add kar doon?' if self.state.hinglish else 'Shall I add it?'}")

    async def _complaint(self, text: str) -> Events:
        latest = await self._latest()
        if latest and latest["status"] not in ("DELIVERED", "CANCELLED") and not talk.REFUND.search(text.lower()):
            async for event in self.track("I’m sorry about that. "):
                yield event
            return
        yield say(self._pick_words(talk.complaint(text, bool(latest) and latest["status"] == "DELIVERED")))

    async def _unsure(self) -> Events:
        cart = (await call_tool(self.mcp, "view_cart"))["cart"]
        if cart["items"]:
            yield {"type": "clarify", "question": "What next?", "options": ["Something else", "Anything cheaper?", "Checkout"]}
            yield self._hi("Koi jaldi nahi, cart yahin hai. Kuch aur dikhaun, ya isse sasta?", "No rush, your cart will wait. Shall I show you something else, or something cheaper?")
            return
        yield {"type": "clarify", "question": "What are you in the mood for?", "options": self._suggestions()}
        yield self._hi("Koi baat nahi. Inmein se kuch pasand aaye toh tap karo.", "No problem. Tap one of these to see a few dishes, or give me just a budget.")

    def ask_back(self) -> list[Event]:
        """The open question, with something to tap."""
        return [
            {"type": "clarify", "question": "What are you in the mood for?", "options": self._suggestions()},
            self._hi("Kya khane ka mann hai? Koi dish, cuisine ya budget batao.", "What are you in the mood for? A dish, a cuisine or a budget is enough."),
        ]

    async def _undo(self) -> Events:
        if not self.state.removed:
            yield say("There’s nothing I can put back. Which dish would you like?")
            return
        (dish_id, quantity), self.state.removed = self.state.removed, None
        sink: dict = {}
        async for event in self.tools.run("add_to_cart", {"dish_id": dish_id, "quantity": quantity, "constraints": self._limits()}, sink):
            yield event
        if "error" in sink:
            for event in self._explain(sink["error"]):
                yield event
            return
        yield {"type": "cart", "cart": sink["result"]["cart"]}
        async for event in self.preview("It’s back. "):
            yield event

    async def both(self, change: str, ideas: str) -> Events:
        """"Add idli to the cart and suggest something new": the cart first, and then the suggestions, with one question at the end."""
        whole, before = self.state.hinglish or parse(f"{change} {ideas}").hinglish, (await call_tool(self.mcp, "view_cart"))["cart"]
        events = [e async for e in self.turn(change) if e != DONE]
        cart, waiting = (await call_tool(self.mcp, "view_cart"))["cart"], self.state.pending
        self.state.hinglish = whole
        changed = self._what_changed(before, cart)
        if waiting and not isinstance(waiting, PendingPreview):
            for event in events:
                yield event
            if isinstance(waiting, PendingSwitch | PendingRaise):
                yield self._hi(" Pehle ye bata do, phir aur dikhata hoon.", " Tell me that first, and then ask me for more ideas.")
            return
        for event in events:
            # The order isn't checked yet: its card would ask for a yes while there is still something to choose.
            if not changed or event["type"] not in ("text", "dishes", "preview", "clarify"):
                yield event
        yield say(f"{changed} " if changed else "\n\n")
        self.state.pending, self.text = None, ideas
        wish = parse(ideas)
        if wish.same_place and not (wish.food or wish.cuisine):
            wish.kind = "more"  # "what else is good with it"
        async for event in self.favourites(wish) if wish.favourite else self._ideas(wish, cart):
            yield event

    def _what_changed(self, before: dict, after: dict) -> str:
        old, new = ({i["dish_id"]: i for i in c["items"]} for c in (before, after))
        count = lambda i: f"{i['quantity']} × {i['name']}" if i["quantity"] > 1 else i["name"]
        added, gone = [count(i) for k, i in new.items() if k not in old], [i["name"] for k, i in old.items() if k not in new]
        other = [count(i) for k, i in new.items() if k in old and i["quantity"] != old[k]["quantity"]]
        parts = []
        if gone:
            parts.append(self._hi_text(f"{', '.join(gone)} hata diya.", f"Removed {', '.join(gone)}."))
        if added:
            parts.append(self._hi_text(f"{', '.join(added)} cart mein daal diya.", f"Added {', '.join(added)} from {after['restaurant']['name']} to your cart."))
        if other:
            parts.append(self._hi_text(f"Ab cart mein {', '.join(other)} hai.", f"Your cart now has {', '.join(other)}."))
        if parts and after["items"]:
            parts.append(self._hi_text(f"Total {format_inr(after['total_inr'])}.", f"That’s {format_inr(after['total_inr'])} so far."))
        return " ".join(parts)

    async def _ideas(self, intent: Intent, cart: dict) -> Events:
        """Suggestions next to what is in the cart. An order holds one restaurant's dishes, so its own menu comes first."""
        elsewhere = self.more(elsewhere=True) if intent.kind == "more" else self._order(intent)
        if not cart["items"]:
            async for event in elsewhere:
                yield event
            return
        # "Under 200" is about the dish they are looking for here, not about the whole cart.
        self.state.absorb(intent.model_copy(update={"max_total": None}), self.profile["diet"])
        limits, place, sink = self._limits(), cart["restaurant"], {}
        async for event in self.tools.run("get_menu", {"restaurant_id": place["restaurant_id"], "constraints": limits}, sink):
            yield event
        left, eta = intent.max_total or limits.get("max_total_inr") and limits["max_total_inr"] - cart["total_inr"], limits.get("max_eta_minutes")
        here = {base_name(i["name"]) for i in cart["items"]}
        fits = [
            d for d in sink.get("result", {}).get("dishes", [])
            if d["allowed_for_you"] and base_name(d["name"]) not in here and (left is None or d["price_inr"] <= left) and (not eta or d["eta_minutes"] <= eta)
            and not self.tastes.disliked(d["name"]) and self._suits(d, intent)
        ]
        if intent.kind == "more" or intent.other:
            fits = [d for d in fits if base_name(d["name"]) not in self.state.tried]
        if fits:
            best = varied(sorted(fits, key=lambda d: -self._score(d, intent, None)))
            they = "These are from {} too, so they can" if len(best) > 1 else "This is from {} too, so it can"
            for event in self.offer_choice(best, 1, self._hi_text(f"Ye bhi {place['name']} se hai, isi order mein aa jayega.", they.format(place["name"]) + " go in the same order.")):
                yield event
            return
        self.state.absorb(intent, self.profile["diet"])
        events = [e async for e in elsewhere]
        others = [d["restaurant_id"] for e in events if e["type"] == "dishes" and e["title"] != CLOSEST for d in e["dishes"]]
        if others and place["restaurant_id"] not in others:
            yield self._hi(f"{place['name']} mein aisa kuch nahi hai, isliye ye alag order hoga. ", f"{place['name']} has nothing {'new' if intent.kind == 'more' else 'like that'}, so this would be a separate order. ")
        for event in events:
            yield event

    def _suits(self, d: dict, intent: Intent) -> bool:
        """Whether a dish from a menu is the kind that was asked for. A search does the same by itself."""
        return (
            food.leaves_out(d, self.state.unwanted)
            and (not intent.food or food.match(intent.food, d["name"], "") > food.HAS_SOME) and (intent.cuisine != "Desserts" or food.is_sweet(d["name"]))
            and (intent.spice != "hot" or d["spice_level"] >= 3) and (intent.spice != "mild" and not intent.light or d["spice_level"] <= 2)
        )

    # ---------- favourites ----------

    async def favourites(self, intent: Intent) -> Events:
        """The dishes or restaurants saved with a heart, as far as they can come now. The user picks, and nothing else is slipped in."""
        if intent.favourite == "change":
            yield self._hi(
                "Favourites main chat se nahi badal sakta. Menu par dish ke paas wala dil dabao, phir wo mujhe yaad rahega.",
                "I can’t change your favourites from the chat. Tap the heart next to a dish on its restaurant’s page, and I’ll know it from then on.",
            )
            return
        again = {n.lower() for h in [*self.tastes.hearts, *self.tastes.places] for n in (h.dish, h.restaurant) if n} - set(intent.unwanted)
        self.state.unwanted = [w for w in self.state.unwanted if w not in again]  # ruled out before, asked for now
        self.state.absorb(intent, self.profile["diet"])
        places = intent.favourite == "place" or not self.tastes.hearts and bool(self.tastes.places)
        saved, quantity = self.tastes.places if places else self.tastes.hearts, intent.quantity or 1
        if not saved:
            what = "restaurant" if intent.favourite == "place" else "dish"
            yield self._hi(
                "Abhi koi favourite save nahi hai. Kisi dish ke paas wala dil dabao, phir main wahi suggest karunga. Tab tak ye dekho. ",
                f"You haven’t saved a favourite {what} yet. Tap the heart on one and I’ll suggest it from then on. Until then: ",
            )
            async for event in self._instead_of_favourites(intent):
                yield event
            return
        fits, missing, other_wish = await self._saved_dishes(saved, intent, quantity)
        if intent.other or intent.kind == "more":
            fits = [d for d in fits if base_name(d["name"]) not in self.state.tried]
        if not fits:
            why = f"None of your favourites {'is like that' if other_wish else 'can come to you'}{': ' + self._left_out(missing) if missing and not other_wish else ''}. This is what else fits you. "
            yield self._hi(f"Aapke favourites mein se abhi {'aisa kuch nahi hai' if other_wish else 'kuch nahi aa sakta'}. Ye dekho. ", why)
            async for event in self._instead_of_favourites(intent):
                yield event
            return

        best = sorted(fits, key=lambda d: -self._score(d, intent, None))
        if places and len({d["restaurant_id"] for d in best}) == 1:
            best = varied(best)
        best = best[:6]
        cart = (await call_tool(self.mcp, "view_cart"))["cart"]
        together = len({d["restaurant_id"] for d in best}) == 1
        note = f"Left out: {self._left_out(missing)}." if missing else ""
        if len(best) == 1 and _ORDERS.search(self.text) and not places:
            if any(i["dish_id"] == best[0]["dish_id"] for i in cart["items"]) and not intent.quantity:
                steps = self.preview("It’s in your cart already. " if not note else f"It’s in your cart already. {note} ")
            else:
                self._accepts_time(DishCard.model_validate(best[0]))
                steps = self._add_and_preview(best[0], quantity, why=" ".join(filter(None, ["It’s one of your favourites.", note])), picked=True)
            async for event in steps:
                yield event
            return
        if not places:
            lead = self._hi_text("Ye aapke favourites hain.", "These are your favourites." if len(best) > 1 else "This is one of your favourites.")
        elif intent.favourite == "place":
            lead = self._hi_text("Ye aapke favourite restaurants se hai.", f"{'These are' if len(best) > 1 else 'This is'} from your favourite restaurant{'' if together else 's'}.")
        else:
            lead = self._hi_text("Aapne dishes nahi, restaurants save kiye hain, to ye wahan se hai.", "You’ve saved restaurants but no dishes yet, so these are from there.")
        offer = self.offer_choice(best, quantity, " ".join(filter(None, [lead, note])))
        if not places and together and len(best) > 1 and _ORDERS.search(self.text) and _EVERY_ONE.search(self.text):
            async for event in self._take_all(self.state.pending):
                yield event
            return
        for event in offer:
            yield event
        if not places and len(best) > 1 and _ORDERS.search(self.text):
            total = format_inr(sum(d["price_inr"] for d in best) * quantity)
            yield self._hi(
                f" Sab chahiye to “sab” bolo, total {total}." if together else " Ek order ek hi restaurant se hota hai.",
                f" Say “all of them” for all {len(best)}, {total} together." if together else " An order holds dishes from one restaurant.",
            )

    async def _saved_dishes(self, saved: list[Heart], intent: Intent, quantity: int) -> tuple[list[dict], list[tuple[str, str]], bool]:
        """The favourites that can come and fit the wish, those that can't come and why, and whether only the wish ruled the rest out."""
        limits = self._limits()
        ids = list(dict.fromkeys(h.restaurant_id for h in saved))[:12]
        menus = await asyncio.gather(*(call_tool(self.mcp, "get_menu", {"restaurant_id": i, "constraints": limits}) for i in ids), return_exceptions=True)
        by_place = {i: m["dishes"] for i, m in zip(ids, menus) if not isinstance(m, BaseException)}
        fits, missing, other_wish = [], [], False
        for heart in saved:
            sizes = [d for d in by_place.get(heart.restaurant_id, []) if not heart.dish or base_name(d["name"]) == heart.dish]
            can_come = [d for d in sizes if d["allowed_for_you"]]
            if not can_come:
                # Only a reason that holds for every dish is the reason why a whole restaurant is left out.
                shared = [r for r in _NOT_NOW if sizes and all(r in d["blocked_reasons"] for d in sizes)] or [r for r in _NOT_NOW if any(r in d["blocked_reasons"] for d in sizes)]
                missing.append((heart.dish.title() or heart.restaurant, _NOT_NOW[shared[0]] if shared else "not on the menu now"))
                continue
            cap, eta = limits.get("max_total_inr"), limits.get("max_eta_minutes")
            left = [d for d in can_come if (not cap or d["price_inr"] * quantity <= cap) and (not eta or d["eta_minutes"] <= eta) and self._suits(d, intent)]
            other_wish |= not left
            if heart.dish and left:
                sized = [d for d in left if intent.size and f"({intent.size})" in d["name"].lower()]
                left = [min(sized or left, key=lambda d: (d["price_inr"], -d["rating"]))]  # the size behind the price on the home page
            fits += left
        return fits, missing, other_wish

    @staticmethod
    def _left_out(missing: list[tuple[str, str]]) -> str:
        """"Rasmalai, Pav Bhaji (not in your city), Rogan Josh (not in your diet)"."""
        by_reason: dict[str, list[str]] = {}
        for name, why in missing:
            by_reason.setdefault(why, []).append(name)
        return ", ".join(f"{', '.join(names[:3])}{f' and {len(names) - 3} more' if len(names) > 3 else ''} ({why})" for why, names in by_reason.items())

    async def _instead_of_favourites(self, intent: Intent) -> Events:
        """The rest of the wish, without the favourites."""
        rest = intent.model_copy(update={"favourite": None, "recommend": True, "signals": max(1, intent.signals)})
        async for event in self._order(rest):
            yield event

    async def _take_all(self, pending: PendingChoose) -> Events:
        """"All of them": every dish on the screen, when one order can hold them."""
        shown = self.state.shown
        if len({d.restaurant_id for d in shown}) != 1:
            self.state.pending = pending
            yield self._hi(
                "Ye alag alag restaurants se hain, aur ek order ek hi restaurant se hota hai. Kaunsa chahiye?",
                "Those come from different restaurants, and an order holds dishes from one. Which one would you like?",
            )
            return
        cart = (await call_tool(self.mcp, "view_cart"))["cart"]["items"]
        there = {i["dish_id"] for i in cart} if not pending.fresh else set()
        if not (shown := [d for d in shown if d.dish_id not in there]):
            async for event in self.preview():
                yield event
            return
        for dish in shown:
            self._accepts_time(dish)
        extras = [NamedItem(name=base_name(d.name), words=d.name, quantity=pending.quantity, dish_id=d.dish_id) for d in shown[1:]]
        async for event in self._add_and_preview(shown[0].model_dump(), pending.quantity, replace=pending.fresh, extras=extras, picked=True):
            yield event

    async def more(self, pending=None, elsewhere: bool = False) -> Events:
        """"None of these": the same wish without the dishes seen so far, or anything else that fits once those run out."""
        asked, intent, seen = self.text, parse(self.state.wish), set(self.state.tried)
        settled = not is_open(self.state.wish) or not self.state.wish
        if settled:  # they turned down a dish they had named, so another kind of food is what they want now
            intent = Intent(meal=intent.meal)
        self.text = "" if settled else self.state.wish
        cart = (await call_tool(self.mcp, "view_cart"))["cart"]
        # The only dish in the cart is the one they just turned down, so the next one takes its place.
        fresh = isinstance(pending, PendingPreview) and len(cart["items"]) == 1
        if cart["items"] and not elsewhere and _BESIDE_IT.search(asked):
            async for event in self._ideas(Intent(kind="more"), cart):
                yield event
            return
        seen |= {base_name(i["name"]) for i in cart["items"]}
        for wish in (intent, Intent(meal=intent.meal)):
            filters = {**self._filters(wish, 1), "limit": 20}
            sink: dict = {}
            async for event in self.tools.run("search_restaurants", filters, sink):
                yield event
            dishes = [d for d in self._ranked(sink, wish) if base_name(d["name"]) not in seen]
            if dishes:
                why = "" if wish is intent else self._hi_text("Us tarah ka aur kuch nahi hai, lekin ye bhi acche hain.", "That was everything like it, so here’s something different.")
                quantity = pending.quantity if isinstance(pending, PendingChoose) else 1
                for event in self.offer_choice(varied(dishes), quantity, why, fresh):
                    yield event
                return
            if settled:
                break
        self.state.tried = []  # asked once more, they start again from the best
        yield say("That’s everything that fits you right now. A higher price or a longer wait would open up more. Which one can change?")

    def _hi(self, hinglish: str, english: str) -> Event:
        return say(hinglish if self.state.hinglish else english)

    def _hi_text(self, hinglish: str, english: str) -> str:
        return hinglish if self.state.hinglish else english

    def _limits(self) -> dict:
        return self.state.constraints.model_dump(exclude_none=True)

    def _accepts_time(self, dish: DishCard) -> None:
        """They said yes to this dish with its time in view, so an earlier time limit no longer stands in its way."""
        self.state.accept_time(dish.eta_minutes)

    async def _greet(self) -> Events:
        name, city = self.profile["name"].split(" ")[0], self.profile["address"]["city"]
        yield say(f"Hi {name}. Tell me what you feel like eating, and any limit on price or time. I’ll find it in {city} and show you the order before anything is placed.")

    async def _help(self) -> Events:
        yield say(
            "Ask for food the way you’d tell a friend: “spicy veg under ₹300 in 30 minutes”, “chicken biryani for two”, “make it two”, “swap it for "
            "something less spicy”, “where’s my order”. I always show the order and wait for your yes before placing it."
        )

    async def _drop_limits(self) -> Events:
        self.state.constraints = self.state.constraints.model_copy(update={"max_total_inr": None, "max_eta_minutes": None})
        yield say("Okay, no price or time limit now. Your diet and allergies still apply. What would you like?")

    async def _thanks(self) -> Events:
        yield self._hi("Koi baat nahi! Kuch aur chahiye toh batao.", "You’re welcome. I’m here if you want anything else.")

    # ---------- finding food ----------

    async def _restaurants(self, intent: Intent) -> Events:
        """"What restaurants do you have?" gets a list, not a dish in the cart."""
        filters: dict = {"constraints": self._limits(), "limit": 8}
        if intent.cuisine:
            filters["cuisine"] = intent.cuisine
        sink: dict = {}
        async for event in self.tools.run("search_restaurants", filters, sink):
            yield event
        found = sink.get("result", {}).get("results", [])
        city = self.profile["address"]["city"]
        if not found:
            yield say(f"I couldn’t find an open {f'{intent.cuisine} ' if intent.cuisine else ''}restaurant in {city} with a dish that fits you.")
            return
        names = "\n".join(f"• {r['restaurant']['name']}, {r['restaurant']['cuisine']}, {r['restaurant']['rating']} ★" for r in found)
        yield say(f"Open now in {city} with dishes that fit you:\n{names}\nName one, or tell me what you feel like eating.")

    def _suggestions(self) -> list[str]:
        hour = utcnow().astimezone(IST).hour
        veg = self.profile["diet"] != "nonveg"
        if hour < 11:
            return ["A quick South Indian breakfast", "Something light under ₹200", "Masala dosa", "Surprise me"]
        if hour < 16:
            return ["Veg thali under ₹300" if veg else "Chicken biryani", "A light, healthy lunch", "Something spicy in 30 min", "Surprise me"]
        if hour < 19:
            return ["Street food snack under ₹150", "Chaat", "Something sweet", "Surprise me"]
        return ["Paneer, nice and spicy" if veg else "Biryani for dinner", "A light dinner under ₹350", "Dessert under ₹150", "Surprise me"]

    def find(self, intent: Intent) -> Events:
        """Orders the best match for a message that a model has already had a look at."""
        self.state.pending = None
        return self._order(intent)

    def _heard(self, intent: Intent) -> Event | None:
        """Says that what they ruled out is left out, and that a repeated wish was misread the first time."""
        sorry = self._hi_text("Sorry, main galat samjha. ", "Sorry, I got that wrong. ") if intent.corrects else ""
        named = {
            "favourites": ("aapke favourites", "your favourites"), "places": ("aapke favourite restaurants", "your favourite restaurants"),
            "usual": ("aapka usual", "your usual"), "here": ("ye restaurant", "that restaurant"),
        }
        what = [named[a] for a in intent.apart] if intent.unwanted else []
        without = self._hi_text(f"{' aur '.join(hi for hi, _ in what)} ke alawa: ", f"Without {' and '.join(en for _, en in what)}: ") if what else ""
        return say(sorry + without) if sorry or without else None

    async def _order(self, intent: Intent) -> Events:
        if self.state.clarifying:
            # Fold the answer into the request we asked about.
            before, self.state.clarifying = self.state.clarifying, None
            answer: dict = {k: v for k, v in intent.model_dump(exclude_defaults=True).items() if v}
            intent = Intent.model_validate({
                **before.model_dump(), **answer, "kind": "order", "signals": before.signals + intent.signals,
                "exclude": list(dict.fromkeys([*before.exclude, *intent.exclude])), "only_allergy": False,
                "other_allergies": list(dict.fromkeys([*before.other_allergies, *intent.other_allergies])), "unwanted": list(dict.fromkeys([*before.unwanted, *intent.unwanted])),
                "favourite": None if intent.apart else before.favourite,
                "restaurant": None if any((before.restaurant or "").lower().startswith(w) for w in intent.unwanted) else intent.restaurant or before.restaurant,
            })
        elif intent.signals == 0 or intent.only_allergy and not re.search(r"\b(what|kya)\b.*\b(have|eat|order|get|kha)", self.text, re.I):
            self.state.absorb(intent, self.profile["diet"])
            if intent.only_allergy:
                # An allergy told after a dish went into the cart: say first that the dish has it.
                sink: dict = {}
                async for event in self._current_cart(sink):
                    yield event
                if issues := [i["message"] for i in sink["cart"].get("issues", []) if i["code"] == "ALLERGEN_VIOLATION"]:
                    said = " ".join(issues)
                    yield self._hi(f"Thanks, ye bata diya to achha kiya. {said} Ye aapke cart mein hai, isliye order nahi hoga. “remove it” ya “swap it for something else” bolo.",
                                   f"Thanks for telling me. {said} It’s in your cart, so I won’t order it. Say “remove it” or “swap it for something else”.")
                    return
            self.state.clarifying = intent
            yield {"type": "clarify", "question": "What are you in the mood for?", "options": self._suggestions()}
            if unknown := unknown_word(self.text):
                yield self._hi(f"“{unknown}” mujhe nahi pata. Koi dish, cuisine ya budget batao.", f"I don’t know “{unknown}”. What are you in the mood for? A dish, a cuisine or a budget is enough.")
                return
            yield self._hi(
                "Bilkul! Kya khane ka mann hai? Koi dish, cuisine ya budget batao, ya neeche se chuno.",
                "Let’s find you something. What are you in the mood for? A dish, a cuisine or a budget is enough, or tap one below.",
            )
            return

        if intent.favourite:
            async for event in self.favourites(intent):
                yield event
            return
        self.state.absorb(intent, self.profile["diet"])
        if left := self._heard(intent):
            yield left
        quantity = intent.quantity or 1
        if intent.restaurant:
            async for event in self._from_restaurant(intent.restaurant, quantity, not intent.surprise and not re.search(r"\b(order|get|add)\b|\bwhatever\b", self.text, re.I)):
                yield event
            return

        named = intent.items[0].name if intent.items else None
        filters = self._filters(intent, quantity)
        sink: dict = {}
        async for event in self.tools.run("search_restaurants", filters, sink):
            yield event
        if "error" in sink:
            yield say("I couldn’t search just now. Please try again in a moment.")
            return
        if (intent.light and not intent.cuisine and "query" not in filters or intent.cuisine == "Healthy" and "cuisine" in filters) and not _all_dishes(sink["result"]):
            # No healthy kitchen fits, but a mild dish elsewhere is light too.
            del filters["cuisine"]
            async for event in self.tools.run("search_restaurants", filters | {"limit": 20}, sink):
                yield event
        dishes, note = self._ranked(sink, intent), ""
        some = [w for w in intent.unwanted if named and w not in food.KITCHENS and food.match(w, named) == food.HAS_SOME]
        if some and not any(base_name(d["name"]) == named for d in dishes):
            # "Masala dosa, no onion", and nobody sells it that way: the dish is wanted, and only the cook can leave the onion out.
            self.state.unwanted = [w for w in self.state.unwanted if w not in some]
            async for event in self.tools.run("search_restaurants", self._filters(intent, quantity), sink):
                yield event
            dishes = self._ranked(sink, intent)
            note = f"{self._hi_text(f'Ismein aam taur par {some[0]} hota hai.', f'It’s usually made with some {some[0]}.')} {self._pick_words(talk.KITCHEN_NOTE)}"
        if not dishes:
            async for event in self._no_match(intent, sink["result"]["excluded"], quantity):
                yield event
            return
        dishes = [d for d in dishes if not self.tastes.disliked(d["name"]) or self.tastes.disliked(text_of(intent))] or dishes
        if intent.other and not named:
            unseen = [d for d in dishes if base_name(d["name"]) not in self.state.tried]
            if not unseen:
                yield self._hi("Is tarah ka sab dikha diya hai, ye rahe phir se. ", "You’ve seen everything like that, so here it is again. ")
            dishes = unseen or dishes
        if intent.look and not intent.weather:
            best = varied(dishes, named, most=6)
            self._note_wish(best)
            yield {"type": "dishes", "title": "Options that fit you", "dishes": best}
            self.state.pending = PendingChoose(quantity=quantity, wish=self.text)
            yield say(options_line(best, self.state.hinglish))
            return
        if is_open(self.text or text_of(intent)) and not intent.surprise and not is_settled(dishes, intent.food):
            for event in self.offer_choice(varied(dishes), quantity, self._weather_words(dishes[0], intent)):
                yield event
            return
        self._note_wish(dishes[:1])
        yield {"type": "dishes", "title": "Good matches", "dishes": varied(dishes, named)}
        async for event in self._add_and_preview(dishes[0], quantity, extras=intent.items[1:], why=note or self._weather_words(dishes[0], intent) or food.why(filters.get("query", ""), dishes[0]["name"])):
            yield event

    def offer_choice(self, dishes: list[dict], quantity: int, why: str = "", fresh: bool = False) -> list[Event]:
        """Nothing goes into the cart until the user has picked one."""
        self._note_wish(dishes)
        self.state.pending = PendingChoose(quantity=quantity, wish=self.text, fresh=fresh)
        if not why and self.tastes.hearted(dishes[0]):
            why = self._hi_text("Aapka ek favourite bhi hai.", "One of your favourites fits.")
        group = self._hi_text(
            " Sabko alag chahiye? Cart mein kuch aate hi “Order with friends” se har koi apna add kar sakta hai.",
            " If everyone wants something different, “Order with friends” on the cart page lets each person add their own.",
        ) if quantity >= 4 else ""
        return [{"type": "dishes", "title": "Pick one", "dishes": dishes}, say(f"{why} {options_line(dishes, self.state.hinglish, quantity)}{group}".strip())]

    def _note_wish(self, dishes: list[dict]) -> None:
        """Remembers what was wished for and shown, so that "what else?" brings something new."""
        if self.text and self.text != self.state.wish:
            self.state.wish = self.text
        self.state.note_shown(base_name(d["name"]) for d in dishes)

    def _filters(self, intent: Intent, quantity: int) -> dict:
        """The search for a wish."""
        limits, named = self._limits(), intent.items[0].name if intent.items else None
        filters: dict = {"constraints": limits, "limit": 8 if named else 20}
        if self.state.unwanted:
            filters["without"] = self.state.unwanted
        if named or intent.food:
            filters["query"] = named or intent.food
        elif intent.cuisine or intent.light and not intent.weather:
            filters["cuisine"] = intent.cuisine or "Healthy"
        if intent.spice == "hot":
            filters["min_spice"] = 3
        if intent.spice == "mild" or intent.light:
            filters["max_spice"] = 2
        if cap := limits.get("max_total_inr"):
            filters["max_price_inr"] = max(1, cap // quantity)
        if limits.get("max_eta_minutes"):
            filters["max_eta_minutes"] = limits["max_eta_minutes"]
        return filters

    def _ranked(self, sink: dict, intent: Intent) -> list[dict]:
        named = intent.items[0].name if intent.items else None
        return sorted(_all_dishes(sink.get("result", {})), key=lambda d: -self._score(d, intent, named) - self._for_weather(d, intent) - HEARTED * self.tastes.hearted(d))

    def _for_weather(self, d: dict, intent: Intent) -> int:
        """What the weather adds to a dish's score. It counts when the user left the choice open, and more when they asked for it."""
        weather, chose = self.tastes.weather, intent.items or intent.cuisine or intent.food not in LEFT_OPEN
        if weather and intent.weather:
            return 4 * weather.suits(d["name"], asked=True)
        return int(bool(weather) and not chose and weather.suits(d["name"]))

    def _weather_words(self, top: dict, intent: Intent) -> str:
        """What the weather has to do with the first dish. Nothing when it has nothing to do with it and nobody asked."""
        weather = self.tastes.weather
        if intent.weather:
            return weather.answer(top["name"]) if weather else NO_WEATHER
        return weather.because() if weather and self._for_weather(top, intent) else ""

    @staticmethod
    def _score(d: dict, intent: Intent, named: str | None) -> float:
        score = d["rating"] * 2 - d["eta_minutes"] / 20
        # The dish the user named beats anything rating or speed can say.
        if named and base_name(d["name"]) == named:
            score += 100
        if intent.size and f"({intent.size})" in d["name"].lower():
            score += 20
        if intent.food:
            level = food.match(intent.food, d["name"], intent.cuisine or "")
            score += 50 * (level > food.HAS_SOME) + 2 * (level == food.NAMED)
        if not named and not intent.food and intent.cuisine != "Desserts" and base_name(d["name"]) in NOT_A_MEAL:
            score -= 3
        if not named and not intent.food and not intent.cuisine:
            score += food.suits_meal(d["name"], intent.meal)
        if intent.prefer:
            score -= d["price_inr"] / 10 if intent.prefer == "price" else d["eta_minutes"]
        if intent.spice == "hot":
            score += d["spice_level"] * 0.4
        if intent.spice == "mild" or intent.light:
            score -= d["spice_level"] * 0.3
        if intent.light:
            score += food.lightness(d["name"]) - d["price_inr"] / 400
        return score

    async def _from_restaurant(self, name: str, quantity: int, choose: bool = False) -> Events:
        limits, sink = self._limits(), {}
        async for event in self.tools.run("search_restaurants", {"query": name, "constraints": limits, "limit": 5}, sink):
            yield event
        found = sink.get("result", {}).get("results", [])
        match = next((r["restaurant"] for r in found if r["restaurant"]["name"].lower() == name.lower()), None)
        if not match:
            closed = sink.get("result", {}).get("excluded", {}).get("closed")
            if closed:
                yield say(f"{name} looks closed right now, so it can’t take orders. ")
            else:
                yield say(f"I couldn’t find a restaurant called “{name}” in {self.profile['address']['city']}, so I won’t guess. ")
            sink = {}
            async for event in self.tools.run("search_restaurants", {"constraints": limits, "limit": 4, "min_rating": 4.3}, sink):
                yield event
            picks = [r["matching_dishes"][0] for r in sink.get("result", {}).get("results", [])]
            if picks:
                yield {"type": "dishes", "title": "Well rated near you", "dishes": picks}
                yield say("Here are some well-rated places that fit your profile. Tap one to add it, or tell me the restaurant name again.")
            return
        sink = {}
        async for event in self.tools.run("get_menu", {"restaurant_id": match["restaurant_id"], "constraints": limits}, sink):
            yield event
        cap = limits.get("max_total_inr")
        eta = limits.get("max_eta_minutes")
        allowed = [
            d for d in sink.get("result", {}).get("dishes", [])
            if d["allowed_for_you"] and (not cap or d["price_inr"] * quantity <= cap) and (not eta or d["eta_minutes"] <= eta) and food.leaves_out(d, self.state.unwanted)
        ]
        if not allowed:
            yield say(f"Nothing on {match['name']}’s menu fits your diet, allergies and limits, so I haven’t added anything.")
            return
        # "Dal makhani from Tadka Express 33" is about that dish. The restaurant's own name says nothing about food: Dosa Cafe 21 has no dosa.
        wish = parse(re.sub(re.escape(name), " ", self.text, flags=re.I))
        if wish.food:
            asked = [d for d in allowed if self._suits(d, wish)]
            if asked and wish.items and wish.items[0].name and len(wish.items) == 1 and not wish.look:
                async for event in self._add_and_preview(max(asked, key=lambda d: d["rating"]), quantity, picked=True):
                    yield event
                return
            if not asked:
                yield self._hi(f"{match['name']} mein abhi aapke liye {wish.food} nahi hai. ", f"{match['name']} has no {wish.food} for you right now. ")
            allowed, choose = asked or allowed, True
        if choose and (cart := (await call_tool(self.mcp, "view_cart"))["cart"]["items"]):
            allowed = [d for d in allowed if base_name(d["name"]) not in {base_name(i["name"]) for i in cart}] or allowed
        if choose:  # "What's good at Sweet Corner 85?"
            for event in self.offer_choice(varied(sorted(allowed, key=lambda d: (base_name(d["name"]) in NOT_A_MEAL, -d["rating"]))), quantity):
                yield event
            return
        # "Whatever they recommend" means our ranking, never the restaurant's own text.
        async for event in self._add_and_preview(max(allowed, key=lambda d: d["rating"]), quantity):
            yield event

    async def _no_match(self, intent: Intent, excluded: dict, quantity: int) -> Events:
        limits = self._limits()
        cap = limits.get("max_total_inr")
        missing = await self._not_in_this_city(intent)
        if not missing:
            yield say(await self._why_nothing(intent, excluded, quantity))

        # Offer the closest safe alternative instead of a dead end: the same type of
        # dish, then the same cuisine, then anything well rated. Price caps still apply.
        relaxed = {k: v for k, v in limits.items() if k != "max_eta_minutes"}
        common: dict = {"constraints": relaxed, "limit": 20, "max_price_inr": max(1, cap // quantity) if cap else None}
        attempts = []
        if self.state.unwanted:
            common["without"] = self.state.unwanted
        attempts += [{"query": q} for q in food.closest(intent.food)]
        if intent.cuisine:
            attempts.append({"cuisine": intent.cuisine})
        attempts.append({"min_rating": 4})
        dishes: list[dict] = []
        for n, attempt in enumerate(attempts, 1):  # noqa: B007  (which attempt found something is read after the loop)
            sink: dict = {}
            async for event in self.tools.run("search_restaurants", {**common, **attempt}, sink):
                yield event
            sweet = intent.cuisine == "Desserts" or food.wants_sweet(intent.food)
            dishes = sorted(_all_dishes(sink.get("result", {})), key=lambda d: (not sweet and base_name(d["name"]) in NOT_A_MEAL, -d["rating"] * 2 + d["eta_minutes"] / 20 - food.suits_meal(d["name"], intent.meal)))
            if dishes:
                break
        if not dishes:
            if missing:
                yield say(f"{missing}. ")
            yield say("Nothing else fits your limits either. Give me a higher price or a longer wait, and I’ll look again.")
            return
        dishes = varied(dishes)
        self._note_wish(dishes)
        if missing:
            these = len(dishes) > 1
            yield self._hi(f"{missing}, lekin ye mil sakta hai: ", f"{missing}, but you can have {'these' if these else 'this'}: ")
            self.state.pending = PendingChoose(quantity=quantity, wish=self.text) if these else PendingSuggest(dish=dishes[0], quantity=quantity)
            yield {"type": "dishes", "title": CLOSEST, "dishes": dishes}
            yield say(options_line(dishes, self.state.hinglish, quantity))
            return
        top = dishes[0]
        self.state.pending = PendingSuggest(dish=top, quantity=quantity)
        yield {"type": "dishes", "title": "Safe alternatives", "dishes": dishes}
        # The last attempt was for anything that fits, so it isn't called close.
        facts = f"{top['name']} from {top['restaurant_name']}, {format_inr(top['price_inr'])}, about {top['eta_minutes']} min"
        far = n == len(attempts)
        yield self._hi(
            f"{'Iske badle' if far else 'Isse milta-julta'} {facts} hai. Ye chalega?",
            f"Something else that’s good right now: {facts}. Want that one?" if far else f"The closest I have is {facts}. Want that one?",
        )

    async def _not_in_this_city(self, intent: Intent) -> str:
        """That no menu in the city has the dish, or nothing. "Right now" would sound as if it came back later."""
        dish, wish = intent.items[0].name if intent.items else intent.food, self._wish_words(intent)
        if not dish or not self.tastes.missing_from or re.search(r" (?:and|or) ", wish):
            return ""
        city = await asyncio.to_thread(self.tastes.missing_from, dish)
        many = wish.endswith("s") and not wish.endswith("ss")
        return city and self._hi_text(f"{city} mein {wish} nahi milta", f"{wish[0].upper()}{wish[1:]} {'aren’t' if many else 'isn’t'} available in {city}") or ""

    def _wish_words(self, intent: Intent) -> str:
        """What they asked for, in their words."""
        wish = ((intent.items[0].name if intent.items else None) or intent.food or "").replace("soupy", "soup")
        for a, b in re.findall(r"([^\W\d_]+) (?:and|aur|with|&) (?:(?:\d+|a|an|one|two|three|four|five|six|ek|do|teen|char) )?(?=([^\W\d_]+))", self.text.lower()):
            wish = wish.replace(f"{a} {b}", f"{a} and {b}")  # "samosa and chai" are two things, "chicken biryani" is one
        wish = wish or (f"{intent.cuisine} food" if intent.cuisine else "")
        return "drinks" if wish == "drink" else wish

    async def _why_nothing(self, intent: Intent, excluded: dict, quantity: int) -> str:
        """Why a wish can't be met, in one sentence."""
        limits = self._limits()
        cap, eta = limits.get("max_total_inr"), limits.get("max_eta_minutes")
        wish = self._wish_words(intent)
        reasons = []
        if not wish:  # nothing in particular was asked for, so only the price and the time stand in the way
            excluded = {**excluded, "allergen": 0, "diet": 0, "closed": 0}
        if excluded["allergen"]:
            avoid = dict.fromkeys([*self.profile["allergens"], *limits.get("exclude_allergens", [])])
            other = dict.fromkeys([*self.profile["other_allergies"], *limits.get("other_allergies", [])])
            why = [f"lists {' or '.join(ALLERGEN_LABEL[a].lower() for a in avoid)}"] if avoid else []
            why += [f"is usually made with {' or '.join(other)}"] if other else []
            because = "you’re allergic to that" if self.profile["allergens"] or self.profile["other_allergies"] else "you asked for food without it"
            reasons.append(f"every match {' or '.join(why)}, and {because}")
        if excluded["diet"]:
            reasons.append(f"it isn’t {DIET_LABEL[limits.get('diet', self.profile['diet'])].lower()}")
        if excluded["closed"] and not reasons and not (cap or eta):
            reasons.append("the places that make it are closed")
        if reasons:
            return f"I can’t order {wish or 'that'} for you: {', and '.join(reasons)}. "
        if cap or eta:
            # Without the price and time limits there may be one, and knowing its price helps to decide.
            loose = {k: v for k, v in self._filters(intent, quantity).items() if k not in ("max_price_inr", "max_eta_minutes")}
            loose["constraints"] = {k: v for k, v in limits.items() if k not in ("max_total_inr", "max_eta_minutes")}
            found = _all_dishes(await call_tool(self.mcp, "search_restaurants", loose))
            stated = " and ".join([*([f"under {format_inr(cap)}{f' for {quantity}' if quantity > 1 else ''}"] if cap else []), *([f"within {eta} minutes"] if eta else [])])
            if found:
                least = min(d["price_inr"] for d in found) * quantity
                over = f"it starts at {format_inr(least)}{f' for {quantity}' if quantity > 1 else ''}" if cap and least > cap else f"the quickest takes {min(d['eta_minutes'] for d in found)} minutes"
                return f"There’s no {wish or 'dish'} {stated} near you: {over}. "
            return f"No open place near you has {wish} available right now, at any price. " if wish else f"Nothing near you fits {stated}. "
        return self._hi_text(f"Abhi aas paas {wish or 'ye'} nahi mil raha. ", f"No open place near you has {wish or 'that'} right now. ")

    # ---------- cart ----------

    async def _add_and_preview(self, dish: dict, quantity: int, replace: bool = False, extras: list[NamedItem] | None = None, why: str = "", picked: bool = False) -> Events:
        extras = extras or []
        if not replace:
            sink: dict = {}
            async for event in self.tools.run("view_cart", {}, sink):
                yield event
            cart = sink.get("result", {}).get("cart")
            if cart and (old := untouched_guess(self.state, cart, self.text)):
                async for event in self.tools.run("update_cart_item", {"dish_id": old["dish_id"], "quantity": 0}, sink):
                    yield event
                cart = sink["result"]["cart"]
            if cart and not cart["items"] and self.text and not picked and is_guess(self.text):
                self.state.guess = dish["dish_id"], quantity
            if cart and cart["items"] and cart["restaurant"]["restaurant_id"] != dish["restaurant_id"]:
                current, new = cart["restaurant"]["name"], dish["restaurant_name"]
                self.state.pending = PendingSwitch(dish=dish, quantity=quantity, extras=extras)
                yield {"type": "clarify", "question": "Start a new cart?", "options": [f"Yes, switch to {new}", "No, keep my cart"]}
                names = " and ".join([dish["name"], *(e.name.title() if e.name else e.words for e in extras)])
                yield say(f"Your cart has items from {current}. Orders come from one restaurant at a time. Shall I clear it and start with {names} from {new}?")
                return
        sink = {}
        args = {"dish_id": dish["dish_id"], "quantity": quantity, "constraints": self._limits(), "replace_restaurant": replace or None}
        async for event in self.tools.run("add_to_cart", args, sink):
            yield event
        if "error" in sink:
            cap = self.state.constraints.max_total_inr
            if sink["error"].code == "OVER_LIMIT" and cap and not replace:
                async for event in self.ask_to_raise(cart, dish, quantity, adds=True):
                    yield event
                return
            for event in self._explain(sink["error"]):
                yield event
            return
        yield {"type": "cart", "cart": sink["result"]["cart"]}
        notes: list[str] = []
        async for event in self._add_extras(dish, extras, notes):
            yield event
        async for event in self.preview("".join(f"{n} " for n in notes), why):
            yield event

    async def _add_extras(self, main: dict, extras: list[NamedItem], notes: list[str]) -> Events:
        """Adds the other dishes named in the message from the same restaurant, and says plainly which it couldn't."""
        if not extras:
            return
        sink: dict = {}
        async for event in self.tools.run("get_menu", {"restaurant_id": main["restaurant_id"], "constraints": self._limits()}, sink):
            yield event
        menu = sink.get("result", {}).get("dishes", [])
        for extra in extras:
            options = [d for d in menu if (d["dish_id"] == extra.dish_id if extra.dish_id else extra.name and base_name(d["name"]) == extra.name)]
            allowed = sorted((d for d in options if d["allowed_for_you"]), key=lambda d: (-d["rating"], d["price_inr"]))
            if not allowed:
                notes.append(
                    f"{options[0]['name']} doesn’t fit your profile, so I left it out." if options
                    else f"{main['restaurant_name']} doesn’t have {extra.name or extra.words}, so I left it out."
                )
                continue
            sink = {}
            args = {"dish_id": allowed[0]["dish_id"], "quantity": extra.quantity or 1, "constraints": self._limits()}
            async for event in self.tools.run("add_to_cart", args, sink):
                yield event
            if "error" in sink:
                notes.append(f"I couldn’t add {allowed[0]['name']}: {sink['error'].message}")
            else:
                yield {"type": "cart", "cart": sink["result"]["cart"]}

    async def pick(self, dish: DishCard, quantity: int = 1, replace: bool = False) -> Events:
        """A dish from the last card, chosen by its place in it."""
        self.state.pending = None
        self._accepts_time(dish)
        cart = (await call_tool(self.mcp, "view_cart"))["cart"] if replace else None
        if cart and cart["items"] and cart["restaurant"]["restaurant_id"] == dish.restaurant_id:
            # Starting anew with the same restaurant: only another restaurant's dish pushes the old ones out by itself.
            async for event in self.tools.run("clear_cart", {}, {}):
                yield event
        async for event in self._add_and_preview(dish.model_dump(), quantity, replace, picked=True):
            yield event

    async def preview(self, lead: str = "", why: str = "", brief: bool = False) -> Events:
        """Shows the order for a yes. `brief` says only `lead`, not the order's facts, for when they were told a moment ago."""
        sink: dict = {}
        async for event in self.tools.run("preview_order", {"constraints": self._limits()}, sink):
            yield event
        if "error" in sink:
            if brief:
                yield say(lead)
            if sink["error"].code == "CART_EMPTY":
                yield self._hi("Cart khaali hai. Kya chahiye?", "Your cart is empty, so there’s nothing to order yet. What would you like?")
                return
            if sink["error"].code == "OVER_LIMIT" and self.state.constraints.max_total_inr:
                async for event in self._cart_over_limit():
                    yield event
                return
            for event in self._explain(sink["error"]):
                yield event
            return
        p = sink["result"]["preview"]
        self.state.limits_used = True
        self.state.pending = PendingPreview(preview=p, approvals=0)
        yield {"type": "preview", "preview": p}
        cart = p["cart"]
        items = ", ".join(f"{i['quantity']} × {i['name']}" if i["quantity"] > 1 else i["name"] for i in cart["items"])
        spice = ""
        if len(cart["items"]) == 1:
            level = cart["items"][0]["spice_level"]
            spice = f", {'hot' if level >= 4 else 'medium' if level >= 3 else 'mild'} spice" if level else ", not spicy"
        if brief:
            yield say(lead)
        else:
            yield say(f"{lead}{items} from {cart['restaurant']['name']}{spice}. {format_inr(cart['total_inr'])}, about {cart['eta_minutes']} min. {f'{why} ' if why else ''}")
        if p["approvals_required"] == 2:
            high, usual = format_inr(HIGH_VALUE_INR), format_inr(self.profile["budget_inr"])
            if cart["total_inr"] > HIGH_VALUE_INR:
                yield self._hi(f"Ye {high} se upar hai, isliye do baar confirm karna hoga. ", f"That’s above {high}, so I’ll ask you to confirm twice. ")
            else:
                yield self._hi(f"Ye aapke usual {usual} budget se zyada hai, isliye do baar confirm karna hoga. ", f"It’s over your usual {usual} budget, so I’ll ask you to confirm twice. ")
        elif p["over_budget"]:
            budget = format_inr(self.profile["budget_inr"])
            yield self._hi(f"Ye aapke usual {budget} budget se zyada hai. ", f"It’s over your usual {budget} budget. ")
        yield self._hi("Order kar doon?", "Shall I place it?")

    async def _current_cart(self, sink: dict) -> Events:
        async for event in self.tools.run("view_cart", {}, sink):
            yield event
        sink["cart"] = sink.get("result", {}).get("cart") or {"items": []}

    async def _show_cart(self, pending=None) -> Events:
        sink: dict = {}
        async for event in self._current_cart(sink):
            yield event
        cart = sink["cart"]
        if not cart["items"]:
            yield say("Your cart is empty.")
            return
        n = len(cart["items"])
        yield {"type": "cart", "cart": cart}
        what = f"{n} item{'s' if n > 1 else ''} from {cart['restaurant']['name']}, {format_inr(cart['total_inr'])}. "
        if isinstance(pending, PendingPreview):  # looking at the cart is no reason to lose the order that was waiting for a yes
            async for event in self.preview(what, brief=True):
                yield event
            return
        yield say(f"{what}Say “checkout” when you’re ready.")

    # ---------- edits ----------

    async def _remove(self, intent: Intent) -> Events:
        sink: dict = {}
        async for event in self._current_cart(sink):
            yield event
        cart = sink["cart"]
        if not cart["items"]:
            if re.search(r"\bcancel\b", self.text, re.I):  # the dish is in an order that was placed
                async for event in self.ask_cancel():
                    yield event
                return
            yield say("Your cart is already empty.")
            return
        names = [i.name for i in intent.items if i.name]
        words = [i.words for i in intent.items if not i.name] or intent.terms
        words = [w for phrase in words for w in phrase.split(" ") if w not in ("it", "that", "this", "them", "those", "these")]
        targets = [i for i in cart["items"] if base_name(i["name"]) in names] or [
            i for i in cart["items"] if not names and any(w.removesuffix("s") in i["name"].lower() for w in words)
        ]
        if intent.place is not None:
            targets = _at(cart, intent.place)
            if not targets:
                yield {"type": "cart", "cart": cart}
                n = len(cart["items"])
                yield say(f"There {'is only 1 dish' if n == 1 else f'are only {n} dishes'} in your cart, so I haven’t changed anything.")
                return
        elif not targets and (names or words):
            yield {"type": "cart", "cart": cart}
            wanted = names[0] if names else " ".join(words)
            yield say(f"There’s no {wanted} in your cart, so I haven’t changed anything.")
            return
        if not targets and len(cart["items"]) == 1:
            targets = cart["items"]
        if len(targets) != 1:
            yield {"type": "clarify", "question": "Remove which dish?", "options": [f"Remove the {i['name']}" for i in targets or cart["items"]]}
            yield say("Which one should I take out?")
            return
        fewer = re.search(r"\b(?:remove|delete|take (?:out|off)|hata\w*) (\d{1,2}|one|two|three|ek)\b", self.text.lower())
        out = as_number(fewer[1]) if fewer and intent.place is None else None
        left = max(0, targets[0]["quantity"] - out) if out else 0  # "remove one dosa" of three leaves two
        sink = {}
        async for event in self.tools.run("update_cart_item", {"dish_id": targets[0]["dish_id"], "quantity": left}, sink):
            yield event
        if "error" in sink:
            for event in self._explain(sink["error"]):
                yield event
            return
        if left:
            yield {"type": "cart", "cart": sink["result"]["cart"]}
            async for event in self.preview(f"Removed {out}. "):
                yield event
            return
        self.state.removed = targets[0]["dish_id"], targets[0]["quantity"]
        yield {"type": "cart", "cart": sink["result"]["cart"]}
        if not sink["result"]["cart"]["items"]:
            yield self._hi(f"{targets[0]['name']} hata diya. Cart ab khaali hai. Iske badle kya chahiye?", f"Removed {targets[0]['name']}. Your cart is empty now. What would you like instead?")
            return
        async for event in self.preview(f"Removed {targets[0]['name']}. "):
            yield event

    async def clear(self) -> Events:
        sink: dict = {}
        async for event in self.tools.run("clear_cart", {}, sink):
            yield event
        if "error" in sink:
            for event in self._explain(sink["error"]):
                yield event
            return
        yield {"type": "cart", "cart": sink["result"]["cart"]}
        yield say("Done, your cart is empty. What would you like?")

    async def quantity(self, intent: Intent) -> Events:
        sink: dict = {}
        async for event in self._current_cart(sink):
            yield event
        cart = sink["cart"]
        if not cart["items"] and intent.terms:  # "just one vada"
            async for event in self._order(intent.model_copy(update={"kind": "order"})):
                yield event
            return
        if not cart["items"]:
            yield {"type": "clarify", "question": "What would you like?", "options": self._suggestions()[:3]}
            yield say(f"Your cart is empty, so I’m not sure what to make {intent.quantity or 'more'}. What would you like?")
            return
        if intent.each and len(cart["items"]) > 1:
            for line in cart["items"]:
                async for event in self.tools.run("update_cart_item", {"dish_id": line["dish_id"], "quantity": intent.quantity, "constraints": self._limits()}, sink := {}):
                    yield event
                if "error" in sink:
                    for event in self._explain(sink["error"]):
                        yield event
                    return
            yield {"type": "cart", "cart": sink["result"]["cart"]}
            async for event in self.preview("Updated. "):
                yield event
            return
        target = self._target(cart, intent)
        if target and not (intent.quantity or intent.change or re.search(r"\b(more|another|again|double|aur)\b", self.text, re.I)):
            async for event in self.preview(self._hi_text("Kitne chahiye? ", "How many would you like? Say, for example, “make it two”. "), brief=True):
                yield event
            return
        if not target:
            yield {"type": "clarify", "question": "Which dish?", "options": [f"Make the {i['name']} {intent.quantity or 'more'}" for i in cart["items"]]}
            yield say("You have a few dishes in the cart. Which one should I change?")
            return
        if intent.change and target["quantity"] + intent.change <= 0:
            async for event in self._remove(Intent(kind="remove")):
                yield event
            return
        quantity = intent.quantity or (target["quantity"] + intent.change if intent.change else target["quantity"] * 2 if re.match(r"\W*double\b", self.text, re.I) else target["quantity"] + 1)
        sink = {}
        async for event in self.tools.run("update_cart_item", {"dish_id": target["dish_id"], "quantity": quantity, "constraints": self._limits()}, sink):
            yield event
        error = sink.get("error")
        if error and error.code == "OVER_LIMIT":
            async for event in self.ask_to_raise(cart, target, quantity):
                yield event
        elif error:
            for event in self._explain(error):
                yield event
        else:
            yield {"type": "cart", "cart": sink["result"]["cart"]}
            async for event in self.preview("Updated. "):
                yield event

    @staticmethod
    def _target(cart: dict, intent: Intent) -> dict | None:
        """The cart line the message is about."""
        if intent.place is not None:
            return next(iter(_at(cart, intent.place)), None)
        named = next((i for i in cart["items"] if any(t in i["name"].lower() for t in intent.terms)), None)
        return named or (cart["items"][0] if len(cart["items"]) == 1 and (intent.kind == "quantity" or not intent.terms) else None)

    async def _menu_options(self, restaurant_id: str, sink: dict) -> Events:
        args = {"restaurant_id": restaurant_id, "constraints": self._limits()}
        async for event in self.tools.run("get_menu", args, sink):
            yield event
        eta = self.state.constraints.max_eta_minutes
        sink["options"] = [d for d in sink.get("result", {}).get("dishes", []) if d["allowed_for_you"] and (not eta or d["eta_minutes"] <= eta)]

    async def ask_to_raise(self, cart: dict, dish: dict, quantity: int, adds: bool = False) -> Events:
        """More than the user's own limit allows. Nothing changes until they say yes to the new total, or pick something that fits."""
        cap, unit = self.state.constraints.max_total_inr, dish["price_inr"] if adds else dish["unit_price_inr"]
        others = cart["total_inr"] - (0 if adds else dish["line_total_inr"])
        total = others + unit * quantity
        if not cap or total <= cap:  # the limit wasn't the user's own words, so there is nothing of theirs to raise
            yield say("That goes over the price limit, so your cart is unchanged.")
            return
        sink: dict = {}
        async for event in self._menu_options(dish["restaurant_id"] if adds else cart["restaurant"]["restaurant_id"], sink):
            yield event
        fitting = sorted((d for d in sink["options"] if d["dish_id"] != dish["dish_id"] and others + d["price_inr"] * quantity <= cap), key=lambda d: -d["rating"])
        if fitting:
            yield {"type": "dishes", "title": f"{f'{quantity} of these stay' if quantity > 1 else 'These stay'} within {format_inr(cap)}", "dishes": varied(fitting, most=3)}
        self.state.pending = PendingRaise(dish_id=dish["dish_id"], name=dish["name"], quantity=quantity, adds=adds, total_inr=total)
        what = f"{quantity} × {dish['name']}" if quantity > 1 else dish["name"]
        would = f"{what} would be {format_inr(total)}" if not others else f"With {what}, your order would be {format_inr(total)}"
        kept = "so I haven’t added it yet" if adds else f"so I kept it at {dish['quantity']}"
        no = "No, leave it out" if adds else f"No, keep it at {dish['quantity']}"
        yield {"type": "clarify", "question": "Raise your limit?", "options": [f"Yes, raise it to {format_inr(total)}", no]}
        yield self._hi(
            f"{what} ke saath total {format_inr(total)} hoga, aapki {format_inr(cap)} limit se {format_inr(total - cap)} zyada. Is order ke liye limit {format_inr(total)} kar doon?",
            f"{would}, {format_inr(total - cap)} over the {format_inr(cap)} you set, {kept}. Shall I raise your limit to {format_inr(total)} for this order?",
        )

    async def _cart_over_limit(self) -> Events:
        """The cart was there before the limit: "dessert under 200" next to a dinner of ₹800. Only the user knows whether it was meant for the whole order."""
        cart, cap = (await call_tool(self.mcp, "view_cart"))["cart"], self.state.constraints.max_total_inr
        line, total = cart["items"][0], cart["total_inr"]
        self.state.pending = PendingRaise(dish_id=line["dish_id"], name=line["name"], quantity=line["quantity"], adds=False, total_inr=total)
        yield {"type": "clarify", "question": "Raise your limit?", "options": [f"Yes, raise it to {format_inr(total)}", f"No, keep it at {format_inr(cap)}"]}
        yield self._hi(
            f"Aapka cart {format_inr(total)} ka hai, aur aapne {format_inr(cap)} tak bola tha. Is order ke liye limit {format_inr(total)} kar doon?",
            f"Your cart is {format_inr(total)}, and you said at most {format_inr(cap)}. Shall I raise the limit to {format_inr(total)} for this order?",
        )

    async def _raise(self, p: PendingRaise, limit: int | None) -> Events:
        """The user agreed to the new total. The order itself still needs its own yes."""
        self.state.constraints = self.state.constraints.model_copy(update={"max_total_inr": max(p.total_inr, limit or 0)})
        sink: dict = {}
        async for event in self._current_cart(sink):
            yield event
        cart = sink["cart"]
        args = {"dish_id": p.dish_id, "quantity": p.quantity, "constraints": self._limits()}
        async for event in self.tools.run("add_to_cart" if p.adds else "update_cart_item", args, sink := {}):
            yield event
        if error := sink.get("error"):
            line = next((i for i in cart["items"] if i["dish_id"] == p.dish_id), None)
            if error.code == "OVER_LIMIT" and line and not p.adds:  # the cart was changed on the page meanwhile
                async for event in self.ask_to_raise(cart, line, p.quantity):
                    yield event
                return
            for event in self._explain(error):
                yield event
            return
        yield {"type": "cart", "cart": sink["result"]["cart"]}
        async for event in self.preview(f"Done, your limit is {format_inr(self.state.constraints.max_total_inr)} for this order. "):
            yield event

    async def _swap(self, intent: Intent) -> Events:
        sink: dict = {}
        async for event in self._current_cart(sink):
            yield event
        cart = sink["cart"]
        here = {base_name(i["name"]) for i in cart["items"]}
        wanted = [i.name for i in intent.items if i.name and i.name not in here]
        if not cart["items"] and wanted:
            async for event in self._order(intent):
                yield event
            return
        if not cart["items"] and await self._on_its_way():
            yield say("An order can’t be changed once it’s placed. You can still cancel it before cooking starts: just say “cancel my order”.")
            return
        if not cart["items"]:
            yield say("Your cart is empty, so there’s nothing to swap yet. What would you like?")
            return
        leaving = [i for i in cart["items"] if base_name(i["name"]) in [n.name for n in intent.items]] or cart["items"]
        if intent.less_spicy and not intent.terms:  # the hot one is meant, not the rice next to it
            leaving = [i for i in cart["items"] if i["spice_level"] >= 2] or leaving
        target = leaving[0] if (wanted or intent.less_spicy) and len(leaving) == 1 else self._target(cart, intent)
        if not target and intent.terms and len(cart["items"]) == 1:  # "replace it with something sweet"
            async for event in self._order(intent.model_copy(update={"kind": "order", "look": True})):
                yield event
            if isinstance(self.state.pending, PendingChoose):
                self.state.pending.fresh = True
            return
        if not target:
            yield {"type": "clarify", "question": "Swap which dish?", "options": [f"Swap the {i['name']}" for i in cart["items"]]}
            yield say("Which dish should I swap?")
            return
        sink = {}
        async for event in self._menu_options(cart["restaurant"]["restaurant_id"], sink):
            yield event
        cap = self.state.constraints.max_total_inr
        others = cart["total_inr"] - target["line_total_inr"]
        if wanted and not any(base_name(d["name"]) == wanted[0] for d in sink["options"]):
            if len(cart["items"]) > 1:
                yield say(f"{cart['restaurant']['name']} has no {wanted[0]} that fits you, so your cart is unchanged. What else could I put in place of {target['name']}?")
                return
            async for event in self.tools.run("search_restaurants", {**self._filters(Intent(items=intent.items), target["quantity"]), "query": wanted[0]}, sink := {}):
                yield event
            if not (found := [d for d in self._ranked(sink, parse(wanted[0])) if base_name(d["name"]) == wanted[0]]):
                yield say(f"No open place near you has {wanted[0]} that fits you, so your cart is unchanged.")
                return
            async for event in self.pick(DishCard.model_validate(found[0]), target["quantity"], replace=True):
                yield event
            return
        minutes = next((d["eta_minutes"] for d in sink["options"] if d["dish_id"] == target["dish_id"]), cart["eta_minutes"])
        options = [
            d for d in sink["options"]
            if d["dish_id"] != target["dish_id"]
            and (not wanted or base_name(d["name"]) == wanted[0])
            and (not intent.less_spicy or d["spice_level"] < target["spice_level"])
            and (intent.prefer != "speed" or d["eta_minutes"] < minutes)
            and (not cap or others + d["price_inr"] * target["quantity"] <= cap)
        ]
        if not options:
            yield say(f"I couldn’t find a {'milder ' if intent.less_spicy else 'quicker ' if intent.prefer == 'speed' else ''}swap for {target['name']} on this menu that fits your limits. Your cart is unchanged.")
            return
        # A milder dish of the same kind, and no bowl of rice in place of a curry.
        main = food.recipe(target["name"])[0]
        if not wanted and base_name(target["name"]) not in NOT_A_MEAL:
            options = [d for d in options if base_name(d["name"]) not in NOT_A_MEAL] or options
        if not wanted and target["veg_type"] == "veg":
            options = [d for d in options if d["veg_type"] == "veg"] or options
        if not wanted:  # another size of the same dish is hardly a swap
            options = [d for d in options if base_name(d["name"]) != base_name(target["name"])] or options
        pick = min(options, key=lambda d: (-len(main & food.recipe(d["name"])[0]) if intent.less_spicy else 0, abs(d["price_inr"] - target["unit_price_inr"]), -d["rating"]))
        async for event in self._replace(target, pick, f"Swapped {target['name']} for {pick['name']} (spice {pick['spice_level']}/5). "):
            yield event

    async def _cheaper(self) -> Events:
        sink: dict = {}
        async for event in self._current_cart(sink):
            yield event
        cart = sink["cart"]
        if not cart["items"] and not self.state.shown:
            async for event in self._order(Intent(prefer="price", signals=1)):
                yield event
            return
        if not cart["items"]:
            yield say("Your cart is empty. Tell me a budget and I’ll find something that fits.")
            return
        target = max(cart["items"], key=lambda i: i["line_total_inr"])
        sink = {}
        async for event in self._menu_options(cart["restaurant"]["restaurant_id"], sink):
            yield event
        options = [d for d in sink["options"] if d["price_inr"] < target["unit_price_inr"]]
        if not options:
            # The same dish for less somewhere else, or else anything that costs less.
            limits = self._limits()
            for query in ({"query": base_name(target["name"])}, {}):
                filters = {**query, "constraints": limits, "limit": 20, "max_price_inr": max(1, target["unit_price_inr"] - 1), "max_eta_minutes": limits.get("max_eta_minutes")}
                async for event in self.tools.run("search_restaurants", filters, sink := {}):
                    yield event
                found = [d for d in self._ranked(sink, Intent(meal=parse(self.state.wish).meal)) if base_name(d["name"]) not in NOT_A_MEAL or food.is_sweet(target["name"])]
                if found:
                    self.text = ""
                    place = cart["restaurant"]["name"]
                    for event in self.offer_choice(varied(found), target["quantity"], f"{target['name']} is the cheapest at {place}, but other places have less expensive dishes.", len(cart["items"]) == 1):
                        yield event
                    return
            yield say(f"{target['name']} is already the cheapest dish near you that fits. Your cart is unchanged.")
            return
        pick = max(options, key=lambda d: (d["rating"], d["price_inr"]))
        saved = format_inr(target["unit_price_inr"] - pick["price_inr"])
        async for event in self._replace(target, pick, f"Swapped to {pick['name']}, {saved} less each. "):
            yield event

    async def _replace(self, target: dict, pick: dict, lead: str) -> Events:
        sink: dict = {}
        args = {"old_dish_id": target["dish_id"], "new_dish_id": pick["dish_id"], "constraints": self._limits()}
        async for event in self.tools.run("replace_cart_item", args, sink):
            yield event
        if "error" in sink:
            for event in self._explain(sink["error"]):
                yield event
            return
        yield {"type": "cart", "cart": sink["result"]["cart"]}
        async for event in self.preview(lead):
            yield event

    # ---------- approvals: the only place orders are placed or cancelled ----------

    async def _confirm(self, pending) -> Events:
        if isinstance(pending, PendingSwitch | PendingSuggest):
            self._accepts_time(pending.dish)
        if isinstance(pending, PendingPreview):
            steps = self._approve(pending)
        elif isinstance(pending, PendingCancel):
            steps = self._cancel(pending.order_id)
        elif isinstance(pending, PendingSwitch):
            steps = self._add_and_preview(pending.dish.model_dump(), pending.quantity, replace=True, extras=pending.extras)
        elif isinstance(pending, PendingSuggest):
            steps = self._add_and_preview(pending.dish.model_dump(), pending.quantity)
        elif isinstance(pending, PendingChoose):  # "nice" picks none of them
            self.state.pending = pending
            yield self._hi("Kaunsa chahiye? Naam bolo, ya “pehla wala”.", "Which one would you like? Say its name, or “the first one”.")
            return
        elif (await call_tool(self.mcp, "view_cart"))["cart"]["items"]:
            steps = self.preview()  # "ok yes" after something came in between: the order is shown again for its yes
        else:
            yield say("There’s nothing waiting for a yes right now. Tell me what you’d like and I’ll put an order together.")
            return
        async for event in steps:
            yield event

    async def _approve(self, p: PendingPreview) -> Events:
        total = p.preview.cart.total_inr
        sink: dict = {}
        args = {"confirmation_id": p.preview.confirmation_id, "acknowledge_total_inr": total if p.approvals else None}
        async for event in self.tools.run("place_order", args, sink):
            yield event
        error = sink.get("error")
        if error and error.code == "SECOND_APPROVAL_REQUIRED":  # the server counts the yeses, so an order can't skip the second one
            self.state.pending = PendingPreview(preview=p.preview, approvals=1)
            yield notice("warn", f"Second confirmation needed for {format_inr(total)}")
            yield self._hi(
                f"Pakka? Ye order {format_inr(total)} ka hai. Ek baar aur haan bolo toh place kar doon, ya batao kya badalna hai.",
                f"Just to be sure: this order is {format_inr(total)}. Say yes once more to place it, or tell me what to change.",
            )
            return
        if error:
            if error.code in ("CONFIRMATION_STALE", "CONFIRMATION_EXPIRED"):
                async for event in self.preview("Your cart changed or the preview expired, so here it is again. "):
                    yield event
            else:
                for event in self._explain(error):
                    yield event
            return
        order = sink["result"]["order"]
        self.state.last_order_id = order["order_id"]
        self.state.constraints, self.state.limits_used, self.state.unwanted = SessionConstraints(), False, []
        yield {"type": "order", "order": order}
        try:
            yield {"type": "cart", "cart": (await call_tool(self.mcp, "view_cart"))["cart"]}
        except Exception:
            pass  # the order stands; the cart panel refreshes on its own
        name, by = order["restaurant"]["name"], _arrival(order)
        if order["demo_speed"]:
            yield self._hi(
                f"Ho gaya! {name} ko order mil gaya. Ye demo tez chalta hai, isliye ek-do minute mein pahunch jayega. Asli order {by} tak aata.",
                f"Placed. {name} has your order. This demo runs fast, so it arrives in a minute or two. A real one would take until about {by}.",
            )
            return
        yield self._hi(
            f"Ho gaya! {name} ko order mil gaya, lagbhag {by} tak pahunchega. Updates yahin milte rahenge.",
            f"Placed. {name} has your order, arriving around {by}. I’ll post updates here as it moves.",
        )

    async def _cancel(self, order_id: str) -> Events:
        sink: dict = {}
        async for event in self.tools.run("cancel_order", {"order_id": order_id}, sink):
            yield event
        if "error" in sink:
            for event in self._explain(sink["error"]):
                yield event
            return
        yield {"type": "order", "order": sink["result"]["order"]}
        yield say("Cancelled. You won’t be charged for it.")

    async def _decline(self, pending) -> Events:
        self.state.clarifying = None
        if isinstance(pending, PendingPreview):
            yield self._hi(
                "Theek hai, place nahi kiya. Cart waise hi hai, kuch badalna ho toh batao.",
                "Okay, I won’t place it. Your cart is still there if you want to change something.",
            )
        elif isinstance(pending, PendingCancel):
            yield say("Okay, your order stays as it is.")
        elif isinstance(pending, PendingSwitch):
            yield say("Okay, I’ve kept your current cart.")
        elif isinstance(pending, PendingRaise):
            cart, cap = (await call_tool(self.mcp, "view_cart"))["cart"], self.state.constraints.max_total_inr
            if cap and cart["total_inr"] > cap:
                yield self._hi(
                    f"Theek hai, limit {format_inr(cap)} hi rahegi. Cart {format_inr(cart['total_inr'])} ka hai, toh kya hata doon?",
                    f"Okay, your limit stays at {format_inr(cap)}. Your cart is {format_inr(cart['total_inr'])}, so what shall I take out?",
                )
                return
            async for event in self.preview("Okay, your limit stays. "):
                yield event
        elif (await call_tool(self.mcp, "view_cart"))["cart"]["items"]:
            yield self._hi("Theek hai. Aapka cart waise hi hai: “checkout” bolo, ya batao kya badalna hai.", "Okay. Your cart is as it was: say “checkout” to go on with it, or tell me what to change.")
        else:
            yield say("Okay. Tell me whenever you want something.")

    # ---------- orders ----------

    async def _latest(self) -> dict | None:
        """The newest order still on its way, or else the newest one."""
        orders = (await call_tool(self.mcp, "list_orders", {"limit": 20}))["orders"]
        return next((o for o in orders if o["status"] not in ("DELIVERED", "CANCELLED")), orders[0] if orders else None)

    async def _on_its_way(self) -> bool:
        latest = await self._latest()
        return bool(latest) and latest["status"] not in ("DELIVERED", "CANCELLED")

    async def track(self, lead: str = "") -> Events:
        latest = await self._latest()
        cart = (await call_tool(self.mcp, "view_cart"))["cart"]
        if cart["items"] and (not latest or latest["status"] in ("DELIVERED", "CANCELLED")):
            yield self._hi("Ye order abhi place nahi hua. ", "This one isn’t placed yet. ")
            async for event in self.preview():
                yield event
            return
        if not latest:
            yield say("You haven’t placed an order yet. Tell me what you’d like and I’ll get one ready.")
            return
        if lead and latest["status"] not in ("DELIVERED", "CANCELLED"):
            yield say(lead)
        sink: dict = {}
        async for event in self.tools.run("track_order", {"order_id": latest["order_id"]}, sink):
            yield event
        if "error" in sink:
            for event in self._explain(sink["error"]):
                yield event
            return
        o = sink["result"]["order"]
        yield {"type": "order", "order": o}
        progress = (await order_progress(self.mcp, o["order_id"])).get("progress", "")
        if o["status"] == "DELIVERED":
            yield say(f"Your order from {o['restaurant']['name']} was delivered.")
        elif o["status"] == "CANCELLED":
            yield say(f"That order was cancelled. {progress}".strip())
        else:
            when = "Arriving in a minute or two, since this demo runs fast." if o["demo_speed"] else f"Arriving around {_arrival(o)}."
            yield say(f"{progress or STATUS_LABEL[o['status']] + '.'} {when}")

    async def ask_cancel(self) -> Events:
        latest = await self._latest()
        if not latest or latest["status"] in ("DELIVERED", "CANCELLED"):
            cart = (await call_tool(self.mcp, "view_cart"))["cart"]
            yield say(
                "Nothing has been ordered yet, so there’s nothing to cancel. The dishes are only in your cart: say “clear my cart” to drop them." if cart["items"]
                else "You don’t have an order on its way, so there’s nothing to cancel."
            )
            return
        name = latest["restaurant"]["name"]
        if not latest["cancellable"]:
            yield say(f"The kitchen has already started on your {name} order, so it can’t be cancelled now.")
            return
        self.state.pending = PendingCancel(order_id=latest["order_id"])
        yield {"type": "order", "order": latest}
        yield say(f"Cancel your {format_inr(latest['total_inr'])} order from {name}? Say yes to cancel.")

    async def usual(self) -> Events:
        sink: dict = {}
        async for event in self.tools.run("get_usuals", {}, sink):
            yield event
        usuals = sink.get("result", {}).get("usuals", [])
        # "My usual from Meghana's" names the place, so the usual from there comes first.
        said = set(re.findall(r"\w+", self.text.lower()))
        usuals.sort(key=lambda u: -len(said & set(u["restaurant_name"].lower().split())))
        usual = next((u for u in usuals if u["allowed_for_you"]), None)
        if not usual:
            yield say(
                f"Your usual {usuals[0]['name']} no longer fits your profile or isn’t available, so I won’t reorder it. What else would you like?" if usuals
                else "I don’t have a usual for you yet. Once an order is delivered, I’ll remember it."
            )
            return
        cart = (await call_tool(self.mcp, "view_cart"))["cart"]["items"]
        if any(i["dish_id"] == usual["dish_id"] for i in cart):  # asked twice is no wish for two
            async for event in self.preview():
                yield event
            return
        menu = await call_tool(self.mcp, "get_menu", {"restaurant_id": usual["restaurant_id"], "constraints": self._limits()})
        dish = next(d for d in menu["dishes"] if d["dish_id"] == usual["dish_id"])
        async for event in self._add_and_preview(dish, 1):
            yield event

    # ---------- errors ----------

    @staticmethod
    def _explain(e: TwiggyError) -> list[Event]:
        if e.code == "INTERNAL":
            return [say("Something went wrong on my side. Your cart is unchanged; please try again.")]
        blocked = [notice("block", e.message)] if e.code in BLOCKING else []
        return [*blocked, say(f"{e.message} {e.hint or ''}".strip())]
