"""Run every check in order, keep the raw output, and report exit codes.

Usage:
    python scripts/run_checks.py

When CLAWHUNT_PG16_DSN is set, the PostgreSQL 16 round trip runs first (it
creates the throw-away schema the pytest PostgreSQL case then reuses).

Every step writes its verbatim stdout/stderr to docs/checks/raw/<step>.log
and one row to docs/checks/run-summary.tsv.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "docs" / "checks" / "raw"
CHECK_DIR = REPO_ROOT / "docs" / "checks"
SCHEMA = "clawhunt_2030_check"


def schema_dsn(base: str) -> str:
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}options=-csearch_path%3D{SCHEMA}"


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    python = sys.executable
    pg_base = os.environ.get("CLAWHUNT_PG16_DSN")

    steps: list[tuple[str, list[str], dict[str, str]]] = []
    if pg_base:
        steps.append(("pg16_migration_check", [python, "scripts/pg16_migration_check.py"], {}))

    pytest_env = {}
    if pg_base:
        pytest_env["CLAWHUNT_PG16_DSN"] = schema_dsn(pg_base)
    steps.append(
        (
            "pytest",
            [
                python,
                "-m",
                "pytest",
                "-q",
                "--junitxml=docs/checks/raw/junit.xml",
            ],
            pytest_env,
        )
    )
    steps.append(("collect_test_summary", [python, "scripts/collect_test_summary.py"], {}))
    steps.append(("generate_evidence", [python, "scripts/generate_evidence.py"], {}))
    steps.append(("negative_control", [python, "scripts/negative_control.py"], {}))

    summary = ["步骤|命令|退出码|日志"]
    failures = 0
    for name, command, extra_env in steps:
        env = os.environ.copy()
        env.update(extra_env)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env.pop("CLAWHUNT_DB_URL", None)
        completed = subprocess.run(
            command,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        output = (completed.stdout or "") + (completed.stderr or "")
        log_path = RAW_DIR / f"{name}.log"
        log_path.write_text(output, encoding="utf-8")
        print(f"===== {name} (exit {completed.returncode}) =====")
        print(output.rstrip())
        print()
        summary.append(
            "|".join([name, " ".join(command[1:]), str(completed.returncode), f"docs/checks/raw/{name}.log"])
        )
        if completed.returncode != 0:
            failures += 1

    (CHECK_DIR / "run-summary.tsv").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary))
    print(f"RESULT: {'OK' if failures == 0 else str(failures) + ' step(s) failed'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

