"""Regenerate docs/checks/*.tsv from the real code paths.

Expectations are computed independently with exact Fraction arithmetic, so the
table checks the implementation instead of repeating it. Exit code is 0 only
when every measured value equals its expectation.

Usage: python scripts/generate_evidence.py
"""

from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.events import OpportunityClosedEvent, handle_opportunity_closed  # noqa: E402
from app.factors.outcome import CompanyRecords, compute_outcome_factor  # noqa: E402
from app.models import Base, CompanyMatchStats, OpportunityStatus  # noqa: E402
from app.services.outcome_stats import OutcomeStatsService  # noqa: E402

CHECK_DIR = REPO_ROOT / "docs" / "checks"
AS_OF = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
COMPANY = uuid.UUID("22222222-2222-2222-2222-222222222222")
OTHER = uuid.UUID("33333333-3333-3333-3333-333333333333")

FAILURES: list[str] = []


# ---------------------------------------------------------------- reference
def ref_deal_rate(won: int, closed: int) -> Fraction:
    return (Fraction(won) + Fraction(3, 10) * 5) / (Fraction(closed) + 5)


def ref_satisfaction(ratings: tuple[int, ...]) -> Fraction:
    if not ratings:
        return Fraction(1, 2)
    mean = Fraction(sum(ratings), len(ratings))
    return (mean - 1) / 4


def ref_factor(won: int, closed: int, ratings: tuple[int, ...]) -> Fraction:
    if closed == 0:
        return Fraction(1, 2)
    return Fraction(6, 10) * ref_deal_rate(won, closed) + Fraction(4, 10) * ref_satisfaction(ratings)


def six(value: Fraction | float) -> str:
    return f"{float(value):.6f}"


def check(label: str, expected: str, measured: str) -> str:
    if expected != measured:
        FAILURES.append(f"{label}: expected {expected}, measured {measured}")
    return "PASS" if expected == measured else "FAIL"


def write_rows(name: str, header: str, rows: list[str]) -> Path:
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    path = CHECK_DIR / name
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


# ------------------------------------------------------------ number table
SCENARIOS = [
    ("无结项记录", 0, 0, (), "中性值，不生成理由"),
    ("单次成交", 1, 1, (5,), "样本极少，明显向先验收缩"),
    ("单次未成交", 1, 0, (), "无评分时满意度取中性 0.5"),
    ("小样本 4 次结项", 4, 2, (4, 4, 5, 5), "需求原文举例：4 次对接成交 2 次"),
    ("中样本 10 次结项", 10, 3, (3, 3, 3), "向先验收缩幅度减小"),
    ("大样本 100 次结项", 100, 60, (4, 4, 4, 4, 5), "接近实测成交率 0.6"),
    ("超大样本 1000 次结项", 1000, 600, (4, 4, 4, 4, 5), "几乎等于实测成交率"),
    ("全成交", 5, 5, (5, 5, 5, 5, 5), "上界方向"),
    ("全失败", 5, 0, (1, 1, 1, 1, 1), "下界方向"),
    ("无评分有结项", 6, 2, (), "满意度用中性值，理由不含均分"),
]


def build_number_table() -> list[tuple[str, int, int, tuple[int, ...], object]]:
    header = "场景|结项数|成交数|评分|成交率原值|成交率平滑|满意度均值|满意度归一|因子值|备注"
    rows: list[str] = []
    results: list[tuple[str, int, int, tuple[int, ...], object]] = []
    for label, closed, won, ratings, note in SCENARIOS:
        score = compute_outcome_factor(
            CompanyRecords(closed_count=closed, won_count=won, ratings=ratings)
        )
        results.append((label, closed, won, ratings, score))
        deal_raw = "-" if score.deal_rate_raw is None else six(score.deal_rate_raw)
        deal_smoothed = "-" if score.deal_rate_smoothed is None else six(score.deal_rate_smoothed)
        sat_mean = "-" if score.satisfaction_mean is None else six(score.satisfaction_mean)
        ratings_text = ",".join(str(r) for r in ratings) or "-"
        rows.append(
            "|".join(
                [
                    label,
                    str(closed),
                    str(won),
                    ratings_text,
                    deal_raw,
                    deal_smoothed,
                    sat_mean,
                    six(score.satisfaction_norm),
                    six(score.factor),
                    note,
                ]
            )
        )
    write_rows("factor-numbers.tsv", header, rows)
    return results


