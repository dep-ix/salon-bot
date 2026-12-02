"""Admin panel logic: day schedule, visit outcome, closing time."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from bot.config import Master
from bot.db import repository as repo
from bot.db.models import (
    BLOCKING_STATUSES,
    OUTCOME_STATUSES,
    BlockedTime,
    Booking,
    BookingStatus,
)
from bot.services.booking import BookingService
from bot.services.slots import Interval, at, day_interval, horizon_days, work_day_for
from bot.services.stats import Stats, compute_stats, stats_fetch_range, stats_period

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DaySchedule:
    day: date
    bookings: list[Booking]  # without cancelled and rejected ones
    blocks: list[BlockedTime]


@dataclass(frozen=True, slots=True)
class ClosedTime:
    block: BlockedTime
    affected: list[Booking]  # active bookings inside the closed time, still valid


class AdminService:
    def __init__(self, booking_service: BookingService) -> None:
        self._booking = booking_service
        self._config = booking_service.config
        self._sessions = booking_service.sessions
        self._tz = self._config.locale.tz

    def now(self) -> datetime:
        return self._booking.now()

    def today(self) -> date:
        return self._booking.today()

    # --- schedule ---

    def schedule_days(self) -> list[date]:
        """«📅 Другой день»: some past days (to mark outcomes) and the booking horizon."""
        back = self._config.admin.schedule_days_back
        first = self.today() - timedelta(days=back)
        return horizon_days(first, back + self._config.booking.horizon_days)

    async def day_schedule(self, day: date) -> DaySchedule:
        bounds = day_interval(day, self._tz)
        async with self._sessions() as session:
            bookings = await repo.bookings_overlapping(
                session, bounds.start, bounds.end, statuses=OUTCOME_STATUSES
            )
            blocks = await repo.blocks_overlapping(session, bounds.start, bounds.end)
        starting_today = [b for b in bookings if b.starts_at >= bounds.start]
        return DaySchedule(day, starting_today, blocks)

    async def booking(self, booking_id: int) -> Booking | None:
        async with self._sessions() as session:
            return await repo.get_booking(session, booking_id)

    # --- «📊 Статистика» ---

    async def stats(self, days: int) -> Stats:
        today = self.today()
        period = stats_period(days)
        dates = stats_fetch_range(period, today)
        start = day_interval(dates.first, self._tz).start
        end = day_interval(dates.last, self._tz).end
        async with self._sessions() as session:
            bookings = await repo.bookings_overlapping(session, start, end, statuses=list(BookingStatus))
            blocks = await repo.blocks_overlapping(session, start, end)
        return compute_stats(bookings, blocks, self._config, period, today, self.now())

    # --- visit outcome ---

    def can_mark_outcome(self, booking: Booking) -> bool:
        return booking.status in OUTCOME_STATUSES and booking.starts_at <= self.now()

    async def set_outcome(self, booking_id: int, *, attended: bool, admin_name: str) -> Booking | None:
        """«✅ Пришёл» / «🚫 Не пришёл». None if the booking cannot be marked (yet)."""
        status = BookingStatus.ATTENDED if attended else BookingStatus.NO_SHOW
        async with self._sessions() as session, session.begin():
            booking = await repo.get_booking(session, booking_id)
            if booking is None or not self.can_mark_outcome(booking):
                return None
            now = self.now()
            booking.status = status
            booking.status_changed_by = admin_name
            booking.updated_at = now
            await repo.enqueue_sheet_sync(session, booking.id, now)
        logger.info("Booking #%s outcome: %s", booking_id, status.value)
        self._booking.changed()
        return booking

    # --- closing time ---

    def block_days(self) -> list[date]:
        return horizon_days(self.today(), self._config.booking.horizon_days)

    def master(self, master_id: str) -> Master | None:
        return self._config.master(master_id)

    def block_starts(self, master: Master, day: date) -> list[time]:
        """Possible start times of a partly closed day: the master's working hours."""
        work_day = work_day_for(master, day)
        if work_day is None:
            return []
        step = self._config.booking.slot_step
        last = at(day, work_day.end, self._tz) - step
        return [moment.time() for moment in _steps(at(day, work_day.start, self._tz), last, step)]

    def block_ends(self, master: Master, day: date, start: time) -> list[time]:
        work_day = work_day_for(master, day)
        if work_day is None:
            return []
        step = self._config.booking.slot_step
        first = at(day, start, self._tz) + step
        return [moment.time() for moment in _steps(first, at(day, work_day.end, self._tz), step)]

    def block_interval(self, day: date, start: time | None, end: time | None) -> Interval:
        """The whole day when start/end are not given."""
        if start is None or end is None:
            return day_interval(day, self._tz)
        return Interval(at(day, start, self._tz), at(day, end, self._tz))

    def is_whole_day(self, block: BlockedTime) -> bool:
        local_start = block.starts_at.astimezone(self._tz)
        whole = day_interval(local_start.date(), self._tz)
        return block.starts_at <= whole.start and block.ends_at >= whole.end

    async def overlapping(self, master_id: str, interval: Interval) -> list[Booking]:
        async with self._sessions() as session:
            return await repo.bookings_overlapping(
                session, interval.start, interval.end, statuses=BLOCKING_STATUSES, master_id=master_id
            )

    async def close_time(self, master_id: str, interval: Interval) -> ClosedTime:
        """Closes the time. Bookings inside it are never cancelled here."""
        async with self._booking.lock, self._sessions() as session, session.begin():
            same = [
                b
                for b in await repo.blocks_overlapping(session, interval.start, interval.end, master_id)
                if b.starts_at == interval.start and b.ends_at == interval.end
            ]
            # A double tap must not close the same time twice.
            block = same[0] if same else await repo.add_block(
                session, master_id, interval.start, interval.end, self.now()
            )
            affected = await repo.bookings_overlapping(
                session, interval.start, interval.end, statuses=BLOCKING_STATUSES, master_id=master_id
            )
        logger.info("Time closed for %s (block #%s)", master_id, block.id)
        return ClosedTime(block, affected)

    async def upcoming_blocks(self) -> list[BlockedTime]:
        now = self.now()
        async with self._sessions() as session:
            return await repo.blocks_overlapping(session, now, now + _FAR_FUTURE)

    async def reopen(self, block_id: int) -> bool:
        async with self._booking.lock, self._sessions() as session, session.begin():
            deleted = await repo.delete_block(session, block_id)
        if deleted:
            logger.info("Block #%s removed", block_id)
        return deleted

    async def block_bookings(self, block_id: int) -> tuple[BlockedTime, list[Booking]] | None:
        async with self._sessions() as session:
            block = await repo.get_block(session, block_id)
            if block is None:
                return None
            bookings = await repo.bookings_overlapping(
                session,
                block.starts_at,
                block.ends_at,
                statuses=BLOCKING_STATUSES,
                master_id=block.master_id,
            )
        return block, bookings

    async def cancel_for_block(self, block_id: int, admin_name: str) -> list[Booking]:
        """Cancels the active bookings inside the closed time («Отменена», by the salon).

        A second tap finds nothing left to cancel, so clients are never messaged twice.
        """
        async with self._booking.lock, self._sessions() as session, session.begin():
            block = await repo.get_block(session, block_id)
            if block is None:
                return []
            bookings = await repo.bookings_overlapping(
                session,
                block.starts_at,
                block.ends_at,
                statuses=BLOCKING_STATUSES,
                master_id=block.master_id,
            )
            now = self.now()
            for booking in bookings:
                booking.status = BookingStatus.CANCELLED
                booking.status_changed_by = admin_name
                booking.updated_at = now
                await repo.enqueue_sheet_sync(session, booking.id, now)
        if bookings:
            logger.info("Block #%s: %s bookings cancelled by the salon", block_id, len(bookings))
            self._booking.changed()
        return bookings


_FAR_FUTURE = timedelta(days=366)


def _steps(first: datetime, last: datetime, step: timedelta) -> list[datetime]:
    moments = []
    moment = first
    while moment <= last:
        moments.append(moment)
        moment += step
    return moments
