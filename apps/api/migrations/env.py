"""Runs database changes, for the server at startup and for the alembic command."""

from alembic import context

from twiggy.config import load_config
from twiggy.db import Base, Database, UtcDateTime


def render_item(kind, item, autogen_context):
    """Writes our own time type as the plain column it is, so a migration doesn't depend on app code."""
    if kind == "type" and isinstance(item, UtcDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def run(connection) -> None:
    context.configure(
        connection=connection, target_metadata=Base.metadata, render_item=render_item,
        render_as_batch=connection.dialect.name == "sqlite",  # SQLite can't alter most columns in place
    )
    context.run_migrations()



connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    with Database(load_config().database_url).migration() as connection:
        run(connection)
