"""Database tables and sessions.

Postgres, through DATABASE_URL. Without one, a SQLite file, so the project can be
tried and tested with nothing installed. The same code runs on both. Writes are
serialised by SELECT ... FOR UPDATE on Postgres and by BEGIN IMMEDIATE on SQLite.

After changing a table here, add a migration (docs/DATABASE.md).
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.util import CommandError
from sqlalchemy import (
    JSON, CheckConstraint, Connection, DateTime, ForeignKey, Index, LargeBinary, String, TypeDecorator, create_engine, event, exc, inspect, text,
)
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import API_DIR
from .util import utcnow

ORDER_STATUSES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED")

# A hosted database may drop a connection that has been quiet for longer than this, so it is tested before use.
IDLE_S = 30


class UtcDateTime(TypeDecorator):
    """Aware UTC datetimes on both databases (SQLite drops the time zone)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(timezone.utc) if value is not None else None

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: UtcDateTime, list[str]: JSON, dict[str, str]: JSON}


def _unique_when(name: str, column: str, condition: str) -> Index:
    """At most one row per value of `column` among the rows that match the condition. The database enforces it."""
    return Index(name, column, unique=True, sqlite_where=text(condition), postgresql_where=text(condition))


def _fk(target: str, cascade: bool = True, **kw):
    return mapped_column(ForeignKey(target, ondelete="CASCADE" if cascade else None), **kw)


def insert_into(s: Session, table):
    """INSERT with ON CONFLICT, which both databases have but SQLAlchemy keeps per dialect."""
    return (postgresql if s.get_bind().dialect.name == "postgresql" else sqlite).insert(table)


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description_raw: Mapped[str]  # as delivered, kept for audit only
    description_clean: Mapped[str]  # injected instructions removed
    description_flagged: Mapped[bool]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]
    added_by_partner: Mapped[bool] = mapped_column(default=False)  # not in the dataset, so test accounts never see it


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("price > 0"),
        CheckConstraint("spice_level BETWEEN 0 AND 5"),
        CheckConstraint("veg_type IN ('veg','egg','nonveg')"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = _fk("restaurants.id", cascade=False, index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]]
    price: Mapped[int]  # whole rupees, like every dataset price
    prep_minutes: Mapped[int]
    rating: Mapped[float]
    added_by_partner: Mapped[bool] = mapped_column(default=False)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("diet IN ('veg','jain','eggetarian','nonveg')"), CheckConstraint("budget_inr > 0"))
    id: Mapped[str] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str | None]  # null for eval users, who only have a token
    name: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list[str]]
    budget_inr: Mapped[int]
    address_label: Mapped[str]
    address_line: Mapped[str]
    city: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    onboarded: Mapped[bool] = mapped_column(default=False)
    profile_version: Mapped[int] = mapped_column(default=1)
    other_allergies: Mapped[list[str]] = mapped_column(default=list, server_default="[]")  # in their own words: no restaurant lists these
    usuals_since: Mapped[datetime] = mapped_column(default=lambda: datetime(1970, 1, 1, tzinfo=timezone.utc))
    is_eval: Mapped[bool] = mapped_column(default=False)
    is_admin: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class WebSession(Base):
    """A browser that is signed in. Signing out deletes it, so a copied cookie stops working too."""

    __tablename__ = "web_sessions"
    id: Mapped[str] = mapped_column(primary_key=True)  # sha256; the id itself is only in the cookie
    user_id: Mapped[str] = _fk("users.id", index=True)
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class GoogleAccount(Base):
    """The Google account a user signs in with."""

    __tablename__ = "google_accounts"
    sub: Mapped[str] = mapped_column(primary_key=True)  # Google's permanent id; an email can change hands
    user_id: Mapped[str] = _fk("users.id", unique=True)
    email: Mapped[str]
    linked_at: Mapped[datetime] = mapped_column(default=utcnow)


class AccessToken(Base):
    __tablename__ = "access_tokens"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = _fk("users.id", index=True)
    label: Mapped[str]
    prefix: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)  # sha256; the token itself is never stored
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]  # null: until it is revoked, as for evaluation users and tokens from before 0012


