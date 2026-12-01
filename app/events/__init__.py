"""Opportunity lifecycle events that drive the incremental update."""

from app.events.handlers import handle_opportunity_closed
from app.events.types import OpportunityClosedEvent

__all__ = ["OpportunityClosedEvent", "handle_opportunity_closed"]