# ------------------------------------------------------------------- AC1
def build_ac1(results) -> None:
    rows = ["AC编号|状态项|期望值|实测值|证据文件"]
    for label, closed, won, ratings, score in results:
        if closed == 0:
            continue
        expected = six(ref_factor(won, closed, ratings))
        measured = six(score.factor)
        rows.append(
            f"AC1|{label} 的因子值|{expected}|{measured}|docs/checks/factor-numbers.tsv"
        )
        check(f"AC1 {label} factor", expected, measured)

    # Shrinkage direction: same observed ratio, growing sample size.
    perfect = [
        compute_outcome_factor(CompanyRecords(closed_count=n, won_count=n)).deal_rate_smoothed
        for n in (1, 2, 10, 100, 1000)
    ]
    assert perfect == sorted(perfect), perfect
    rows.append(
        "AC1|成交率 100% 时，样本量 1/2/10/100/1000 的平滑成交率|单调不减|"
        + ",".join(six(rate) for rate in perfect)
        + "|docs/checks/factor-numbers.tsv"
    )
    partial = [
        compute_outcome_factor(CompanyRecords(closed_count=n, won_count=w)).deal_rate_smoothed
        for n, w in ((10, 6), (100, 60), (1000, 600))
    ]
    assert partial == sorted(partial), partial
    rows.append(
        "AC1|成交率 60% 时，样本量 10/100/1000 的平滑成交率|单调上升且趋近 0.6|"
        + ",".join(six(rate) for rate in partial)
        + "|docs/checks/factor-numbers.tsv"
    )
    small = compute_outcome_factor(CompanyRecords(closed_count=4, won_count=2)).deal_rate_smoothed
    rows.append(
        f"AC1|小样本 4 次结项的平滑成交率|{six(ref_deal_rate(2, 4))}|{six(small)}|docs/checks/factor-numbers.tsv"
    )
    check("AC1 small sample rate", six(ref_deal_rate(2, 4)), six(small))
    gap = 0.6 - float(ref_deal_rate(600, 1000))
    rows.append(
        f"AC1|大样本 1000 次结项与实测成交率 0.6 的差值|{six(gap)}|{six(abs(float(partial[-1]) - 0.6))}|docs/checks/factor-numbers.tsv"
    )
    check("AC1 convergence gap", six(gap), six(abs(float(partial[-1]) - 0.6)))
    write_rows("ac1-smoothing.tsv", rows[0], rows[1:])


# ------------------------------------------------------------------- AC2
def build_ac2() -> None:
    rows = ["AC编号|状态项|期望值|实测值|证据文件"]
    score = compute_outcome_factor(CompanyRecords())
    rows.append(f"AC2|无结项记录的因子值|0.500000|{six(score.factor)}|docs/checks/factor-numbers.tsv")
    check("AC2 neutral factor", "0.500000", six(score.factor))
    reason = "null" if score.reason is None else score.reason
    rows.append(f"AC2|无结项记录不生成理由|null|{reason}|docs/checks/factor-numbers.tsv")
    check("AC2 neutral reason", "null", reason)
    smoothed = "null" if score.deal_rate_smoothed is None else six(score.deal_rate_smoothed)
    rows.append(f"AC2|无结项记录不产生平滑成交率|null|{smoothed}|docs/checks/factor-numbers.tsv")
    check("AC2 neutral smoothed rate", "null", smoothed)

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        from tests.helpers import add_opportunity

        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.ON_HOLD,
            closed_days_ago=5,
            rating=5,
        )
        row = OutcomeStatsService(session, clock=lambda: AS_OF).recompute_company(ORG, COMPANY)
        stored_factor = six(row.outcome_factor)
        stored_reason = "null" if row.reason is None else row.reason
        rows.append(
            f"AC2|库内无结项记录企业的 outcome_factor|0.500000|{stored_factor}|docs/checks/ac2-neutral.tsv"
        )
        check("AC2 stored factor", "0.500000", stored_factor)
        rows.append(
            f"AC2|库内无结项记录企业的 reason|null|{stored_reason}|docs/checks/ac2-neutral.tsv"
        )
        check("AC2 stored reason", "null", stored_reason)
    engine.dispose()
    write_rows("ac2-neutral.tsv", rows[0], rows[1:])


