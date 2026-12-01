"""Service layer: turns stored opportunities into company_match_stats rows."""

from app.services.outcome_stats import (
    OutcomeStatsService,
    RecomputeSummary,
    collect_company_records,
    window_start_for,
)

__all__ = [
    "OutcomeStatsService",
    "RecomputeSummary",
    "collect_company_records",
    "window_start_for",
]

