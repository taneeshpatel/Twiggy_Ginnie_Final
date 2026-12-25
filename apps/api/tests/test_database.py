"""The migrations build the tables the code expects, and keep the data of an older database."""

import threading
from datetime import timedelta

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config as AlembicConfig
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, Table, event, inspect, text, update
from sqlalchemy.exc import IntegrityError

from twiggy.config import API_DIR, Config
from twiggy.db import Base, Database, GoogleAccount, Order, User
from twiggy.domain.context import build_context
from twiggy.util import utcnow


def test_migrations_match_the_models(ctx):
    """Fails when a table in db.py was changed without `python -m alembic revision --autogenerate`."""
    with ctx.db.engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_migrating_again_changes_nothing(ctx):
    with ctx.db.read() as s:
        before = s.query(User).count(), s.query(Order).count()
    ctx.db.migrate()
    with ctx.db.read() as s:
        assert (s.query(User).count(), s.query(Order).count()) == before


OLD_TIME = utcnow() - timedelta(minutes=1)
OLD_USER = dict(
    id="u1", email="old@example.com", name="Old", diet="veg", allergens=[], budget_inr=500, address_label="Home", address_line="1 Road",
    city="Pune", lat=18.5, lng=73.8, onboarded=True, profile_version=1, usuals_since=OLD_TIME, is_eval=False, created_at=OLD_TIME,
)


def _add_old_rows(s, **rows: dict) -> None:
    """Straight into the tables, because today's classes have columns that an older release doesn't."""
    for table, values in rows.items():
        s.execute(Table(table, MetaData(), autoload_with=s.connection()).insert().values(values))


def test_an_order_from_before_partners_still_arrives(tmp_path):
    """It was being cooked by the simulator when the new release was installed."""
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    database = Database(url)
    config = AlembicConfig(API_DIR / "alembic.ini")
    with database.migration() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0003")
    with database.tx() as s:
        _add_old_rows(
            s, users=OLD_USER,
            restaurants=dict(
                id="R001", name="Old Place", city="Pune", cuisine="Healthy", description_raw="", description_clean="", description_flagged=False,
                lat=18.51, lng=73.81, rating=4, open_hours="", is_open=True, price_band=1,
            ),
            dishes=dict(
                id="D0001", restaurant_id="R001", name="Dal", veg_type="veg", jain_friendly=False, spice_level=1, allergens=[], price=100,
                prep_minutes=10, rating=4,
            ),
            carts=dict(id="c1", user_id="u1", restaurant_id="R001", version=1, status="closed", updated_at=OLD_TIME),
            confirmations=dict(id="cnf", user_id="u1", cart_id="c1", cart_hash="", total_inr=100, expires_at=OLD_TIME, consumed_at=OLD_TIME, created_at=OLD_TIME),
            orders=dict(
                id="ord_OLD", user_id="u1", confirmation_id="cnf", restaurant_id="R001", total_inr=100, address_label="Home", address_line="1 Road",
                city="Pune", lat=18.5, lng=73.8, eta_minutes=20, status="PREPARING", next_transition_at=OLD_TIME, placed_at=OLD_TIME,
            ),
            order_items=dict(order_id="ord_OLD", dish_id="D0001", name="Dal", quantity=1, unit_price_inr=100, position=0),
            order_events=dict(order_id="ord_OLD", status="PREPARING", at=OLD_TIME),
        )
    database.engine.dispose()

    old = build_context(Config(database_url=url, env="test", sim_speed="test"))
    for hours in (1, 2):
        old.fulfilment.tick(utcnow() + timedelta(hours=hours))
    order = old.orders.track("u1", "ord_OLD")
    assert [e["status"] for e in order["events"]] == ["PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert [i["name"] for i in order["items"]] == ["Dal"]
    old.db.close()


@pytest.mark.parametrize("release", ["0001", "0002"])
def test_a_database_from_before_migrations_keeps_its_accounts(tmp_path, release):
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    database = Database(url)
    config = AlembicConfig(API_DIR / "alembic.ini")
    with database.migration() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, release)
        connection.execute(text("DROP TABLE alembic_version"))
    with database.tx() as s:
        _add_old_rows(s, users=OLD_USER)

    database.migrate()

    assert "google_accounts" in inspect(database.engine).get_table_names()
    with database.tx() as s:
        user = s.query(User).filter_by(email="old@example.com").one()
        s.add(GoogleAccount(sub="1", user_id=user.id, email=user.email))
    database.engine.dispose()


def test_an_unreachable_database_is_explained_without_the_password():
    with pytest.raises(RuntimeError, match="docs/DATABASE.md") as error:
        build_context(Config(database_url="postgresql://twiggy:hunter2@127.0.0.1:1/twiggy"))
    assert "hunter2" not in str(error.value)


def test_the_database_itself_refuses_an_unknown_order_status(ctx, new_user, find_dish):
    user = new_user(diet="nonveg", city="Bengaluru", budget=5000)
    ctx.carts.add(user, find_dish(lambda d, r: r.city == "Bengaluru" and r.is_open).id)
    order = ctx.orders.place(user, ctx.orders.preview(user)["confirmation_id"])
    with pytest.raises(IntegrityError), ctx.db.tx() as s:
        s.execute(update(Order).where(Order.id == order["order_id"]).values(status="LOST"))
    assert ctx.orders.track(user, order["order_id"])["status"] != "LOST"


def test_migrations_can_be_undone_and_done_again(tmp_path):
    database, config = Database(f"sqlite:///{(tmp_path / 'again.db').as_posix()}"), AlembicConfig(API_DIR / "alembic.ini")
    for step in (("upgrade", "head"), ("downgrade", "0011"), ("upgrade", "head")):
        with database.migration() as connection:
            config.attributes["connection"] = connection
            getattr(command, step[0])(config, step[1])
            if step[1] == "head":
                assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    database.engine.dispose()


def test_a_database_from_a_newer_twiggy_is_explained(tmp_path):
    """Seen on the live server: old code met a database that newer code on a laptop had already updated."""
    database = Database(f"sqlite:///{(tmp_path / 'new.db').as_posix()}")
    database.migrate()
    with database.tx() as s:
        s.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    with pytest.raises(RuntimeError, match="newer version of Twiggy"):
        database.migrate()


def test_production_needs_postgres():
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        build_context(Config(env="production"))


def test_shopping_takes_few_trips_to_the_database(ctx, new_user, find_dish):
    """A hosted database can be 50 ms away or more, so every statement is felt."""
    user = new_user(diet="nonveg", city="Bengaluru", budget=5000)
    dish = find_dish(lambda d, r: r.city == "Bengaluru" and r.is_open)
    ctx.carts.add(user, dish.id)  # makes the cart
    count, me = 0, threading.get_ident()

    def statement(_conn, _cursor, sql, *_):
        nonlocal count
        if threading.get_ident() == me:  # the simulator runs in another thread
            count += not sql.startswith("BEGIN")

    def trips(do) -> int:
        nonlocal count
        count = 0
        do()
        return count

    event.listen(ctx.db.engine, "before_cursor_execute", statement)
    try:
        assert trips(lambda: ctx.carts.view(user)) == 1
        assert trips(lambda: ctx.carts.add(user, dish.id)) <= 4
        preview = {}
        assert trips(lambda: preview.update(ctx.orders.preview(user))) <= 3
        assert trips(lambda: ctx.orders.place(user, preview["confirmation_id"])) <= 8
        assert trips(lambda: ctx.orders.list(user)) == 3
    finally:
        event.remove(ctx.db.engine, "before_cursor_execute", statement)