class Cart(Base):
    """One open cart per user. Placing an order closes it."""

    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint("status IN ('open','closed')"),
        _unique_when("carts_one_open", "user_id", "status = 'open'"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = _fk("users.id")
    restaurant_id: Mapped[str | None] = _fk("restaurants.id", cascade=False)
    version: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="open")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    # What the user told an outside assistant about this order, such as "under ₹300" (domain/stated.py).
    stated: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 50"),)
    cart_id: Mapped[str] = _fk("carts.id", primary_key=True)
    dish_id: Mapped[str] = _fk("dishes.id", cascade=False, primary_key=True)
    quantity: Mapped[int]
    position: Mapped[int]


class Confirmation(Base):
    """A preview's confirmation id: single use, short lived, bound to one exact cart."""

    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = _fk("users.id", index=True)
    cart_id: Mapped[str] = _fk("carts.id", index=True)
    cart_hash: Mapped[str]
    total_inr: Mapped[int]
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    superseded_at: Mapped[datetime | None]
    # Two when the total is above ₹2,000 or over the user's usual budget. Then the first place_order is refused, and this is when.
    approvals_required: Mapped[int] = mapped_column(default=1)
    asked_again_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("orders_user", "user_id", "placed_at"), Index("orders_restaurant", "restaurant_id", "placed_at"),
        CheckConstraint(f"status IN {ORDER_STATUSES}", name="orders_status"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = _fk("users.id")
    # UNIQUE is the last line of defence against a duplicate order.
    confirmation_id: Mapped[str] = _fk("confirmations.id", cascade=False, unique=True)
    restaurant_id: Mapped[str] = _fk("restaurants.id", cascade=False)
    total_inr: Mapped[int]
    address_label: Mapped[str]
    address_line: Mapped[str]
    city: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    eta_minutes: Mapped[int]
    status: Mapped[str]
    # When the simulator, or a time limit, acts next. Null while the order waits for a person.
    next_transition_at: Mapped[datetime | None] = mapped_column(index=True)
    placed_at: Mapped[datetime] = mapped_column(default=utcnow)
    kitchen: Mapped[str] = mapped_column(default="simulated")  # who cooks: partner or simulated. Delivery.mode is the other half
    cook_minutes: Mapped[int | None]  # null on orders from before the kitchen could set it
    ready_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None]  # a code from fulfilment.CANCEL_REASONS
    kitchen_note: Mapped[str] = mapped_column(default="")


class OrderItem(Base):
    __tablename__ = "order_items"
    order_id: Mapped[str] = _fk("orders.id", primary_key=True)
    dish_id: Mapped[str] = _fk("dishes.id", cascade=False, primary_key=True)
    name: Mapped[str]
    quantity: Mapped[int]
    unit_price_inr: Mapped[int]
    position: Mapped[int]


class OrderEvent(Base):
    __tablename__ = "order_events"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[str] = _fk("orders.id", index=True)
    status: Mapped[str]
    step: Mapped[str | None]  # a finer step within the status, such as READY. Null when the status itself changed
    actor: Mapped[str | None]  # customer, restaurant, rider, admin, simulator or system. Null on older orders
    actor_user_id: Mapped[str | None]
    at: Mapped[datetime] = mapped_column(default=utcnow)


class RestaurantMember(Base):
    """Which account runs which restaurant."""

    __tablename__ = "restaurant_members"
    __table_args__ = (CheckConstraint("role IN ('owner','staff')"),)
    restaurant_id: Mapped[str] = _fk("restaurants.id", primary_key=True)
    user_id: Mapped[str] = _fk("users.id", primary_key=True, index=True)
    role: Mapped[str] = mapped_column(default="owner")
    added_at: Mapped[datetime] = mapped_column(default=utcnow)


