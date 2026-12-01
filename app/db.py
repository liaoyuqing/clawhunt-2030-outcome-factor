"""Engine/session helpers. The DSN only ever comes from the environment."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_DSN_ENV = "CLAWHUNT_DB_URL"


def dsn_from_env(variable: str = DEFAULT_DSN_ENV) -> str:
    """Read the database URL from an environment variable, never from code."""
    value = os.environ.get(variable)
    if not value:
        raise RuntimeError(f"environment variable {variable} is not set")
    return value


def build_engine(dsn: str) -> Engine:
    return create_engine(dsn, pool_pre_ping=True)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

