"""Booking logic on top of the database: availability, creating bookings, admin decisions."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig, Master, Service
from bot.db import repository as repo
from bot.db.models import Booking, BookingStatus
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


class BookingService:
    def __init__(
        self,
        config: AppConfig,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock | None = None,
        on_change: ChangeListener | None = None,
    ) -> None:
        self._config = config
        self._sessions = sessions
        self._tz = config.locale.tz
        self._clock = clock or (lambda: datetime.now(self._tz))
        # Called after a booking change is committed (wakes the Google Sheets sync).
        self._on_change = on_change or (lambda: None)
        # One process => one lock is enough to make "check slot + insert" atomic.
        self._lock = asyncio.Lock()

    def now(self) -> datetime:
        return self._clock().astimezone(self._tz)

    def today(self) -> date:
        return self.now().date()

    # --- availability ---

    async def days(self, service_id: str, master_id: str | None) -> list[DayAvailability]:
        service, masters = self._resolve(service_id, master_id)
        days = horizon_days(self.today(), self._config.booking.horizon_days)
        async with self._sessions() as session:
            free = await self._free_by_day(session, service, masters, days)
        return [DayAvailability(day, self._day_status(day, masters, free[day])) for day in days]

    async def times(self, service_id: str, master_id: str | None, day: date) -> list[datetime]:
        service, masters = self._resolve(service_id, master_id)
        if day not in horizon_days(self.today(), self._config.booking.horizon_days):
            return []
        async with self._sessions() as session:
            free = await self._free_by_day(session, service, masters, [day])
        return list(free[day])

    async def nearest(
        self, service_id: str, master_id: str | None, target: datetime
    ) -> list[datetime]:
        service, masters = self._resolve(service_id, master_id)
        days = horizon_days(self.today(), self._config.booking.horizon_days)
        async with self._sessions() as session:
            free = await self._free_by_day(session, service, masters, days)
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
        async with self._lock, self._sessions() as session, session.begin():
            free = await self._free_by_day(session, service, masters, [day])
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
        self, session: AsyncSession, service: Service, masters: Sequence[Master], days: list[date]
    ) -> dict[date, dict[datetime, list[str]]]:
        span = Interval(day_interval(days[0], self._tz).start, day_interval(days[-1], self._tz).end)
        busy = await repo.busy_intervals(session, [m.id for m in masters], span.start, span.end)
        now = self.now()
        return {
            day: free_starts_by_master(
                day=day,
                masters=masters,
                duration=service.duration,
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
