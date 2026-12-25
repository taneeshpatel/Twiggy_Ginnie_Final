"""What food words mean: "potato", "aloo" and "batata" are one thing, and a masala dosa has it inside.

The dataset gives a dish a name, but no ingredients, so a search by name alone can't answer "something made of potato".
This file knows the usual recipe of the dishes on the menus and the English and Hindi words people use. It is about
taste, never about safety: a kitchen may cook differently, and allergies are checked against the allergens it declares.

A dish that a restaurant adds later is understood by the words in its name.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .spelling import ASKED_WITH, Speller

# One meaning, and every way to say it.
WORDS = {
    # ingredients
    "potato": "potato|potatoes|aloo|aaloo|alu|aalu|batata|batate|spud",
    "paneer": "paneer|panner|panir|paner|cottage cheese|cheese|cheesy",
    "chicken": "chicken|murgh|murg|murga|kukkad",
    "mutton": "mutton|lamb|gosht|goat",
    "egg": "egg|eggs|anda|ande|omelette",
    "fish": "fish|machli|machhli|macchi|meen",
    "prawn": "prawn|prawns|shrimp|shrimps|jhinga",
    "crab": "crab|kekda",
    "rice": "rice|chawal|pulao|pulav",
    "wheat": "wheat|gehu|atta|maida",
    "lentil": "lentil|lentils|dal|daal|dhal|urad|moong",
    "chickpea": "chickpea|chickpeas|chole|chhole|channa|chana|garbanzo",
    "peanut": "peanut|peanuts|moongphali|mungfali|groundnut|groundnuts",
    "sprouts": "sprout|sprouts",
    "millet": "millet|millets|bajra|jowar|ragi",
    "quinoa": "quinoa",
    "semolina": "semolina|rava|sooji|suji",
    "tomato": "tomato|tomatoes|tamatar",
    "onion": "onion|onions|pyaz|pyaaz|kanda",
    "garlic": "garlic|lehsun|lasun",
    "coconut": "coconut|nariyal",
    "capsicum": "capsicum|bell pepper|shimla mirch",
    "cauliflower": "cauliflower|gobi|gobhi",
    "cabbage": "cabbage|patta gobhi",
    "peas": "peas|matar|mutter",
    "vegetables": "vegetable|vegetables|veggies|sabzi|sabji|subzi",
    "lemon": "lemon|nimbu|lime",
    "chocolate": "chocolate|choco|chocolaty|cocoa",
    "fruit": "fruit|fruits|fruity|phal",
    "milk": "milk|doodh|milky",
    "jaggery": "jaggery|gud",
    # kinds
    "bread": "bread|breads|paratha|parantha|pav",
    "noodles": "noodle|noodles|chowmein|chow mein|hakka",
    "curry": "curry|curries|gravy|saalan|salan",
    "sweet": "sweet|sweets|dessert|desserts|meetha|mithai|sugary",
    "snack": "snack|snacks|chaat|street food|namkeen|chatpata|chatpati|tangy|munchies|starter|starters",
    "breakfast": "breakfast|nashta|naashta",
    "fried": "fried|deep fried|tala hua",
    "crunchy": "crunchy|crispy|crisp|kurkura",
    "grilled": "grilled|tandoori|barbecue|bbq|roasted",
    "salad": "salad|salads",
    "meat": "meat|meaty|non veg|nonveg|non vegetarian",
    "protein": "protein|high protein|protein rich",
    "roll": "roll|rolls|wrap|wraps|frankie",
    # asked for often, on no menu here
    "burger": "burger|burgers", "pizza": "pizza|pizzas", "samosa": "samosa|samosas", "momos": "momo|momos|dumpling|dumplings", "pasta": "pasta|macaroni|spaghetti",
    "sandwich": "sandwich|sandwiches|toast", "fries": "fries|french fries|chips|wedges", "ice cream": "ice cream|icecream|kulfi", "cake": "cake|cakes|pastry",
    "soup": "soup|soups|soupy|shorba|broth", "drink": "drink|drinks|juice|lassi|coffee|tea|chai|coke|cola|soda|shake|milkshake|smoothie|buttermilk|chaas",
    "mango": "mango|mangoes|aam", "mushroom": "mushroom|mushrooms", "spinach": "spinach|palak", "okra": "okra|bhindi", "aubergine": "aubergine|brinjal|eggplant|baingan",
    "kebab": "kebab|kebabs|kabab|kabob", "poha": "poha", "maggi": "maggi|ramen", "beef": "beef", "naan": "naan|nan|kulcha", "roti": "roti|chapati|phulka", "sushi": "sushi", "taco": "taco|tacos|burrito|burritos|nachos", "shawarma": "shawarma|falafel|hummus",
    "donut": "donut|donuts|doughnut|doughnuts", "pancake": "pancake|pancakes|waffle|waffles", "dhokla": "dhokla", "steak": "steak|steaks", "pork": "pork|bacon|ham", "duck": "duck", "kidney beans": "rajma|kidney beans",
}

# What comes closest to something no menu has.
CLOSEST = {
    "burger": "bread snack", "pizza": "bread", "samosa": "potato snack", "momos": "noodles", "pasta": "noodles", "sandwich": "bread", "fries": "potato", "ice cream": "sweet",
    "cake": "sweet", "soup": "lentil", "mango": "fruit", "mushroom": "vegetables", "spinach": "vegetables", "okra": "vegetables", "aubergine": "vegetables", "kebab": "grilled",
    "poha": "breakfast", "maggi": "noodles", "beef": "mutton", "pork": "chicken", "duck": "chicken", "kidney beans": "lentil", "cauliflower": "vegetables",
    "naan": "bread", "roti": "bread", "sushi": "rice", "taco": "roll", "shawarma": "roll", "donut": "sweet", "pancake": "sweet", "dhokla": "snack", "steak": "grilled",
}

# The usual recipe: what the dish is made of or is, and after the bar what is only also in it.
RECIPES = {
    "aloo paratha": "potato wheat bread breakfast",
    "bhel puri": "snack crunchy | potato onion tomato peanut lemon",
    "butter chicken": "chicken curry | tomato onion garlic milk",
    "chettinad chicken": "chicken curry | coconut onion garlic tomato",
    "chicken kathi roll": "chicken roll bread snack | egg onion wheat",
    "chilli paneer": "paneer fried | capsicum onion garlic",
    "chocolate brownie": "chocolate sweet | egg milk wheat",
    "chole bhature": "chickpea bread | fried breakfast wheat onion garlic tomato",
    "crab masala": "crab curry | onion garlic tomato",
    "dabeli": "potato bread snack | peanut onion",
    "dal makhani": "lentil curry | milk tomato onion garlic",
    "egg biryani": "egg rice | onion garlic",
    "egg fried rice": "egg rice | vegetables garlic",
    "fish fry": "fish fried | crunchy garlic",
    "fruit custard": "fruit milk sweet",
    "grilled chicken bowl": "chicken grilled | vegetables",
    "gulab jamun": "sweet milk",
    "hyderabadi chicken biryani": "chicken rice | onion garlic",
    "idli sambar": "rice lentil breakfast | vegetables",
    "jeera rice": "rice",
    "kadai paneer": "paneer curry | capsicum tomato onion garlic",
    "kung pao chicken": "chicken | peanut capsicum garlic",
    "lemon rice": "rice lemon | peanut lentil",
    "masala dosa": "potato rice breakfast | lentil crunchy onion",
    "medu vada": "lentil fried breakfast crunchy snack",
    "millet khichdi": "millet lentil | vegetables",
    "mutton biryani": "mutton rice | onion garlic",
    "mysore masala dosa": "potato rice breakfast | lentil crunchy onion garlic",
    "paneer biryani": "paneer rice | onion garlic",
    "paneer butter masala": "paneer curry | tomato onion garlic milk",
    "paneer tikka salad": "paneer salad grilled | vegetables onion",
    "pani puri": "snack crunchy | potato chickpea",
    "pav bhaji": "potato vegetables bread snack | peas cauliflower capsicum tomato onion garlic",
    "peanut chikki": "peanut jaggery sweet crunchy",
    "prawn curry": "prawn curry | coconut onion garlic tomato",
    "quinoa salad": "quinoa salad vegetables",
    "rasmalai": "sweet milk",
    "rava upma": "semolina breakfast | vegetables onion",
    "rogan josh": "mutton curry | onion garlic",
    "schezwan fried rice": "rice | vegetables garlic",
    "sprouts chaat": "sprouts snack | lentil onion tomato",
    "vada pav": "potato bread snack | fried garlic",
    "veg dum biryani": "rice vegetables | potato onion garlic",
    "veg hakka noodles": "noodles vegetables | cabbage garlic wheat",
    "veg manchurian": "vegetables | cabbage fried garlic",
    "veg thali": "vegetables lentil bread rice",
}
MEAT = {"chicken", "mutton", "fish", "prawn", "crab"}
PROTEIN = MEAT | {"paneer", "egg", "sprouts", "chickpea", "lentil", "quinoa"}
# A word of a dish's name that would mislead: Pani Puri has no "pani", and Schezwan Fried Rice isn't fried food.
KINDS = {"bread", "noodles", "curry", "sweet", "snack", "breakfast", "fried", "crunchy", "grilled", "salad", "meat", "protein", "roll"}

# For "anything but South Indian".
KITCHENS = {
    "south indian": {"masala dosa", "mysore masala dosa", "idli sambar", "medu vada", "rava upma", "lemon rice", "chettinad chicken"},
    "north indian": {
        "aloo paratha", "butter chicken", "chole bhature", "dal makhani", "jeera rice", "kadai paneer", "paneer butter masala", "rogan josh", "veg thali",
    },
    "chinese": {"chilli paneer", "egg fried rice", "kung pao chicken", "schezwan fried rice", "veg hakka noodles", "veg manchurian"},
}

NAMED, MADE_OF, HAS_SOME, AT_THE_PLACE = 4, 3, 2, 1  # how well a dish answers a word

_MEANING = {phrase: meaning for meaning, phrases in WORDS.items() for phrase in phrases.split("|")}
_PHRASE = re.compile(rf"\b({'|'.join(sorted(map(re.escape, _MEANING), key=len, reverse=True))})\b")
_DISH_WORDS = {w for name in RECIPES for w in name.split()} - {"veg"}  # a diet, not a dish
_ANY_FOOD = re.compile(rf"\b({'|'.join(sorted(map(re.escape, {*_MEANING, *_DISH_WORDS, *(w + 's' for w in _DISH_WORDS)}), key=len, reverse=True))})\b")
_speller = Speller({*ASKED_WITH, *_DISH_WORDS, *(w for phrase in _MEANING for w in phrase.split())})
respell = _speller.text
_EMPTY = set(
    "a an the some something anything any of in on for to me my is are made make with and aur or ya ka ki ke wala wali wale waala kuch koi dish dishes food foods item "
    "items khana khane meal meals lunch dinner tasty good nice best vegetarian shakahari spicy teekha cuisine style type please based containing contains loaded filled".split()
)

# What a model adds to a search to describe a dish. No dish or restaurant is called that, so searching for it finds nothing.
_DESCRIBES = re.compile(r"\b(?:light|lighter|halka|savou?ry|salty|refreshing|cooling|warm|warming|cozy|cosy|hearty|comforting|comfort|filling|weather|suitable|non|not|no|other than|veg)\b")


def words_of(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]


def base_name(name: str) -> str:
    """"Kadai Paneer (Regular)" is kadai paneer."""
    return re.sub(r"\s*\(.*?\)", "", name).strip().lower()


def meaning_of(word: str) -> str:
    """"Machli" is fish. A word we don't know stays as it is."""
    return _MEANING.get(word) or _MEANING.get(word.removesuffix("s")) or word


