"""AC1 / AC2 at the pure-function level: no database involved."""

from __future__ import annotations

import pytest

from app.factors.outcome import (
    NEUTRAL_FACTOR,
    CompanyRecords,
    compute_outcome_factor,
    normalize_satisfaction,
    satisfaction_from_ratings,
    shrink_satisfaction,
    smooth_deal_rate,
)

APPROX = dict(rel=1e-6, abs=1e-6)


class TestSmoothDealRate:
    def test_empty_sample_returns_prior(self):
        # 0 pseudo-observations: the formula falls back to the prior itself.
        assert smooth_deal_rate(0, 0) == pytest.approx(0.3, **APPROX)

    def test_single_won_deal_is_pulled_towards_prior(self):
        # (1 + 0.3 * 5) / (1 + 5) = 2.5 / 6
        assert smooth_deal_rate(1, 1) == pytest.approx(0.416667, **APPROX)

    def test_single_lost_deal_is_pulled_towards_prior(self):
        # (0 + 1.5) / (1 + 5) = 0.25
        assert smooth_deal_rate(0, 1) == pytest.approx(0.25, **APPROX)

    def test_small_sample_shrinks_to_prior(self):
        raw = 2 / 4
        smoothed = smooth_deal_rate(2, 4)
        assert smoothed == pytest.approx(0.388889, **APPROX)
        assert abs(smoothed - 0.3) < abs(raw - 0.3)

    def test_medium_sample_moves_closer_to_observed(self):
        assert smooth_deal_rate(60, 100) == pytest.approx(0.585714, **APPROX)

    def test_large_sample_converges_to_observed_rate(self):
        smoothed = smooth_deal_rate(600, 1000)
        assert smoothed == pytest.approx(0.598507, **APPROX)
        assert abs(smoothed - 0.6) < 0.002

    def test_very_large_sample_barely_moves(self):
        assert smooth_deal_rate(6000, 10000) == pytest.approx(0.59985, **APPROX)

    def test_monotone_in_sample_size_for_fixed_ratio(self):
        values = [smooth_deal_rate(6 * n, 10 * n) for n in (1, 2, 10, 100, 1000)]
        assert values == sorted(values)
        assert values[-1] < 0.6

    def test_custom_prior_and_strength(self):
        # prior 0.5, strength 1: (1 + 0.5) / 2
        assert smooth_deal_rate(1, 1, prior=0.5, strength=1) == pytest.approx(0.75, **APPROX)

    @pytest.mark.parametrize("won, closed", [(-1, 2), (0, -1), (3, 2)])
    def test_invalid_counts_rejected(self, won, closed):
        with pytest.raises(ValueError):
            smooth_deal_rate(won, closed)

    def test_invalid_prior_rejected(self):
        with pytest.raises(ValueError):
            smooth_deal_rate(1, 2, prior=1.5)

    def test_non_positive_strength_rejected(self):
        with pytest.raises(ValueError):
            smooth_deal_rate(1, 2, strength=0)


class TestSatisfaction:
    @pytest.mark.parametrize(
        "mean_rating, expected",
        [(1, 0.0), (3, 0.5), (4.5, 0.875), (5, 1.0)],
    )
    def test_normalization_scale(self, mean_rating, expected):
        assert normalize_satisfaction(mean_rating) == pytest.approx(expected, **APPROX)

    @pytest.mark.parametrize("mean_rating", [0.9, 5.1])
    def test_normalization_rejects_out_of_scale(self, mean_rating):
        with pytest.raises(ValueError):
            normalize_satisfaction(mean_rating)

    def test_mean_of_ratings(self):
        assert satisfaction_from_ratings([4, 5]) == pytest.approx(4.5, **APPROX)

    def test_no_ratings_returns_none(self):
        assert satisfaction_from_ratings([]) is None

    def test_rating_out_of_scale_rejected(self):
        with pytest.raises(ValueError):
            satisfaction_from_ratings([0, 3])

    def test_shrunk_satisfaction_starts_at_neutral(self):
        assert shrink_satisfaction([]) == pytest.approx(0.5, **APPROX)

    def test_shrunk_satisfaction_pulls_small_sample_to_neutral(self):
        # four 4.5 ratings -> normalized total 3.5; (3.5 + 2.5) / 9
        assert shrink_satisfaction([4, 4, 5, 5]) == pytest.approx(0.666667, **APPROX)

    def test_shrunk_satisfaction_follows_large_sample(self):
        ratings = [5] * 1000
        assert shrink_satisfaction(ratings) > 0.99


