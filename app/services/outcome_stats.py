"""Reads opportunities, applies the pure factor, upserts company_match_stats.

Only the closed (won/lost) opportunities inside the 365-day window are read;
on-hold deals are excluded by the status filter, so they never reach the
denominator.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.factors.outcome import (
    CompanyRecords,
    OutcomeScore,
    SatisfactionMode,
    WINDOW_DAYS,
    compute_outcome_factor,
)
from app.models import CLOSED_STATUSES, CompanyMatchStats, Opportunity, OpportunityStatus


def window_start_for(as_of: datetime, window_days: int = WINDOW_DAYS) -> datetime:
    """Inclusive lower bound of the look-back window."""
    return as_of - timedelta(days=window_days)


def collect_company_records(
    session: Session,
    *,
    org_id: uuid.UUID,
    company_id: uuid.UUID,
    as_of: datetime | None = None,
    window_days: int = WINDOW_DAYS,
) -> CompanyRecords:
    """Aggregate the closed deals of one company inside the look-back window."""
    moment = as_of or datetime.now(timezone.utc)
    start = window_start_for(moment, window_days)
    stmt = select(Opportunity.status, Opportunity.counterparty_rating).where(
        Opportunity.org_id == org_id,
        Opportunity.company_id == company_id,
        Opportunity.deleted_at.is_(None),
        Opportunity.status.in_(CLOSED_STATUSES),
        Opportunity.closed_at.is_not(None),
        Opportunity.closed_at >= start,
        Opportunity.closed_at <= moment,
    ).order_by(Opportunity.closed_at.asc(), Opportunity.id.asc())
    rows = session.execute(stmt).all()
    won_count = sum(1 for status, _ in rows if status == OpportunityStatus.CLOSED_WON.value)
    ratings = tuple(int(rating) for _, rating in rows if rating is not None)
    return CompanyRecords(closed_count=len(rows), won_count=won_count, ratings=ratings)


@dataclass(frozen=True)
class RecomputeSummary:
    """Outcome of one full pass (used by the nightly task and the tests)."""

    as_of: datetime
    companies: int
    neutral_companies: int
    with_satisfaction: int

    def as_dict(self) -> dict[str, object]:
        return {
            "as_of": self.as_of.isoformat(),
            "companies": self.companies,
            "neutral_companies": self.neutral_companies,
            "with_satisfaction": self.with_satisfaction,
        }


class OutcomeStatsService:
    """Writes one stats row per company, either incrementally or in full."""

    def __init__(
        self,
        session: Session,
        clock: Callable[[], datetime] | None = None,
        satisfaction_mode: SatisfactionMode = "raw",
    ) -> None:
        self._session = session
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._satisfaction_mode = satisfaction_mode

    @property
    def session(self) -> Session:
        return self._session

    def recompute_company(
        self,
        org_id: uuid.UUID,
        company_id: uuid.UUID,
        as_of: datetime | None = None,
    ) -> CompanyMatchStats:
        """Recompute and upsert the stats row of a single company."""
        moment = as_of or self._clock()
        records = collect_company_records(
            self._session, org_id=org_id, company_id=company_id, as_of=moment
        )
        score = compute_outcome_factor(records, satisfaction_mode=self._satisfaction_mode)
        return self._upsert(org_id, company_id, score, moment)

    def recompute_all(self, as_of: datetime | None = None) -> RecomputeSummary:
        """Full pass: every company seen in opportunities or already in stats."""
        moment = as_of or self._clock()
        pairs: set[tuple[uuid.UUID, uuid.UUID]] = {
            (org_id, company_id)
            for org_id, company_id in self._session.execute(
                select(Opportunity.org_id, Opportunity.company_id)
                .where(Opportunity.deleted_at.is_(None))
                .distinct()
            )
        }
        pairs |= {
            (org_id, company_id)
            for org_id, company_id in self._session.execute(
                select(CompanyMatchStats.org_id, CompanyMatchStats.company_id)
            )
        }

        neutral = 0
        with_satisfaction = 0
        for org_id, company_id in sorted(pairs, key=lambda pair: (str(pair[0]), str(pair[1]))):
            row = self.recompute_company(org_id, company_id, as_of=moment)
            if row.closed_count == 0:
                neutral += 1
            if row.rating_count > 0:
                with_satisfaction += 1
        return RecomputeSummary(
            as_of=moment,
            companies=len(pairs),
            neutral_companies=neutral,
            with_satisfaction=with_satisfaction,
        )

    def _upsert(
        self,
        org_id: uuid.UUID,
        company_id: uuid.UUID,
        score: OutcomeScore,
        computed_at: datetime,
    ) -> CompanyMatchStats:
        row = self._session.execute(
            select(CompanyMatchStats).where(
                CompanyMatchStats.org_id == org_id,
                CompanyMatchStats.company_id == company_id,
            )
        ).scalar_one_or_none()

        window_days = WINDOW_DAYS
        values = {
            "window_days": window_days,
            "window_start": window_start_for(computed_at, window_days).date(),
            "closed_count": score.closed_count,
            "won_count": score.won_count,
            "rating_count": score.rating_count,
            "deal_rate_raw": score.deal_rate_raw,
            "deal_rate_smoothed": score.deal_rate_smoothed,
            "satisfaction_mean": score.satisfaction_mean,
            "satisfaction_norm": score.satisfaction_norm,
            "satisfaction_shrunk": score.satisfaction_shrunk,
            "outcome_factor": score.factor,
            "reason": score.reason,
            "computed_at": computed_at,
        }

        if row is None:
            row = CompanyMatchStats(
                org_id=org_id,
                company_id=company_id,
                created_by="system:outcome-factor",
                **values,
            )
            self._session.add(row)
        else:
            # A revived row keeps its id so the unique key stays stable.
            row.deleted_at = None
            for column, value in values.items():
                setattr(row, column, value)
        self._session.flush()
        return row

