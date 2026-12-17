"""Alembic environment. Uses the app's own engine (app/db.py), so the same
DATABASE_URL handling -- driver normalisation and the real (unmasked)
password -- applies to migrations too. A caller can hand in an open
connection via config.attributes["connection"] (the startup runner and the
tests do this)."""
from __future__ import annotations

from alembic import context

from app import orm  # noqa: F401  (registers every model on Base.metadata)
from app.db import Base, engine

config = context.config
target_metadata = Base.metadata


def _configure(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # SQLite can't ALTER most things in place; batch mode rebuilds the
        # table instead. No effect on Postgres.
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )


def run_migrations_offline() -> None:
    context.configure(url=str(engine.url), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure(connection)
        with context.begin_transaction():
            context.run_migrations()
        return
    with engine.connect() as connection:
        _configure(connection)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
