"""SheetSync with a fake in-memory sheet: queue, same-row updates, retries, backfill."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot import texts
from bot.config import AppConfig, Settings
from bot.db import repository as repo
from bot.db.models import SheetSyncTask
from bot.services.booking import BookingRequest, BookingService
from bot.services.seed import reset_demo_data
from bot.services.sheets import layout
from bot.services.sheets.layout import Col, SheetRow
from bot.services.sheets.sync import SheetSync, build_sheet_sync
from bot.services.slots import at
from tests.conftest import MONDAY, FakeClock

TUESDAY = date(2026, 12, 8)
SHEET_ID = 42
WAIT_STEP = 0.01
WAIT_LIMIT = 2.0


def _value(cell: dict[str, Any]) -> Any:
    return next(iter(cell.get("userEnteredValue", {}).values()), None)


class GoogleDown(Exception):
    pass


class FakeSheet:
    """Applies the real batchUpdate requests to an in-memory grid."""

    def __init__(self) -> None:
        self.grid: list[list[dict[str, Any]]] | None = None  # None = sheet does not exist
        self.down = False
        self.prepare_calls = 0
        self.before_upsert: Callable[[], None] | None = None

    def prepare(self) -> bool:
        self.prepare_calls += 1
        self._check()
        if self.grid is not None:
            return False
        self.grid = [[{"userEnteredValue": {"stringValue": t}} for t in texts.SHEET_COLUMNS]]
        return True

    def upsert(self, rows: Sequence[SheetRow]) -> None:
        self._check()
        if self.before_upsert is not None:
            self.before_upsert()
        assert self.grid is not None
        id_column = [_value(row[Col.ID]) for row in self.grid]
        for request in layout.upsert_requests(SHEET_ID, id_column, rows):
            if "updateCells" in request:
                body = request["updateCells"]
                self.grid[body["start"]["rowIndex"]] = body["rows"][0]["values"]
            else:
                self.grid.extend(r["values"] for r in request["appendCells"]["rows"])

    def replace_all(self, rows: Sequence[SheetRow]) -> None:
        self._check()
        assert self.grid is not None
        del self.grid[1:]
        self.upsert(rows)

    def _check(self) -> None:
        if self.down:
            raise GoogleDown("503 Service Unavailable")

    # --- assertions ---

    def table(self) -> list[tuple[Any, ...]]:
        """(№, client, status) of every data row, in sheet order."""
        assert self.grid is not None
        return [
            tuple(_value(row[c]) for c in (Col.ID, Col.CLIENT, Col.STATUS))
            for row in self.grid[1:]
        ]


@pytest.fixture
def sheet() -> FakeSheet:
    return FakeSheet()


@pytest.fixture
def sync(
    sheet: FakeSheet, sessions: async_sessionmaker[AsyncSession], config: AppConfig
) -> SheetSync:
    return SheetSync(sheet, sessions, config)


@pytest.fixture
def service(
    config: AppConfig,
    sessions: async_sessionmaker[AsyncSession],
    clock: FakeClock,
    sync: SheetSync,
) -> BookingService:
    return BookingService(config, sessions, clock=clock, on_change=sync.wake)


async def book(service: BookingService, config: AppConfig, hhmm: str, name: str = "Анна") -> int:
    booking = await service.create(
        BookingRequest(
            telegram_id=1,
            client_name=name,
            client_phone="+79990004567",
            service_id="women_haircut",
            master_id="anna",
            starts_at=at(TUESDAY, time.fromisoformat(hhmm), config.locale.tz),
        )
    )
    return booking.id


async def queue(sessions: async_sessionmaker[AsyncSession]) -> list[SheetSyncTask]:
    async with sessions() as session:
        return list(await session.scalars(select(SheetSyncTask)))


async def test_new_booking_appears_and_status_updates_same_row(
    sync: SheetSync,
    service: BookingService,
    sheet: FakeSheet,
    config: AppConfig,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    first = await book(service, config, "10:00", "Анна")
    second = await book(service, config, "12:00", "Мария")
    assert len(await queue(sessions)) == 2

    assert await sync.sync_once()
    assert sheet.table() == [(first, "Анна", "Новая"), (second, "Мария", "Новая")]
    assert await queue(sessions) == []

    await service.decide(first, confirm=True, admin_name="Дина")
    await service.decide(second, confirm=False, admin_name="Дина")
    assert await sync.sync_once()
    assert sheet.table() == [(first, "Анна", "Подтверждена"), (second, "Мария", "Отклонена")]


async def test_same_row_is_found_after_the_owner_sorts_the_sheet(
    sync: SheetSync, service: BookingService, sheet: FakeSheet, config: AppConfig
) -> None:
    first = await book(service, config, "10:00", "Анна")
    second = await book(service, config, "12:00", "Мария")
    await sync.sync_once()
    assert sheet.grid is not None
    sheet.grid[1], sheet.grid[2] = sheet.grid[2], sheet.grid[1]  # sorted by the owner

    await service.decide(first, confirm=True, admin_name="Дина")
    await sync.sync_once()
    assert sheet.table() == [(second, "Мария", "Новая"), (first, "Анна", "Подтверждена")]


async def test_google_down_keeps_the_queue_and_retries(
    sync: SheetSync,
    service: BookingService,
    sheet: FakeSheet,
    config: AppConfig,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    sheet.down = True
    booking_id = await book(service, config, "10:00")
    assert not await sync.sync_once()
    assert not await sync.sync_once()
    assert sheet.grid is None

    sheet.down = False
    assert await sync.sync_once()
    assert sheet.table() == [(booking_id, "Анна", "Новая")]
    assert await queue(sessions) == []


async def test_failed_upsert_counts_attempts(
    sync: SheetSync,
    service: BookingService,
    sheet: FakeSheet,
    config: AppConfig,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    await sync.sync_once()  # the sheet is ready
    booking_id = await book(service, config, "10:00")
    sheet.down = True
    assert not await sync.sync_once()
    [task] = await queue(sessions)
    assert task.booking_id == booking_id
    assert task.attempts == 1
    assert task.last_error is not None and "503" in task.last_error


async def test_change_during_sync_is_not_lost(
    sync: SheetSync,
    service: BookingService,
    sheet: FakeSheet,
    config: AppConfig,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    booking_id = await book(service, config, "10:00")
    loop = asyncio.get_running_loop()

    def admin_confirms_meanwhile() -> None:
        sheet.before_upsert = None
        # upsert() runs in a worker thread: run the change on the event loop and wait.
        asyncio.run_coroutine_threadsafe(
            service.decide(booking_id, confirm=True, admin_name="Дина"), loop
        ).result()

    sheet.before_upsert = admin_confirms_meanwhile
    assert await sync.sync_once()
    assert len(await queue(sessions)) == 1  # the newer revision is still queued

    assert await sync.sync_once()
    assert sheet.table() == [(booking_id, "Анна", "Подтверждена")]
    assert await queue(sessions) == []


async def test_new_sheet_is_filled_with_existing_bookings(
    sync: SheetSync,
    service: BookingService,
    sheet: FakeSheet,
    config: AppConfig,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    first = await book(service, config, "10:00")
    await sync.sync_once()

    sheet.grid = None  # the owner deleted the sheet
    sheet.down = True
    second = await book(service, config, "12:00", "Мария")
    assert not await sync.sync_once()
    sheet.down = False
    assert await sync.sync_once()
    assert sheet.prepare_calls >= 2
    assert sorted(sheet.table()) == [(first, "Анна", "Новая"), (second, "Мария", "Новая")]


async def test_batches(
    sheet: FakeSheet,
    sessions: async_sessionmaker[AsyncSession],
    config: AppConfig,
    clock: FakeClock,
) -> None:
    small = config.model_copy(
        update={"google_sheets": config.google_sheets.model_copy(update={"batch_size": 2})}
    )
    sync = SheetSync(sheet, sessions, small)
    service = BookingService(small, sessions, clock=clock)
    ids = [await book(service, small, hhmm) for hhmm in ("10:00", "11:00", "12:00", "16:00", "17:00")]
    assert await sync.sync_once()
    assert [row[0] for row in sheet.table()] == ids


async def test_wake_syncs_right_away(
    sync: SheetSync, service: BookingService, sheet: FakeSheet, config: AppConfig
) -> None:
    worker = asyncio.create_task(sync.run())
    try:
        booking_id = await book(service, config, "10:00")  # calls sync.wake()
        waited = 0.0
        while (sheet.grid is None or len(sheet.grid) < 2) and waited < WAIT_LIMIT:
            await asyncio.sleep(WAIT_STEP)
            waited += WAIT_STEP
        assert sheet.table() == [(booking_id, "Анна", "Новая")]
    finally:
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker


async def test_on_change_is_called_after_commit(
    config: AppConfig, sessions: async_sessionmaker[AsyncSession], clock: FakeClock
) -> None:
    calls: list[datetime] = []
    service = BookingService(config, sessions, clock=clock, on_change=lambda: calls.append(clock()))
    booking_id = await book(service, config, "10:00")
    await service.decide(booking_id, confirm=True, admin_name="Дина")
    await service.decide(booking_id, confirm=False, admin_name="Дина")  # already decided
    assert len(calls) == 2


def make_settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    monkeypatch.setenv("BOT_TOKEN", "123:test")
    for key, val in env.items():
        monkeypatch.setenv(key, val)
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_sheet_sync_is_off_without_settings(
    monkeypatch: pytest.MonkeyPatch,
    config: AppConfig,
    sessions: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    no_id = make_settings(monkeypatch, SPREADSHEET_ID="")
    assert build_sheet_sync(config, no_id, sessions) is None

    no_file = make_settings(
        monkeypatch, SPREADSHEET_ID="abc", GOOGLE_CREDENTIALS_FILE=str(tmp_path / "missing.json")
    )
    assert build_sheet_sync(config, no_file, sessions) is None


def test_spreadsheet_url_is_reduced_to_id(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://docs.google.com/spreadsheets/d/1AbC-d_9/edit#gid=0"
    assert make_settings(monkeypatch, SPREADSHEET_ID=url).spreadsheet_id == "1AbC-d_9"
    assert make_settings(monkeypatch, SPREADSHEET_ID=" 1AbC ").spreadsheet_id == "1AbC"


async def test_rebuild_rewrites_the_whole_sheet(
    sync: SheetSync,
    service: BookingService,
    sheet: FakeSheet,
    config: AppConfig,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    await book(service, config, "11:00", name="Проверка")
    assert await sync.sync_once()
    await reset_demo_data(sessions, config, MONDAY)
    assert await sync.rebuild()
    rows = sheet.table()
    async with sessions() as session:
        bookings = await repo.all_bookings(session)
    assert [row[0] for row in rows] == [b.id for b in bookings]
    assert all(row[1] != "Проверка" for row in rows)

    sheet.down = True
    assert not await sync.rebuild()
    assert sync.last_error is not None