def near(a: str, b: str) -> bool:
    """One typo allowed in longer words ("panner" is paneer, "kadhai" is kadai)."""
    if a == b or a.removesuffix("s") == b:
        return True
    if min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 1:
        return False
    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i, j = i + 1, j + 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(a) >= len(b):
            i += 1
        if len(b) >= len(a):
            j += 1
    return edits + (len(a) - i) + (len(b) - j) <= 1


@lru_cache(4096)
def recipe(name: str) -> tuple[frozenset[str], frozenset[str]]:
    """What a dish mainly is, and what is also in it."""
    base = base_name(name)
    main, _, also = RECIPES.get(base, "").partition("|")
    mainly = set(main.split())
    if not mainly:
        mainly = {_MEANING[p] for p in _PHRASE.findall(base)}
    if mainly & MEAT:
        mainly.add("meat")
    # Lentils ground into a fried snack are no protein meal.
    if mainly & PROTEIN and not (mainly & PROTEIN == {"lentil"} and {"fried", "rice"} & (mainly | set(also.split()))):
        mainly.add("protein")
    return frozenset(mainly), frozenset(also.split())


@dataclass(frozen=True)
class Need:
    """One thing a search asks for."""

    words: tuple[str, ...]
    meaning: str | None

    @property
    def is_food(self) -> bool:
        return self.meaning is not None or any(_starts(w, _DISH_WORDS) for w in self.words)


