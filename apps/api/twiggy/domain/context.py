from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from ..catalog import Catalog, load_catalog, with_partners
from ..config import Config
from ..db import Database, RestaurantSettings
from ..weather import WeatherService
from .events import EventBus

if TYPE_CHECKING:
    from .cart import CartService
    from .fulfilment import FulfilmentService
    from .groups import GroupService
    from .orders import OrderService


log = logging.getLogger("twiggy")


@dataclass
class Context:
    """Everything a request handler or tool needs."""

    config: Config
    db: Database
    catalog: Catalog  # the dataset as delivered
    live: Catalog = field(init=False)  # the dataset with what partners changed
    closing: dict[str, datetime] = field(init=False)  # when each open partner restaurant closes by itself
    events: EventBus = field(default_factory=EventBus)
    _refreshing: Lock = field(default_factory=Lock, repr=False)
    carts: CartService = field(init=False)
    orders: OrderService = field(init=False)
    fulfilment: FulfilmentService = field(init=False)
    groups: GroupService = field(init=False)
    weather: WeatherService = field(init=False)

    def __post_init__(self):
        from .cart import CartService
        from .fulfilment import FulfilmentService
        from .groups import GroupService
        from .orders import OrderService

        self.carts = CartService(self)
        self.orders = OrderService(self)
        self.fulfilment = FulfilmentService(self)
        self.groups = GroupService(self)
        self.weather = WeatherService("" if self.config.env == "test" else self.config.weather_url, self.config.weather_backup_url, self.config.public_origin)
        self.refresh_live()

    def refresh_live(self) -> None:
        """After a partner changed something. Replaced in one go, so a search never sees half of it."""
        from .kitchen import all_day, closing_time

        with self._refreshing, self.db.read() as s:
            self.live = with_partners(s, self.catalog)
            opened = dict(s.execute(select(RestaurantSettings.restaurant_id, RestaurantSettings.opened_at).where(RestaurantSettings.is_open)).all())
        self.closing = {r: closing_time(self.live.restaurants[r].open_hours, at) for r, at in opened.items() if at and not all_day(self.live.restaurants[r].open_hours)}

    def catalog_for(self, profile: dict) -> Catalog:
        """Test-token accounts always see the original dataset, so a partner's changes can't alter official results."""
        return self.catalog if profile["is_eval"] else self.live


def build_context(config: Config) -> Context:
    """Opens the database, creates and seeds it on first use, and loads the catalogue."""
    from ..seed import seed

    if config.production and not config.database_url:
        raise RuntimeError("Set DATABASE_URL to a Postgres database in production.")
    database = Database(config.database_url)
    try:
        database.migrate()
    except OperationalError as e:
        raise RuntimeError(f"Can't open the {database.label}. Is it running, and is DATABASE_URL right? See docs/DATABASE.md. ({e.orig})") from None
    log.info("using %s%s", database.label, "" if config.database_url else " (set DATABASE_URL to use Postgres)")
    with database.read() as s:
        catalog = load_catalog(s)
    if not catalog.dishes:
        report = seed(database)
        print(f"seeded {report['restaurants']} restaurants, {report['dishes']} dishes", flush=True)
        with database.read() as s:
            catalog = load_catalog(s)
    return Context(config, database, catalog)
