"""Orders and cart changes in one model request.

Free AI plans count requests, so the model doesn't search, read, add and then
write a sentence in four of them. It says once what the user wants (which dish,
how spicy, how many, what matters most), and this file carries that out through
the same MCP tools. Only when nothing fits does the model get another look, with
the closest safe dishes in hand.
"""

import asyncio
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field

from .. import food
from ..errors import TwiggyError
from ..food import base_name
from ..mcp_server import TOOLS
from ..policy import cuisine_of
from ..schemas import Cuisine
from ..weather import LEFT_OPEN
from .parse import NamedItem, match_dish_name, parse
from .guard import wants_new_cart
from .rules import HEARTED, MORE, NO_WEATHER, NOT_A_MEAL, is_guess, is_open, is_settled, untouched_guess, varied
from .memory import Tastes
from .state import PendingSwitch
from .tools import call_tool

if TYPE_CHECKING:
    from .llm import Turn

SPICE_LEVEL = {"mild": 1, "medium": 2, "hot": 4}
Prefer = Literal["rating", "price", "speed"]
Change = Literal["cheaper", "milder", "spicier", "faster"]


class Wish(BaseModel):
    """What the user wants one dish to be."""

    query: str | None = None
    dish_id: str | None = None
    cuisine: Annotated[Cuisine | None, BeforeValidator(cuisine_of)] = None
    min_spice: int | None = None
    max_spice: int | None = None
    max_price_inr: int | None = None
    prefer: Prefer | None = None
    # Read from the user's words by code, not asked of the model.
    meal: str | None = None
    light: bool = False
    weather: bool = False
    quantity: Annotated[int, Field(ge=1, le=50), BeforeValidator(lambda v: 1 if v is None else v)] = 1


class OrderFood(BaseModel):
    items: Annotated[list[Wish], Field(min_length=1, max_length=8)]
    restaurant: str | None = None
    constraints: Any = None
    start_new_cart: bool | None = None


class CartChange(Wish):
    dish_id: str
    quantity: Annotated[int, Field(ge=0, le=50)] | None = None
    swap: bool | None = None
    swap_to_be: Change | None = None
    swap_to: str | None = None


class ChangeCart(BaseModel):
    changes: Annotated[list[CartChange], Field(min_length=1, max_length=8)]
    constraints: Any = None


# What the model reads when its words name nothing. Without it, a search for "vegetarian dinner" became "nothing fits".
NO_SUCH_WORDS = "No open restaurant near this user has that."
# Why the server hid what was found. Seen live: "Dabeli isn’t available right now", to someone with a peanut allergy.
HIDDEN = {"allergen": "it lists something this user is allergic to or asked to leave out", "diet": "it doesn’t fit this user’s diet"}
LOOK_AGAIN = (
    "Nothing was added. If one of `closest` is what the user asked for in other words, call order_food again with its dish_id. If it is "
    "something else, tell the user why their wish can’t be met and offer one of these. If `closest` is empty, say nothing fits."
)


def score(d: dict, w: Wish, tastes: Tastes | None = None) -> tuple:
    """Higher is better: the dish that was named, then what the user cares about, then rating, speed and what they like."""
    named = bool(w.query) and base_name(d["name"]) == w.query.strip().lower()
    first = {"price": -d["price_inr"], "speed": -d["eta_minutes"]}.get(w.prefer or "", 0)
    taste = d["spice_level"] * 0.4 if (w.min_spice or 0) >= 3 else -d["spice_level"] * 0.3 if w.max_spice is not None else 0
    level = food.match(w.query, d["name"], w.cuisine or "", d["restaurant_name"]) if w.query else 0
    taste += 2 * (level == food.NAMED)
    if not level and w.cuisine != "Desserts" and base_name(d["name"]) in NOT_A_MEAL and not (w.query and food.wants_sweet(w.query)):
        taste -= 3
    if not w.query and not w.cuisine:
        taste += food.suits_meal(d["name"], w.meal)
    if w.light:
        taste += food.lightness(d["name"])
    if tastes:
        taste += goes_with_weather(d, w, tastes) * (4 if w.weather else 1)
        taste += 0.6 * tastes.liked(d["name"]) + HEARTED * tastes.hearted(d)
        if tastes.spice and w.min_spice is None and w.max_spice is None:
            taste -= 0.3 * abs(d["spice_level"] - SPICE_LEVEL[tastes.spice])
    return named, min(level, food.MADE_OF), first, d["rating"] * 2 - d["eta_minutes"] / 20 + taste


