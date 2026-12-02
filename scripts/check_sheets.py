"""Checks the real Google Sheet against the database.

Run from the project folder:
    .venv\\Scripts\\python.exe -m scripts.check_sheets
    .venv\\Scripts\\python.exe -m scripts.check_sheets --with-test-booking

It syncs first (the same code as the bot, no Telegram), then prints OK / MISMATCH for
the sheet names, the «Записи» header and rows, and every «Сводка» value.
Only labels and numbers are printed: never client names, phones or secrets.
The credentials file is read only by gspread inside the bot code.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot import texts
from bot.config import AppConfig, Settings, Weekday, load_config, load_settings
from bot.db import repository as repo
from bot.db.engine import create_engine, create_session_factory, init_db
from bot.db.models import Booking, BookingStatus, Client
from bot.services.sheets import layout
from bot.services.sheets.google import GoogleBookingSheet, explain_error
from bot.services.sheets.sync import SheetSync
from bot.services.summary import Period, Summary, compute, daily_days, period_text
from bot.utils.formatting import format_date_short

TEST_CLIENT_NAME = "Проверка"
TEST_CLIENT_PHONE = "+70000000000"
TEST_TELEGRAM_ID = 0  # no Telegram user has id 0, so nothing can ever be sent to it
TEST_CHANGED_BY = "check_sheets"


@dataclass(frozen=True, slots=True)
class Check:
    label: str
    ok: bool
    details: str

    def line(self) -> str:
        return f"{'OK' if self.ok else 'MISMATCH':<9} {self.label}: {self.details}"


def _same(label: str, sheet_value: object, expected: object) -> Check:
    if _normalize(sheet_value) == _normalize(expected):
        return Check(label, True, str(expected))
    return Check(label, False, f"sheet {sheet_value!r}, database {expected!r}")


def _normalize(value: object) -> object:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _at(row: Sequence[Any], column: int) -> object:
    return row[column] if column < len(row) else ""


def _cell(rows: Sequence[Sequence[Any]], row: int, column: int) -> object:
    return _at(rows[row], column) if row < len(rows) else ""


# --- pure comparisons (tested in tests/test_check_sheets.py) ---


def check_titles(titles: Sequence[str]) -> list[Check]:
    checks = [
        Check(f"sheet «{title}»", title in titles, "exists" if title in titles else "missing")
        for title in (texts.SHEET_BOOKINGS, texts.SHEET_SUMMARY)
    ]
    for title in layout.DEFAULT_SHEET_TITLES:
        if title in titles:
            checks.append(Check(f"sheet «{title}»", False, "still exists (has it any data?)"))
    return checks


def check_bookings(rows: Sequence[Sequence[Any]], bookings: Sequence[Booking]) -> list[Check]:
    header = [str(value) for value in (rows[0] if rows else [])]
    checks = [_same("«Записи» header", header, list(texts.SHEET_COLUMNS))]
    found: dict[int, list[str]] = {}
    reviews: dict[int, tuple[object, object]] = {}
    for row in rows[layout.HEADER_ROWS :]:
        booking_id = layout.as_booking_id(_at(row, layout.Col.ID))
        if booking_id is not None:
            found.setdefault(booking_id, []).append(str(_at(row, layout.Col.STATUS)))
            reviews.setdefault(
                booking_id,
                (_normalize(_at(row, layout.Col.RATING)), _at(row, layout.Col.COMMENT)),
            )
    missing = [b.id for b in bookings if b.id not in found]
    doubled = sorted(i for i, statuses in found.items() if len(statuses) > 1)
    wrong = [
        b.id
        for b in bookings
        if b.id in found and found[b.id][0] != texts.SHEET_STATUSES[b.status.value]
    ]
    wrong_review = [
        b.id
        for b in bookings
        if b.id in reviews
        and reviews[b.id] != ("" if b.rating is None else b.rating, b.review_comment or "")
    ]
    checks.append(
        Check(
            "«Записи» rows",
            not (missing or doubled or wrong),
            f"{len(bookings)} bookings in the database, {len(found)} numbered rows"
            + (f"; missing №{missing}" if missing else "")
            + (f"; repeated №{doubled}" if doubled else "")
            + (f"; wrong status №{wrong}" if wrong else ""),
        )
    )
    checks.append(
        Check(
            "«Записи» оценки и комментарии",
            not wrong_review,
            f"{sum(1 for b in bookings if b.rating is not None)} rated bookings"
            + (f"; wrong №{wrong_review}" if wrong_review else ""),
        )
    )
    return checks


def check_summary(
    values: Sequence[Sequence[Any]],
    formatted: Sequence[Sequence[Any]],
    expected: Summary,
    master_names: Sequence[str],
    today: date,
) -> list[Check]:
    checks: list[Check] = []
    for period, row in layout.SUMMARY_PERIOD_ROWS.items():
        name = f"«Сводка» {layout.SUMMARY_PERIOD_LABELS[period]}"
        totals = expected.periods[period]
        checks += [
            _same(f"{name}, даты", _cell(formatted, row, layout.SummaryCol.DATES), period_text(period, today)),
            _same(f"{name}, записей", _cell(values, row, layout.SummaryCol.BOOKINGS), totals.bookings),
            _same(f"{name}, выручка", _cell(values, row, layout.SummaryCol.REVENUE), totals.revenue),
        ]
    for offset, master in enumerate(master_names):
        row = layout.SUMMARY_MASTERS_FIRST_ROW + offset
        totals = expected.masters[master]
        name = f"«Сводка» мастер {master}"
        checks += [
            _same(f"{name}, имя", _cell(values, row, layout.MasterCol.NAME), master),
            _same(f"{name}, записей", _cell(values, row, layout.MasterCol.BOOKINGS), totals.bookings),
            _same(f"{name}, выручка", _cell(values, row, layout.MasterCol.REVENUE), totals.revenue),
        ]
    for offset, day in enumerate(daily_days(today)):
        row = layout.SUMMARY_DAILY_FIRST_ROW + offset
        name = f"«Сводка» по дням {format_date_short(day)}"
        checks += [
            _same(f"{name}, день", _cell(formatted, row, layout.DailyCol.DAY), format_date_short(day)),
            _same(f"{name}, записей", _cell(values, row, layout.DailyCol.BOOKINGS), expected.daily[day]),
        ]
    return checks


# --- running against the real sheet ---


class Checker:
    def __init__(
        self,
        config: AppConfig,
        sheet: GoogleBookingSheet,
        sync: SheetSync,
        sessions: async_sessionmaker[AsyncSession],
    ) -> None:
        self.config = config
        self.sheet = sheet
        self.sync = sync
        self.sessions = sessions

    async def run(self, title: str) -> tuple[list[Check], Summary]:
        print(f"\n== {title}")
        if not await self.sync.sync_once():
            check = Check("sync", False, f"Google Sheets sync failed: {self.sync.last_error}")
            print(check.line())
            return [check], Summary()
        async with self.sessions() as session:
            bookings = await repo.all_bookings(session)
            queued = await repo.sheet_sync_queue_size(session)
        tz = self.config.locale.tz
        today = datetime.now(tz).date()
        masters = [m.name for m in self.config.masters]
        expected = compute(bookings, masters, today, tz)

        checks = [Check("sync queue", queued == 0, f"{queued} rows waiting")]
        checks += check_titles(await asyncio.to_thread(self.sheet.sheet_titles))
        checks += check_bookings(await self._read(texts.SHEET_BOOKINGS, formatted=False), bookings)
        checks += check_summary(
            await self._read(texts.SHEET_SUMMARY, formatted=False),
            await self._read(texts.SHEET_SUMMARY, formatted=True),
            expected,
            masters,
            today,
        )
        for check in checks:
            print(check.line())
        return checks, expected

    async def _read(self, title: str, *, formatted: bool) -> list[list[Any]]:
        return await asyncio.to_thread(self.sheet.read_values, title, formatted=formatted)


async def add_test_booking(config: AppConfig, sessions: async_sessionmaker[AsyncSession]) -> int:
    """A booking today at a time that has already passed, so no reminder is due."""
    tz = config.locale.tz
    now = datetime.now(tz)
    service = config.services[0]
    master = config.masters_for(service.id)[0]
    opening = config.salon.opening_hours.get(Weekday.from_date(now.date()))
    start_time = opening.start if opening is not None else time(0, 0)
    starts_at = datetime.combine(now.date(), start_time, tzinfo=tz)
    if starts_at > now - timedelta(hours=1):
        starts_at = datetime.combine(now.date(), time(0, 0), tzinfo=tz)
    async with sessions() as session, session.begin():
        client = await repo.get_client(session, TEST_TELEGRAM_ID)
        if client is None:
            client = Client(
                telegram_id=TEST_TELEGRAM_ID,
                name=TEST_CLIENT_NAME,
                phone=TEST_CLIENT_PHONE,
                created_at=now,
                updated_at=now,
            )
            session.add(client)
        booking = Booking(
            client=client,
            client_name=TEST_CLIENT_NAME,
            client_phone=TEST_CLIENT_PHONE,
            service_id=service.id,
            service_name=service.name,
            master_id=master.id,
            master_name=master.name,
            starts_at=starts_at,
            ends_at=starts_at + service.duration,
            price=service.price,
            price_from=service.price_from,
            status=BookingStatus.NEW,
            status_changed_by=TEST_CHANGED_BY,
            created_at=now,
            updated_at=now,
        )
        session.add(booking)
        await session.flush()
        await repo.enqueue_sheet_sync(session, booking.id, now)
    return booking.id


async def cancel_test_booking(sessions: async_sessionmaker[AsyncSession], booking_id: int) -> None:
    now = datetime.now().astimezone()
    async with sessions() as session, session.begin():
        await repo.change_status(
            session,
            booking_id,
            expected=BookingStatus.NEW,
            new=BookingStatus.CANCELLED,
            changed_by=TEST_CHANGED_BY,
            now=now,
        )
        await repo.enqueue_sheet_sync(session, booking_id, now)


async def main(with_test_booking: bool) -> int:
    config = load_config()
    settings: Settings = load_settings()
    if not settings.spreadsheet_id or not settings.credentials_path.is_file():
        print("Google Sheets is not configured: check SPREADSHEET_ID and GOOGLE_CREDENTIALS_FILE in .env")
        return 2
    engine = create_engine(config.database.file_path)
    await init_db(engine)
    sessions = create_session_factory(engine)
    sheet = GoogleBookingSheet(settings.credentials_path, settings.spreadsheet_id, config)
    checker = Checker(config, sheet, SheetSync(sheet, sessions, config, explain=explain_error), sessions)
    try:
        results, _ = await checker.run("Current data")
        if with_test_booking:
            booking_id = await add_test_booking(config, sessions)
            checks, expected = await checker.run(f"With test booking №{booking_id} for today")
            today_count = expected.periods[Period.TODAY].bookings
            checks.append(Check("test booking counted today", today_count > 0, f"{today_count} today"))
            print(checks[-1].line())
            results += checks
            await cancel_test_booking(sessions, booking_id)
            results += (await checker.run(f"Test booking №{booking_id} cancelled"))[0]
    finally:
        await engine.dispose()
    failed = [check for check in results if not check.ok]
    print(f"\n{len(results) - len(failed)} OK, {len(failed)} MISMATCH")
    return 1 if failed else 0


def run() -> None:
    parser = argparse.ArgumentParser(description="Check the Google Sheet against the database.")
    parser.add_argument(
        "--with-test-booking",
        action="store_true",
        help="add a booking for today, check, cancel it and check again",
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    # Tracebacks may contain request URLs; the short secret-free reason is printed instead.
    logging.getLogger("bot.services.sheets.sync").setLevel(logging.CRITICAL)
    sys.exit(asyncio.run(main(args.with_test_booking)))


if __name__ == "__main__":
    run()
