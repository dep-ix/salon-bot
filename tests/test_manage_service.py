"""Client changes: move, cancel, deadline, «Приду», and the DB upgrade."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig
from bot.db import repository as repo
from bot.db.engine import create_engine, init_db
from bot.db.models import CHANGED_BY_CLIENT, Booking, BookingStatus
from bot.services.booking import (
    BookingNotFoundError,
    BookingRequest,
    BookingService,
    SlotTakenError,
    TooLateToChangeError,
)
from bot.services.slots import at
from tests.conftest import FakeClock

TUESDAY = date(2026, 12, 8)
WEDNESDAY = date(2026, 12, 9)
CLIENT, OTHER = 1, 2


def moment(config: AppConfig, day: date, hhmm: str) -> datetime:
    return at(day, time.fromisoformat(hhmm), config.locale.tz)


async def book(
    service: BookingService, config: AppConfig, day: date, hhmm: str, user: int = CLIENT
) -> Booking:
    return await service.create(
        BookingRequest(
            telegram_id=user,
            client_name="Мария",
            client_phone="+79991234567",
            service_id="manicure",
            master_id="dina",
            starts_at=moment(config, day, hhmm),
        )
    )


async def get(sessions: async_sessionmaker[AsyncSession], booking_id: int) -> Booking:
    async with sessions() as session:
        booking = await repo.get_booking(session, booking_id)
    assert booking is not None
    return booking


async def test_upcoming_list_has_only_own_active_future_bookings(
    config: AppConfig, booking_service: BookingService, clock: FakeClock
) -> None:
    first = await book(booking_service, config, WEDNESDAY, "12:00")
    second = await book(booking_service, config, TUESDAY, "10:00")
    await book(booking_service, config, TUESDAY, "12:00", user=OTHER)
    cancelled = await book(booking_service, config, TUESDAY, "16:00")
    await booking_service.cancel_by_client(cancelled.id, CLIENT)
    assert [b.id for b in await booking_service.upcoming_for(CLIENT)] == [second.id, first.id]

    clock.now = moment(config, TUESDAY, "10:00")  # the visit has started
    assert [b.id for b in await booking_service.upcoming_for(CLIENT)] == [first.id]


async def test_reschedule_keeps_number_and_resets_status(
    config: AppConfig,
    booking_service: BookingService,
    sessions: async_sessionmaker[AsyncSession],
    clock: FakeClock,
) -> None:
    booking = await book(booking_service, config, TUESDAY, "10:00")
    await booking_service.decide(booking.id, confirm=True, admin_name="Дина")
    await booking_service.confirm_visit(booking.id, CLIENT)
    async with sessions() as session, session.begin():
        await repo.claim_reminder(session, booking.id, repo.ReminderColumn.FIRST, clock.now)
        await repo.set_admin_message_id(session, booking.id, 555)

    new_start = moment(config, WEDNESDAY, "16:00")
    moved = await booking_service.reschedule(booking.id, CLIENT, new_start)

    assert moved.old_starts_at == moment(config, TUESDAY, "10:00")
    assert moved.old_admin_message_id == 555
    saved = await get(sessions, booking.id)
    assert saved.id == booking.id
    assert saved.starts_at == new_start
    assert saved.ends_at - saved.starts_at == timedelta(minutes=90)  # duration kept
    assert saved.status is BookingStatus.NEW
    assert saved.status_changed_by == CHANGED_BY_CLIENT
    assert saved.previous_starts_at == moment(config, TUESDAY, "10:00")
    assert saved.reminder_first_sent_at is None and saved.client_confirmed_at is None
    assert saved.admin_message_id is None
    assert saved.made_at == clock.now
    async with sessions() as session:
        queued = await repo.pending_sheet_syncs(session, 10)
    assert [b.id for b, _ in queued] == [booking.id]  # the same sheet row is updated


async def test_own_time_does_not_block_a_small_move(
    config: AppConfig, booking_service: BookingService
) -> None:
    booking = await book(booking_service, config, TUESDAY, "10:00")
    times = [t.strftime("%H:%M") for t in await booking_service.move_times(booking, TUESDAY)]
    assert "10:00" not in times  # the same time is not offered
    assert "10:30" in times  # overlaps the booking itself, but that is fine
    await booking_service.reschedule(booking.id, CLIENT, moment(config, TUESDAY, "10:30"))


async def test_move_to_a_taken_time_is_refused(
    config: AppConfig, booking_service: BookingService
) -> None:
    booking = await book(booking_service, config, TUESDAY, "10:00")
    await book(booking_service, config, TUESDAY, "16:00", user=OTHER)
    with pytest.raises(SlotTakenError):
        await booking_service.reschedule(booking.id, CLIENT, moment(config, TUESDAY, "16:30"))


async def test_someone_elses_booking_is_not_found(
    config: AppConfig, booking_service: BookingService
) -> None:
    booking = await book(booking_service, config, TUESDAY, "10:00")
    with pytest.raises(BookingNotFoundError):
        await booking_service.cancel_by_client(booking.id, OTHER)
    with pytest.raises(BookingNotFoundError):
        await booking_service.reschedule(booking.id, OTHER, moment(config, TUESDAY, "12:00"))


async def test_cancel_frees_the_slot_once(
    config: AppConfig, booking_service: BookingService, sessions: async_sessionmaker[AsyncSession]
) -> None:
    booking = await book(booking_service, config, TUESDAY, "10:00")
    await booking_service.cancel_by_client(booking.id, CLIENT)
    saved = await get(sessions, booking.id)
    assert saved.status is BookingStatus.CANCELLED
    assert saved.status_changed_by == CHANGED_BY_CLIENT
    assert moment(config, TUESDAY, "10:00") in await booking_service.times("manicure", "dina", TUESDAY)
    with pytest.raises(BookingNotFoundError):  # a second tap
        await booking_service.cancel_by_client(booking.id, CLIENT)


async def test_deadline(config: AppConfig, booking_service: BookingService, clock: FakeClock) -> None:
    booking = await book(booking_service, config, TUESDAY, "12:00")
    clock.now = moment(config, TUESDAY, "10:00")  # exactly 2 hours before: still allowed
    assert booking_service.can_change(booking)
    clock.now = moment(config, TUESDAY, "10:01")
    assert not booking_service.can_change(booking)
    with pytest.raises(TooLateToChangeError):
        await booking_service.cancel_by_client(booking.id, CLIENT)
    with pytest.raises(TooLateToChangeError):
        await booking_service.reschedule(booking.id, CLIENT, moment(config, WEDNESDAY, "12:00"))


async def test_will_come_is_saved_once(
    config: AppConfig, booking_service: BookingService, sessions: async_sessionmaker[AsyncSession]
) -> None:
    booking = await book(booking_service, config, TUESDAY, "12:00")
    _, first = await booking_service.confirm_visit(booking.id, CLIENT)
    _, second = await booking_service.confirm_visit(booking.id, CLIENT)
    assert (first, second) == (True, False)
    saved = await get(sessions, booking.id)
    assert saved.client_confirmed_at is not None
    assert saved.status is BookingStatus.NEW  # the status does not change


async def test_init_db_adds_new_columns_to_an_old_database(tmp_path: Path) -> None:
    engine = create_engine(tmp_path / "old.db")
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "CREATE TABLE bookings (id INTEGER PRIMARY KEY, client_id INTEGER, client_name VARCHAR(64),"
                " client_phone VARCHAR(16), service_id VARCHAR(32), service_name VARCHAR(64),"
                " master_id VARCHAR(32), master_name VARCHAR(64), starts_at DATETIME, ends_at DATETIME,"
                " price INTEGER, price_from BOOLEAN, status VARCHAR(16), status_changed_by VARCHAR(64),"
                " admin_message_id BIGINT, created_at DATETIME, updated_at DATETIME)"
            )
        )
        await connection.execute(text("INSERT INTO bookings (id, client_name) VALUES (7, 'Мария')"))
    await init_db(engine)
    async with engine.connect() as connection:
        columns = await connection.run_sync(
            lambda sync: {c["name"] for c in inspect(sync).get_columns("bookings")}
        )
        kept = await connection.scalar(text("SELECT client_name FROM bookings WHERE id = 7"))
    await engine.dispose()
    assert {"rescheduled_at", "reminder_first_sent_at", "client_confirmed_at"} <= columns
    assert kept == "Мария"