def goes_with_weather(d: dict, w: Wish, tastes: Tastes) -> bool:
    """Counts only when the user left the choice open or asked for it."""
    if w.weather:
        return bool(tastes.weather) and tastes.weather.suits(d["name"], asked=True)
    return bool(tastes.weather) and (w.query or "").lower() in LEFT_OPEN and not (w.cuisine or w.dish_id or w.prefer) and tastes.weather.suits(d["name"])


def weather_words(d: dict, w: Wish, tastes: Tastes) -> str:
    if w.weather:
        return tastes.weather.answer(d["name"]) if tastes.weather else NO_WEATHER
    return tastes.weather.because() if goes_with_weather(d, w, tastes) else ""


def to_their_taste(turn: "Turn", found: list[dict], w: Wish) -> list[dict]:
    """Best first, without what the user dislikes, unless they asked for it or nothing else is left."""
    if turn.seen_before and not (w.query and base_name(found[0]["name"] if found else "") == w.query.strip().lower()):
        found = [d for d in found if base_name(d["name"]) not in turn.seen_before] or found
    wanted = [d for d in found if not turn.tastes.disliked(d["name"]) or turn.tastes.disliked(w.query or "")]
    return sorted(wanted or found, key=lambda d: score(d, w, turn.tastes), reverse=True)


def reason(turn: "Turn", pick: dict, found: list[dict], w: Wish) -> str:
    """Why this dish, from facts only."""
    times = next((u["times"] for u in turn.known.usuals if u["dish_id"] == pick["dish_id"]), 0) if turn.known else 0
    if times:
        return f"You’ve had it {'once' if times == 1 else f'{times} times'} before."
    if about_it := weather_words(pick, w, turn.tastes):
        return about_it
    if turn.tastes.hearted(pick):
        return "It’s one of your favourites."
    n = len(found)
    if n > 1 and w.prefer == "price" and pick["price_inr"] == min(d["price_inr"] for d in found):
        return f"The cheapest of {n} I found."
    if n > 1 and w.prefer == "speed" and pick["eta_minutes"] == min(d["eta_minutes"] for d in found):
        return f"The quickest of {n} I found."
    if n > 1 and pick["rating"] == max(d["rating"] for d in found):
        return f"Rated {pick['rating']}, the best of {n} I found."
    return f"Rated {pick['rating']}."


def fits(d: dict, w: Wish) -> bool:
    return (
        d["allowed_for_you"] and food.match(w.query or "", d["name"]) > 0 and (w.min_spice is None or d["spice_level"] >= w.min_spice)
        and (w.max_spice is None or d["spice_level"] <= w.max_spice) and (not w.max_price_inr or d["price_inr"] <= w.max_price_inr)
    )


def spice_range(said: str | None, low: int | None, high: int | None) -> tuple[int | None, int | None]:
    """The spice to search for. When a model leaves out "teekha", the user's word still counts."""
    if low is None and high is None and said:
        return (3, None) if said == "hot" else (None, 2)
    return low, high


def in_time(d: dict, limits: dict) -> bool:
    return d["eta_minutes"] <= limits.get("max_eta_minutes", d["eta_minutes"])


def describe(d: dict) -> str:
    """One dish in one line, which takes the model a third of the tokens of JSON fields."""
    return f"{d['dish_id']} {d['name']}, ₹{d['price_inr']}, {d['eta_minutes']} min, spice {d['spice_level']}, rated {d['rating']}, {d['veg_type']}"


async def _search(turn: "Turn", limits: dict, **filters) -> dict:
    return await turn.use("search_restaurants", {**filters, "constraints": limits, "limit": 20, "without": turn.state.unwanted or None})


def _dishes(found: dict) -> list[dict]:
    return [d for r in found["results"] for d in r["matching_dishes"] if d["allowed_for_you"]]


# ---------- ordering ----------


