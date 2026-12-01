"""Materialized historical-outcome statistics per candidate company."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AuditMixin, Base, UUIDPrimaryKeyMixin


class CompanyMatchStats(UUIDPrimaryKeyMixin, AuditMixin, Base):
    """One row per (org_id, company_id): factor plus every intermediate value.

    The intermediate columns exist so the acceptance table can be rebuilt from
    the database alone (input counts -> smoothed rate -> factor).
    """

    __tablename__ = "company_match_stats"

    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=365)
    window_start: Mapped[date] = mapped_column(Date, nullable=False)

    closed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    won_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    deal_rate_raw: Mapped[float | None] = mapped_column(Float, nullable=True)
    deal_rate_smoothed: Mapped[float | None] = mapped_column(Float, nullable=True)
    satisfaction_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    satisfaction_norm: Mapped[float] = mapped_column(Float, nullable=False)
    satisfaction_shrunk: Mapped[float | None] = mapped_column(Float, nullable=True)

    outcome_factor: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "org_id", "company_id", name="uq_company_match_stats_org_company"
        ),
        CheckConstraint(
            "outcome_factor >= 0 and outcome_factor <= 1",
            name="ck_company_match_stats_factor_range",
        ),
        CheckConstraint(
            "won_count <= closed_count",
            name="ck_company_match_stats_counts",
        ),
        CheckConstraint(
            "closed_count >= 0 and won_count >= 0 and rating_count >= 0",
            name="ck_company_match_stats_non_negative",
        ),
        Index("ix_company_match_stats_org_factor", "org_id", "outcome_factor"),
    )

