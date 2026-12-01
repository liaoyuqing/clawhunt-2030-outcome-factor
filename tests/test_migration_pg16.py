"""Same migration round-trip on PostgreSQL 16, when a disposable DSN is given.

Skipped by default. The DSN must point at a throw-away schema because the
test drops the two tables during the downgrade step; scripts/pg16_migration_check.py
sets that up and is the evidence source for the PostgreSQL run.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

REPO_ROOT = Path(__file__).resolve().parents[1]
DSN = os.environ.get("CLAWHUNT_PG16_DSN")

pytestmark = pytest.mark.skipif(not DSN, reason="CLAWHUNT_PG16_DSN is not set")


def _config() -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    # ConfigParser would treat a percent-encoded password as interpolation.
    config.set_main_option("sqlalchemy.url", DSN.replace("%", "%%"))
    return config


def test_pg16_upgrade_downgrade_upgrade():
    config = _config()
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    engine = create_engine(DSN)
    try:
        with engine.connect() as connection:
            version = connection.execute(text("select version()")).scalar_one()
            assert "PostgreSQL 16" in version
        names = set(inspect(engine).get_table_names())
        assert {"opportunities", "company_match_stats"} <= names
    finally:
        engine.dispose()

    command.downgrade(config, "base")
    engine = create_engine(DSN)
    try:
        names = set(inspect(engine).get_table_names())
        assert "company_match_stats" not in names
        assert "opportunities" not in names
    finally:
        engine.dispose()

    command.upgrade(config, "head")

