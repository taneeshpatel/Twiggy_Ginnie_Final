"""What a conversation remembers between turns, and the events a turn streams.

The graph saves the state with the conversation (saver.py). A confirmation id
in it is still checked again (owner, cart, expiry, single use) when an order is
placed.
"""

from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .. import food
from ..policy import stricter_diet
from ..schemas import MAX_OTHER_ALLERGIES, DishCard, Preview, SessionConstraints
from .parse import Intent, NamedItem

MAX_UNWANTED = 60  # as many as a search takes

# One streamed event. Shapes are in packages/contracts/src/events.ts.
Event = dict[str, Any]


class PendingPreview(BaseModel):
    kind: Literal["preview"] = "preview"
    preview: Preview
    approvals: int = 0


class PendingCancel(BaseModel):
    kind: Literal["cancel"] = "cancel"
    order_id: str


class PendingSwitch(BaseModel):
    kind: Literal["switch"] = "switch"
    dish: DishCard
    quantity: int
    extras: list[NamedItem] = []


class PendingSuggest(BaseModel):
    kind: Literal["suggest"] = "suggest"
    dish: DishCard
    quantity: int


class PendingRaise(BaseModel):
    """The user asked for more than their own price limit allows. Only they can raise it, after they have heard the new total."""

    kind: Literal["raise"] = "raise"
    dish_id: str
    name: str
    quantity: int
    adds: bool  # a new dish in the cart, or else a new quantity of one that is there
    total_inr: int


class PendingChoose(BaseModel):
    """Genie showed a few dishes for an open wish and asked which one. They are in `shown`."""

    kind: Literal["choose"] = "choose"
    quantity: int = 1
    wish: str = ""  # the message they were shown for
    fresh: bool = False  # it asked for a new cart


Pending = PendingPreview | PendingCancel | PendingSwitch | PendingSuggest | PendingRaise | PendingChoose


class ThreadState(BaseModel):
    constraints: SessionConstraints = Field(default_factory=SessionConstraints)
    # The price and time limits have been used for something in the cart, so the next request for food starts without them.
    limits_used: bool = False
    # Food the user doesn’t feel like in this order ("without paneer"). Taste, not safety: allergens are in the constraints.
    unwanted: list[str] = []
    # The user has been told that no AI model is connected. Once is enough.
    told_no_ai: bool = False
    # What Genie put in an empty cart for a loose wish ("something without paneer"), as dish id and quantity. The user hasn’t agreed to it yet.
    guess: tuple[str, int] | None = None
    # What a "yes" would approve right now.
    pending: Pending | None = Field(None, discriminator="kind")
    # The vague request we asked a question about.
    clarifying: Intent | None = None
    last_order_id: str | None = None
    # The dishes in the last card, in the order the user sees them, so "the second one" means something.
    shown: list[DishCard] = []
    hinglish: bool = False
    # The last wish for food, and the names of the dishes shown or named in this chat, so "something else" brings different ones.
    wish: str = ""
    tried: list[str] = []
    # The dish taken out last, for "add it back".
    removed: tuple[str, int] | None = None

    @classmethod
    def load(cls, raw: Any) -> "ThreadState":
        """A state saved by an older version of the app starts afresh instead of failing the chat."""
        try:
            return cls.model_validate(raw or {})
        except ValidationError:
            return cls()

    def note_shown(self, names: Iterable[str]) -> None:
        self.tried = list(dict.fromkeys([*self.tried, *names]))[-60:]

    def accept_time(self, minutes: int) -> None:
        """The user chose a dish knowing how long it takes."""
        limit = self.constraints.max_eta_minutes
        if limit and minutes > limit:
            self.constraints = self.constraints.model_copy(update={"max_eta_minutes": None})

    def asks_again(self, intent: Intent, text: str) -> None:
        """A dish or restaurant they ruled out before and name now is wanted after all."""
        text = text.lower()
        self.unwanted = [w for w in self.unwanted if w in intent.unwanted or " " not in w or w not in text]

    def absorb(self, intent: Intent, saved_diet: str) -> None:
        """Merges the limits a message states. A newer price or time replaces the old one; diet and allergens only get stricter.

        Diet and allergens hold for the whole conversation. A price or time limit belongs to one order: "under ₹300" for a
        snack must not block the dinner asked for next.
        """
        c = self.constraints
        names_food = bool(intent.items or intent.terms or intent.unwanted or intent.cuisine or intent.restaurant or intent.meal or intent.light)
        another_order = self.limits_used and intent.kind in ("order", "usual") and names_food and not intent.adds
        if another_order or intent.drops_limits:
            c = c.model_copy(update={"max_total_inr": None, "max_eta_minutes": None})
        if another_order or intent.max_total or intent.max_eta:
            self.limits_used = False
        # "Without paneer" holds for the messages that follow, until the next order or until they ask for paneer after all.
        before = [] if another_order else [w for w in self.unwanted if w != (intent.cuisine or "").lower() and not any(food.share(term, w) for term in intent.terms if food.meaning_of(term) == w or food.meaning_of(term) not in food.KINDS)]
        self.unwanted = list(dict.fromkeys([*before, *intent.unwanted]))[-MAX_UNWANTED:]
        self.constraints = SessionConstraints(
            diet=stricter_diet(c.diet or saved_diet, intent.diet) if intent.diet else c.diet,
            exclude_allergens=list(dict.fromkeys([*(c.exclude_allergens or []), *intent.exclude])) or None,
            other_allergies=list(dict.fromkeys([*(c.other_allergies or []), *intent.other_allergies]))[:MAX_OTHER_ALLERGIES] or None,
            max_total_inr=intent.max_total or c.max_total_inr,
            max_eta_minutes=intent.max_eta or c.max_eta_minutes,
        )

    def dump(self) -> dict:
        """Plain JSON, to be saved. Unset limits and issue fields are left out, but empty values the UI reads stay."""
        out = self.model_dump(exclude={"constraints", "pending"})
        out["clarifying"] = self.clarifying.model_dump(exclude_none=True) if self.clarifying else None
        out["constraints"] = self.constraints.model_dump(exclude_none=True)
        out["pending"] = self.pending.model_dump(exclude_unset=True) | {"kind": self.pending.kind} if self.pending else None
        return out


def say(text: str) -> Event:
    return {"type": "text", "delta": text}


def notice(tone: Literal["info", "warn", "block"], text: str) -> Event:
    return {"type": "notice", "tone": tone, "text": text}


DONE: Event = {"type": "done"}