@lru_cache(1024)
def needs(query: str) -> tuple[tuple[Need, ...], ...]:
    """"Aloo or paneer curry" is potato, or else paneer and curry."""
    choices = []
    for part in re.split(r"\b(?:or|ya)\b|/", query.lower()):
        text, found, at = " ".join(words_of(part)), [], 0
        for m in _PHRASE.finditer(text):
            found += [Need((w,), None) for w in text[at:m.start()].split() if w not in _EMPTY]
            found.append(Need(tuple(m[0].split()), _MEANING[m[0]]))
            at = m.end()
        found += [Need((w,), None) for w in text[at:].split() if w not in _EMPTY and (len(w) > 1 or w.isdigit())]
        if found:
            choices.append(tuple(found))
    return tuple(choices)


def search_words(query: str, unwanted: Iterable[str] = ()) -> str | None:
    """A model's search without the words that only describe ("light sweet") or that the user ruled out ("not sweet")."""
    text = _DESCRIBES.sub(" ", " ".join(words_of(query)))
    if unwanted:
        text = _PHRASE.sub(lambda m: " " if _MEANING[m[0]] in unwanted else m[0], text)
    left = " ".join(text.split())
    return (query if left == " ".join(words_of(query)) else left) if needs(left) else None


def _starts(term: str, words: Iterable[str]) -> bool:
    """A term starts some word. One with digits must be the whole word, so "Spice House 7" isn't 71."""
    if any(c.isdigit() for c in term):
        return term in words
    stem = term[:-1] if len(term) > 3 and term.endswith("s") and not term.endswith("ss") else term
    return any(w.startswith(stem) for w in words)


