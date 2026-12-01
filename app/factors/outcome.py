"""Pure scoring logic for the historical-outcome match factor.

Every function in this module is a deterministic mapping from counts to
numbers: no database session, no clock, no network. That is what makes the
acceptance table in ``docs/checks/factor-numbers.tsv`` reproducible offline.

Formula fixed by the requirement:

    deal_rate_smoothed = (won + prior * strength) / (closed + strength)
    satisfaction_norm  = (mean_rating - 1) / 4          # 1..5 -> 0..1
    factor             = 0.6 * deal_rate_smoothed + 0.4 * satisfaction_norm

with prior = 0.3, strength = 5, and factor = 0.5 (neutral) when the company
has no closed opportunity at all. The neutral case carries no reason text.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal, Sequence

# Requirement-fixed constants. Do not tune without changing docs/checks.
DEAL_RATE_PRIOR = 0.3
DEAL_RATE_PRIOR_STRENGTH = 5.0
SATISFACTION_PRIOR_NORM = 0.5
SATISFACTION_PRIOR_STRENGTH = 5.0
WEIGHT_DEAL_RATE = 0.6
WEIGHT_SATISFACTION = 0.4
NEUTRAL_FACTOR = 0.5
WINDOW_DAYS = 365
RATING_MIN = 1
RATING_MAX = 5
EVIDENCE_SOURCE = "商机结项记录"
DECIMALS = 6

SatisfactionMode = Literal["raw", "shrunk"]


def clamp_unit(value: float) -> float:
    """Clamp a ratio into [0, 1] so rounding can never leak outside the range."""
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return value


def validate_counts(closed_count: int, won_count: int) -> None:
    """Reject impossible record counts instead of silently producing a score."""
    if isinstance(closed_count, bool) or not isinstance(closed_count, int):
        raise TypeError("closed_count must be an int")
    if isinstance(won_count, bool) or not isinstance(won_count, int):
        raise TypeError("won_count must be an int")
    if closed_count < 0:
        raise ValueError("closed_count must not be negative")
    if won_count < 0:
        raise ValueError("won_count must not be negative")
    if won_count > closed_count:
        raise ValueError("won_count must not exceed closed_count")


def validate_rating(rating: int) -> None:
    """Ratings are integers on the 1..5 scale handed over by the counterparty."""
    if isinstance(rating, bool) or not isinstance(rating, int):
        raise TypeError("rating must be an int")
    if not RATING_MIN <= rating <= RATING_MAX:
        raise ValueError("rating must be between 1 and 5")


def _smoothed_deal_rate_value(
    won_count: int,
    closed_count: int,
    prior: float,
    strength: float,
) -> float:
    """Unrounded shrinkage value, shared by the public helper and the factor."""
    validate_counts(closed_count, won_count)
    if not 0.0 <= prior <= 1.0:
        raise ValueError("prior must be within [0, 1]")
    if strength <= 0:
        raise ValueError("strength must be positive")
    return (won_count + prior * strength) / (closed_count + strength)


def smooth_deal_rate(
    won_count: int,
    closed_count: int,
    prior: float = DEAL_RATE_PRIOR,
    strength: float = DEAL_RATE_PRIOR_STRENGTH,
) -> float:
    """Beta-style shrinkage of the deal rate towards ``prior``.

    ``strength`` is the weight (in pseudo-observations) of the prior, so a
    company with few closed opportunities stays close to 0.3 and a company
    with many closed opportunities converges to its own observed ratio.
    """
    smoothed = _smoothed_deal_rate_value(won_count, closed_count, prior, strength)
    return round(smoothed, DECIMALS)


def normalize_satisfaction(mean_rating: float) -> float:
    """Map a mean counterparty rating on the 1..5 scale onto 0..1."""
    if not RATING_MIN <= mean_rating <= RATING_MAX:
        raise ValueError("mean_rating must be between 1 and 5")
    normalized = (mean_rating - RATING_MIN) / (RATING_MAX - RATING_MIN)
    return round(clamp_unit(normalized), DECIMALS)


def _mean_rating_value(ratings: Sequence[int]) -> float | None:
    """Unrounded arithmetic mean of the ratings, or None when there is none."""
    values = tuple(ratings)
    for rating in values:
        validate_rating(rating)
    if not values:
        return None
    return sum(values) / len(values)


def satisfaction_from_ratings(ratings: Sequence[int]) -> float | None:
    """Arithmetic mean of the counterparty ratings, or None when there is none."""
    mean = _mean_rating_value(ratings)
    return None if mean is None else round(mean, DECIMALS)


def _shrink_satisfaction_value(
    ratings: Sequence[int],
    prior: float,
    strength: float,
) -> float:
    """Unrounded shrinkage value of the normalized satisfaction."""
    values = tuple(ratings)
    for rating in values:
        validate_rating(rating)
    if not 0.0 <= prior <= 1.0:
        raise ValueError("prior must be within [0, 1]")
    if strength <= 0:
        raise ValueError("strength must be positive")
    normalized_total = sum(
        (rating - RATING_MIN) / (RATING_MAX - RATING_MIN) for rating in values
    )
    return clamp_unit((normalized_total + prior * strength) / (len(values) + strength))


def shrink_satisfaction(
    ratings: Sequence[int],
    prior: float = SATISFACTION_PRIOR_NORM,
    strength: float = SATISFACTION_PRIOR_STRENGTH,
) -> float:
    """Optional shrinkage of the normalized satisfaction towards 0.5.

    The requirement text smooths the deal rate only, so ``raw`` is the
    default mode used by the factor. The shrunk variant is kept because the
    ticket title mentions "成交率与满意度平滑"; both columns are stored on
    ``company_match_stats`` and asserted separately in the tests.
    """
    shrunk = _shrink_satisfaction_value(ratings, prior, strength)
    return round(shrunk, DECIMALS)


@dataclass(frozen=True)
class CompanyRecords:
    """Closed-opportunity records aggregated for one company.

    ``closed_count`` covers closed-won and closed-lost only; on-hold (搁置)
    opportunities are filtered out before this object is built, which is what
    keeps them out of the denominator.
    """

    closed_count: int = 0
    won_count: int = 0
    ratings: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        validate_counts(self.closed_count, self.won_count)
        for rating in self.ratings:
            validate_rating(rating)
        if self.closed_count == 0 and self.ratings:
            raise ValueError("ratings require at least one closed opportunity")


@dataclass(frozen=True)
class OutcomeScore:
    """One scoring result: the factor plus every intermediate value used."""

    factor: float
    has_records: bool
    closed_count: int
    won_count: int
    rating_count: int
    deal_rate_raw: float | None
    deal_rate_smoothed: float | None
    satisfaction_mean: float | None
    satisfaction_norm: float
    satisfaction_shrunk: float | None
    reason: str | None

    def as_dict(self) -> dict[str, object]:
        """Flat dict, handy for CLI output and the evidence generator."""
        return {
            "factor": self.factor,
            "has_records": self.has_records,
            "closed_count": self.closed_count,
            "won_count": self.won_count,
            "rating_count": self.rating_count,
            "deal_rate_raw": self.deal_rate_raw,
            "deal_rate_smoothed": self.deal_rate_smoothed,
            "satisfaction_mean": self.satisfaction_mean,
            "satisfaction_norm": self.satisfaction_norm,
            "satisfaction_shrunk": self.satisfaction_shrunk,
            "reason": self.reason,
        }


def build_reason(score: OutcomeScore) -> str | None:
    """Human-readable evidence line, or None when there is no closed record.

    Example produced for closed_count=4, won_count=2, mean rating 4.5:
    "过往 4 次对接成交 2 次，平均满意度 4.5（来源：商机结项记录）".
    """
    if not score.has_records:
        return None
    if score.rating_count == 0 or score.satisfaction_mean is None:
        return (
            f"过往 {score.closed_count} 次对接成交 {score.won_count} 次，"
            f"暂无满意度评价（来源：{EVIDENCE_SOURCE}）"
        )
    return (
        f"过往 {score.closed_count} 次对接成交 {score.won_count} 次，"
        f"平均满意度 {score.satisfaction_mean:.1f}（来源：{EVIDENCE_SOURCE}）"
    )


def compute_outcome_factor(
    records: CompanyRecords,
    satisfaction_mode: SatisfactionMode = "raw",
) -> OutcomeScore:
    """Return the historical-outcome factor for one company.

    No closed opportunity -> neutral 0.5 with ``reason`` left as None, and no
    smoothed deal rate at all (the neutral value must not be explained away as
    a shrinkage result).
    """
    if satisfaction_mode not in ("raw", "shrunk"):
        raise ValueError("satisfaction_mode must be raw or shrunk")

    if records.closed_count == 0:
        return OutcomeScore(
            factor=NEUTRAL_FACTOR,
            has_records=False,
            closed_count=0,
            won_count=0,
            rating_count=0,
            deal_rate_raw=None,
            deal_rate_smoothed=None,
            satisfaction_mean=None,
            satisfaction_norm=NEUTRAL_FACTOR,
            satisfaction_shrunk=None,
            reason=None,
        )

    # The factor is computed from unrounded components; rounding happens only on
    # the values that are reported/stored, so the table stays reproducible.
    deal_rate_raw_value = records.won_count / records.closed_count
    deal_rate_smoothed_value = _smoothed_deal_rate_value(
        records.won_count, records.closed_count, DEAL_RATE_PRIOR, DEAL_RATE_PRIOR_STRENGTH
    )
    satisfaction_mean_value = _mean_rating_value(records.ratings)
    satisfaction_mean = (
        None if satisfaction_mean_value is None else round(satisfaction_mean_value, DECIMALS)
    )
    if satisfaction_mean_value is None:
        satisfaction_norm_value = NEUTRAL_FACTOR
        satisfaction_shrunk_value = NEUTRAL_FACTOR
    else:
        satisfaction_norm_value = (satisfaction_mean_value - RATING_MIN) / (
            RATING_MAX - RATING_MIN
        )
        satisfaction_shrunk_value = _shrink_satisfaction_value(
            records.ratings, SATISFACTION_PRIOR_NORM, SATISFACTION_PRIOR_STRENGTH
        )
    used_satisfaction = (
        satisfaction_norm_value if satisfaction_mode == "raw" else satisfaction_shrunk_value
    )
    factor = round(
        WEIGHT_DEAL_RATE * deal_rate_smoothed_value + WEIGHT_SATISFACTION * used_satisfaction,
        DECIMALS,
    )
    deal_rate_raw = round(deal_rate_raw_value, DECIMALS)
    deal_rate_smoothed = round(deal_rate_smoothed_value, DECIMALS)
    satisfaction_norm = round(clamp_unit(satisfaction_norm_value), DECIMALS)
    satisfaction_shrunk = round(clamp_unit(satisfaction_shrunk_value), DECIMALS)
    score = OutcomeScore(
        factor=clamp_unit(factor),
        has_records=True,
        closed_count=records.closed_count,
        won_count=records.won_count,
        rating_count=len(records.ratings),
        deal_rate_raw=deal_rate_raw,
        deal_rate_smoothed=deal_rate_smoothed,
        satisfaction_mean=satisfaction_mean,
        satisfaction_norm=satisfaction_norm,
        satisfaction_shrunk=satisfaction_shrunk,
        reason=None,
    )
    return replace(score, reason=build_reason(score))
