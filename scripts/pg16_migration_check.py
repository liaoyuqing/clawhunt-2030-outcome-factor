"""Prove the migration round-trip on PostgreSQL 16 in a throw-away schema.

The DSN comes from CLAWHUNT_PG16_DSN; it is never printed or written down.
A dedicated schema keeps this check away from the tables of other work.

Usage: python scripts/pg16_migration_check.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

CHECK_DIR = REPO_ROOT / "docs" / "checks"
DSN_ENV = "CLAWHUNT_PG16_DSN"
SCHEMA = "clawhunt_2030_check"
HEADER = "AC编号|状态项|期望值|实测值|证据文件"
TABLES = ("company_match_stats", "opportunities")


def schema_dsn(base: str, schema: str) -> str:
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}options=-csearch_path%3D{schema}"


def main() -> int:
    base = os.environ.get(DSN_ENV)
    if not base:
        print(f"error: environment variable {DSN_ENV} is not set", file=sys.stderr)
        return 2

    import psycopg
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text

    plain = base.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(plain) as connection:
        connection.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        connection.execute(f"CREATE SCHEMA {SCHEMA}")
        version = connection.execute("select version()").fetchone()[0]

    print(f"PG_VERSION|{version}")
    print(f"SCHEMA|{SCHEMA}")

    dsn = schema_dsn(base, SCHEMA)
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", dsn.replace("%", "%%"))

    rows = [HEADER]

    def table_names() -> set[str]:
        engine = create_engine(dsn)
        try:
            return set(inspect(engine).get_table_names())
        finally:
            engine.dispose()

    def revision() -> str:
        engine = create_engine(dsn)
        try:
            with engine.connect() as connection:
                value = connection.execute(
                    text("select version_num from alembic_version")
                ).scalar()
            return str(value)
        finally:
            engine.dispose()

    command.upgrade(config, "head")
    created = table_names()
    created_text = ",".join(sorted(created))
    print(f"STEP|upgrade head|OK|{created_text}")
    rows.append(
        "ALL|PostgreSQL 16 上 upgrade head 建表|"
        + "alembic_version,company_match_stats,opportunities|"
        + created_text
        + "|docs/checks/migration-pg16.tsv"
    )
    current_revision = revision()
    rows.append(
        "ALL|迁移版本号|0001_initial|"
        + current_revision
        + "|docs/checks/migration-pg16.tsv"
    )

    command.downgrade(config, "base")
    dropped = table_names()
    print(f"STEP|downgrade base|OK|{sorted(dropped)}")
    remaining = ",".join(sorted(name for name in TABLES if name in dropped)) or "none"
    rows.append(
        "ALL|PostgreSQL 16 上 downgrade base 清空业务表|none|"
        + remaining
        + "|docs/checks/migration-pg16.tsv"
    )

    command.upgrade(config, "head")
    again = table_names()
    print(f"STEP|upgrade head (second run)|OK|{sorted(again)}")
    missing = [name for name in TABLES if name not in again]
    missing_text = ",".join(missing) or "none"
    rows.append(
        "ALL|再次 upgrade head 后缺失的业务表|none|"
        + missing_text
        + "|docs/checks/migration-pg16.tsv"
    )

    ok = (
        "PostgreSQL 16" in version
        and not missing
        and not (set(TABLES) & dropped)
        and current_revision == "0001_initial"
    )
    verdict = "通过" if ok else "失败"
    rows.append(
        "ALL|PostgreSQL 16 迁移往返结论|通过|"
        + verdict
        + "|docs/checks/migration-pg16.tsv"
    )
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    (CHECK_DIR / "migration-pg16.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    if not ok:
        print("RESULT: FAILED", file=sys.stderr)
        return 1
    print("RESULT: OK (upgrade/downgrade/upgrade round trip on PostgreSQL 16)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
