"""AC1 / AC2 / AC4 on the service layer, against a real schema."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.models import CompanyMatchStats, OpportunityStatus
from app.services.outcome_stats import (
    OutcomeStatsService,
    collect_company_records,
    window_start_for,
)
from tests.conftest import AS_OF
from tests.helpers import add_opportunity

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
COMPANY = uuid.UUID("22222222-2222-2222-2222-222222222222")
OTHER_COMPANY = uuid.UUID("33333333-3333-3333-3333-333333333333")

APPROX = dict(rel=1e-6, abs=1e-6)


def _seed_mixed(session) -> None:
    add_opportunity(
        session,
        org_id=ORG,
        company_id=COMPANY,
        status=OpportunityStatus.CLOSED_WON,
        closed_days_ago=10,
        rating=4,
    )
    add_opportunity(
        session,
        org_id=ORG,
        company_id=COMPANY,
        status=OpportunityStatus.CLOSED_WON,
        closed_days_ago=40,
    )
    add_opportunity(
        session,
        org_id=ORG,
        company_id=COMPANY,
        status=OpportunityStatus.CLOSED_LOST,
        closed_days_ago=90,
        rating=5,
    )
    add_opportunity(
        session,
        org_id=ORG,
        company_id=COMPANY,
        status=OpportunityStatus.CLOSED_LOST,
        closed_days_ago=200,
    )
    # Noise that must never reach the denominator.
    add_opportunity(
        session,
        org_id=ORG,
        company_id=COMPANY,
        status=OpportunityStatus.ON_HOLD,
        closed_days_ago=5,
        rating=1,
    )
    add_opportunity(session, org_id=ORG, company_id=COMPANY, status=OpportunityStatus.OPEN)
    add_opportunity(
        session,
        org_id=ORG,
        company_id=COMPANY,
        status=OpportunityStatus.CLOSED_WON,
        closed_days_ago=30,
        soft_deleted=True,
    )


class TestCollectRecords:
    def test_window_start_is_365_days(self):
        assert window_start_for(AS_OF) == AS_OF.replace(year=2025, month=12, day=1)

    def test_only_closed_deals_inside_window_are_counted(self, session):
        _seed_mixed(session)
        records = collect_company_records(
            session, org_id=ORG, company_id=COMPANY, as_of=AS_OF
        )
        assert records.closed_count == 4
        assert records.won_count == 2
        # Order follows closed_at; only the multiset of ratings matters.
        assert sorted(records.ratings) == [4, 5]

    def test_on_hold_deal_is_not_in_denominator(self, session):
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_WON,
            closed_days_ago=3,
        )
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.ON_HOLD,
            closed_days_ago=2,
        )
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.ON_HOLD,
            closed_days_ago=1,
        )
        records = collect_company_records(
            session, org_id=ORG, company_id=COMPANY, as_of=AS_OF
        )
        assert records.closed_count == 1
        assert records.won_count == 1

    def test_closed_deal_older_than_window_is_ignored(self, session):
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_WON,
            closed_days_ago=366,
        )
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_WON,
            closed_days_ago=364,
        )
        records = collect_company_records(
            session, org_id=ORG, company_id=COMPANY, as_of=AS_OF
        )
        assert records.closed_count == 1

    def test_other_company_is_isolated(self, session):
        add_opportunity(
            session,
            org_id=ORG,
            company_id=OTHER_COMPANY,
            status=OpportunityStatus.CLOSED_WON,
            closed_days_ago=1,
        )
        records = collect_company_records(
            session, org_id=ORG, company_id=COMPANY, as_of=AS_OF
        )
        assert records.closed_count == 0


class TestRecomputeCompany:
    def test_mixed_records_produce_expected_row(self, session):
        _seed_mixed(session)
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        row = service.recompute_company(ORG, COMPANY)

        assert row.closed_count == 4
        assert row.won_count == 2
        assert row.rating_count == 2
        assert row.deal_rate_raw == pytest.approx(0.5, **APPROX)
        assert row.deal_rate_smoothed == pytest.approx(0.388889, **APPROX)
        assert row.satisfaction_mean == pytest.approx(4.5, **APPROX)
        assert row.satisfaction_norm == pytest.approx(0.875, **APPROX)
        assert row.outcome_factor == pytest.approx(0.583333, **APPROX)
        assert row.reason == "过往 4 次对接成交 2 次，平均满意度 4.5（来源：商机结项记录）"
        assert row.window_days == 365
        assert row.computed_at == AS_OF

    def test_no_closed_records_is_neutral_and_has_no_reason(self, session):
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.ON_HOLD,
            closed_days_ago=4,
            rating=5,
        )
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        row = service.recompute_company(ORG, COMPANY)

        assert row.outcome_factor == pytest.approx(0.5, **APPROX)
        assert row.reason is None
        assert row.closed_count == 0
        assert row.deal_rate_smoothed is None
        assert row.deal_rate_raw is None
        assert row.satisfaction_norm == pytest.approx(0.5, **APPROX)

    def test_on_hold_only_company_keeps_neutral_factor(self, session):
        for days in (3, 7, 30):
            add_opportunity(
                session,
                org_id=ORG,
                company_id=COMPANY,
                status=OpportunityStatus.ON_HOLD,
                closed_days_ago=days,
                rating=5,
            )
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        row = service.recompute_company(ORG, COMPANY)
        assert row.closed_count == 0
        assert row.rating_count == 0
        assert row.outcome_factor == pytest.approx(0.5, **APPROX)
        assert row.reason is None

    def test_upsert_is_idempotent(self, session):
        _seed_mixed(session)
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        first = service.recompute_company(ORG, COMPANY)
        row_id = first.id
        second = service.recompute_company(ORG, COMPANY)

        assert second.id == row_id
        total = session.execute(select(func.count()).select_from(CompanyMatchStats)).scalar_one()
        assert total == 1

    def test_second_run_refreshes_computed_at(self, session):
        _seed_mixed(session)
        moments = iter([AS_OF, AS_OF.replace(hour=13)])
        service = OutcomeStatsService(session, clock=lambda: next(moments))
        service.recompute_company(ORG, COMPANY)
        row = service.recompute_company(ORG, COMPANY)
        assert row.computed_at == AS_OF.replace(hour=13)

    def test_explicit_as_of_overrides_clock(self, session):
        _seed_mixed(session)
        service = OutcomeStatsService(session, clock=lambda: AS_OF.replace(year=2027))
        row = service.recompute_company(ORG, COMPANY, as_of=AS_OF)
        assert row.computed_at == AS_OF
        assert row.closed_count == 4


class TestRecomputeAll:
    def test_full_pass_updates_every_company(self, session):
        _seed_mixed(session)
        add_opportunity(
            session,
            org_id=ORG,
            company_id=OTHER_COMPANY,
            status=OpportunityStatus.CLOSED_WON,
            closed_days_ago=2,
            rating=5,
        )
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        summary = service.recompute_all()

        assert summary.companies == 2
        assert summary.neutral_companies == 0
        assert summary.with_satisfaction == 2
        assert summary.as_of == AS_OF

    def test_company_whose_records_aged_out_becomes_neutral(self, session):
        _seed_mixed(session)
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        service.recompute_company(ORG, COMPANY)

        # A stats row left behind by a company whose deals all fell out of the
        # 365-day window: the full pass must reset it to neutral.
        session.add(
            CompanyMatchStats(
                org_id=ORG,
                company_id=OTHER_COMPANY,
                window_days=365,
                window_start=AS_OF.date(),
                closed_count=4,
                won_count=3,
                rating_count=4,
                deal_rate_raw=0.75,
                deal_rate_smoothed=0.65,
                satisfaction_mean=4.5,
                satisfaction_norm=0.875,
                satisfaction_shrunk=0.8,
                outcome_factor=0.7,
                reason="stale row",
                computed_at=AS_OF,
            )
        )
        session.flush()

        summary = service.recompute_all()
        assert summary.companies == 2
        assert summary.neutral_companies == 1
        row = session.execute(
            select(CompanyMatchStats).where(CompanyMatchStats.company_id == OTHER_COMPANY)
        ).scalar_one()
        assert row.outcome_factor == pytest.approx(0.5, **APPROX)
        assert row.closed_count == 0
        assert row.reason is None

