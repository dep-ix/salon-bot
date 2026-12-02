from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

import pytest
from aiogram import Dispatcher
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig, load_config
from bot.db.engine import create_engine, create_session_factory, init_db
from bot.handlers import build_root_router
from bot.services.booking import BookingService

# Monday, 7 December 2026, 09:00 Moscow — before any master starts work.
MONDAY = datetime.fromisoformat("2026-12-07T09:00:00+03:00")


class FakeClock:
    """A clock tests can move."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def config() -> AppConfig:
    return load_config()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(MONDAY)


@pytest.fixture
async def sessions(tmp_path: Path) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_engine(tmp_path / "test.db")
    await init_db(engine)
    yield create_session_factory(engine)
    await engine.dispose()


def release_root_router(dispatcher: Dispatcher) -> None:
    """Lets the next test attach the shared root router to a new dispatcher."""
    root = build_root_router()
    dispatcher.sub_routers.remove(root)
    root._parent_router = None  # aiogram has no public "detach"


@pytest.fixture
def booking_service(
    config: AppConfig, sessions: async_sessionmaker[AsyncSession], clock: FakeClock
) -> BookingService:
    return BookingService(config, sessions, clock=clock)
