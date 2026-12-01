"""Shared fixtures: in-memory SQLite schema and a fixed clock."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models import Base

# Every test pins the same instant so window boundaries are exact.
AS_OF = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def engine():
    created = create_engine("sqlite://")
    Base.metadata.create_all(created)
    yield created
    created.dispose()


@pytest.fixture()
def session(engine) -> Session:
    with Session(engine) as active_session:
        yield active_session


@pytest.fixture()
def session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture()
def fixed_clock():
    return lambda: AS_OF

