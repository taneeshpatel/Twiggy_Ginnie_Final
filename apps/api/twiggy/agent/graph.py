"""Genie's conversation as a LangGraph graph.

    listen ──▶ think ⇄ act ──▶ wrap_up ─┐
       ├─────▶ rules ◀─ (no model)      ├─▶ remember ─▶ ask ─▶ end
       └─────▶ decide ──────────────────┘                └─ pauses until the user answers, then back to listen

The pause is the safety rule: while a preview or a cancellation waits, the graph
stands still at `ask`, saved in the database. Only the user's next message wakes
it, and only a plain yes or no goes to `decide`, the one step that may place or
cancel an order. The model never sees that step.
"""

import asyncio
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from .. import food
from ..errors import TwiggyError
from ..policy import ALLERGEN_LABEL
from ..food import respell
from ..schemas import DishCard
from .guard import dishes_in, screen
from . import talk
from .llm import Turn
from .memory import recall
from .parse import MAX_QUANTITY, Intent, all_of_them, by_weather, corrects_amount, half_yes, just_no, left_out, orders_it, own_allergies, plain_quantity, reads_all, stray_number, understood, without_left_out, without_other
from .rules import RulesAgent, amount_at, answer_to, chosen_from, compares, here, place_of, two_requests
from .state import Event, Pending, ThreadState, notice, say
from .tools import call_tool

HISTORY = 12  # messages of plain text the model gets to read back
MAX_NODES = 40

_OFFERS_TO_ADD = re.compile(r"\b(?:i can(?: also)?|shall i|should i|want me to|like me to) (?:add|order|get)\b", re.I)


class Conversation(TypedDict, total=False):
    """What is saved between turns."""

    text: str  # the user's latest message
    thread: dict  # ThreadState as JSON
    history: list[dict]


def _step(run: Callable[[Turn, Conversation], Awaitable[str | None]]):
    """Gives a step its working state, and saves what it changed. A returned name is where the graph goes next."""

    async def node(saved: Conversation, runtime: Runtime[Turn]) -> Command | dict:
        turn = runtime.context
        turn.begin_step(ThreadState.load(saved.get("thread")), runtime.stream_writer)
        goto = await run(turn, saved)
        update = {"thread": turn.state.dump()}
        return Command(goto=goto, update=update) if goto else update

    return node


EXACT = re.compile(
    r"\s*(check ?out|preview my order again|what['’]?s in my cart|clear my cart|get me my usual|cancel my order|where['’]?s my order|where is my order)\s*[?.!]?\s*$", re.I,
)

SHORT_QUESTION = 8  # words. In a longer one about paying or delivery there may be a second request.

SMALL_TALK = re.compile(r"\s*(hi|hii+|hey|hello|namaste|(ok(ay)? )?(thanks|thank you|thx)( (a lot|so much|genie|twiggy))?|shukriya|dhanyavaad|help|what can you do)( genie| twiggy)?\s*[?.!]*\s*$", re.I)


def offered(saved: Conversation, state: ThreadState) -> DishCard | None:
    """The one dish on the screen that Genie's last message offered to add ("I can add one Paneer Butter Masala")."""
    last = next((m["content"] for m in reversed(saved.get("history", [])) if m["role"] == "assistant"), "")
    said = " ".join(last.lower().split())
    if not _OFFERS_TO_ADD.search(said):
        return None
    named = [d for d in state.shown if food.base_name(d.name) in said]
    return named[0] if len({food.base_name(d.name) for d in named}) == 1 and named[0].allowed_for_you else None


async def _odd_number(turn: Turn, saved: Conversation, number: int) -> bool:
    """"Yes, order 240": the dish on the screen that costs ₹240, or else a question. False when the number is an answer."""
    state = turn.state
    waiting = state.pending
    if waiting and (waiting.kind in ("raise", "cancel", "switch") or waiting.kind == "preview" and waiting.preview.cart.total_inr == number):
        return False
    try:
        profile = (await call_tool(turn.mcp, "get_profile"))["profile"]
    except TwiggyError:
        return False  # signed out, which the next step says
    agent = RulesAgent(turn.mcp, state, turn.tools, turn.tastes)
    agent.profile, agent.text = profile, saved["text"]
    same = [d for d in state.shown if d.price_inr == number and d.allowed_for_you]
    if len(same) == 1 and not (waiting and waiting.kind == "preview"):
        await turn.forward(agent.pick(same[0], replace=bool(waiting and waiting.kind == "choose" and waiting.fresh)))
    else:
        await turn.forward(agent.odd_number(number, offered(saved, state)))
    return True