def _meets(need: Need, name: str, cuisine: str, place: str, is_place: bool) -> int:
    in_name = words_of(name)
    if all(_starts(w, in_name) for w in need.words):
        return NAMED
    if need.meaning:
        mainly, also = recipe(name)
        if need.meaning not in KINDS and need.meaning in {_MEANING.get(w) for w in in_name}:
            return NAMED
        if need.meaning in mainly:
            return MADE_OF
        if need.meaning in also:
            return HAS_SOME
    if all(_starts(w, words_of(cuisine)) for w in need.words):
        return MADE_OF
    return AT_THE_PLACE if is_place and all(_starts(w, words_of(place)) for w in need.words) else 0


@lru_cache(65536)
def match(query: str, name: str, cuisine: str = "", place: str = "") -> int:
    """How well a dish answers a search, 0 for not at all. Everything asked for has to be there.

    A restaurant's name counts only when the search has a word that isn't food: "Dosa Co 25" is a place, but "dosa" is a
    dish, and Dosa Co 25 also sells other things.
    """
    choices = needs(query)
    if not choices:
        return NAMED
    return max(min(_meets(n, name, cuisine, place, not all(x.is_food for x in c)) for n in c) for c in choices)


def _is_unwanted(word: str, name: str, jain: bool, place: str) -> bool:
    if word in ("onion", "garlic"):
        return not jain
    if word in KITCHENS:
        return base_name(name) in KITCHENS[word]
    if " " in word and word in RECIPES:  # "apart from kadai paneer" says nothing about other paneer
        return base_name(name) == word
    # "No dosa" says nothing about a restaurant called Dosa Cafe 21.
    return bool(match(word, name)) or bool(place) and (place == word or not _ANY_FOOD.fullmatch(word) and place.startswith(f"{word} "))


def leaves_out(dish: Any, unwanted: Iterable[str], place: str = "") -> bool:
    """Whether a dish is none of these and usually has none of them in it, not even a little. A restaurant can be unwanted too.

    For onion and garlic the Jain mark says it better than the recipe.
    """
    jain, name = (dish["jain_friendly"], dish["name"]) if isinstance(dish, dict) else (dish.jain_friendly, dish.name)
    place = (place or (dish.get("restaurant_name", "") if isinstance(dish, dict) else "")).lower()
    return not any(_is_unwanted(word, name, jain, place) for word in unwanted)


