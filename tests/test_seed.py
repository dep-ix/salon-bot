"""Demo data: realistic, private, inside the schedules, deterministic."""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig
from bot.db import repository as repo
from bot.db.models import BlockedTime, Booking, BookingStatus, Client
from bot.services.booking import BookingRequest, BookingService
from bot.services.seed import SeedData, generate, reset_demo_data
from bot.services.slots import working_intervals
from tests.conftest import MONDAY

NOW = MONDAY.replace(hour=15)
DEMO_PHONE = re.compile(r"^\+7999000\d{4}$")


@pytest.fixture
def data(config: AppConfig) -> SeedData:
    return generate(config, NOW)


def local_day(booking: Booking, config: AppConfig) -> object:
    return booking.starts_at.astimezone(config.locale.tz).date()


def test_people_are_fictional(data: SeedData) -> None:
    assert all(DEMO_PHONE.match(c.phone) for c in data.clients)
    assert all(c.telegram_id < 0 for c in data.clients)  # never a real Telegram user
    assert len({c.phone for c in data.clients}) == len(data.clients)
    assert all(" " in c.name for c in data.clients)  # first name and surname
    assert all(b.is_demo and b.generated for b in data.bookings)


def test_regular_clients_come_back(data: SeedData) -> None:
    visits = Counter(b.client_phone for b in data.bookings)
    assert max(visits.values()) >= 4


def test_men_book_the_mens_haircut(data: SeedData) -> None:
    for booking in data.bookings:
        is_man = not booking.client_name.split()[1].endswith("а")  # surnames: Орлов, Орлова
        assert is_man == (booking.service_id == "men_haircut")


def test_visits_fit_the_schedule_without_overlaps(data: SeedData, config: AppConfig) -> None:
    tz = config.locale.tz
    masters = {m.id: m for m in config.masters}
    for booking in data.bookings:
        master = masters[booking.master_id]
        assert booking.service_id in master.services
        pieces = working_intervals(master, local_day(booking, config), tz)  # type: ignore[arg-type]
        assert any(p.start <= booking.starts_at and booking.ends_at <= p.end for p in pieces)
    by_master = sorted(data.bookings, key=lambda b: (b.master_id, b.starts_at))
    for first, second in zip(by_master, by_master[1:], strict=False):
        if first.master_id == second.master_id:
            assert first.ends_at <= second.starts_at


def test_next_two_weeks_are_half_full(data: SeedData, config: AppConfig) -> None:
    tz = config.locale.tz
    today = NOW.date()
    closed = {(b.master_id, b.starts_at.astimezone(tz).date()) for b in data.blocks}
    working = timedelta()
    for master in config.masters:
        for offset in range(config.booking.horizon_days):
            day = today + timedelta(days=offset)
            if (master.id, day) not in closed:
                working += sum((p.end - p.start for p in working_intervals(master, day, tz)), timedelta())
    booked = sum(
        (
            b.ends_at - b.starts_at
            for b in data.bookings
            if local_day(b, config) >= today and b.status is not BookingStatus.CANCELLED  # type: ignore[operator]
        ),
        timedelta(),
    )
    assert 0.5 <= booked / working <= 0.6
    assert len(data.blocks) == 1 and not any(
        (b.master_id, local_day(b, config)) in closed for b in data.bookings
    )


def test_status_mix(data: SeedData, config: AppConfig) -> None:
    today = NOW.date()
    yesterday = today - timedelta(days=1)
    past = Counter(b.status for b in data.bookings if local_day(b, config) < today - timedelta(days=2))  # type: ignore[operator]
    assert past[BookingStatus.ATTENDED] / sum(past.values()) > 0.75
    assert past[BookingStatus.CANCELLED] > 0 and past[BookingStatus.NO_SHOW] > 0
    assert BookingStatus.NEW not in past and BookingStatus.CONFIRMED not in past

    # Monday: the salon was closed yesterday, so Saturday has the visits to mark.
    saturday = today - timedelta(days=2)
    assert not any(local_day(b, config) == yesterday for b in data.bookings)
    marks = Counter(b.status for b in data.bookings if local_day(b, config) == saturday)
    assert marks[BookingStatus.CONFIRMED] == config.demo.unmarked_yesterday  # «Пришёл / Не пришёл»
    assert marks[BookingStatus.NO_SHOW] == 1
    assert marks[BookingStatus.ATTENDED] > marks[BookingStatus.CONFIRMED]

    future = Counter(b.status for b in data.bookings if local_day(b, config) > today)  # type: ignore[operator]
    assert future[BookingStatus.CONFIRMED] > future[BookingStatus.NEW] > 0
    assert BookingStatus.ATTENDED not in future


def test_ratings(data: SeedData) -> None:
    rated = [b for b in data.bookings if b.rating is not None]
    assert all(b.status is BookingStatus.ATTENDED for b in rated)
    ratings = Counter(b.rating for b in rated)
    assert ratings[5] > ratings[4] > ratings[3]
    assert any(b.rating <= 3 for b in rated)  # type: ignore[operator]
    for booking in rated:
        assert booking.rated_at is not None and booking.rated_at <= NOW
        assert (booking.review_comment is not None) == (booking.rating <= 3)  # type: ignore[operator]


def test_bookings_are_made_before_the_visit(data: SeedData) -> None:
    for booking in data.bookings:
        assert booking.created_at <= NOW and booking.created_at < booking.starts_at
    created = [b.created_at for b in data.bookings]
    assert created == sorted(created)  # so № grows with the creation time


def test_the_same_day_gives_the_same_data(config: AppConfig) -> None:
    def picture(now: datetime) -> list[tuple[str, datetime, BookingStatus]]:
        return [
            (b.client_name, b.starts_at, b.status)
            for b in generate(config, now).bookings
            if local_day(b, config) != now.date()  # today's earlier visits wait for a mark
        ]

    assert picture(NOW) == picture(NOW)
    assert sorted(picture(NOW.replace(hour=9)), key=str) == sorted(picture(NOW.replace(hour=22)), key=str)


async def test_reset_replaces_everything(
    config: AppConfig, sessions: async_sessionmaker[AsyncSession], booking_service: BookingService
) -> None:
    await booking_service.create(
        BookingRequest(
            telegram_id=1,
            client_name="Проверка",
            client_phone="+79990000001",
            service_id="manicure",
            master_id="dina",
            starts_at=MONDAY + timedelta(days=1, hours=3),
        )
    )
    result = await reset_demo_data(sessions, config, NOW)
    assert result.bookings > 0 and result.clients > 0
    async with sessions() as session:
        bookings = await repo.all_bookings(session)
        assert len(bookings) == result.bookings
        assert all(b.client_name != "Проверка" for b in bookings)
        assert await session.scalar(select(func.count()).select_from(Client)) == result.clients
        assert await session.scalar(select(func.count()).select_from(BlockedTime)) == 1
        assert await repo.sheet_sync_queue_size(session) == 0

    again = await reset_demo_data(sessions, config, NOW)
    assert again == result
