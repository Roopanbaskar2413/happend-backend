"""Runs Alembic migrations when the app starts.

Running them at startup (not as a separate deploy step) means a deploy can't
forget them, and Render's start command doesn't change. Three cases:

* Empty database: upgrade to head, which creates every table.
* Database built by the old `create_all()` startup (tables exist, no
  `alembic_version` table): create any missing tables the same way the old
  startup did, record it as the baseline revision, then upgrade to head.
  Existing rows are never touched.
* Already migrated: upgrade to head (a no-op when nothing is new).

On Postgres an advisory lock makes sure two processes starting at once
can't both migrate.

After migrating, any remaining difference between the live schema and the
models (say, a column added to a model without a migration, or a legacy
table missing a column) is logged as a warning, so it shows up in the deploy
logs instead of as a 500 later.
"""
from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger("migrations")

ROOT = Path(__file__).resolve().parent.parent
BASELINE_REVISION = "0001_baseline"
_PG_LOCK_ID = 727_001  # any fixed number; just has to be the same in every process


def alembic_config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def schema_drift(connection) -> list:
    from app import orm  # noqa: F401
    from app.db import Base

    ctx = MigrationContext.configure(connection, opts={"compare_type": False})
    return compare_metadata(ctx, Base.metadata)


def run_migrations(engine: Engine) -> str:
    """Brings the database up to the latest revision; returns that revision."""
    from app import orm  # noqa: F401
    from app.db import Base

    cfg = alembic_config()
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _PG_LOCK_ID})

        cfg.attributes["connection"] = connection
        tables = set(inspect(connection).get_table_names())
        if "alembic_version" not in tables and "users" in tables:
            logger.info("existing database without migration history: stamping %s", BASELINE_REVISION)
            Base.metadata.create_all(bind=connection)  # only adds tables that are missing
            command.stamp(cfg, BASELINE_REVISION)
        command.upgrade(cfg, "head")

        drift = schema_drift(connection)
        if drift:
            logger.warning("database schema differs from the models: %s", drift)

        current = MigrationContext.configure(connection).get_current_revision()
    logger.info("database at revision %s", current)
    return current
