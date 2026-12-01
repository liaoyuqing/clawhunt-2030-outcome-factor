"""Event payload received from the opportunity module when a deal closes."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.factors.outcome import validate_rating

Outcome = Literal["won", "lost"]


@dataclass(frozen=True)
class OpportunityClosedEvent:
    """Minimal contract of the "deal closed" event.

    The generating side only has to publish these fields; everything else is
    rebuilt from the stored opportunity row.
    """

    opportunity_id: uuid.UUID
    org_id: uuid.UUID
    company_id: uuid.UUID
    outcome: Outcome
    closed_at: datetime
    counterparty_rating: int | None = None
    event_id: str | None = None

    def __post_init__(self) -> None:
        if self.outcome not in ("won", "lost"):
            raise ValueError("outcome must be won or lost")
        if self.counterparty_rating is not None:
            validate_rating(self.counterparty_rating)
        if self.closed_at.tzinfo is None:
            raise ValueError("closed_at must be timezone aware")

