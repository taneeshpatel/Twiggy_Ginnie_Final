"""Diet, allergen and limit rules. Every search, cart write, preview and order goes through these functions."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, get_args

from . import food
from .schemas import ALLERGENS, City, Cuisine, SessionConstraints

# Orders above this need a second, separate approval.
HIGH_VALUE_INR = 2000
CONFIRMATION_TTL_S = 5 * 60

ALLERGEN_LABEL = {
    "peanut": "Peanut", "tree_nut": "Tree nut", "dairy": "Dairy", "gluten": "Gluten", "soy": "Soy", "egg": "Egg", "shellfish": "Shellfish",
}
DIET_LABEL = {"veg": "Vegetarian", "jain": "Jain", "eggetarian": "Eggetarian", "nonveg": "Non-veg"}
STATUS_LABEL = {
    "PLACED": "Placed", "ACCEPTED": "Accepted", "PREPARING": "Preparing", "OUT_FOR_DELIVERY": "Out for delivery",
    "DELIVERED": "Delivered", "CANCELLED": "Cancelled",
}

# How people and models write a diet.
_DIET_WORDS = {"vegetarian": "veg", "pure veg": "veg", "vegan": "veg", "egg": "eggetarian", "non veg": "nonveg", "non vegetarian": "nonveg"}
DIET_RANK = {"jain": 0, "veg": 1, "eggetarian": 2, "nonveg": 3}


def diet_of(word: object) -> str | None:
    key = " ".join(str(word).lower().replace("-", " ").replace("_", " ").split())
    return key if key in DIET_LABEL else _DIET_WORDS.get(key)


# How cities were called, and what people call them still.
_CITY_WORDS = {"bangalore": "Bengaluru", "blr": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai", "poona": "Pune"}


def city_of(word: object) -> str | None:
    key = " ".join(str(word).lower().split())
    return next((c for c in get_args(City) if c.lower() == key), None) or _CITY_WORDS.get(key)


CUISINE_WORDS = [
    (re.compile(rf"\b({words})\b"), cuisine)
    for words, cuisine in [
        ("south indian|dosa|idli|vada|upma|sambar|uttapam", "South Indian"),
        ("north indian|dal makhani|butter chicken|kadai|naan|roti|paneer butter", "North Indian"),
        ("chinese|noodles|manchurian|hakka|schezwan|fried rice|kung pao", "Chinese"),
        ("street food|chaat|pav|puri|bhel|dabeli|roll", "Street Food"),
        ("healthy|salad|quinoa|millet|bowl|sprouts|diet food", "Healthy"),
        ("seafood|fish|prawns?|crab|shrimp", "Seafood"),
        ("biryani|biryanis|pulao", "Biryani"),
        ("desserts?|sweets?|meetha|mithai|brownie|jamun|rasmalai|custard|kheer", "Desserts"),
    ]
]


def cuisine_of(value: object) -> str | None:
    """The cuisine a model means by "dessert" or "south indian food"."""
    name = str(value or "").strip().lower()
    return next((c for c in get_args(Cuisine) if c.lower() == name), None) or next((c for pattern, c in CUISINE_WORDS if pattern.search(name)), None)


def stricter_diet(a: str, b: str | None) -> str:
    return b if b and DIET_RANK[b] < DIET_RANK[a] else a


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if diet == "jain":
        return veg_type == "veg" and jain_friendly
    if diet == "veg":
        return veg_type == "veg"
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    return True


_SYNONYMS = {
    "peanut": "peanut peanuts groundnut groundnuts moongphali moongfali mungfali singdana",
    "tree_nut": "almond almonds cashew cashews kaju badam walnut pistachio",
    "dairy": "milk lactose paneer cheese ghee curd doodh dahi makhan",
    "gluten": "wheat maida atta",
    "soy": "soya soybean",
    "egg": "eggs anda",
    "shellfish": "prawn prawns shrimp crab lobster jhinga",
}
SYNONYMS: dict[str, list[str]] = {word: [allergen] for allergen, words in _SYNONYMS.items() for word in words.split()}
SYNONYMS |= {"tree nut": ["tree_nut"], "tree nuts": ["tree_nut"]}
# "nuts" is ambiguous, so it tightens to both.
SYNONYMS |= {"nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"]}


def canonical_allergens(text: str) -> list[str]:
    """Map free text such as "groundnuts" or "nuts" onto canonical allergens."""
    key = text.strip().lower()
    return [key] if key in ALLERGENS else list(SYNONYMS.get(key, []))


def contained_allergens(allergens: list[str], veg_type: str) -> set[str]:
    """An egg-type dish always counts as containing egg, listed or not."""
    return set(allergens) | ({"egg"} if veg_type == "egg" else set())


def conflicting_allergens(allergens: list[str], veg_type: str, avoid: list[str]) -> list[str]:
    contains = contained_allergens(allergens, veg_type)
    return [a for a in avoid if a in contains]


def split_allergies(words: Iterable[str]) -> tuple[list[str], list[str]]:
    """Free text as the allergens that restaurants list, and the rest in one spelling: "machli" is fish."""
    listed: list[str] = []
    other: list[str] = []
    for text in words:
        word = " ".join(re.findall(r"[^\W\d_]+", text.lower()))[:30].strip()
        if word == "seafood":
            listed, other = [*listed, "shellfish"], [*other, "fish"]
        elif known := canonical_allergens(word) or canonical_allergens(word.replace(" ", "_")):
            listed += known
        elif word:
            other.append(food.meaning_of(word))
    return list(dict.fromkeys(listed)), list(dict.fromkeys(other))


@dataclass
class Limits:
    """The profile merged with anything stated in the conversation."""

    diet: str
    allergens: list[str] = field(default_factory=list)
    # Allergies no restaurant lists. Only the name and the usual recipe can say something about them.
    other: list[str] = field(default_factory=list)
    max_total_inr: int | None = None
    max_eta_minutes: int | None = None

    def allows_diet(self, dish: Any) -> bool:
        return diet_allows(self.diet, dish.veg_type, dish.jain_friendly)

    def conflicts(self, dish: Any) -> list[str]:
        return conflicting_allergens(dish.allergens, dish.veg_type, self.allergens)

    def usually_in(self, dish: Any) -> list[str]:
        """Those that the dish usually contains. None found is no promise: the restaurant doesn't list them."""
        return [word for word in self.other if not food.leaves_out(dish, [word]) or food.match(word, dish.name)]

    def suits(self, dish: Any) -> bool:
        return self.allows_diet(dish) and not self.conflicts(dish) and not self.usually_in(dish)


def limits_for(profile: dict, session: SessionConstraints | None = None) -> Limits:
    session = session or SessionConstraints()
    return Limits(
        diet=stricter_diet(profile["diet"], session.diet),
        allergens=list(dict.fromkeys([*profile["allergens"], *(session.exclude_allergens or [])])),
        other=list(dict.fromkeys([*profile["other_allergies"], *(session.other_allergies or [])])),
        max_total_inr=session.max_total_inr,
        max_eta_minutes=session.max_eta_minutes,
    )