class RestaurantSettings(Base):
    """A restaurant run by a partner. Kept apart from the dataset's row, which never changes."""

    __tablename__ = "restaurant_settings"
    restaurant_id: Mapped[str] = _fk("restaurants.id", primary_key=True)
    is_open: Mapped[bool] = mapped_column(default=False)
    opened_at: Mapped[datetime | None]  # when the switch was last turned on; it turns off by itself at closing time
    seen_at: Mapped[datetime | None]  # when someone last had the order board open
    open_hours: Mapped[str | None]  # null: as in the dataset
    description: Mapped[str | None]  # as typed. Customers and Genie get it cleaned


class DishChange(Base):
    """What a partner changed about a dish. Null: as it was."""

    __tablename__ = "dish_changes"
    __table_args__ = (CheckConstraint("price > 0"), CheckConstraint("state IN ('on','sold_out','removed')"))
    dish_id: Mapped[str] = _fk("dishes.id", primary_key=True)
    price: Mapped[int | None]
    prep_minutes: Mapped[int | None]
    allergens: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    state: Mapped[str] = mapped_column(default="on")
    changed_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    changed_by: Mapped[str]


class Rider(Base):
    """An approved delivery partner."""

    __tablename__ = "riders"
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    city: Mapped[str] = mapped_column(index=True)
    vehicle: Mapped[str]
    is_online: Mapped[bool] = mapped_column(default=False)
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    seen_at: Mapped[datetime | None]


class Application(Base):
    """A request to run a restaurant or to deliver, decided by an admin."""

    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint("kind IN ('restaurant','rider')"),
        CheckConstraint("status IN ('pending','approved','rejected')"),
        _unique_when("applications_one_pending", "user_id", "status = 'pending'"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = _fk("users.id", index=True)
    kind: Mapped[str]
    restaurant_id: Mapped[str | None] = _fk("restaurants.id")
    details: Mapped[dict[str, str]]
    status: Mapped[str] = mapped_column(default="pending")
    reply: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None]
    decided_by: Mapped[str | None]


class Delivery(Base):
    """The delivery half of an order, from the moment cooking starts."""

    __tablename__ = "deliveries"
    __table_args__ = (
        CheckConstraint("mode IN ('partner','simulated')"),
        CheckConstraint("step IN ('SEARCHING','ASSIGNED','AT_RESTAURANT','PICKED_UP','DELIVERED','CANCELLED')"),
        _unique_when("deliveries_one_per_rider", "rider_id", "step IN ('ASSIGNED','AT_RESTAURANT','PICKED_UP')"),
    )
    order_id: Mapped[str] = _fk("orders.id", primary_key=True)
    mode: Mapped[str]
    rider_id: Mapped[str | None] = _fk("riders.user_id", cascade=False, index=True)
    step: Mapped[str]
    pickup_code: Mapped[str] = mapped_column(default="")  # the same on the kitchen's and the rider's screen
    code: Mapped[str]  # the customer reads it out at the door
    code_tries: Mapped[int] = mapped_column(default=0)
    cash_inr: Mapped[int | None]
    problem: Mapped[str] = mapped_column(default="")
    next_transition_at: Mapped[datetime | None] = mapped_column(index=True)  # when to look for the next rider
    picked_up_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]


class DeliveryOffer(Base):
    """One delivery offered to one rider. A delivery has one open offer at a time, and so does a rider."""

    __tablename__ = "delivery_offers"
    __table_args__ = (
        CheckConstraint("state IN ('open','taken','skipped','expired','dropped','withdrawn')"),
        _unique_when("delivery_offers_one_open", "order_id", "state = 'open'"),
        _unique_when("delivery_offers_one_per_rider", "rider_id", "state = 'open'"),
    )
    order_id: Mapped[str] = _fk("orders.id", primary_key=True)
    rider_id: Mapped[str] = _fk("riders.user_id", primary_key=True)
    state: Mapped[str] = mapped_column(default="open")
    offered_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]