async def order_food(turn: "Turn", a: OrderFood) -> dict | None:
    """Puts what the user asked for in the cart. Returns nothing when that worked, or else what the model should read."""
    for w in a.items:
        if on_screen := next((d for d in turn.state.shown if d.dish_id == w.dish_id), None):
            turn.state.accept_time(on_screen.eta_minutes)
    limits = turn.limits(a.constraints)
    cap = limits.get("max_total_inr")
    if len(a.items) == 1 and not a.items[0].dish_id and not a.restaurant:
        a.items[0].query = turn.search_for(a.items[0].query)
    if len(a.items) == 1:
        said = parse(turn.text)
        a.items[0].meal, a.items[0].light, a.items[0].weather, a.items[0].prefer = said.meal, said.light, said.weather, a.items[0].prefer or said.prefer
        a.items[0].min_spice, a.items[0].max_spice = spice_range(said.spice, a.items[0].min_spice, a.items[0].max_spice)
    # "Something sweet under 200" doesn't choose a dish, so the user does. Nothing is added before that.
    choose = len(a.items) == 1 and not a.items[0].dish_id and is_open(turn.text, a.items[0].query)
    if choose and match_dish_name((a.items[0].query or "").lower()):
        a.items[0].query = turn.search_for(None)  # the model named a dish that the user didn't
    # The model can't decide alone to throw a cart away. Without the user's word for it, they are asked.
    fresh = bool(a.start_new_cart) and wants_new_cart(turn.text)
    cart = (await call_tool(turn.mcp, "view_cart"))["cart"]
    old = untouched_guess(turn.state, cart, turn.text)
    keep = cart if cart["items"] and not fresh and not old else None

    menu = None
    if a.restaurant:
        name = a.restaurant.strip().lower()
        found = await _search(turn, limits, query=a.restaurant.strip()[:80])
        match = next((r["restaurant"] for r in found["results"] if name in r["restaurant"]["name"].lower()), None)
        if not match:
            why = f"{a.restaurant} is closed now." if found["excluded"]["closed"] else f"There is no restaurant called {a.restaurant} here with a dish that fits this user. Say so, don’t guess."
            return await no_match(turn, a.items[0], limits, why, {})
        menu = (await turn.use("get_menu", {"restaurant_id": match["restaurant_id"], "constraints": limits}))["dishes"]

    options, hidden = [], {}
    for w in a.items:
        each = min(filter(None, [w.max_price_inr, max(1, cap // w.quantity) if cap else None]), default=None)
        if w.dish_id:
            # Only dishes on the user's screen or from a tool in this message, so a made-up id can't end up in the cart.
            found = [turn.seen[w.dish_id]] if w.dish_id in turn.seen else []
        elif menu is not None:
            found = [d for d in menu if in_time(d, limits) and fits(d, w.model_copy(update={"max_price_inr": each})) and food.leaves_out(d, turn.state.unwanted)]
        else:
            result = await _search(
                turn, limits, query=(w.query or "")[:80] or None, cuisine=w.cuisine, min_spice=w.min_spice, max_spice=w.max_spice, max_price_inr=each,
            )
            found = _dishes(result)
            if not found and w.query and w.cuisine:
                # "Something with potato" is no less right for coming from another kitchen than the model expected.
                result = await _search(turn, limits, query=w.query[:80], min_spice=w.min_spice, max_spice=w.max_spice, max_price_inr=each)
                found = _dishes(result)
            if not found and w.cuisine == "Healthy" and not w.query:
                # No healthy kitchen fits, but a light dish of another one does.
                w.cuisine, w.light = None, True
                result = await _search(turn, limits, max_spice=2, max_price_inr=each)
                found = _dishes(result)
            if not options:
                hidden = {why: n for why, n in result["excluded"].items() if n}
        options.append(to_their_taste(turn, found, w))
    if not options[0]:
        return await no_match(turn, a.items[0], limits, NO_SUCH_WORDS if a.items[0].query and not hidden else "", hidden)

    if choose and not is_settled(options[0], a.items[0].query):
        here = [d for d in options[0] if keep and MORE.search(turn.text) and d["restaurant_id"] == keep["restaurant"]["restaurant_id"]]
        best = varied(here or options[0])
        turn.offer_choice(best, a.items[0].quantity, weather_words(best[0], a.items[0], turn.tastes), fresh)
        return None

    # "Order one paneer and one chole" with that paneer already in the cart means one paneer, not two.
    there: dict[int, dict] = {}
    if keep and not MORE.search(turn.text):
        for i, (w, found) in enumerate(zip(a.items, options)):
            line = next((x for x in keep["items"] if w.query and base_name(x["name"]) == base_name(found[0]["name"] if found else "")), None)
            same = line and next((d for d in found if d["dish_id"] == line["dish_id"]), None)
            if same and all(x is not line for x in there.values()):
                there[i] = line
                options[i] = [same, *(d for d in found if d is not same)]

    # One restaurant per order: the one already in the cart if it can, then the one that has most of the dishes within the
    # limit, then the one with the best main dish.
    plans = []
    for restaurant_id in dict.fromkeys(d["restaurant_id"] for d in options[0]):
        in_cart = bool(keep) and restaurant_id == keep["restaurant"]["restaurant_id"]
        room = cap - (keep["total_inr"] if in_cart else 0) if cap else None
        plan = _within([[d for d in found if d["restaurant_id"] == restaurant_id] for found in options], a.items, room)
        if plan[0]:
            plans.append((in_cart, sum(d is not None for d in plan), score(plan[0], a.items[0], turn.tastes), plan))
    here = [d for d in options[0] if keep and d["restaurant_id"] == keep["restaurant"]["restaurant_id"]]
    if here and cap and len(a.items) == 1 and not any(p[0] for p in plans) and (not plans or MORE.search(turn.text)):
        await turn.ask_to_raise(keep, here[0], a.items[0].quantity, adds=True)
        return None
    if not plans:
        return await no_match(turn, a.items[0], limits, f"With what is in the cart, it would cost more than the limit of ₹{cap}.", {})
    in_cart, _, _, picks = max(plans, key=lambda p: p[:3])
    main = picks[0]
    alternatives = varied([picks[0], *(d for d in options[0] if d["dish_id"] != picks[0]["dish_id"])], a.items[0].query)
    turn.emit({"type": "dishes", "title": "Good matches", "dishes": alternatives})

    if keep and not in_cart:
        named = [picks[0]["name"], *(d["name"] for d in picks[1:] if d)]
        extras = [NamedItem(name=base_name(d["name"]), words=d["name"], quantity=w.quantity) for d, w in zip(picks[1:], a.items[1:]) if d]
        turn.state.pending = PendingSwitch(dish=picks[0], quantity=a.items[0].quantity, extras=extras)
        turn.emit({"type": "clarify", "question": "Start a new cart?", "options": [f"Yes, switch to {main['restaurant_name']}", "No, keep my cart"]})
        turn.close(
            f"Your cart has items from {keep['restaurant']['name']}. Orders come from one restaurant at a time. Shall I clear it and start with "
            f"{' and '.join(named)} from {main['restaurant_name']}?"
        )
        return None

    turn.note_wish(main)
    if old:
        await turn.use("update_cart_item", {"dish_id": old["dish_id"], "quantity": 0})
    if not keep and len(a.items) == 1 and is_guess(turn.text):
        turn.state.guess = main["dish_id"], a.items[0].quantity
    if len(a.items) == 1 and not a.items[0].dish_id:
        turn.because(" ".join(filter(None, [food.why(a.items[0].query or "", main["name"]), reason(turn, main, options[0], a.items[0])])))
    for i, (w, d) in enumerate(zip(a.items, picks)):
        if not d:
            turn.lead(f"{main['restaurant_name']} has no {w.query or w.cuisine or 'other dish'} that fits, so I left it out.")
            continue
        if i and d["dish_id"] == main["dish_id"] and w.query and base_name(w.query.lower()) != base_name(d["name"]):
            turn.lead(f"I couldn’t find {w.query} on its own, so I left that out.")
            continue
        if i in there and there[i]["dish_id"] == d["dish_id"]:
            if there[i]["quantity"] == w.quantity:
                turn.lead(f"{d['name']} was already in your cart.")
                turn.cart_changed((await call_tool(turn.mcp, "view_cart"))["cart"])
            else:
                turn.cart_changed((await turn.use("update_cart_item", {"dish_id": d["dish_id"], "quantity": w.quantity, "constraints": limits}))["cart"])
            continue
        args = {"dish_id": d["dish_id"], "quantity": w.quantity, "constraints": limits, "replace_restaurant": True if fresh and i == 0 else None}
        try:
            turn.cart_changed((await turn.use("add_to_cart", args))["cart"])
        except TwiggyError as e:
            if i == 0:
                raise
            turn.lead(f"I couldn’t add {d['name']}: {e.message}")
    return None


def _within(here: list[list[dict]], items: list[Wish], cap: int | None) -> list[dict | None]:
    """The best dish for each wish, leaving enough of the limit for the others."""
    cost = lambda d, w: d["price_inr"] * w.quantity
    cheapest = [min((cost(d, w) for d in found), default=0) for found, w in zip(here, items)]
    left, picks = cap, []
    for i, (found, w) in enumerate(zip(here, items)):
        room = None if left is None else left - sum(cheapest[i + 1:])
        pick = next((d for d in found if room is None or cost(d, w) <= room), None)
        if pick and left is not None:
            left -= cost(pick, w)
        picks.append(pick)
    if picks and not picks[0] and here[0] and len(items) > 1:
        # The main dish alone may still fit when the rest doesn't.
        return [*_within(here[:1], items[:1], cap), *[None] * (len(items) - 1)]
    return picks


async def no_match(turn: "Turn", w: Wish, limits: dict, why: str, hidden: dict) -> dict | None:
    """Looks once for what comes closest, so the model can judge it instead of searching again.

    When code understands every word of the message, it doesn't need judging: a model that searched for a dish called
    "jain food" found nothing, although the user can eat half of the menus.
    """
    if await turn.order_by_code():
        return None
    if w.query and turn.tastes.missing_from and (city := await asyncio.to_thread(turn.tastes.missing_from, w.query)):
        why = f"No menu in {city} has {w.query}. Say it isn’t available in {city}, not “right now”, and what of `closest` they can have there."
    elif w.query and (reason := next((r for kind, r in HIDDEN.items() if hidden.get(kind)), None)):
        why = f"It is sold near the user, but {reason}. Give that as the reason. Don’t say it isn’t available."
    tries: list[dict] = [{"query": q} for q in food.closest(w.query or "")]
    tries += [{"cuisine": w.cuisine}] if w.cuisine else []
    closest: dict[str, dict] = {}
    for filters in [*tries, {}]:
        found = _dishes(await _search(turn, limits, max_price_inr=w.max_price_inr, **filters))
        # One dish per restaurant and name, so four sizes of one dish don't fill the list.
        for d in sorted(found, key=lambda d: score(d, w), reverse=True):
            if base_name(d["name"]) not in {base_name(x["name"]) for x in closest.values()}:
                closest[d["dish_id"]] = d
            if len(closest) >= 8:
                break
        if len(closest) >= 8 or (closest and filters):
            break
    turn.seen.update(closest)
    turn.offers = list(closest.values())
    return {"added": [], "why": why or "Nothing matches all of that.", "hidden": hidden, "closest": [describe(d) for d in closest.values()], "next": LOOK_AGAIN}


# ---------- changing the cart ----------


async def change_cart(turn: "Turn", a: ChangeCart) -> dict | None:
    """New quantities, removals and swaps."""
    limits = turn.limits(a.constraints)
    for c in a.changes:
        cart = (await call_tool(turn.mcp, "view_cart"))["cart"]
        line = next((i for i in cart["items"] if i["dish_id"] == c.dish_id), None)
        if not line:
            return {"error": "NOT_IN_CART", "message": f"{c.dish_id} is not in the cart.", "cart": [f"{i['dish_id']} {i['name']}" for i in cart["items"]]}
        if c.swap_to and (other := turn.seen.get(c.swap_to)) and other["restaurant_id"] != cart["restaurant"]["restaurant_id"]:
            # Another restaurant's dish can't join this cart, so the user is asked about switching.
            return await order_food(turn, OrderFood(items=[Wish(dish_id=c.swap_to, quantity=c.quantity or line["quantity"])], constraints=a.constraints))
        if c.swap or c.swap_to_be or c.swap_to:
            menu = await turn.use("get_menu", {"restaurant_id": cart["restaurant"]["restaurant_id"], "constraints": limits})
            # A cart line has no time of its own. The menu does, or else the cart's time counts.
            timed = {**line, "eta_minutes": next((d["eta_minutes"] for d in menu["dishes"] if d["dish_id"] == c.dish_id), cart["eta_minutes"])}
            wanted = [d for d in menu["dishes"] if d["dish_id"] != c.dish_id and (d["dish_id"] == c.swap_to and d["allowed_for_you"] if c.swap_to else fits(d, c) and _differs(d, timed, c.swap_to_be))]
            # What the rest of the cart leaves of the limit. The best dish is no use when it costs too much.
            others, cap = cart["total_inr"] - line["line_total_inr"], limits.get("max_total_inr")
            found = [d for d in wanted if in_time(d, limits) and (not cap or others + d["price_inr"] * (c.quantity or line["quantity"]) <= cap)]
            if wanted and not found:
                return {
                    "changed": False, "why": f"{cart['restaurant']['name']} has that only outside the user's price or time limit. The cart is unchanged.",
                    "over_the_limit": [describe(d) for d in sorted(wanted, key=lambda d: d["price_inr"])[:4]],
                }
            if not found:
                turn.seen.update({d["dish_id"]: d for d in menu["dishes"] if d["allowed_for_you"]})
                others = [describe(d) for d in menu["dishes"] if d["allowed_for_you"] and d["dish_id"] != c.dish_id][:12]
                return {"changed": False, "why": f"{cart['restaurant']['name']} has no such dish. The cart is unchanged.", "others_here": others}
            if line["veg_type"] == "veg" and not (c.query or c.cuisine or c.swap_to):  # "something quicker" is no wish for chicken
                found = [d for d in found if d["veg_type"] == "veg"] or found
            new = to_their_taste(turn, found, c)[0]
            result = await turn.use("replace_cart_item", {"old_dish_id": c.dish_id, "new_dish_id": new["dish_id"], "constraints": limits})
            turn.lead(f"Swapped {line['name']} for {new['name']}.")
            if c.quantity:
                result = await turn.use("update_cart_item", {"dish_id": new["dish_id"], "quantity": c.quantity, "constraints": limits})
        elif c.quantity is None:
            return {"error": "VALIDATION", "message": "Give a quantity, or set swap."}
        else:
            try:
                result = await turn.use("update_cart_item", {"dish_id": c.dish_id, "quantity": c.quantity, "constraints": limits})
            except TwiggyError as e:
                if e.code != "OVER_LIMIT" or len(a.changes) > 1:
                    raise
                await turn.ask_to_raise(cart, line, c.quantity)
                return None
            if c.quantity == 0:
                turn.lead(f"Removed {line['name']}.")
        turn.cart_changed(result["cart"])
    return None


def _differs(d: dict, line: dict, how: Change | None) -> bool:
    match how:
        case "cheaper":
            return d["price_inr"] < line["unit_price_inr"]
        case "milder":
            return d["spice_level"] < line["spice_level"]
        case "spicier":
            return d["spice_level"] > line["spice_level"]
        case "faster":
            return d["eta_minutes"] < line["eta_minutes"]
    return True


# ---------- what the model sees ----------

_search_schema = TOOLS["search_restaurants"].tool.input_schema["properties"]
_limits = {k: v for k, v in _search_schema["constraints"]["properties"].items() if k != "other_allergies"}  # code reads those from the user's words
CONSTRAINTS = {**_search_schema["constraints"], "properties": _limits, "description": "Limits for the whole order."}
QUERY = {
    "type": "string",
    "description": "Words of a dish name, e.g. \"kadai paneer\". Or an ingredient or kind, in the user’s words: \"aloo\". Not a diet, price or restaurant.",
}
_wish = {
    "query": QUERY,
    "cuisine": _search_schema["cuisine"],
    "min_spice": {"type": "integer", "description": "0 (none) to 5 (very hot). Spicy is 3."},
    "max_spice": {"type": "integer"},
    "max_price_inr": {"type": "integer", "description": "Per dish."},
    "prefer": {"type": "string", "enum": ["rating", "price", "speed"], "description": "What matters most."},
}
_dish_id = {"type": "string", "description": "e.g. D0001"}

WITHOUT = {"type": "array", "items": {"type": "string"}, "description": "Food, dishes or restaurants they don’t want."}
ORDER_FOOD = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array", "description": "One entry per dish, the main dish first.",
            "items": {"type": "object", "properties": {
                **_wish, "dish_id": {**_dish_id, "description": "Only an id from On screen or a tool result."}, "quantity": {"type": "integer"},
            }},
        },
        "restaurant": {"type": "string", "description": "Only if the user named one."},
        "without": WITHOUT,
        "constraints": CONSTRAINTS,
        "start_new_cart": {"type": "boolean", "description": "Only after the user agreed to drop their cart."},
    },
    "required": ["items"],
}
CHANGE_CART = {
    "type": "object",
    "properties": {
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "dish_id": {**_dish_id, "description": "A dish in the cart."},
                    "quantity": {"type": "integer", "description": "The new quantity. 0 removes it."},
                    "swap": {"type": "boolean", "description": "Swap it for another dish of this restaurant, described below."},
                    "swap_to_be": {"type": "string", "enum": ["cheaper", "milder", "spicier", "faster"], "description": "Compared with this dish."},
                    "swap_to": {"type": "string", "description": "Swap it for this dish_id."},
                    **{k: {f: x for f, x in v.items() if f != "description"} for k, v in _wish.items() if k != "cuisine"},
                },
                "required": ["dish_id"],
            },
        },
    },
    "required": ["changes"],
}
