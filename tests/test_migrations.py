"""Alembic migrations: fresh databases are built by the migrations, databases
created by the old create_all() startup are adopted without losing data, and
the migrations always match the models."""
import logging

import pytest
from sqlalchemy import create_engine, inspect, text

from app import orm  # noqa: F401
from app.db import Base
from app.migrations_runner import BASELINE_REVISION, head_revision, run_migrations, schema_drift


@pytest.fixture()
def db_file(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    yield engine
    engine.dispose()


def _revision(engine):
    with engine.connect() as conn:
        return conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def test_fresh_database_is_built_by_migrations(db_file):
    assert run_migrations(db_file) == head_revision()
    tables = set(inspect(db_file).get_table_names())
    assert set(Base.metadata.tables) <= tables
    assert "alembic_version" in tables


def test_migrations_match_the_models_exactly(db_file):
    # Fails when a model changes without a matching migration.
    run_migrations(db_file)
    with db_file.connect() as conn:
        assert schema_drift(conn) == []


def test_legacy_create_all_database_is_adopted_without_losing_rows(db_file):
    Base.metadata.create_all(db_file)
    with db_file.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, password_hash, email_verified, created_at) "
                "VALUES ('u1', 'old@example.com', 'x', 1, '2026-01-01 00:00:00')"
            )
        )

    assert run_migrations(db_file) == head_revision()
    assert _revision(db_file) == head_revision()
    with db_file.connect() as conn:
        assert conn.execute(text("SELECT email FROM users")).scalar_one() == "old@example.com"


def test_legacy_database_missing_a_newer_table_gets_it(db_file):
    Base.metadata.create_all(db_file)
    with db_file.begin() as conn:
        conn.execute(text("DROP TABLE stay_selections"))
    run_migrations(db_file)
    assert "stay_selections" in inspect(db_file).get_table_names()


def test_running_migrations_twice_is_a_no_op(db_file):
    run_migrations(db_file)
    run_migrations(db_file)
    assert _revision(db_file) == head_revision()


def test_schema_drift_is_logged(db_file, caplog):
    # A legacy table missing a column the model has: the startup log says so.
    Base.metadata.create_all(db_file)
    with db_file.begin() as conn:
        conn.execute(text("ALTER TABLE memories DROP COLUMN music_backend"))
    with caplog.at_level(logging.WARNING, logger="migrations"):
        run_migrations(db_file)
    assert any("music_backend" in r.getMessage() for r in caplog.records)


def test_baseline_is_the_first_revision():
    from alembic.script import ScriptDirectory

    from app.migrations_runner import alembic_config

    script = ScriptDirectory.from_config(alembic_config())
    assert script.get_base() == BASELINE_REVISION
