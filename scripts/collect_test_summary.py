"""Turn the pytest JUnit report into docs/checks/test-run.tsv.

Usage: python -m pytest --junitxml=docs/checks/raw/junit.xml -q
       python scripts/collect_test_summary.py
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECK_DIR = REPO_ROOT / "docs" / "checks"
JUNIT = CHECK_DIR / "raw" / "junit.xml"
HEADER = "AC编号|状态项|期望值|实测值|证据文件"
MODULES = (
    "tests.test_outcome_pure",
    "tests.test_service_sqlite",
    "tests.test_event_incremental",
    "tests.test_nightly_recompute",
    "tests.test_migration_sqlite",
    "tests.test_migration_pg16",
)


def main() -> int:
    if not JUNIT.exists():
        print(f"error: {JUNIT} is missing, run pytest with --junitxml first", file=sys.stderr)
        return 2

    root = ET.parse(JUNIT).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))

    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    per_module: dict[str, dict[str, int]] = {}
    for suite in suites:
        for key in totals:
            totals[key] += int(suite.get(key, 0))
        for case in suite.iter("testcase"):
            classname = case.get("classname") or ""
            # Module-level test functions carry the module as classname.
            parts = classname.split(".")
            module = ".".join(parts[:-1]) if parts and parts[-1].startswith("Test") else classname
            bucket = per_module.setdefault(module, {"passed": 0, "skipped": 0, "failed": 0})
            if case.find("failure") is not None or case.find("error") is not None:
                bucket["failed"] += 1
            elif case.find("skipped") is not None:
                bucket["skipped"] += 1
            else:
                bucket["passed"] += 1

    failed = totals["failures"] + totals["errors"]
    passed = totals["tests"] - failed - totals["skipped"]
    rows = [HEADER]
    rows.append(
        "ALL|pytest 全量用例|0 失败|"
        f"{passed} passed, {totals['skipped']} skipped, {failed} failed|docs/checks/raw/pytest.log"
    )
    rows.append(
        f"ALL|pytest 退出码|0|{'0' if failed == 0 else '1'}|docs/checks/raw/pytest.log"
    )
    for module in MODULES:
        bucket = per_module.get(module)
        if bucket is None:
            print(f"error: no test cases recorded for {module}", file=sys.stderr)
            return 1
        rows.append(
            f"ALL|{module} 用例|0 失败|"
            f"{bucket['passed']} passed, {bucket['skipped']} skipped, {bucket['failed']} failed|docs/checks/raw/junit.xml"
        )

    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    (CHECK_DIR / "test-run.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())