class SavedAddress(Base):
    """An address the user can switch to. The one in use is copied onto the user."""

    __tablename__ = "saved_addresses"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = _fk("users.id", index=True)
    label: Mapped[str]
    line: Mapped[str]
    city: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Favourite(Base):
    __tablename__ = "favourites"
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    restaurant_id: Mapped[str] = _fk("restaurants.id", cascade=False, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class FavouriteDish(Base):
    __tablename__ = "favourite_dishes"
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    dish_id: Mapped[str] = _fk("dishes.id", cascade=False, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class OrderRating(Base):
    """A customer's rating of their own delivered order. Shown only to them, never mixed into the dataset's ratings."""

    __tablename__ = "order_ratings"
    __table_args__ = (CheckConstraint("stars BETWEEN 1 AND 5"),)
    order_id: Mapped[str] = _fk("orders.id", primary_key=True)
    user_id: Mapped[str] = _fk("users.id", index=True)
    stars: Mapped[int]
    comment: Mapped[str] = mapped_column(default="")
    rated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Group(Base):
    """A group order: the host's open cart, shared through an invite link."""

    __tablename__ = "groups"
    id: Mapped[str] = mapped_column(primary_key=True)
    host_user_id: Mapped[str] = _fk("users.id")
    cart_id: Mapped[str] = _fk("carts.id", unique=True)
    invite_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]


class GroupMember(Base):
    __tablename__ = "group_members"
    group_id: Mapped[str] = _fk("groups.id", primary_key=True)
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    joined_at: Mapped[datetime] = mapped_column(default=utcnow)


class GroupLine(Base):
    """Who added what. The cart's own lines are the per-dish sums of these."""

    __tablename__ = "group_lines"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 50"),)
    group_id: Mapped[str] = _fk("groups.id", primary_key=True)
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    dish_id: Mapped[str] = _fk("dishes.id", cascade=False, primary_key=True)
    quantity: Mapped[int]
    added_at: Mapped[datetime] = mapped_column(default=utcnow)


class Taste(Base):
    """Something a user told Genie about what they like to eat (domain/tastes.py)."""

    __tablename__ = "tastes"
    __table_args__ = (CheckConstraint("kind IN ('like','dislike','spice')"),)
    user_id: Mapped[str] = _fk("users.id", primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class Conversation(Base):
    """One chat with Genie, as listed under "Earlier chats"."""

    __tablename__ = "conversations"
    __table_args__ = (Index("conversations_by_user", "user_id", "updated_at"),)
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = _fk("users.id")
    title: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatTurn(Base):
    """What the page showed for one message: the user's words, and Genie's reply as the events it streamed."""

    __tablename__ = "chat_turns"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = _fk("conversations.id", index=True)
    text: Mapped[str]
    events: Mapped[list[dict]] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class GraphState(Base):
    """Where a conversation's graph stands (agent/saver.py). Only the latest state is kept."""

    __tablename__ = "graph_states"
    conversation_id: Mapped[str] = _fk("conversations.id", primary_key=True)
    checkpoint_id: Mapped[str]
    kind: Mapped[str]
    data: Mapped[bytes] = mapped_column(LargeBinary)


class GraphWrite(Base):
    """What a step produced before its state was complete. A graph paused for the user's yes has its question here."""

    __tablename__ = "graph_writes"
    conversation_id: Mapped[str] = _fk("conversations.id", primary_key=True)
    checkpoint_id: Mapped[str] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str]
    kind: Mapped[str]
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Database:
    def __init__(self, url: str = ""):
        if not url:
            folder = API_DIR / ".data"
            folder.mkdir(exist_ok=True)
            url = f"sqlite:///{(folder / 'twiggy.db').as_posix()}"
        # Hosted Postgres hands out postgres:// or postgresql:// URLs; both mean the psycopg driver here.
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+psycopg://" + url[len(prefix):]
        self.url = url
        # Hosted Postgres often sits behind a connection pooler, which server-side prepared statements can break.
        options = {"connect_args": {"prepare_threshold": None, "connect_timeout": 10}} if url.startswith("postgresql+psycopg:") else {}
        self.engine = create_engine(url, pool_use_lifo=True, **options)
        self.kind = self.engine.dialect.name
        if self.kind == "sqlite":
            event.listen(self.engine, "connect", _sqlite_connect)
            event.listen(self.engine, "begin", _sqlite_begin)
            reads = self.engine
        else:
            event.listen(self.engine, "checkin", _note_last_use)
            event.listen(self.engine, "checkout", _test_if_idle)
            # Without a transaction around them, reads need no BEGIN and ROLLBACK: two trips fewer to a database far away.
            reads = self.engine.execution_options(isolation_level="AUTOCOMMIT")
        self._read = sessionmaker(reads, expire_on_commit=False)
        self._write = sessionmaker(self.engine.execution_options(twiggy_write=True), expire_on_commit=False)

    @property
    def label(self) -> str:
        """Where the data is, without the password."""
        u = self.engine.url
        return f"SQLite file {u.database}" if self.kind == "sqlite" else f"Postgres database {u.database} at {u.host}"

    @contextmanager
    def migration(self) -> Iterator[Connection]:
        """One transaction for changing tables."""
        if self.kind != "sqlite":
            with self.engine.begin() as connection:
                _wait_for_setup_turn(connection)
                yield connection
            return
        # Changing a SQLite table replaces it, and with foreign keys on, dropping the old copy would delete the rows that point to it.
        engine = create_engine(self.url, execution_options={"twiggy_write": True})
        event.listen(engine, "connect", _sqlite_connect_for_migration)
        event.listen(engine, "begin", _sqlite_begin)
        try:
            with engine.begin() as connection:
                yield connection
        finally:
            engine.dispose()

    def migrate(self) -> None:
        """Brings the tables up to date. Safe to run on every start."""
        config = AlembicConfig(API_DIR / "alembic.ini")
        with self.migration() as connection:
            config.attributes["connection"] = connection
            tables = set(inspect(connection).get_table_names())
            if "users" in tables and "alembic_version" not in tables:
                # Made before migrations existed, by one of the two versions that were released.
                command.stamp(config, "0002" if "google_accounts" in tables else "0001")
            try:
                command.upgrade(config, "head")
            except CommandError as e:
                if "locate revision" not in str(e):
                    raise
                raise RuntimeError(
                    "This database was updated by a newer version of Twiggy than the one starting now. Deploy the newest code, and don't "
                    "share the live database with a copy on your own computer. Nothing was changed."
                ) from e

    @contextmanager
    def tx(self) -> Iterator[Session]:
        """One write transaction: commits at the end, rolls back on any error."""
        with self._write.begin() as s:
            yield s

    @contextmanager
    def setup(self) -> Iterator[Session]:
        """A write transaction for loading the menus, one server at a time."""
        with self.tx() as s:
            _wait_for_setup_turn(s.connection())
            yield s

    @contextmanager
    def read(self) -> Iterator[Session]:
        with self._read() as s:
            yield s

    def close(self) -> None:
        self.engine.dispose()


def _wait_for_setup_turn(connection: Connection) -> None:
    """Until the transaction ends, no other server can set up this database. SQLite's write lock already does this."""
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(7331)"))


def _note_last_use(_conn, record) -> None:
    record.info["last_used"] = time.monotonic()


def _test_if_idle(conn, record, _proxy) -> None:
    """Replaces a connection that died while it was idle. Testing on every use would cost a trip each time."""
    if time.monotonic() - record.info.get("last_used", time.monotonic()) < IDLE_S:
        return
    try:
        conn.execute("SELECT 1")
        conn.rollback()
    except Exception as e:
        raise exc.DisconnectionError from e  # the pool opens a new one and tries again


def _sqlite_connect(conn, _record) -> None:
    conn.isolation_level = None  # we issue BEGIN ourselves, below
    for pragma in ("journal_mode=WAL", "foreign_keys=ON", "busy_timeout=10000"):
        conn.execute(f"PRAGMA {pragma}")


def _sqlite_connect_for_migration(conn, _record) -> None:
    conn.isolation_level = None
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("PRAGMA busy_timeout=10000")


def _sqlite_begin(conn) -> None:
    # Taking the write lock up front stops two writers from both reading and then both trying to write.
    write = conn.get_execution_options().get("twiggy_write")
    conn.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