def _milder_swap(intent: Intent, waiting: Pending | None) -> bool:
    """A swap that asks for nothing but less spice. With other wishes in it ("less spicy, with mushroom") the model reads it."""
    if not intent.less_spicy or intent.items or intent.cuisine or intent.max_total or len(intent.terms) > 1:
        return False
    if intent.kind == "swap":
        return waiting is None or waiting.kind == "preview"
    return intent.kind == "order" and not intent.terms and bool(waiting) and waiting.kind == "preview"


_SAVED = re.compile(r"\bfav(?:s|ou?rites?)?\b", re.I)
_THE_OTHER = re.compile(r"\bthe other(?: one)?\s*[.!]*$", re.I)  # one of the cards, not something new


def _by_rules(intent: Intent, waiting: Pending | None, text: str) -> bool:
    """Whether code answers a message of which it knows every word. It does where it knows more than a model, or where there is one true answer."""
    # The hearts are saved on the website. Code knows them, and which of them can come now.
    if intent.favourite:
        return True
    if _THE_OTHER.search(text):  # one of the cards, which a model can tell from the chat
        return False
    # "Something apart from my favourites": code knows what those are, and leaves them out. With more in it, a model reads it.
    if intent.kind == "order" and not intent.items and "?" not in text and any(left_out(text)[:2]) and understood(without_other(without_left_out(text))):
        return True
    # What goes with the weather is known here, and a model without a reason only says "perfect for this weather".
    if by_weather(intent, text) and not (waiting and waiting.kind == "switch"):
        return True
    # "None of these" and "add it back" need the memory of what was shown, and paying or delivery fees have one true answer.
    # So does "remove the first item", when the cart is on the screen: code can count its lines.
    if intent.kind == "remove" and intent.place is not None and waiting and waiting.kind == "preview":
        return True
    # "Swap the paneer for something less spicy" is a comparison with the cart, which code can't get wrong.
    if _milder_swap(intent, waiting):
        return True
    if intent.kind in ("more", "undo"):
        return True
    # "Something else, but spicy": code knows what was shown before.
    if intent.other and intent.kind == "order" and not any(i.name for i in intent.items) and "?" not in text and understood(without_other(text)):
        return True
    return bool(waiting) and (half_yes(text) and "?" not in text or waiting.kind == "choose" and compares(intent))


