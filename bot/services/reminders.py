"""Reminders 24 h and 2 h before the visit and the review rule.

Restart-safe by design: nothing is kept in memory. Every `check_interval_seconds` the
worker reads the due reminders from the database, marks each one as sent (a compare-and-set,
so two checks can never send it twice) and only then sends it. A failed network send clears
the mark, so the next check tries again.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig, Reminders
from bot.db import repository as repo
from bot.db.models import BLOCKING_STATUSES, Booking, BookingStatus
from bot.db.repository import ReminderColumn
from bot.services.notifications import SendResult, send_reminder

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]
JOB_ID = "reminders"


class ReminderKind(StrEnum):
    FIRST = "first"  # 24 h before: «Приду», «Перенести», «Отменить»
    SECOND = "second"  # 2 h before: only «Приду» and the salon phone


COLUMNS: dict[ReminderKind, ReminderColumn] = {
    ReminderKind.FIRST: ReminderColumn.FIRST,
    ReminderKind.SECOND: ReminderColumn.SECOND,
}


def offset(kind: ReminderKind, rules: Reminders) -> timedelta:
    return rules.first_before if kind is ReminderKind.FIRST else rules.second_before


def kind_for_hours(hours: int, rules: Reminders) -> ReminderKind | None:
    """«24» or «2» from /demo_remind."""
    if hours == rules.first_hours_before:
        return ReminderKind.FIRST
    if hours == rules.second_hours_before:
        return ReminderKind.SECOND
    return None


def sent_at(booking: Booking, kind: ReminderKind) -> datetime | None:
    value: datetime | None = getattr(booking, COLUMNS[kind].value)
    return value


def is_due(booking: Booking, kind: ReminderKind, rules: Reminders, now: datetime) -> bool:
    """True when this reminder should be sent now.

    - only «Новая» and «Подтверждена», not sent yet;
    - its time has come;
    - skipped if the booking (or its last move) was made after the reminder time;
    - a late 24 h reminder is not sent once the 2 h one is due (the bot was offline).
    """
    if booking.status not in BLOCKING_STATUSES or sent_at(booking, kind) is not None:
        return False
    send_at = booking.starts_at - offset(kind, rules)
    if now < send_at or booking.made_at >= send_at:
        return False
    too_late = booking.starts_at - (rules.second_before if kind is ReminderKind.FIRST else timedelta())
    return now < too_late


def counts_as_attended(booking: Booking, now: datetime, grace: timedelta) -> bool:
    """For review requests (stage 4): «Визит состоялся», or «Подтверждена» with no mark
    `grace` after the visit ended. The sheet status is not changed."""
    if booking.status is BookingStatus.ATTENDED:
        return True
    return booking.status is BookingStatus.CONFIRMED and now >= booking.ends_at + grace


class ReminderWorker:
    def __init__(
        self,
        bot: Bot,
        config: AppConfig,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock | None = None,
    ) -> None:
        self._bot = bot
        self._config = config
        self._rules = config.reminders
        self._sessions = sessions
        self._tz = config.locale.tz
        self._clock = clock or (lambda: datetime.now(self._tz))
        self._scheduler: Any = None  # APScheduler has no type hints

    def start(self) -> None:
        scheduler = AsyncIOScheduler(timezone=self._tz)
        scheduler.add_job(
            self.check,
            "interval",
            seconds=self._rules.check_interval_seconds,
            id=JOB_ID,
            next_run_time=datetime.now(self._tz),  # right after a start: catches up missed ones
            max_instances=1,
            coalesce=True,
        )
        scheduler.start()
        self._scheduler = scheduler

    def stop(self) -> None:
        if self._scheduler is not None:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None

    async def check(self) -> int:
        """Sends every due reminder. Returns how many were sent."""
        try:
            return await self._check()
        except Exception:  # a background job must survive any error
            logger.exception("Reminder check failed")
            return 0

    async def _check(self) -> int:
        now = self._clock()
        async with self._sessions() as session:
            candidates = await repo.reminder_candidates(session, now, now + self._rules.first_before)
        sent = 0
        for booking in candidates:
            for kind in ReminderKind:
                if is_due(booking, kind, self._rules, now) and await self._send(booking, kind, now):
                    sent += 1
        return sent

    async def _send(self, booking: Booking, kind: ReminderKind, now: datetime) -> bool:
        column = COLUMNS[kind]
        async with self._sessions() as session, session.begin():
            if not await repo.claim_reminder(session, booking.id, column, now):
                return False  # already sent, or the booking changed meanwhile
        result = await send_reminder(
            self._bot,
            self._config,
            booking,
            second=kind is ReminderKind.SECOND,
            today=now.astimezone(self._tz).date(),
        )
        if result is SendResult.RETRY:
            async with self._sessions() as session, session.begin():
                await repo.release_reminder(session, booking.id, column)
            return False
        logger.info("Reminder %s for booking #%s: %s", kind.value, booking.id, result.value)
        return result is SendResult.SENT
