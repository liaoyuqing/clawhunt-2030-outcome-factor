"""Nightly full recompute: python -m app.tasks.recompute --as-of <ISO-8601>.

The DSN is read from an environment variable (CLAWHUNT_DB_URL by default) and
is never printed, so the command output can be attached as evidence as-is.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

from app.db import DEFAULT_DSN_ENV, build_engine, build_session_factory
from app.services.outcome_stats import OutcomeStatsService


def parse_as_of(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="app.tasks.recompute",
        description="Nightly full recompute of company_match_stats",
    )
    parser.add_argument("--as-of", dest="as_of", default=None)
    parser.add_argument("--dsn-env", dest="dsn_env", default=DEFAULT_DSN_ENV)
    args = parser.parse_args(argv)

    dsn = os.environ.get(args.dsn_env)
    if not dsn:
        print(f"error: environment variable {args.dsn_env} is not set", file=sys.stderr)
        return 2

    engine = build_engine(dsn)
    factory = build_session_factory(engine)
    try:
        with factory() as session:
            summary = OutcomeStatsService(session).recompute_all(as_of=parse_as_of(args.as_of))
            session.commit()
    finally:
        engine.dispose()

    print(json.dumps(summary.as_dict(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