async def _listen(turn: Turn, saved: Conversation) -> Literal["decide", "rules", "think", "remember"]:
    text = respell(saved["text"])  # the model reads it as it was typed
    # Emergencies and attempts to change the rules are answered here. An order that was waiting for a yes is withdrawn.
    if answer := screen(text):
        turn.state.pending = turn.state.clarifying = None
        turn.emit(say(answer))
        return "remember"
    intent, state = answer_to(turn.state, text), turn.state
    # What Genie only talked about counts as seen too.
    state.note_shown(sorted(dishes_in(next((m["content"] for m in reversed(saved.get("history", [])) if m["role"] == "assistant"), ""))))
    listed, other = own_allergies(text) if turn.tastes.save_allergies else ([], [])
    if listed or other:
        # Said about themselves, so it belongs in the profile, where menus and checkout see it too.
        await asyncio.to_thread(turn.tastes.save_allergies, listed, other)
        turn.emit({"type": "profile"})  # the page reloads it
    if listed:
        names = " and ".join(ALLERGEN_LABEL[a].lower() for a in listed)
        turn.emit(notice("info", f"I’ve added {names} to the allergies in your profile, so it is checked on every order. You can change it in Settings."))
    if unlisted := [w for w in intent.other_allergies if w not in (state.constraints.other_allergies or [])]:
        names, kept = " or ".join(unlisted), "I’ve kept it in your profile. " if other else ""
        turn.emit(notice("warn", f"Restaurants don’t list {names}, so I can’t check for it. {kept}I leave out dishes that are usually made with it, but please ask the restaurant before you order."))
    if intent.address:
        state.pending = None  # a yes would send it to the old address
        turn.emit(notice("info", "I can’t change the address from the chat. Your order goes to the address at the top of the page: tap it to choose or add another one."))
        if intent.kind == "order" and intent.signals == 0 and (not turn.models or len(text.split()) <= 8):
            turn.emit(say("Once the address is right, tell me what you’d like to eat, or say “checkout” to go on with your cart."))
            return "remember"
    if intent.too_many:
        state.pending = None
        again = f"order {MAX_QUANTITY} {intent.food}" if intent.kind == "order" and intent.food else f"make it {MAX_QUANTITY}"
        turn.emit(say(f"I can add at most {MAX_QUANTITY} of one dish, so {intent.too_many} is too many for one order. Tell me again with a smaller number, for example “{again}”."))
        return "remember"
    if (number := stray_number(text)) and await _odd_number(turn, saved, number):
        return "remember"
    # Rules may only answer what they have read to the last word. Everything else is for a model, while there is one.
    read = not turn.models or reads_all(text)
    if read and (parts := two_requests(state, text)):
        # "Add idli and suggest something new". A model does one of the two, so code does both.
        try:
            await turn.forward(RulesAgent(turn.mcp, state, turn.tools, turn.tastes).both(*parts))
        except TwiggyError:
            turn.emit(say("Please sign in again to keep ordering."))
        return "remember"
    if not turn.models:
        if turn.no_ai_notice and not state.told_no_ai:
            state.told_no_ai = True
            turn.emit(notice("warn", turn.no_ai_notice))
        return "decide" if state.pending and intent.kind in ("confirm", "decline") and not intent.with_edit else "rules"
    # A yes or no to something waiting for approval never goes through the model.
    chosen = chosen_from(state, text)
    if state.pending and (intent.kind == "decline" and (read or just_no(text)) or intent.kind == "confirm" and not intent.with_edit and (read or not chosen)):
        return "decide"
    # "Make it two" about the one dish on the card has a single meaning, so it doesn't cost a request either.
    waiting = state.pending
    if waiting and (plain_quantity(text) or corrects_amount(text)) and (waiting.kind in ("raise", "suggest", "choose", "switch") or waiting.kind == "preview" and len(waiting.preview.cart.items) == 1):
        return "rules"
    # Neither do a hello or a thank you, the page's own buttons, or "order karo" when nothing is waiting: the cart is shown for a yes.
    if SMALL_TALK.match(text) or EXACT.match(text) or (not state.pending and orders_it(text)):
        return "rules"
    # The hearts are saved on the website. Code knows them, and which of them can come now.
    if waiting and waiting.kind == "choose" and all_of_them(text):
        return "rules"
    if (read or by_weather(intent, text)) and _by_rules(intent, waiting, text) or len(text.split()) <= SHORT_QUESTION and not (intent.terms or intent.items or intent.cuisine) and talk.service(text):
        return "rules"
    # The model isn't needed to count. With something in the cart it is: "the second one" may be a swap.
    place = place_of(text)
    # A yes to a dish that a model offered only in words. The order check still asks for its own yes.
    agreed = offered(saved, state) if intent.kind == "confirm" and not intent.with_edit and not waiting else None
    # Anything else withdraws it, so an old yes can't approve a new cart. After an answer to a question it is asked again.
    turn.waiting = waiting
    state.pending = state.clarifying = None
    try:
        known = await recall(turn.mcp)
    except TwiggyError:
        turn.emit(say("Please sign in again to keep ordering."))
        return "remember"
    turn.limits_before = state.constraints, state.limits_used
    # Limits the user states are read here as well, so the model can't drop them. Neither can it offer what they ruled out.
    if intent.apart:
        intent.unwanted += turn.tastes.ruled_out(intent.apart, known.usuals, here(state, known.cart))
    elif _SAVED.search(text):  # "leave it, I do want my favourites now": they count again
        hearts = {w.lower() for w in turn.tastes.ruled_out(["favourites", "places"], known.usuals, [])}
        state.unwanted = [w for w in state.unwanted if w.lower() not in hearts]
    state.asks_again(intent, text)
    state.absorb(intent, known.profile["diet"])
    state.hinglish = intent.hinglish
    if place is not None and state.shown and place < len(state.shown) and state.shown[place].allowed_for_you:
        agreed = state.shown[place]
    if agreed and not known.cart["items"]:
        agent = RulesAgent(turn.mcp, state, turn.tools, turn.tastes)
        agent.profile = known.profile
        await turn.forward(agent.pick(agreed, amount_at(text)))
        return "remember"
    turn.prepare(text, saved.get("history", []), known, intent, saved["text"])
    return "think"


