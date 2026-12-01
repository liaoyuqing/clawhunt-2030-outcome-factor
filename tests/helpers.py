"""Small builders shared by the database-backed tests."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import Opportunity, OpportunityStatus
from tests.conftest import AS_OF


def add_opportunity(
    session: Session,
    *,
    org_id: uuid.UUID,
    company_id: uuid.UUID,
    status: OpportunityStatus | str,
    closed_days_ago: int | None = None,
    rating: int | None = None,
    as_of: datetime = AS_OF,
    soft_deleted: bool = False,
    opportunity_id: uuid.UUID | None = None,
) -> Opportunity:
    status_value = status.value if isinstance(status, OpportunityStatus) else status
    closed_at = None if closed_days_ago is None else as_of - timedelta(days=closed_days_ago)
    row = Opportunity(
        id=opportunity_id or uuid.uuid4(),
        org_id=org_id,
        company_id=company_id,
        status=status_value,
        closed_at=closed_at,
        counterparty_rating=rating,
        deleted_at=as_of if soft_deleted else None,
        created_by="test",
    )
    session.add(row)
    session.flush()
    return row