def made_of(name: str) -> list[str]:
    """The usual ingredients of a dish, the main ones first. Kinds of food, such as "snack", are left out."""
    main, _, also = RECIPES.get(base_name(name), "").partition("|")
    return [w for w in [*main.split(), *also.split()] if w not in KINDS]


def lightness(name: str) -> int:
    """How light a dish usually is, compared with others: steamed rice and lentils are, fried snacks and sweets aren't."""
    mainly, also = recipe(name)
    if "sweet" in mainly or "fried" in mainly | also:
        return -2
    if mainly & {"salad", "grilled", "sprouts", "quinoa", "millet"} or {"rice", "lentil"} <= mainly:
        return 2
    return -("milk" in also) - ("snack" in mainly)


def suits_meal(name: str, meal: str | None) -> int:
    """Whether a dish is what people eat at that time of day. Nobody who asks for dinner means a vada."""
    mainly, _ = recipe(name)
    if meal in ("lunch", "dinner"):
        return -4 if "sweet" in mainly else -2 if mainly & {"snack", "breakfast"} else 1
    if meal == "breakfast":
        return 3 if "breakfast" in mainly else -1
    if meal == "snack":
        return 2 if "snack" in mainly else -1
    return 0


def is_sweet(name: str) -> bool:
    return "sweet" in recipe(name)[0]


def share(a: str, b: str) -> bool:
    """Whether two searches are about the same food: "aloo" and "masala dosa" are, "aloo" and "rasmalai" aren't."""
    return bool(match(a, b) or match(b, a)) or any(match(a, name) and match(b, name) == NAMED for name in RECIPES)


def wants_sweet(query: str) -> bool:
    return any(is_sweet(name) and match(query, name) for name in RECIPES) or "sweet" in closest(query)


def why(query: str, name: str) -> str:
    """"Usually made with potato." when the name of the dish doesn't show it."""
    found = [n for choice in needs(query) for n in choice if n.meaning and n.meaning not in KINDS and _meets(n, name, "", "", False) in (MADE_OF, HAS_SOME)]
    return f"Usually made with {found[0].meaning}." if found else ""


def _like(need: Need) -> str:
    """What the dishes that answer a wish mostly are: chocolate is something sweet, a biryani is rice."""
    kinds = Counter(k for name in RECIPES if _meets(need, name, "", "", False) >= MADE_OF for k in recipe(name)[0])
    return " ".join(k for k, _ in kinds.most_common() if k not in need.words and k != need.meaning and k not in ("meat", "protein"))


def closest(query: str) -> list[str]:
    """Searches for something similar, when nothing matches all of it: first the parts of the wish, then what comes near."""
    foods = [n for choice in needs(query) for n in choice if n.is_food]
    parts = [" ".join(n.words) for n in foods] if len(foods) > 1 else []
    # An ingredient says more about a wish than a kind of dish does.
    parts.sort(key=lambda p: _MEANING.get(p) in KINDS)
    near_it = [CLOSEST.get(n.meaning) or _like(n) for n in foods]
    near_it = [words for words in near_it if words]
    return list(dict.fromkeys([*parts, *near_it, *(w for words in near_it for w in words.split())]))


# ---------- what a message asks for ----------

