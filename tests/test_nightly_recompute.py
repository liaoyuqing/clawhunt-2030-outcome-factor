"""Nightly full recompute and its command-line entry point."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, CompanyMatchStats, OpportunityStatus
from app.services.outcome_stats import OutcomeStatsService
from app.tasks.recompute import main, parse_as_of
from tests.conftest import AS_OF
from tests.helpers import add_opportunity

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
COMPANY = uuid.UUID("22222222-2222-2222-2222-222222222222")
OTHER_COMPANY = uuid.UUID("33333333-3333-3333-3333-333333333333")

APPROX = dict(rel=1e-6, abs=1e-6)


class TestParseAsOf:
    def test_naive_value_gets_utc(self):
        assert parse_as_of("2026-12-01T12:00:00").tzinfo is not None

    def test_aware_value_is_kept(self):
        assert parse_as_of(AS_OF.isoformat()) == AS_OF


class TestFullRecompute:
    def test_full_pass_equals_incremental_value(self, session):
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_WON,
            closed_days_ago=20,
            rating=5,
        )
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_LOST,
            closed_days_ago=60,
            rating=3,
        )
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        incremental = service.recompute_company(ORG, COMPANY)
        summary = service.recompute_all()
        session.flush()

        row = session.execute(select(CompanyMatchStats)).scalar_one()
        assert summary.companies == 1
        assert row.outcome_factor == incremental.outcome_factor
        assert row.closed_count == incremental.closed_count
        assert row.reason == incremental.reason

    def test_full_pass_visits_every_company_once(self, session):
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_WON,
            closed_days_ago=1,
        )
        add_opportunity(
            session,
            org_id=ORG,
            company_id=OTHER_COMPANY,
            status=OpportunityStatus.CLOSED_LOST,
            closed_days_ago=1,
        )
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        summary = service.recompute_all()
        assert summary.companies == 2
        assert summary.with_satisfaction == 0
        assert summary.neutral_companies == 0


class TestCommandLine:
    def test_cli_prints_json_and_exits_zero(self, tmp_path, monkeypatch, capsys):
        db_path = tmp_path / "nightly.db"
        dsn = "sqlite:///" + db_path.as_posix()
        engine = create_engine(dsn)
        Base.metadata.create_all(engine)
        with Session(engine) as seeding:
            add_opportunity(
                seeding,
                org_id=ORG,
                company_id=COMPANY,
                status=OpportunityStatus.CLOSED_WON,
                closed_days_ago=2,
                rating=5,
            )
            seeding.commit()
        engine.dispose()

        monkeypatch.setenv("CLAWHUNT_DB_URL", dsn)
        exit_code = main(["--as-of", AS_OF.isoformat()])

        assert exit_code == 0
        payload = json.loads(capsys.readouterr().out.strip())
        assert payload["companies"] == 1
        assert payload["neutral_companies"] == 0

        check_engine = create_engine(dsn)
        with Session(check_engine) as verifying:
            row = verifying.execute(select(CompanyMatchStats)).scalar_one()
            assert row.outcome_factor == pytest.approx(0.65, **APPROX)
            assert row.window_days == 365
        check_engine.dispose()

    def test_cli_without_dsn_fails_loudly(self, monkeypatch, capsys):
        monkeypatch.delenv("CLAWHUNT_DB_URL", raising=False)
        assert main([]) == 2
        assert "CLAWHUNT_DB_URL" in capsys.readouterr().err

