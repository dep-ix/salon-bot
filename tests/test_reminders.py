"""Reminders and the review rule."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendMessage, TelegramMethod
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig
from bot.db import repository as repo
from bot.db.models import Booking, BookingStatus
from bot.services.booking import BookingRequest, BookingService
from bot.services.reminders import (
    ReminderKind,
    ReminderWorker,
    counts_as_attended,
    is_due,
    kind_for_hours,
)
from bot.services.slots import at
from tests.conftest import FakeClock
from tests.fake_telegram import FakeSession

THURSDAY = date(2026, 12, 10)
HOUR = timedelta(hours=1)


def visit(config: AppConfig, **overrides: Any) -> Booking:
    starts_at = at(THURSDAY, time(12), config.locale.tz)
    values: dict[str, Any] = {
        "starts_at": starts_at,
        "ends_at": starts_at + timedelta(minutes=90),
        "status": BookingStatus.NEW,
        "created_at": starts_at - timedelta(days=3),
    }
    values.update(overrides)
    return Booking(**values)


def test_due_times(config: AppConfig) -> None:
    rules = config.reminders
    booking = visit(config)
    start = booking.starts_at
    assert not is_due(booking, ReminderKind.FIRST, rules, start - 25 * HOUR)
    assert is_due(booking, ReminderKind.FIRST, rules, start - 24 * HOUR)
    assert is_due(booking, ReminderKind.FIRST, rules, start - 3 * HOUR)  # late, still useful
    assert not is_due(booking, ReminderKind.FIRST, rules, start - 2 * HOUR)  # the 2 h one is due
    assert is_due(booking, ReminderKind.SECOND, rules, start - 2 * HOUR)
    assert not is_due(booking, ReminderKind.SECOND, rules, start)


@pytest.mark.parametrize(
    ("status", "due"),
    [
        (BookingStatus.NEW, True),
        (BookingStatus.CONFIRMED, True),
        (BookingStatus.CANCELLED, False),
        (BookingStatus.REJECTED, False),
    ],
)
def test_only_active_bookings(config: AppConfig, status: BookingStatus, due: bool) -> None:
    booking = visit(config, status=status)
    assert is_due(booking, ReminderKind.SECOND, config.reminders, booking.starts_at - HOUR) is due


def test_skipped_when_booked_after_the_reminder_time(config: AppConfig) -> None:
    booking = visit(config)
    booking.created_at = booking.starts_at - 5 * HOUR
    now = booking.starts_at - 4 * HOUR
    assert not is_due(booking, ReminderKind.FIRST, config.reminders, now)
    assert is_due(booking, ReminderKind.SECOND, config.reminders, booking.starts_at - 2 * HOUR)

    booking.rescheduled_at = booking.starts_at - 90 * timedelta(minutes=1)  # moved 1.5 h before
    assert not is_due(booking, ReminderKind.SECOND, config.reminders, booking.starts_at - HOUR)


def test_not_sent_twice(config: AppConfig) -> None:
    booking = visit(config, reminder_second_sent_at=datetime(2026, 12, 10, 9, tzinfo=config.locale.tz))
    assert not is_due(booking, ReminderKind.SECOND, config.reminders, booking.starts_at - HOUR)


def test_kind_for_hours(config: AppConfig) -> None:
    assert kind_for_hours(24, config.reminders) is ReminderKind.FIRST
    assert kind_for_hours(2, config.reminders) is ReminderKind.SECOND
    assert kind_for_hours(5, config.reminders) is None


def test_counts_as_attended(config: AppConfig) -> None:
    grace = config.reviews.auto_attended_after
    booking = visit(config, status=BookingStatus.CONFIRMED)
    assert not counts_as_attended(booking, booking.ends_at + grace - timedelta(minutes=1), grace)
    assert counts_as_attended(booking, booking.ends_at + grace, grace)
    assert counts_as_attended(visit(config, status=BookingStatus.ATTENDED), booking.starts_at, grace)
    for status in (BookingStatus.NEW, BookingStatus.NO_SHOW, BookingStatus.CANCELLED):
        assert not counts_as_attended(visit(config, status=status), booking.ends_at + 10 * grace, grace)


# --- the worker with a real database and a fake Telegram ---


class FlakySession(FakeSession):
    """Fails the first `failures` sends with a network error."""

    def __init__(self, failures: int = 0) -> None:
        super().__init__()
        self.failures = failures

    async def make_request(self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None) -> Any:
        if isinstance(method, SendMessage) and self.failures:
            self.failures -= 1
            raise TelegramNetworkError(method=method, message="timeout")
        return await super().make_request(bot, method, timeout)


def make_bot(session: FakeSession) -> Bot:
    return Bot("42:TEST", session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


async def book_thursday(config: AppConfig, booking_service: BookingService) -> Booking:
    return await booking_service.create(
        BookingRequest(
            telegram_id=1,
            client_name="Мария",
            client_phone="+79991234567",
            service_id="manicure",
            master_id="dina",
            starts_at=at(THURSDAY, time(12), config.locale.tz),
        )
    )


async def test_worker_sends_each_reminder_once_even_after_restart(
    config: AppConfig,
    booking_service: BookingService,
    sessions: async_sessionmaker[AsyncSession],
    clock: FakeClock,
) -> None:
    booking = await book_thursday(config, booking_service)
    telegram = FakeSession()
    clock.now = booking.starts_at - 23 * HOUR
    assert await ReminderWorker(make_bot(telegram), config, sessions, clock).check() == 1
    assert await ReminderWorker(make_bot(telegram), config, sessions, clock).check() == 0  # restart
    [message] = telegram.of(SendMessage)
    assert "Напоминаем о записи" in message.text and "Завтра в 12:00" in message.text
    buttons = [b.text for row in message.reply_markup.inline_keyboard for b in row]
    assert buttons == ["👍 Приду", "🔁 Перенести", "❌ Отменить"]

    clock.now = booking.starts_at - 2 * HOUR
    assert await ReminderWorker(make_bot(telegram), config, sessions, clock).check() == 1
    second = telegram.of(SendMessage)[-1]
    assert "Сегодня в 12:00" in second.text and config.salon.phone in second.text
    assert [b.text for row in second.reply_markup.inline_keyboard for b in row] == ["👍 Приду"]


async def test_worker_retries_after_a_network_error(
    config: AppConfig,
    booking_service: BookingService,
    sessions: async_sessionmaker[AsyncSession],
    clock: FakeClock,
) -> None:
    booking = await book_thursday(config, booking_service)
    telegram = FlakySession(failures=1)
    worker = ReminderWorker(make_bot(telegram), config, sessions, clock)
    clock.now = booking.starts_at - 3 * HOUR
    assert await worker.check() == 0
    async with sessions() as session:
        saved = await repo.get_booking(session, booking.id)
    assert saved is not None and saved.reminder_first_sent_at is None  # released for a retry
    assert await worker.check() == 1


async def test_worker_skips_cancelled_bookings(
    config: AppConfig,
    booking_service: BookingService,
    sessions: async_sessionmaker[AsyncSession],
    clock: FakeClock,
) -> None:
    booking = await book_thursday(config, booking_service)
    await booking_service.cancel_by_client(booking.id, 1)
    clock.now = booking.starts_at - 2 * HOUR
    telegram = FakeSession()
    assert await ReminderWorker(make_bot(telegram), config, sessions, clock).check() == 0
    assert telegram.of(SendMessage) == []