class TestOutcomeFactor:
    def test_no_closed_records_is_neutral_without_reason(self):
        score = compute_outcome_factor(CompanyRecords())
        assert score.factor == NEUTRAL_FACTOR
        assert score.has_records is False
        assert score.reason is None
        assert score.deal_rate_smoothed is None
        assert score.deal_rate_raw is None
        assert score.satisfaction_norm == NEUTRAL_FACTOR

    def test_no_records_ignores_satisfaction_mode(self):
        score = compute_outcome_factor(CompanyRecords(), satisfaction_mode="shrunk")
        assert score.factor == NEUTRAL_FACTOR
        assert score.reason is None

    def test_typical_case_matches_hand_computed_value(self):
        score = compute_outcome_factor(CompanyRecords(closed_count=4, won_count=2, ratings=(4, 4, 5, 5)))
        assert score.deal_rate_raw == pytest.approx(0.5, **APPROX)
        assert score.deal_rate_smoothed == pytest.approx(0.388889, **APPROX)
        assert score.satisfaction_mean == pytest.approx(4.5, **APPROX)
        assert score.satisfaction_norm == pytest.approx(0.875, **APPROX)
        # 0.6 * 0.388889 + 0.4 * 0.875
        assert score.factor == pytest.approx(0.583333, **APPROX)

    def test_reason_text_matches_required_evidence_style(self):
        score = compute_outcome_factor(CompanyRecords(closed_count=4, won_count=2, ratings=(4, 4, 5, 5)))
        assert score.reason == "过往 4 次对接成交 2 次，平均满意度 4.5（来源：商机结项记录）"

    def test_reason_without_ratings(self):
        score = compute_outcome_factor(CompanyRecords(closed_count=1, won_count=0))
        assert score.reason == "过往 1 次对接成交 0 次，暂无满意度评价（来源：商机结项记录）"
        assert score.satisfaction_norm == NEUTRAL_FACTOR

    def test_factor_is_weighted_sum_of_components(self):
        score = compute_outcome_factor(CompanyRecords(closed_count=10, won_count=3))
        expected = 0.6 * score.deal_rate_smoothed + 0.4 * score.satisfaction_norm
        assert score.factor == pytest.approx(expected, **APPROX)

    def test_factor_uses_raw_satisfaction_by_default(self):
        score = compute_outcome_factor(CompanyRecords(closed_count=4, won_count=2, ratings=(4, 4, 5, 5)))
        expected = 0.6 * 0.388889 + 0.4 * 0.875
        assert score.factor == pytest.approx(expected, **APPROX)
        assert score.satisfaction_shrunk == pytest.approx(0.666667, **APPROX)

    def test_factor_uses_unrounded_rating_mean(self):
        # (4 + 5 + 5) / 3 = 14/3: the factor must use the exact mean, so the
        # expected value is built from the fraction instead of 4.666667.
        score = compute_outcome_factor(CompanyRecords(closed_count=3, won_count=1, ratings=(4, 5, 5)))
        assert score.satisfaction_mean == pytest.approx(4.666667, **APPROX)
        assert score.satisfaction_norm == pytest.approx(0.916667, **APPROX)
        exact_norm = (14 / 3 - 1) / 4
        assert score.factor == round(0.6 * 0.3125 + 0.4 * exact_norm, 6)
        assert score.factor == pytest.approx(0.554167, **APPROX)

    def test_shrunk_satisfaction_mode(self):
        score = compute_outcome_factor(
            CompanyRecords(closed_count=4, won_count=2, ratings=(4, 4, 5, 5)),
            satisfaction_mode="shrunk",
        )
        # 0.6 * 0.388889 + 0.4 * 0.666667
        assert score.factor == pytest.approx(0.5, **APPROX)

    def test_invalid_satisfaction_mode_rejected(self):
        with pytest.raises(ValueError):
            compute_outcome_factor(CompanyRecords(), satisfaction_mode="median")

    @pytest.mark.parametrize(
        "closed, won, ratings",
        [(0, 0, ()), (1, 0, ()), (1, 1, (1,)), (50, 0, (1,) * 50), (50, 50, (5,) * 50)],
    )
    def test_factor_stays_inside_unit_interval(self, closed, won, ratings):
        score = compute_outcome_factor(CompanyRecords(closed_count=closed, won_count=won, ratings=ratings))
        assert 0.0 <= score.factor <= 1.0

    def test_ratings_without_closed_records_rejected(self):
        with pytest.raises(ValueError):
            CompanyRecords(closed_count=0, won_count=0, ratings=(5,))

    def test_more_wins_never_lower_the_factor(self):
        ratings = (4, 4, 5, 5)
        factors = [
            compute_outcome_factor(CompanyRecords(closed_count=6, won_count=w, ratings=ratings)).factor
            for w in range(7)
        ]
        assert factors == sorted(factors)

    def test_as_dict_is_json_ready(self):
        payload = compute_outcome_factor(CompanyRecords(closed_count=4, won_count=2)).as_dict()
        assert payload["closed_count"] == 4
        assert payload["reason"].startswith("过往 4 次对接成交 2 次")
