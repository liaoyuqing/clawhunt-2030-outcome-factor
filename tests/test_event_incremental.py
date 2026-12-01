"""AC3: a closed-deal event refreshes the statistics of that company only."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.events import OpportunityClosedEvent, handle_opportunity_closed
from app.models import CompanyMatchStats, Opportunity, OpportunityStatus
from app.services.outcome_stats import OutcomeStatsService
from tests.conftest import AS_OF
from tests.helpers import add_opportunity

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
COMPANY = uuid.UUID("22222222-2222-2222-2222-222222222222")
OTHER_COMPANY = uuid.UUID("33333333-3333-3333-3333-333333333333")

APPROX = dict(rel=1e-6, abs=1e-6)


def _service(session) -> OutcomeStatsService:
    return OutcomeStatsService(session, clock=lambda: AS_OF)


def _won_event(company_id: uuid.UUID = COMPANY, rating: int | None = 5) -> OpportunityClosedEvent:
    return OpportunityClosedEvent(
        opportunity_id=uuid.uuid4(),
        org_id=ORG,
        company_id=company_id,
        outcome="won",
        closed_at=AS_OF - timedelta(days=1),
        counterparty_rating=rating,
    )


class TestOpportunityClosedEvent:
    def test_event_updates_the_affected_company(self, session):
        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_LOST,
            closed_days_ago=10,
            rating=2,
        )
        service = _service(session)
        before = service.recompute_company(ORG, COMPANY)
        assert before.closed_count == 1
        assert before.won_count == 0
        assert before.outcome_factor == pytest.approx(0.25, **APPROX)
        before_id = before.id

        after = handle_opportunity_closed(session, _won_event(), service=service)

        assert after.id == before_id
        assert after.closed_count == 2
        assert after.won_count == 1
        assert after.deal_rate_raw == pytest.approx(0.5, **APPROX)
        assert after.deal_rate_smoothed == pytest.approx(0.357143, **APPROX)
        assert after.satisfaction_mean == pytest.approx(3.5, **APPROX)
        assert after.outcome_factor == pytest.approx(0.464286, **APPROX)
        assert after.computed_at == AS_OF
        assert "成交 1 次" in after.reason

    def test_event_is_written_to_the_opportunity_row(self, session):
        event = _won_event(rating=4)
        handle_opportunity_closed(session, event, service=_service(session))

        row = session.get(Opportunity, event.opportunity_id)
        assert row is not None
        assert row.status == OpportunityStatus.CLOSED_WON.value
        # SQLite hands back naive datetimes; PostgreSQL keeps the offset.
        assert row.closed_at == event.closed_at.replace(tzinfo=None)
        assert row.counterparty_rating == 4

    def test_redelivery_does_not_double_count(self, session):
        event = _won_event()
        handle_opportunity_closed(session, event, service=_service(session))
        handle_opportunity_closed(session, event, service=_service(session))

        row = session.execute(select(CompanyMatchStats)).scalar_one()
        assert row.closed_count == 1
        assert row.won_count == 1
        assert session.execute(select(func.count()).select_from(Opportunity)).scalar_one() == 1

    def test_event_creates_statistics_for_a_new_company(self, session):
        after = handle_opportunity_closed(session, _won_event(), service=_service(session))

        assert after.closed_count == 1
        assert after.won_count == 1
        assert after.satisfaction_norm == pytest.approx(1.0, **APPROX)
        assert after.outcome_factor == pytest.approx(0.65, **APPROX)

    def test_other_company_statistics_are_untouched(self, session):
        add_opportunity(
            session,
            org_id=ORG,
            company_id=OTHER_COMPANY,
            status=OpportunityStatus.CLOSED_WON,
            closed_days_ago=5,
            rating=5,
        )
        service = _service(session)
        other_before = service.recompute_company(ORG, OTHER_COMPANY)
        other_factor = other_before.outcome_factor
        other_computed_at = other_before.computed_at

        handle_opportunity_closed(session, _won_event(), service=service)

        other_after = session.execute(
            select(CompanyMatchStats).where(CompanyMatchStats.company_id == OTHER_COMPANY)
        ).scalar_one()
        assert other_after.outcome_factor == other_factor
        assert other_after.computed_at == other_computed_at

    def test_event_with_unknown_outcome_is_rejected(self):
        with pytest.raises(ValueError):
            OpportunityClosedEvent(
                opportunity_id=uuid.uuid4(),
                org_id=ORG,
                company_id=COMPANY,
                outcome="maybe",
                closed_at=AS_OF,
            )

    def test_event_with_naive_timestamp_is_rejected(self):
        with pytest.raises(ValueError):
            OpportunityClosedEvent(
                opportunity_id=uuid.uuid4(),
                org_id=ORG,
                company_id=COMPANY,
                outcome="won",
                closed_at=AS_OF.replace(tzinfo=None),
            )

    def test_event_with_out_of_scale_rating_is_rejected(self):
        with pytest.raises(ValueError):
            _won_event(rating=6)

    def test_event_for_a_foreign_company_is_rejected(self, session):
        existing = add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_LOST,
            closed_days_ago=3,
        )
        event = OpportunityClosedEvent(
            opportunity_id=existing.id,
            org_id=ORG,
            company_id=OTHER_COMPANY,
            outcome="won",
            closed_at=AS_OF,
        )
        with pytest.raises(ValueError):
            handle_opportunity_closed(session, event, service=_service(session))

