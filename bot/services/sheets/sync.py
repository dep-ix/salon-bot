"""Background sync of bookings to Google Sheets.

The database is the source of truth. Every booking change puts the booking into
`sheet_sync_queue` in the same transaction. This worker sends queued rows right
away when woken up, and retries failed ones every `retry_interval_seconds`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig, Settings
from bot.db import repository as repo
from bot.services.sheets.google import GoogleBookingSheet, explain_error
from bot.services.sheets.layout import SheetRow, booking_row

logger = logging.getLogger(__name__)

ErrorExplainer = Callable[[BaseException], str]


class BookingSheet(Protocol):
    """Blocking sheet operations (run in a worker thread)."""

    def prepare(self) -> bool:
        """Creates missing sheets. True if the bookings sheet was just created."""
        ...

    def upsert(self, rows: Sequence[SheetRow]) -> None: ...

    def replace_all(self, rows: Sequence[SheetRow]) -> None:
        """Clears all booking rows and writes `rows` (demo reset)."""
        ...


def _default_explainer(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


class SheetSync:
    def __init__(
        self,
        sheet: BookingSheet,
        sessions: async_sessionmaker[AsyncSession],
        config: AppConfig,
        explain: ErrorExplainer = _default_explainer,
    ) -> None:
        self._sheet = sheet
        self._sessions = sessions
        self._config = config
        self._explain = explain
        self._wakeup = asyncio.Event()
        self._prepared = False
        self._failing = False
        self._in_flight: list[int] = []  # booking ids being sent right now
        self._lock = asyncio.Lock()  # a rebuild never runs at the same time as a sync
        self.last_error: str | None = None  # short, secret-free reason of the last failure

    def wake(self) -> None:
        """Ask for a sync now (called after a booking change is committed)."""
        self._wakeup.set()

    async def run(self) -> None:
        """Runs until cancelled."""
        interval = self._config.google_sheets.retry_interval_seconds
        while True:
            self._wakeup.clear()
            await self.sync_once()
            with suppress(TimeoutError):
                await asyncio.wait_for(self._wakeup.wait(), timeout=interval)

    async def sync_once(self) -> bool:
        """Sends everything queued. False if Google failed (the queue is kept for a retry)."""
        async with self._lock:
            return await self._sync_locked()

    async def rebuild(self) -> bool:
        """Rewrites «Записи» from the database (after /demo_reset). False if Google failed."""
        async with self._lock:
            try:
                self._prepared = False
                await self._prepare_if_needed()
                async with self._sessions() as session:
                    bookings = await repo.all_bookings(session)
                rows = [booking_row(booking, self._config) for booking in bookings]
                await asyncio.to_thread(self._sheet.replace_all, rows)
            except Exception as exc:  # the database is already reset; report and go on
                self._prepared = False
                self.last_error = self._explain(exc)
                logger.error("Google Sheets rebuild failed (%s)", self.last_error, exc_info=exc)
                return False
            logger.info("Google Sheets: rebuilt with %s rows", len(rows))
            return await self._sync_locked()  # changes made while the rows were written

    async def _sync_locked(self) -> bool:
        try:
            await self._prepare_if_needed()
            await self._send_pending()
        except Exception as exc:  # a background worker must survive any error
            self._prepared = False  # the sheet may have been renamed or deleted
            await self._on_failure(exc)
            return False
        self.last_error = None
        if self._failing:
            self._failing = False
            logger.info("Google Sheets sync works again")
        return True

    async def _prepare_if_needed(self) -> None:
        if self._prepared:
            return
        created = await asyncio.to_thread(self._sheet.prepare)
        self._prepared = True
        if created:
            async with self._sessions() as session, session.begin():
                count = await repo.enqueue_all_bookings(session, datetime.now(UTC))
            logger.info("Google Sheets: created the bookings sheet, %s bookings queued", count)

    async def _send_pending(self) -> None:
        limit = self._config.google_sheets.batch_size
        while True:
            async with self._sessions() as session:
                pending = await repo.pending_sheet_syncs(session, limit)
            if not pending:
                return
            rows = [booking_row(booking, self._config) for booking, _ in pending]
            self._in_flight = [booking.id for booking, _ in pending]
            await asyncio.to_thread(self._sheet.upsert, rows)
            self._in_flight = []
            async with self._sessions() as session, session.begin():
                await repo.finish_sheet_syncs(session, {b.id: rev for b, rev in pending})
            logger.info("Google Sheets: %s rows synced", len(rows))
            if len(pending) < limit:
                return

    async def _on_failure(self, exc: Exception) -> None:
        reason = self._explain(exc)
        self.last_error = reason
        async with self._sessions() as session, session.begin():
            if self._in_flight:
                await repo.fail_sheet_syncs(session, self._in_flight, reason)
            queued = await repo.sheet_sync_queue_size(session)
        self._in_flight = []
        retry = self._config.google_sheets.retry_interval_seconds
        if self._failing:
            logger.warning(
                "Google Sheets sync failed again (%s); %s rows wait", reason, queued
            )
            return
        self._failing = True
        logger.error(
            "Google Sheets sync failed (%s); %s rows wait, retry every %s s",
            reason,
            queued,
            retry,
            exc_info=exc,
        )


def build_sheet_sync(
    config: AppConfig, settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> SheetSync | None:
    """None (with a warning) if Google Sheets is not configured in .env."""
    if not settings.spreadsheet_id:
        logger.warning("SPREADSHEET_ID is empty: Google Sheets sync is disabled")
        return None
    if not settings.credentials_path.is_file():
        logger.warning(
            "Google credentials file %s not found: Google Sheets sync is disabled",
            settings.credentials_path.name,
        )
        return None
    sheet = GoogleBookingSheet(settings.credentials_path, settings.spreadsheet_id, config)
    return SheetSync(sheet, sessions, config, explain=explain_error)
