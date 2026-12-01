"""Incremental update: one closed deal -> one refreshed stats row."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.events.types import OpportunityClosedEvent
from app.models import CompanyMatchStats, Opportunity, OpportunityStatus
from app.services.outcome_stats import OutcomeStatsService


def apply_event_to_opportunity(session: Session, event: OpportunityClosedEvent) -> Opportunity:
    """Idempotently write the event onto the local opportunity stub row."""
    status = (
        OpportunityStatus.CLOSED_WON.value
        if event.outcome == "won"
        else OpportunityStatus.CLOSED_LOST.value
    )
    row = session.get(Opportunity, event.opportunity_id)
    if row is None:
        row = Opportunity(
            id=event.opportunity_id,
            org_id=event.org_id,
            company_id=event.company_id,
            status=status,
            closed_at=event.closed_at,
            counterparty_rating=event.counterparty_rating,
            created_by="system:opportunity-event",
        )
        session.add(row)
    else:
        if row.org_id != event.org_id or row.company_id != event.company_id:
            raise ValueError("event does not match the stored opportunity")
        row.status = status
        row.closed_at = event.closed_at
        if event.counterparty_rating is not None:
            row.counterparty_rating = event.counterparty_rating
    session.flush()
    return row


def handle_opportunity_closed(
    session: Session,
    event: OpportunityClosedEvent,
    service: OutcomeStatsService | None = None,
) -> CompanyMatchStats:
    """Refresh the affected company only, then return the updated row.

    Re-delivering the same event is harmless: the opportunity row is upserted
    by id and the stats row is recomputed from stored records, so counts do not
    double.
    """
    apply_event_to_opportunity(session, event)
    stats_service = service or OutcomeStatsService(session)
    return stats_service.recompute_company(event.org_id, event.company_id)

