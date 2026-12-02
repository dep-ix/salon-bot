"""Admin logic: schedule, visit outcome, closing time."""

from __future__ import annotations

from datetime import date, time

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig
from bot.db import repository as repo
from bot.db.models import Booking, BookingStatus
from bot.services.admin import AdminService
from bot.services.booking import BookingRequest, BookingService
from bot.services.slots import at
from tests.conftest import FakeClock

TUESDAY = date(2026, 12, 8)


@pytest.fixture
def admin(booking_service: BookingService) -> AdminService:
    return AdminService(booking_service)


async def book(booking_service: BookingService, config: AppConfig, hhmm: str, user: int = 1) -> Booking:
    return await booking_service.create(
        BookingRequest(
            telegram_id=user,
            client_name="Мария",
            client_phone="+79990004567",
            service_id="manicure",
            master_id="dina",
            starts_at=at(TUESDAY, time.fromisoformat(hhmm), config.locale.tz),
        )
    )


async def test_outcome_only_after_the_visit_started(
    config: AppConfig, booking_service: BookingService, admin: AdminService, clock: FakeClock
) -> None:
    booking = await book(booking_service, config, "10:00")
    assert await admin.set_outcome(booking.id, attended=True, admin_name="Дина") is None

    clock.now = at(TUESDAY, time(10), config.locale.tz)
    marked = await admin.set_outcome(booking.id, attended=True, admin_name="Дина")
    assert marked is not None and marked.status is BookingStatus.ATTENDED
    fixed = await admin.set_outcome(booking.id, attended=False, admin_name="Дина")  # a wrong tap
    assert fixed is not None and fixed.status is BookingStatus.NO_SHOW


async def test_cancelled_booking_cannot_be_marked(
    config: AppConfig, booking_service: BookingService, admin: AdminService, clock: FakeClock
) -> None:
    booking = await book(booking_service, config, "10:00")
    await booking_service.cancel_by_client(booking.id, 1)
    clock.now = at(TUESDAY, time(11), config.locale.tz)
    assert await admin.set_outcome(booking.id, attended=True, admin_name="Дина") is None


async def test_day_schedule_hides_cancelled(
    config: AppConfig, booking_service: BookingService, admin: AdminService
) -> None:
    kept = await book(booking_service, config, "10:00")
    gone = await book(booking_service, config, "12:00")
    await booking_service.cancel_by_client(gone.id, 1)
    schedule = await admin.day_schedule(TUESDAY)
    assert [b.id for b in schedule.bookings] == [kept.id]


async def test_closing_time_lists_bookings_and_never_cancels_them(
    config: AppConfig,
    booking_service: BookingService,
    admin: AdminService,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    inside = await book(booking_service, config, "12:00")
    outside = await book(booking_service, config, "16:00")
    interval = admin.block_interval(TUESDAY, time(12, 30), time(14))
    assert [b.id for b in await admin.overlapping("dina", interval)] == [inside.id]

    closed = await admin.close_time("dina", interval)
    again = await admin.close_time("dina", interval)  # a double tap
    assert again.block.id == closed.block.id
    assert [b.id for b in closed.affected] == [inside.id]
    async with sessions() as session:
        still = await repo.get_booking(session, inside.id)
    assert still is not None and still.status is BookingStatus.NEW

    times = await booking_service.times("manicure", "dina", TUESDAY)
    assert at(TUESDAY, time(13), config.locale.tz) not in times  # closed for new bookings

    cancelled = await admin.cancel_for_block(closed.block.id, "Дина")
    assert [b.id for b in cancelled] == [inside.id]
    assert cancelled[0].status is BookingStatus.CANCELLED and cancelled[0].status_changed_by == "Дина"
    assert await admin.cancel_for_block(closed.block.id, "Дина") == []  # nothing twice
    async with sessions() as session:
        untouched = await repo.get_booking(session, outside.id)
    assert untouched is not None and untouched.status is BookingStatus.NEW


async def test_whole_day_and_reopen(
    config: AppConfig, booking_service: BookingService, admin: AdminService
) -> None:
    closed = await admin.close_time("dina", admin.block_interval(TUESDAY, None, None))
    assert admin.is_whole_day(closed.block)
    assert await booking_service.times("manicure", "dina", TUESDAY) == []
    assert [b.id for b in await admin.upcoming_blocks()] == [closed.block.id]

    assert await admin.reopen(closed.block.id)
    assert not await admin.reopen(closed.block.id)
    assert await booking_service.times("manicure", "dina", TUESDAY) != []


def test_block_time_grids(config: AppConfig, admin: AdminService) -> None:
    anna = config.master("anna")
    assert anna is not None
    starts = admin.block_starts(anna, TUESDAY)
    assert starts[0] == time(10) and starts[-1] == time(18, 30)  # works 10:00 to 19:00
    ends = admin.block_ends(anna, TUESDAY, time(18))
    assert ends == [time(18, 30), time(19)]
    assert admin.block_starts(anna, date(2026, 12, 12)) == []  # Saturday: day off
