"""The menu catalogue, held in memory: 120 restaurants and 3,000 dishes that rarely change."""

import math
import re
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field, replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import db, food
from .injection import scan_description
from .policy import Limits, limits_for
from .schemas import SearchFilters, SessionConstraints

# Default delivery point per city (centroid of its restaurants), for profiles without a pinned address.
CITY_CENTRES = {
    "Bengaluru": (12.968, 77.5871, "Shivajinagar"),
    "Mumbai": (19.059, 72.8782, "Bandra East"),
    "Delhi": (28.6225, 77.2146, "Connaught Place"),
    "Hyderabad": (17.3892, 78.4804, "Abids"),
    "Chennai": (13.0689, 80.2747, "Egmore"),
    "Pune": (18.5116, 73.8745, "Camp"),
}
ROAD_FACTOR = 1.35
RIDER_KMPH = 18


@dataclass
class Restaurant:
    id: str
    name: str
    city: str
    cuisine: str
    description: str  # cleaned; the raw text never leaves the database
    description_flagged: bool
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


@dataclass
class Dish:
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    state: str = "on"  # or sold_out, or removed: only a partner can change it


# ---------- delivery time ----------


def haversine_km(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    d_lat, d_lng = math.radians(b_lat - a_lat), math.radians(b_lng - a_lng)
    h = math.sin(d_lat / 2) ** 2 + math.cos(math.radians(a_lat)) * math.cos(math.radians(b_lat)) * math.sin(d_lng / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def travel_minutes(km: float) -> int:
    return math.ceil(km * ROAD_FACTOR * 60 / RIDER_KMPH)


def eta_minutes(prep: list[int], restaurant: Restaurant, address: dict) -> int:
    """Slowest prep time in the order plus distance-based travel. Search, cart, preview and orders all use this."""
    km = haversine_km(restaurant.lat, restaurant.lng, address["lat"], address["lng"])
    return max(prep, default=0) + travel_minutes(km)


# ---------- catalogue ----------


@dataclass
class Catalog:
    restaurants: dict[str, Restaurant] = field(default_factory=dict)
    dishes: dict[str, Dish] = field(default_factory=dict)
    by_restaurant: dict[str, list[Dish]] = field(default_factory=lambda: defaultdict(list))
    partner_run: set[str] = field(default_factory=set)  # restaurants with a real person behind them

    def restaurant_card(self, r: Restaurant, address: dict) -> dict:
        km = haversine_km(r.lat, r.lng, address["lat"], address["lng"])
        return {
            "restaurant_id": r.id, "name": r.name, "city": r.city, "cuisine": r.cuisine,
            "description": r.description, "description_flagged": r.description_flagged,
            "rating": r.rating, "price_band": r.price_band, "open_hours": r.open_hours, "is_open": r.is_open,
            "distance_km": math.floor(km * 10 + 0.5) / 10, "travel_minutes": travel_minutes(km),
        }

    def dish_card(self, d: Dish, r: Restaurant, address: dict, limits: Limits, city: str) -> dict:
        reasons = []
        if not limits.allows_diet(d):
            reasons.append("DIET")
        if limits.conflicts(d) or limits.usually_in(d):
            reasons.append("ALLERGEN")
        if not r.is_open:
            reasons.append("RESTAURANT_CLOSED")
        if d.state != "on":
            reasons.append("SOLD_OUT")
        if r.city != city:
            reasons.append("OTHER_CITY")
        return {
            "dish_id": d.id, "name": d.name, "restaurant_id": r.id, "restaurant_name": r.name, "veg_type": d.veg_type,
            "jain_friendly": d.jain_friendly, "spice_level": d.spice_level, "allergens": d.allergens, "price_inr": d.price,
            "prep_minutes": d.prep_minutes, "eta_minutes": eta_minutes([d.prep_minutes], r, address), "rating": d.rating,
            "allowed_for_you": not reasons, "blocked_reasons": reasons,
        }

    def search(self, profile: dict, f: SearchFilters, hearts: Collection[str] = ()) -> dict:
        """What fits, the best first. `hearts` are ids of the user's favourite dishes, which come first on their restaurant's list."""
        found = self._search(profile, f, hearts)
        if not found["results"] and not any(found["excluded"].values()) and f.query and (meant := food.usual_spelling(f.query.lower())) != f.query.lower():
            return self._search(profile, f.model_copy(update={"query": meant}), hearts)  # "dessserrt"
        return found

    def _search(self, profile: dict, f: SearchFilters, hearts: Collection[str]) -> dict:
        limits = limits_for(profile, f.constraints)
        address = profile["address"]
        city = f.city or address["city"]
        query = f.query or ""
        # Words that describe a dish and stand in no name.
        veg_only = f.veg_only or bool(re.search(r"\b(vegetarian|shakahari)\b", query, re.I))
        min_spice = f.min_spice if f.min_spice is not None else 3 if re.search(r"\b(spicy|teekha)\b", query, re.I) else None
        # The stricter one: a filter never loosens what the user said.
        price_cap = min(filter(None, [f.max_price_inr, limits.max_total_inr]), default=None)
        eta_cap = min(filter(None, [f.max_eta_minutes, limits.max_eta_minutes]), default=None)
        saved = {(d.restaurant_id, food.base_name(d.name)) for i in hearts if (d := self.dishes.get(i))}  # all sizes share a heart
        excluded = {"diet": 0, "allergen": 0, "closed": 0, "other": 0}
        results = []

        for r in self.restaurants.values():
            if r.city != city or (f.cuisine and r.cuisine != f.cuisine) or (f.min_rating and r.rating < f.min_rating):
                continue
            matching, best = [], 0
            for d in self.by_restaurant[r.id]:
                fit = min(food.match(query, d.name, r.cuisine, r.name), food.MADE_OF)
                if not fit:
                    continue
                card = self.dish_card(d, r, address, limits, city)
                if "DIET" in card["blocked_reasons"]:
                    excluded["diet"] += 1
                elif "ALLERGEN" in card["blocked_reasons"]:
                    excluded["allergen"] += 1
                elif not r.is_open and f.open_only is not False:
                    excluded["closed"] += 1
                elif (
                    d.state != "on"
                    or (f.without and not food.leaves_out(d, f.without, r.name))
                    or (veg_only and d.veg_type != "veg")
                    or (price_cap and d.price > price_cap)
                    or (eta_cap and card["eta_minutes"] > eta_cap)
                    or (min_spice is not None and d.spice_level < min_spice)
                    or (f.max_spice is not None and d.spice_level > f.max_spice)
                ):
                    excluded["other"] += 1
                else:
                    matching.append((-fit, (r.id, food.base_name(d.name)) not in saved, card))
                    best = max(best, fit)
            if matching:
                # Food made of what was asked for comes before food that only has some of it.
                matching.sort(key=lambda m: (m[0], m[1], -m[2]["rating"], m[2]["eta_minutes"]))
                results.append((-best, {"restaurant": self.restaurant_card(r, address), "matching_dishes": [card for *_, card in matching[:6]]}))

        results.sort(key=lambda x: (not x[1]["restaurant"]["is_open"], x[0], -x[1]["restaurant"]["rating"], x[1]["restaurant"]["travel_minutes"]))
        return {"results": [found for _, found in results[: f.limit or 10]], "excluded": excluded}

    def sells(self, city: str, query: str) -> bool:
        """Whether a menu in the city has it at all, also when it is sold out or the place is closed for now."""
        return any(
            d.state != "removed" and food.match(query, d.name, r.cuisine, r.name)
            for r in self.restaurants.values() if r.city == city for d in self.by_restaurant[r.id]
        )

    def menu(self, profile: dict, restaurant_id: str, constraints: SessionConstraints | None = None) -> dict | None:
        r = self.restaurants.get(restaurant_id)
        if not r:
            return None
        limits = limits_for(profile, constraints)
        address = profile["address"]
        return {
            "restaurant": self.restaurant_card(r, address),
            "dishes": [self.dish_card(d, r, address, limits, address["city"]) for d in self.by_restaurant[r.id]],
        }


    def storefront(self, profile: dict, city: str) -> dict:
        """One city's restaurants with their whole menus, open and best rated first."""
        found = [
            {**self.menu(profile, r.id), "lat": r.lat, "lng": r.lng}
            for r in self.restaurants.values() if r.city == city and self.by_restaurant.get(r.id)  # a new one may have no dishes yet
        ]
        found.sort(key=lambda m: (not m["restaurant"]["is_open"], -m["restaurant"]["rating"], m["restaurant"]["travel_minutes"]))
        return {"city": city, "restaurants": found}


def public_restaurant(card: dict) -> dict:
    """Seller prose never reaches a model: it can carry injected instructions."""
    return {k: v for k, v in card.items() if k not in ("description", "description_flagged")}


def _restaurant(r: db.Restaurant) -> Restaurant:
    return Restaurant(
        r.id, r.name, r.city, r.cuisine, r.description_clean, r.description_flagged, r.lat, r.lng, r.rating, r.open_hours, r.is_open, r.price_band,
    )


def _dish(d: db.Dish) -> Dish:
    return Dish(d.id, d.restaurant_id, d.name, d.veg_type, d.jain_friendly, d.spice_level, d.allergens, d.price, d.prep_minutes, d.rating)


def load_catalog(s: Session) -> Catalog:
    """The dataset as delivered."""
    cat = Catalog()
    for r in s.scalars(select(db.Restaurant).where(~db.Restaurant.added_by_partner).order_by(db.Restaurant.id)):
        cat.restaurants[r.id] = _restaurant(r)
    for d in s.scalars(select(db.Dish).where(~db.Dish.added_by_partner).order_by(db.Dish.id)):
        cat.dishes[d.id] = _dish(d)
        cat.by_restaurant[d.restaurant_id].append(cat.dishes[d.id])
    return cat


def with_partners(s: Session, dataset: Catalog) -> Catalog:
    """The dataset with what partners added and changed. The dataset itself is left as it is."""
    restaurants, dishes = dict(dataset.restaurants), dict(dataset.dishes)
    restaurants |= {r.id: _restaurant(r) for r in s.scalars(select(db.Restaurant).where(db.Restaurant.added_by_partner).order_by(db.Restaurant.id))}
    dishes |= {d.id: _dish(d) for d in s.scalars(select(db.Dish).where(db.Dish.added_by_partner).order_by(db.Dish.id))}
    live = Catalog(restaurants, dishes)
    for row in s.scalars(select(db.RestaurantSettings)):
        changes = {"is_open": row.is_open}
        if row.open_hours is not None:
            changes["open_hours"] = row.open_hours
        if row.description is not None:
            changes["description"], changes["description_flagged"] = scan_description(row.description)
        live.partner_run.add(row.restaurant_id)
        restaurants[row.restaurant_id] = replace(restaurants[row.restaurant_id], **changes)
    for row in s.scalars(select(db.DishChange)):
        changes = {k: v for k in ("price", "prep_minutes", "allergens") if (v := getattr(row, k)) is not None}
        dishes[row.dish_id] = replace(dishes[row.dish_id], state=row.state, **changes)
    for d in dishes.values():
        if d.state != "removed":  # old orders still need its name
            live.by_restaurant[d.restaurant_id].append(d)
    return live
