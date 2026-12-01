"""The Alembic migration runs up, down and up again on a fresh database."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TABLES = {"opportunities", "company_match_stats"}


def _config(db_path: Path) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", "sqlite:///" + db_path.as_posix())
    return config


def _tables(db_path: Path) -> set[str]:
    engine = create_engine("sqlite:///" + db_path.as_posix())
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_downgrade_upgrade(tmp_path):
    db_path = tmp_path / "migration.db"
    config = _config(db_path)

    command.upgrade(config, "head")
    assert EXPECTED_TABLES <= _tables(db_path)

    command.downgrade(config, "base")
    remaining = _tables(db_path)
    assert not (EXPECTED_TABLES & remaining)

    command.upgrade(config, "head")
    assert EXPECTED_TABLES <= _tables(db_path)


def test_migrated_schema_matches_the_models(tmp_path):
    db_path = tmp_path / "schema.db"
    command.upgrade(_config(db_path), "head")

    engine = create_engine("sqlite:///" + db_path.as_posix())
    try:
        columns = {
            column["name"] for column in inspect(engine).get_columns("company_match_stats")
        }
        expected = {
            "id",
            "org_id",
            "site_id",
            "created_at",
            "created_by",
            "updated_at",
            "deleted_at",
            "company_id",
            "window_days",
            "window_start",
            "closed_count",
            "won_count",
            "rating_count",
            "deal_rate_raw",
            "deal_rate_smoothed",
            "satisfaction_mean",
            "satisfaction_norm",
            "satisfaction_shrunk",
            "outcome_factor",
            "reason",
            "computed_at",
        }
        assert columns == expected
    finally:
        engine.dispose()


def test_check_constraint_rejects_out_of_range_factor(tmp_path):
    """Reverse control: the database itself refuses an impossible factor."""
    db_path = tmp_path / "constraint.db"
    command.upgrade(_config(db_path), "head")

    engine = create_engine("sqlite:///" + db_path.as_posix())
    try:
        with Session(engine) as session:
            from app.models import CompanyMatchStats

            session.add(
                CompanyMatchStats(
                    org_id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
                    company_id=uuid.UUID("22222222-2222-2222-2222-222222222222"),
                    window_days=365,
                    window_start=date(2026, 12, 1),
                    closed_count=1,
                    won_count=0,
                    rating_count=0,
                    satisfaction_norm=0.5,
                    outcome_factor=1.5,
                    computed_at=datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
    finally:
        engine.dispose()

