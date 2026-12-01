"""Local stub of the opportunity (商机) table, kept minimal on purpose.

The real platform table belongs to another ticket; this delivery only needs
the columns the outcome factor reads, so the integration point is documented
in README.md and the table is created by the same migration.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AuditMixin, Base, UUIDPrimaryKeyMixin


class OpportunityStatus(str, Enum):
    """Deal lifecycle. Only the two CLOSED_* values feed the factor."""

    OPEN = "open"
    ON_HOLD = "on_hold"
    CLOSED_WON = "closed_won"
    CLOSED_LOST = "closed_lost"


CLOSED_STATUSES: tuple[str, ...] = (
    OpportunityStatus.CLOSED_WON.value,
    OpportunityStatus.CLOSED_LOST.value,
)


class Opportunity(UUIDPrimaryKeyMixin, AuditMixin, Base):
    __tablename__ = "opportunities"

    # Candidate member company taking part in the deal (one of the two sides).
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    counterparty_org_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=OpportunityStatus.OPEN.value
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Rating (1..5) handed over by the counterparty when the deal closed.
    counterparty_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status in ('open', 'on_hold', 'closed_won', 'closed_lost')",
            name="ck_opportunities_status_allowed",
        ),
        CheckConstraint(
            "counterparty_rating is null or (counterparty_rating between 1 and 5)",
            name="ck_opportunities_rating_range",
        ),
        Index(
            "ix_opportunities_org_company_status_closed",
            "org_id",
            "company_id",
            "status",
            "closed_at",
        ),
    )

