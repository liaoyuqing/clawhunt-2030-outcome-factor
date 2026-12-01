"""Pure scoring functions (no database, no clock, no I/O)."""

from app.factors.outcome import (
    CompanyRecords,
    OutcomeScore,
    compute_outcome_factor,
    build_reason,
    normalize_satisfaction,
    satisfaction_from_ratings,
    shrink_satisfaction,
    smooth_deal_rate,
)

__all__ = [
    "CompanyRecords",
    "OutcomeScore",
    "build_reason",
    "compute_outcome_factor",
    "normalize_satisfaction",
    "satisfaction_from_ratings",
    "shrink_satisfaction",
    "smooth_deal_rate",
]

