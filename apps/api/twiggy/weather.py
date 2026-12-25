"""What the weather is like in a city right now, and which dishes go with it. Data: Open-Meteo.com, or MET Norway when that can't answer. Both CC BY 4.0.

Only the city's own coordinates are sent, never a person's address. One answer
serves everyone in the city for half an hour. Weather is a nice extra: when the
service is slow or gone, nobody notices.

Open-Meteo counts its free limit per IP address, and hosts such as Render share one between many apps, so it can refuse us for
what others asked.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from typing import Literal

import httpx

from .catalog import CITY_CENTRES
from .food import base_name
from .util import utcnow

log = logging.getLogger("twiggy")

FRESH_S, RETRY_S = 1800, 300
TIMEOUT_S = 4
HOT_FROM, COLD_TO = 33, 16
COOL_TO = 22
Kind = Literal["rain", "hot", "cold"]
Feel = Literal["rain", "hot", "cold", "cool", "warm"]

_FRESHLY_FRIED = {"vada pav", "medu vada", "pav bhaji", "chole bhature", "aloo paratha", "veg manchurian", "chilli paneer", "masala dosa", "mysore masala dosa", "chicken kathi roll"}
_WARMING = {"dal makhani", "butter chicken", "rogan josh", "kadai paneer", "paneer butter masala", "millet khichdi", "aloo paratha", "chole bhature", "mutton biryani", "pav bhaji"}
_LIGHT = {"idli sambar", "lemon rice", "quinoa salad", "paneer tikka salad", "sprouts chaat", "bhel puri", "pani puri", "rava upma", "grilled chicken bowl"}
_STEAMING = {"idli sambar", "rava upma", "masala dosa", "mysore masala dosa", "veg dum biryani", "egg biryani", "hyderabadi chicken biryani"}
GOES_WITH: dict[Feel, set[str]] = {"rain": _FRESHLY_FRIED, "hot": _LIGHT, "cold": _WARMING, "cool": _WARMING | _STEAMING, "warm": _LIGHT}
_WARM_SWEETS, _COLD_SWEETS = {"gulab jamun", "chocolate brownie"}, {"rasmalai", "fruit custard"}

# What someone asks for who leaves the dish to Genie.
LEFT_OPEN = {"", "snack", "snacks", "food", "meal"}


@dataclass(frozen=True)
class Weather:
    city: str
    degrees: int
    raining: bool

    @property
    def kind(self) -> Kind | None:
        """Nothing on an ordinary day, so that weather is only mentioned when it matters."""
        return "rain" if self.raining else "hot" if self.degrees >= HOT_FROM else "cold" if self.degrees <= COLD_TO else None

    @property
    def feel(self) -> Feel:
        """For someone who asks what goes with the weather: an ordinary day has an answer too."""
        return self.kind or ("cool" if self.degrees <= COOL_TO else "warm")

    @property
    def sky(self) -> str:
        return f"{self.degrees}° and {'raining' if self.raining else 'dry'} in {self.city}"

    def suits(self, dish_name: str, asked: bool = False) -> bool:
        """`asked` is for a user who names the weather. Without it, only weather worth mentioning speaks for a dish."""
        name = base_name(dish_name)
        if not asked:
            return bool(self.kind) and name in GOES_WITH[self.kind]
        return name in GOES_WITH[self.feel] or name in (_COLD_SWEETS if self.feel in ("hot", "warm") else _WARM_SWEETS)

    def answer(self, dish_name: str) -> str:
        """What the weather is and why this dish goes with it, for a user who asked."""
        name = base_name(dish_name)
        if not self.suits(name, asked=True):
            return f"It’s {self.sky} right now."
        why = {"rain": "something hot off the pan", "hot": "something light", "warm": "something light"}.get(self.feel, "something warm")
        why = "a sweet that’s nice warm" if name in _WARM_SWEETS else "a sweet that’s served cold" if name in _COLD_SWEETS else why
        return f"It’s {self.sky} right now, so {why} is a good fit."

    def because(self) -> str:
        """Why this dish, in one sentence."""
        return {
            "rain": f"It’s raining in {self.city}, so I went for something hot off the pan.", "hot": f"It’s {self.degrees}° in {self.city}, so I kept it light.",
            "cold": f"It’s {self.degrees}° in {self.city}, so I went for something warming.",
        }.get(self.kind or "", "")

    def fact(self) -> str:
        """For the model, which can't know the weather otherwise and would talk about it all the same."""
        now = f"{self.degrees}°, {'raining' if self.raining else 'dry'}"
        return f"Weather in {self.city} now: {now}. Goes with it, if a search finds it: {', '.join(sorted(GOES_WITH[self.feel])[:5])}.{'' if self.kind else ' Mention it only if asked.'}"


class WeatherService:
    def __init__(self, url: str, backup_url: str = "", site: str = ""):
        self.url, self.backup_url = url, backup_url
        self.site = site  # MET Norway wants to know who is asking
        self._known: dict[str, tuple[float, Weather | None]] = {}  # until when, and what
        self._asking = Lock()

    def latest(self, city: str) -> Weather | None:
        """What is known already, without waiting for anything."""
        until, weather = self._known.get(city, (0.0, None))
        return weather if until > time.monotonic() else None

    def now(self, city: str) -> Weather | None:
        if not self.url.startswith("http"):
            return None
        with self._asking:
            if self._known.get(city, (0.0, None))[0] > time.monotonic():
                return self._known[city][1]
            weather = self._try(self._open_meteo, city)
            if not weather and self.backup_url.startswith("http"):
                weather = self._try(self._met_norway, city)
            self._known[city] = time.monotonic() + (FRESH_S if weather else RETRY_S), weather
            return weather

    @staticmethod
    def _try(ask: Callable[[str], Weather], city: str) -> Weather | None:
        try:
            return ask(city)
        except (httpx.HTTPError, LookupError, TypeError, ValueError) as e:
            why = f"answered {e.response.status_code}" if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
            log.info("no weather for %s from %s: %s", city, ask.__name__.strip("_"), why)
            return None

    def _open_meteo(self, city: str) -> Weather:
        lat, lng, _ = CITY_CENTRES[city]
        r = httpx.get(self.url, params={"latitude": lat, "longitude": lng, "current": "temperature_2m,precipitation"}, timeout=TIMEOUT_S)
        r.raise_for_status()
        current = r.json()["current"]
        return Weather(city, round(float(current["temperature_2m"])), float(current["precipitation"]) > 0)

    def _met_norway(self, city: str) -> Weather:
        lat, lng, _ = CITY_CENTRES[city]
        headers = {"User-Agent": f"Twiggy/1.0 {self.site}".strip()}
        r = httpx.get(self.backup_url, params={"lat": round(lat, 4), "lon": round(lng, 4)}, headers=headers, timeout=TIMEOUT_S)
        r.raise_for_status()
        hours = r.json()["properties"]["timeseries"]  # a cached answer can start an hour or two ago
        now = max((h for h in hours if datetime.fromisoformat(h["time"]) <= utcnow()), key=lambda h: h["time"], default=hours[0])["data"]
        return Weather(city, round(float(now["instant"]["details"]["air_temperature"])), float(now["next_1_hours"]["details"]["precipitation_amount"]) > 0)