async def _think(turn: Turn, _saved: Conversation) -> str:
    try:
        goto = await turn.think()
    except Exception:
        goto = turn.broke()
    return "remember" if goto == "done" else goto


async def _act(turn: Turn, _saved: Conversation) -> str:
    try:
        goto = await turn.act()
    except Exception:
        goto = turn.broke()
    return "remember" if goto == "done" else goto


async def _wrap_up(turn: Turn, _saved: Conversation) -> None:
    await turn.wrap_up()


async def _rules(turn: Turn, saved: Conversation) -> None:
    if turn.fell_back:  # the model had the turn first, so the message's limits were already counted
        turn.state.constraints, turn.state.limits_used = turn.limits_before
        turn.state.pending = turn.waiting
    intent = answer_to(turn.state, respell(saved["text"]))
    if intent.kind == "order" and len(intent.items) > 1 and not intent.restaurant and not turn.state.clarifying and await turn.order_named(intent):
        return
    await turn.forward(RulesAgent(turn.mcp, turn.state, turn.tools, turn.tastes).turn(saved["text"]))


async def _decide(turn: Turn, saved: Conversation) -> None:
    """The only step that places or cancels an order: the user has just answered what `ask` was waiting for."""
    await turn.forward(RulesAgent(turn.mcp, turn.state, turn.tools, turn.tastes).turn(saved["text"]))


def _remember(saved: Conversation, runtime: Runtime[Turn]) -> Conversation:
    said = runtime.context.said.strip()
    new = [{"role": "user", "content": saved["text"]}, *([{"role": "assistant", "content": said}] if said else [])]
    return {"history": [*saved.get("history", []), *new][-HISTORY:]}


def _ask(saved: Conversation) -> Command[Literal["listen", "__end__"]]:
    pending = saved["thread"]["pending"]
    if not pending:
        return Command(goto=END)
    # Nothing before this line may have an effect: the step runs again from its start when the answer comes.
    answer = interrupt({"waiting_for": pending["kind"]})
    return Command(goto="listen", update={"text": answer})


def build_graph() -> StateGraph:
    graph = StateGraph(Conversation, context_schema=Turn)
    graph.add_node("listen", _step(_listen), destinations=("decide", "rules", "think", "remember"))
    graph.add_node("think", _step(_think), destinations=("act", "wrap_up", "rules", "remember"))
    graph.add_node("act", _step(_act), destinations=("think", "wrap_up", "rules", "remember"))
    graph.add_node("wrap_up", _step(_wrap_up))
    graph.add_node("rules", _step(_rules))
    graph.add_node("decide", _step(_decide))
    graph.add_node("remember", _remember)
    graph.add_node("ask", _ask)
    graph.add_edge(START, "listen")
    for name in ("wrap_up", "rules", "decide"):
        graph.add_edge(name, "remember")
    graph.add_edge("remember", "ask")
    return graph


class Genie:
    """The compiled graph with somewhere to keep conversations."""

    def __init__(self, saver: BaseCheckpointSaver):
        self.graph = build_graph().compile(checkpointer=saver)

    async def say(self, turn: Turn, conversation_id: str, text: str) -> AsyncIterator[Event]:
        """One message from the user, as the events to show. Saved once, when the turn ends or pauses."""
        config = {"configurable": {"thread_id": conversation_id}, "recursion_limit": MAX_NODES}
        paused = (await self.graph.aget_state(config)).interrupts
        message = Command(resume=text) if paused else {"text": text}
        async for event in self.graph.astream(message, config, context=turn, stream_mode="custom", durability="exit"):
            yield event

    async def memory(self, conversation_id: str) -> ThreadState:
        saved = await self.graph.aget_state({"configurable": {"thread_id": conversation_id}})
        return ThreadState.load(saved.values.get("thread"))
