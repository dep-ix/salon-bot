"""Booking logic on top of the database: availability, creating, moving and cancelling bookings."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig, Master, Service
from bot.db import repository as repo
from bot.db.models import (
    BLOCKING_STATUSES,
    CHANGED_BY_CLIENT,
    NOT_RATABLE_STATUSES,
    Booking,
    BookingStatus,
)
from bot.services.slots import (
    Interval,
    day_interval,
    free_starts_by_master,
    horizon_days,
    nearest_starts,
    pick_master,
    work_day_for,
)

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]
ChangeListener = Callable[[], None]


class SlotTakenError(Exception):
    """The chosen time is no longer free."""


class UnknownChoiceError(ValueError):
    """A service or master id that is not in config.yaml (e.g. after a config edit)."""


class BookingNotFoundError(Exception):
    """No such active booking of this client (wrong id, someone else's, or already over)."""


class TooLateToChangeError(Exception):
    """The visit is closer than `cancel_deadline_hours`."""


class DayStatus(StrEnum):
    AVAILABLE = "available"
    DAY_OFF = "day_off"
    FULL = "full"


@dataclass(frozen=True, slots=True)
class DayAvailability:
    day: date
    status: DayStatus


@dataclass(frozen=True, slots=True)
class BookingRequest:
    telegram_id: int
    client_name: str
    client_phone: str
    service_id: str
    master_id: str | None  # None = "any free master"
    starts_at: datetime


@dataclass(frozen=True, slots=True)
class Contact:
    name: str
    phone: str


@dataclass(frozen=True, slots=True)
class Moved:
    booking: Booking  # already at the new time
    old_starts_at: datetime
    old_ends_at: datetime
    old_previous_starts_at: datetime | None
    old_admin_message_id: int | None
    old_demo_message_id: int | None = None


@dataclass(frozen=True, slots=True)
class Rated:
    booking: Booking
    first: bool  # False: the visit was already rated (a second tap)


class BookingService:
    def __init__(
        self,
        config: AppConfig,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock | None = None,
        on_change: ChangeListener | None = None,
        admin_ids: Collection[int] = (),
    ) -> None:
        self._config = config
        self._admin_ids = frozenset(admin_ids)
        self._sessions = sessions
        self._tz = config.locale.tz
        self._clock = clock or (lambda: datetime.now(self._tz))
        # Called after a booking change is committed (wakes the Google Sheets sync).
        self._on_change = on_change or (lambda: None)
        # One process => one lock is enough to make "check slot + insert" atomic.
        self.lock = asyncio.Lock()

    @property
    def config(self) -> AppConfig:
        return self._config

    @property
    def sessions(self) -> async_sessionmaker[AsyncSession]:
        return self._sessions

    def now(self) -> datetime:
        return self._clock().astimezone(self._tz)

    def changed(self) -> None:
        """Call after committing a booking change (wakes the Google Sheets sync)."""
        self._on_change()

    def today(self) -> date:
        return self.now().date()

    # --- availability ---

    async def days(self, service_id: str, master_id: str | None) -> list[DayAvailability]:
        service, masters = self._resolve(service_id, master_id)
        days = horizon_days(self.today(), self._config.booking.horizon_days)
        async with self._sessions() as session:
            free = await self._free_by_day(session, service.duration, masters, days)
        return [DayAvailability(day, self._day_status(day, masters, free[day])) for day in days]

    async def times(self, service_id: str, master_id: str | None, day: date) -> list[datetime]:
        service, masters = self._resolve(service_id, master_id)
        if day not in horizon_days(self.today(), self._config.booking.horizon_days):
            return []
        async with self._sessions() as session:
            free = await self._free_by_day(session, service.duration, masters, [day])
        return list(free[day])

    async def nearest(
        self, service_id: str, master_id: str | None, target: datetime
    ) -> list[datetime]:
        service, masters = self._resolve(service_id, master_id)
        days = horizon_days(self.today(), self._config.booking.horizon_days)
        async with self._sessions() as session:
            free = await self._free_by_day(session, service.duration, masters, days)
        all_starts = [start for by_start in free.values() for start in by_start]
        return nearest_starts(all_starts, target, self._config.booking.alternatives_count)

    # --- clients ---

    async def saved_contact(self, telegram_id: int) -> Contact | None:
        async with self._sessions() as session:
            client = await repo.get_client(session, telegram_id)
        return None if client is None else Contact(client.name, client.phone)

    # --- bookings ---

    async def create(self, request: BookingRequest) -> Booking:
        """Re-checks the slot and inserts the booking atomically. Raises SlotTakenError."""
        service, masters = self._resolve(request.service_id, request.master_id)
        day = request.starts_at.astimezone(self._tz).date()
        async with self.lock, self._sessions() as session, session.begin():
            free = await self._free_by_day(session, service.duration, masters, [day])
            candidates = free[day].get(request.starts_at.astimezone(self._tz), [])
            if not candidates:
                raise SlotTakenError
            master = self._pick(candidates, await self._load(session, candidates, day))
            now = self.now()
            client = await repo.upsert_client(
                session, request.telegram_id, request.client_name, request.client_phone, now
            )
            booking = Booking(
                client=client,
                client_name=request.client_name,
                client_phone=request.client_phone,
                service_id=service.id,
                service_name=service.name,
                master_id=master.id,
                master_name=master.name,
                starts_at=request.starts_at,
                ends_at=request.starts_at + service.duration,
                price=service.price,
                price_from=service.price_from,
                status=BookingStatus.NEW,
                created_at=now,
                updated_at=now,
            )
            session.add(booking)
            await session.flush()
            await repo.enqueue_sheet_sync(session, booking.id, now)
        logger.info("Booking #%s created (master=%s)", booking.id, master.id)
        self._on_change()
        return booking

    async def get(self, booking_id: int) -> Booking | None:
        async with self._sessions() as session:
            return await repo.get_booking(session, booking_id)

    async def decide(self, booking_id: int, *, confirm: bool, admin_name: str) -> Booking | None:
        """Admin confirms or rejects a new booking. None if it was already decided."""
        new_status = BookingStatus.CONFIRMED if confirm else BookingStatus.REJECTED
        now = self.now()
        async with self._sessions() as session, session.begin():
            changed = await repo.change_status(
                session,
                booking_id,
                expected=BookingStatus.NEW,
                new=new_status,
                changed_by=admin_name,
                now=now,
            )
            if changed:
                await repo.enqueue_sheet_sync(session, booking_id, now)
        if not changed:
            return None
        logger.info("Booking #%s -> %s", booking_id, new_status.value)
        self._on_change()
        return await self.get(booking_id)

    async def set_admin_message(self, booking_id: int, message_id: int) -> None:
        async with self._sessions() as session, session.begin():
            await repo.set_admin_message_id(session, booking_id, message_id)

    async def set_demo_message(self, booking_id: int, message_id: int) -> None:
        """The admin card copy in the visitor's own chat (demo mode)."""
        await self._update(booking_id, demo_message_id=message_id)

    async def _update(self, booking_id: int, **values: object) -> None:
        async with self._sessions() as session, session.begin():
            booking = await repo.get_booking(session, booking_id)
            if booking is not None:
                for name, value in values.items():
                    setattr(booking, name, value)

    # --- «Мои записи» ---

    async def upcoming_for(self, telegram_id: int) -> list[Booking]:
        async with self._sessions() as session:
            return await repo.upcoming_client_bookings(session, telegram_id, self.now())

    async def client_booking(self, booking_id: int, telegram_id: int) -> Booking:
        """An upcoming active booking of this client. Raises BookingNotFoundError."""
        async with self._sessions() as session:
            booking = await repo.get_booking(session, booking_id)
        self._check_owner(booking, telegram_id)
        assert booking is not None
        return booking

    def can_change(self, booking: Booking) -> bool:
        """The client may move or cancel only until `cancel_deadline_hours` before the visit."""
        return booking.starts_at - self.now() >= self._config.booking.cancel_deadline

    async def move_days(self, booking: Booking) -> list[DayAvailability]:
        """Dates for moving the booking: the same master and service duration."""
        master = self._booking_master(booking)
        days = horizon_days(self.today(), self._config.booking.horizon_days)
        async with self._sessions() as session:
            free = await self._move_options(session, booking, master, days)
        return [DayAvailability(day, self._day_status(day, [master], free[day])) for day in days]

    async def move_times(self, booking: Booking, day: date) -> list[datetime]:
        """Free start times on `day`, without the booking's current time."""
        master = self._booking_master(booking)
        if day not in horizon_days(self.today(), self._config.booking.horizon_days):
            return []
        async with self._sessions() as session:
            free = await self._move_options(session, booking, master, [day])
        return list(free[day])

    async def reschedule(self, booking_id: int, telegram_id: int, new_start: datetime) -> Moved:
        """Moves the booking (same №, master and service) and sends it back to «Новая».

        Raises BookingNotFoundError, TooLateToChangeError or SlotTakenError.
        """
        day = new_start.astimezone(self._tz).date()
        async with self.lock, self._sessions() as session, session.begin():
            booking = await repo.get_booking(session, booking_id)
            self._check_owner(booking, telegram_id)
            assert booking is not None
            if not self.can_change(booking):
                raise TooLateToChangeError
            master = self._booking_master(booking)
            free = await self._move_options(session, booking, master, [day])
            if master.id not in free[day].get(new_start.astimezone(self._tz), []):
                raise SlotTakenError
            moved = Moved(
                booking,
                booking.starts_at,
                booking.ends_at,
                booking.previous_starts_at,
                booking.admin_message_id,
                booking.demo_message_id,
            )
            now = self.now()
            duration = booking.ends_at - booking.starts_at
            booking.previous_starts_at = booking.starts_at
            booking.starts_at, booking.ends_at = new_start, new_start + duration
            booking.status = BookingStatus.NEW
            booking.status_changed_by = CHANGED_BY_CLIENT
            booking.rescheduled_at = booking.updated_at = now
            booking.reminder_first_sent_at = booking.reminder_second_sent_at = None
            booking.client_confirmed_at = None
            booking.admin_message_id = None  # a new admin card is sent
            booking.demo_message_id = None
            await repo.enqueue_sheet_sync(session, booking.id, now)
        logger.info("Booking #%s moved by the client", booking_id)
        self._on_change()
        return moved

    async def cancel_by_client(self, booking_id: int, telegram_id: int) -> Booking:
        """Raises BookingNotFoundError or TooLateToChangeError."""
        async with self.lock, self._sessions() as session, session.begin():
            booking = await repo.get_booking(session, booking_id)
            self._check_owner(booking, telegram_id)
            assert booking is not None
            if not self.can_change(booking):
                raise TooLateToChangeError
            now = self.now()
            booking.status = BookingStatus.CANCELLED
            booking.status_changed_by = CHANGED_BY_CLIENT
            booking.updated_at = now
            await repo.enqueue_sheet_sync(session, booking.id, now)
        logger.info("Booking #%s cancelled by the client", booking_id)
        self._on_change()
        return booking

    async def confirm_visit(self, booking_id: int, telegram_id: int) -> tuple[Booking, bool]:
        """«✅ Приду» from a reminder. True if this is the first tap.

        Raises BookingNotFoundError. The status and the sheet do not change.
        """
        async with self._sessions() as session, session.begin():
            booking = await repo.get_booking(session, booking_id)
            self._check_owner(booking, telegram_id)
            assert booking is not None
            first_tap = booking.client_confirmed_at is None
            if first_tap:
                booking.client_confirmed_at = self.now()
        return booking, first_tap

    def is_owner(self, booking: Booking, telegram_id: int) -> bool:
        """The booking's own client, or an admin acting for a generated demo client
        (/demo_remind and /demo_review send such messages to the admin)."""
        if booking.client.telegram_id == telegram_id:
            return True
        return booking.generated and telegram_id in self._admin_ids

    def _check_owner(self, booking: Booking | None, telegram_id: int) -> None:
        if (
            booking is None
            or not self.is_owner(booking, telegram_id)
            or booking.status not in BLOCKING_STATUSES
            or booking.starts_at <= self.now()
        ):
            raise BookingNotFoundError

    # --- reviews (stage 4) ---

    async def rate(self, booking_id: int, telegram_id: int, rating: int) -> Rated:
        """Saves the rating once (a second tap keeps the first). Raises BookingNotFoundError."""
        async with self._sessions() as session, session.begin():
            booking = await repo.get_booking(session, booking_id)
            if (
                booking is None
                or not self.is_owner(booking, telegram_id)
                or booking.status in NOT_RATABLE_STATUSES
            ):
                raise BookingNotFoundError
            first = booking.rating is None
            if first:
                now = self.now()
                booking.rating, booking.rated_at, booking.updated_at = rating, now, now
                await repo.enqueue_sheet_sync(session, booking.id, now)
        if first:
            logger.info("Booking #%s rated %s", booking_id, rating)
            self._on_change()
        return Rated(booking, first)

    async def save_comment(self, booking_id: int, telegram_id: int, comment: str) -> Booking | None:
        """The answer to «что пошло не так». None if there is nothing to comment on."""
        limit = self._config.reviews.comment_max_length
        async with self._sessions() as session, session.begin():
            booking = await repo.get_booking(session, booking_id)
            if (
                booking is None
                or not self.is_owner(booking, telegram_id)
                or booking.rating is None
                or booking.review_comment is not None
            ):
                return None
            now = self.now()
            booking.review_comment = comment.strip()[:limit]
            booking.updated_at = now
            await repo.enqueue_sheet_sync(session, booking.id, now)
        self._on_change()
        return booking

    async def set_review_alert(self, booking_id: int, message_id: int) -> None:
        await self._update(booking_id, review_alert_message_id=message_id)

    async def reset_review(self, booking_id: int) -> Booking | None:
        """/demo_review: forgets an old rating, so the same visit can be rated again."""
        async with self._sessions() as session, session.begin():
            booking = await repo.get_booking(session, booking_id)
            if booking is None:
                return None
            had_review = booking.rating is not None or booking.review_comment is not None
            booking.rating = booking.review_comment = None
            booking.rated_at = None
            booking.review_alert_message_id = None
            if had_review:
                booking.updated_at = self.now()
                await repo.enqueue_sheet_sync(session, booking.id, booking.updated_at)
        if had_review:
            self._on_change()
        return booking

    def _booking_master(self, booking: Booking) -> Master:
        master = self._config.master(booking.master_id)
        if master is None:
            raise UnknownChoiceError(f"unknown master {booking.master_id!r}")
        return master

    async def _move_options(
        self, session: AsyncSession, booking: Booking, master: Master, days: list[date]
    ) -> dict[date, dict[datetime, list[str]]]:
        duration = booking.ends_at - booking.starts_at
        free = await self._free_by_day(session, duration, [master], days, booking.id)
        current = booking.starts_at.astimezone(self._tz)
        for by_start in free.values():
            by_start.pop(current, None)  # "moving" to the same time changes nothing
        return free

    # --- helpers ---

    def _resolve(self, service_id: str, master_id: str | None) -> tuple[Service, list[Master]]:
        service = self._config.service(service_id)
        if service is None:
            raise UnknownChoiceError(f"unknown service {service_id!r}")
        masters = self._config.masters_for(service_id)
        if master_id is not None:
            masters = [m for m in masters if m.id == master_id]
            if not masters:
                raise UnknownChoiceError(f"master {master_id!r} does not do {service_id!r}")
        return service, masters

    async def _free_by_day(
        self,
        session: AsyncSession,
        duration: timedelta,
        masters: Sequence[Master],
        days: list[date],
        exclude_booking_id: int | None = None,
    ) -> dict[date, dict[datetime, list[str]]]:
        span = Interval(day_interval(days[0], self._tz).start, day_interval(days[-1], self._tz).end)
        busy = await repo.busy_intervals(
            session, [m.id for m in masters], span.start, span.end, exclude_booking_id
        )
        now = self.now()
        return {
            day: free_starts_by_master(
                day=day,
                masters=masters,
                duration=duration,
                busy=busy,
                now=now,
                rules=self._config.booking,
                tz=self._tz,
            )
            for day in days
        }

    @staticmethod
    def _day_status(
        day: date, masters: Sequence[Master], free: dict[datetime, list[str]]
    ) -> DayStatus:
        if free:
            return DayStatus.AVAILABLE
        if all(work_day_for(m, day) is None for m in masters):
            return DayStatus.DAY_OFF
        return DayStatus.FULL

    async def _load(self, session: AsyncSession, master_ids: list[str], day: date) -> dict[str, int]:
        if len(master_ids) == 1:
            return {}
        bounds = day_interval(day, self._tz)
        return await repo.count_bookings(session, master_ids, bounds.start, bounds.end)

    def _pick(self, candidates: list[str], load: dict[str, int]) -> Master:
        master = self._config.master(pick_master(candidates, load))
        assert master is not None  # candidates come from config
        return master