_FILL = r"(?:(?:a|an|any|the|more|much|too|some|of|with|made|want|to|eat|have|add|put|me|us|give|show|suggest|recommend|bring|send|like|something|anything|dish|dishes)\s+)*"
_FOOD = _ANY_FOOD.pattern.removeprefix(r"\b").removesuffix(r"\b")
_LIST = rf"{_FOOD}(?:\s*(?:,|and|or|nor|aur|ya)?\s*(?:no\s+)?{_FOOD})*"
_UNWANTED = [
    re.compile(rf"\b(?:no|not|without|other than|apart from|aside from|(?:any|every|some)thing but|excluding|except for|besides|bina|avoid|except|skip|hate|bored (?:of|with)|tired of|sick of|fed up (?:of|with)|don'?t|do not|doesn'?t|nothing|never|(?:can'?t|cannot|can not)(?: (?:tolerate|digest|stand|take|handle))?|so over)\s+{_FILL}(?P<what>{_LIST})\b"),
    # "I had dosa in the morning" asks for something else.
    re.compile(rf"\b(?:had|ate|eaten)\s+{_FILL}(?P<what>{_LIST})\s+(?:in the|this|for (?:breakfast|lunch|dinner)|today|yesterday|earlier|last|just now)\b"),
    re.compile(rf"\b(?P<what>{_LIST})[\s-]+(?:ke bina|ke alawa|ke siwa|(?:ko )?chh?od (?:ke|kar|kr)|se (?:(?:pet|mann|man|dil) bhar|bore|bor|thak|pak|tang)|nahi|nahin|mat|free)\b"),
]
_ONE = rf"no\s+(?:{_FOOD})"
_NO_AND_NO = re.compile(rf"\b{_ONE}(?:\s*(?:,|and|aur)?\s*{_ONE})+\b")  # "no onion no garlic paneer" still wants paneer
_LONG = {w for w in {*_MEANING, *_DISH_WORDS} if len(w) > 5 and " " not in w and _MEANING.get(w) not in KINDS}
_NOT_FOOD = {"better", "butler", "bitter", "batter", "matter"}
_WITH_A_DRINK = re.compile(r"\b(?:with|for)\s+(?:my\s+|a\s+|evening\s+|morning\s+)*(?:tea|chai|coffee)\b|\b(?:chai|tea|coffee) ke saath\b")


# Words that people often spell another way, and that are more than a slip away. The others are matched by `respell` and `_spelled`.
_SPELLINGS = {
    "idly": "idli", "idlis": "idli", "dosai": "dosa", "dhosa": "dosa", "dosha": "dosa", "wada": "vada", "vadai": "vada", "chikn": "chicken", "chiken": "chicken", "chikan": "chicken",
    "biriyani": "biryani", "briyani": "biryani", "biriani": "biryani", "bhajji": "bhaji", "manchuria": "manchurian", "spicey": "spicy", "restraunt": "restaurant", "restraunts": "restaurants",
    "poori": "puri", "poories": "puri", "momoes": "momos", "chekout": "checkout",
}
# "Pavbhaji" and "masaladosa": a dish's name written as one word.
_SPELLINGS.update({name.replace(" ", ""): name for name in RECIPES if " " in name})
_SPELLED_SO = re.compile(rf"\b(?:{'|'.join(_SPELLINGS)})\b")


def usual_spelling(text: str) -> str:
    return respell(_SPELLED_SO.sub(lambda m: _SPELLINGS[m[0]], text))


@lru_cache(4096)
def _spelled(word: str) -> str:
    """"Biriyani" is biryani. Only for long words, since short ones are too often another word."""
    if len(word) < 6 or word in _NOT_FOOD or _ANY_FOOD.fullmatch(word):
        return word
    return next((w for w in sorted(_LONG) if near(word, w)), word)


def without_food(raw: str) -> str:
    """A message without the food words we know."""
    text = re.sub(r"[^\w\s₹'-]", " ", usual_spelling(raw.lower().replace("’", "'")))
    return _ANY_FOOD.sub(" ", " ".join(_spelled(w) for w in text.split()))


def asked_for(raw: str) -> tuple[str, list[str], str]:
    """The food words of a message as a search, the meanings the user doesn't want, and the message without the latter."""
    # A sentence ends a list: "no maggi? noodles then" still wants noodles.
    text = re.sub(r"[^\w\s,;'-]", " ", re.sub(r"[?!]|\.(?!\d)", " ; ", usual_spelling(raw.lower().replace("’", "'"))))
    text = " ".join(_spelled(w) for w in _WITH_A_DRINK.sub(" ", text).split())
    unwanted: list[str] = []
    for m in _NO_AND_NO.finditer(text):
        unwanted += [_MEANING.get(p, p) for p in _ANY_FOOD.findall(m[0])]
    text = _NO_AND_NO.sub(" , ", text)
    for pattern in _UNWANTED:
        for m in pattern.finditer(text):
            unwanted += [_MEANING.get(p, p) for p in _ANY_FOOD.findall(m["what"])]
        text = pattern.sub(" , ", text)
    wanted: list[str] = []
    either = False
    for m in re.finditer(rf"{_ANY_FOOD.pattern}|\b(or|ya)\b", text):
        if m[2]:
            either = bool(wanted)
            continue
        if m[1] in wanted:
            continue
        wanted += ["or", m[1]] if either else [m[1]]
        either = False
    return " ".join(wanted), list(dict.fromkeys(unwanted)), text
