"""Reverse controls: a wrong implementation must produce different numbers.

Each control compares the delivered behaviour with a plausible-but-wrong one
and fails when the two are indistinguishable, i.e. when the test suite could
not tell them apart.

Usage: python scripts/negative_control.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from app.factors.outcome import CompanyRecords, compute_outcome_factor  # noqa: E402

CHECK_DIR = REPO_ROOT / "docs" / "checks"
HEADER = "AC编号|状态项|期望值|实测值|证据文件"
FAILURES: list[str] = []


def row(ac: str, item: str, expected: str, measured: str) -> str:
    return f"{ac}|{item}|{expected}|{measured}|docs/checks/negative-control.tsv"


def expect_gap(ac: str, item: str, correct: float, wrong: float, minimum: float) -> str:
    gap = abs(correct - wrong)
    status = "通过" if gap >= minimum else "无法区分"
    if gap < minimum:
        FAILURES.append(f"{ac} {item}: gap {gap:.6f} < {minimum}")
    return row(ac, item, f"差值 >= {minimum:.6f}", f"{gap:.6f}（{status}）")


def main() -> int:
    rows = [HEADER]

    # 1. No shrinkage at all: 2/4 = 0.5 instead of 0.388889.
    score = compute_outcome_factor(CompanyRecords(closed_count=4, won_count=2, ratings=(4, 4, 5, 5)))
    rows.append(
        expect_gap(
            "AC1",
            "无平滑实现（2/4=0.5）与平滑成交率 0.388889 的差值",
            float(score.deal_rate_smoothed),
            2 / 4,
            0.05,
        )
    )

    # 2. Satisfaction normalized as mean/5 instead of (mean-1)/4.
    wrong_satisfaction = 4.5 / 5
    rows.append(
        expect_gap(
            "AC1",
            "满意度若按 mean/5 归一（0.900000）与 (mean-1)/4（0.875000）的差值",
            float(score.satisfaction_norm),
            wrong_satisfaction,
            0.01,
        )
    )

    # 3. On-hold deals counted in the denominator (2 closed + 3 on hold).
    correct = compute_outcome_factor(CompanyRecords(closed_count=2, won_count=1, ratings=(4, 2)))
    wrong = compute_outcome_factor(CompanyRecords(closed_count=5, won_count=1, ratings=(4, 2)))
    rows.append(
        expect_gap(
            "AC4",
            "搁置计入分母（closed=5）与正确分母（closed=2）的因子差值",
            float(correct.factor),
            float(wrong.factor),
            0.03,
        )
    )

    # 4. No records: a naive implementation returns 0 (or divides by zero).
    neutral = compute_outcome_factor(CompanyRecords())
    rows.append(
        expect_gap("AC2", "无结项记录时朴素实现返回 0 与中性 0.5 的差值", float(neutral.factor), 0.0, 0.4)
    )

    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    (CHECK_DIR / "negative-control.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    if FAILURES:
        for failure in FAILURES:
            print(f"FAIL {failure}", file=sys.stderr)
        return 1
    print("RESULT: OK (every wrong implementation is measurably different)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