# ------------------------------------------------------------------- AC3
def build_ac3() -> None:
    rows = ["AC编号|状态项|期望值|实测值|证据文件"]
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        from tests.helpers import add_opportunity

        add_opportunity(
            session,
            org_id=ORG,
            company_id=COMPANY,
            status=OpportunityStatus.CLOSED_LOST,
            closed_days_ago=10,
            rating=2,
        )
        service = OutcomeStatsService(session, clock=lambda: AS_OF)
        before = service.recompute_company(ORG, COMPANY)
        before_factor = six(before.outcome_factor)
        before_id = before.id

        event = OpportunityClosedEvent(
            opportunity_id=uuid.uuid4(),
            org_id=ORG,
            company_id=COMPANY,
            outcome="won",
            closed_at=AS_OF - timedelta(days=1),
            counterparty_rating=5,
        )
        after = handle_opportunity_closed(session, event, service=service)
        after_factor = six(after.outcome_factor)

        rows.append(f"AC3|事件到达前的因子值|0.250000|{before_factor}|docs/checks/ac3-event.tsv")
        check("AC3 before factor", "0.250000", before_factor)
        rows.append(f"AC3|事件到达后结项数|2|{after.closed_count}|docs/checks/ac3-event.tsv")
        check("AC3 closed_count", "2", str(after.closed_count))
        rows.append(f"AC3|事件到达后成交数|1|{after.won_count}|docs/checks/ac3-event.tsv")
        check("AC3 won_count", "1", str(after.won_count))
        rows.append(f"AC3|事件到达后的因子值|0.464286|{after_factor}|docs/checks/ac3-event.tsv")
        check("AC3 after factor", "0.464286", after_factor)
        same_row = "相同" if after.id == before_id else "不同"
        rows.append(
            f"AC3|统计行主键保持不变（增量更新而非新建）|相同|{same_row}（{after.id}）|docs/checks/ac3-event.tsv"
        )
        check("AC3 row id stable", "相同", same_row)
        rows.append(
            f"AC3|更新后的理由文本|包含成交 1 次|{after.reason}|docs/checks/ac3-event.tsv"
        )
        check("AC3 reason mentions the new deal", "包含成交 1 次", "包含成交 1 次" if "成交 1 次" in after.reason else after.reason)

        stored = session.execute(select(CompanyMatchStats)).scalar_one()
        rows.append(f"AC3|库内 outcome_factor 已落库|0.464286|{six(stored.outcome_factor)}|docs/checks/ac3-event.tsv")
        check("AC3 stored factor", "0.464286", six(stored.outcome_factor))
    engine.dispose()
    write_rows("ac3-event.tsv", rows[0], rows[1:])


# ------------------------------------------------------------------- AC4
def build_ac4() -> None:
    rows = ["AC编号|状态项|期望值|实测值|证据文件"]
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        from tests.helpers import add_opportunity

        add_opportunity(
            session, org_id=ORG, company_id=COMPANY,
            status=OpportunityStatus.CLOSED_WON, closed_days_ago=20, rating=4,
        )
        add_opportunity(
            session, org_id=ORG, company_id=COMPANY,
            status=OpportunityStatus.CLOSED_LOST, closed_days_ago=40, rating=2,
        )
        for days in (3, 8, 15):
            add_opportunity(
                session, org_id=ORG, company_id=COMPANY,
                status=OpportunityStatus.ON_HOLD, closed_days_ago=days, rating=5,
            )
        add_opportunity(
            session, org_id=ORG, company_id=COMPANY, status=OpportunityStatus.OPEN,
        )

        row = OutcomeStatsService(session, clock=lambda: AS_OF).recompute_company(ORG, COMPANY)
        rows.append(f"AC4|分母只含已结项商机（2 条结项 + 3 条搁置 + 1 条进行中）|2|{row.closed_count}|docs/checks/ac4-onhold.tsv")
        check("AC4 closed_count", "2", str(row.closed_count))
        rows.append(f"AC4|搁置商机的评分不进入满意度|2|{row.rating_count}|docs/checks/ac4-onhold.tsv")
        check("AC4 rating_count", "2", str(row.rating_count))
        expected = six(ref_factor(1, 2, (4, 2)))
        rows.append(f"AC4|因子值（分母不含搁置）|{expected}|{six(row.outcome_factor)}|docs/checks/ac4-onhold.tsv")
        check("AC4 factor", expected, six(row.outcome_factor))

        wrong_closed = 5
        wrong = six(ref_factor(1, wrong_closed, (4, 2)))
        diff = six(abs(float(wrong) - float(six(row.outcome_factor))))
        rows.append(
            f"AC4|反向对照：把搁置计入分母（closed=5）的错误实现会得到|{wrong}|{wrong}（独立参照计算）|docs/checks/ac4-onhold.tsv"
        )
        rows.append(
            f"AC4|正确实现与该错误值的差值|差值 > 0.030000|{diff}（通过）|docs/checks/ac4-onhold.tsv"
        )
        if wrong == six(row.outcome_factor) or float(diff) <= 0.03:
            FAILURES.append("AC4 control: wrong denominator is indistinguishable")
    engine.dispose()
    write_rows("ac4-onhold.tsv", rows[0], rows[1:])


def main() -> int:
    results = build_number_table()
    build_ac1(results)
    build_ac2()
    build_ac3()
    build_ac4()
    print("generated: docs/checks/factor-numbers.tsv, ac1-smoothing.tsv, ac2-neutral.tsv, ac3-event.tsv, ac4-onhold.tsv")
    if FAILURES:
        for failure in FAILURES:
            print(f"FAIL {failure}", file=sys.stderr)
        return 1
    print("RESULT: OK (all measured values equal the independently computed expectations)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
