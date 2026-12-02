"""The pure comparisons of scripts/check_sheets.py."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from bot import texts
from bot.db.models import Booking, BookingStatus
from bot.services.sheets import layout
from bot.services.summary import Period, compute
from scripts.check_sheets import check_bookings, check_summary, check_titles

MSK = ZoneInfo("Europe/Moscow")
TODAY = date(2026, 12, 2)
MASTERS = ["Анна", "Дина"]


def booking(booking_id: int, status: BookingStatus = BookingStatus.NEW) -> Booking:
    starts_at = datetime(2026, 12, 2, 12, tzinfo=MSK)
    return Booking(
        id=booking_id,
        master_name="Анна",
        starts_at=starts_at,
        ends_at=starts_at + timedelta(hours=1),
        price=2000,
        status=status,
    )


def test_titles() -> None:
    assert all(c.ok for c in check_titles([texts.SHEET_BOOKINGS, texts.SHEET_SUMMARY]))
    assert not all(c.ok for c in check_titles([texts.SHEET_BOOKINGS, texts.SHEET_SUMMARY, "Лист1"]))
    assert not all(c.ok for c in check_titles([texts.SHEET_BOOKINGS]))


def test_bookings_rows() -> None:
    header = list(texts.SHEET_COLUMNS)

    def row(booking_id: int, status: str) -> list[Any]:
        cells: list[Any] = [""] * len(layout.Col)
        cells[layout.Col.ID], cells[layout.Col.STATUS] = booking_id, status
        return cells

    bookings = [booking(1), booking(2, BookingStatus.CONFIRMED)]
    good = [header, row(1, "Новая"), row(2, "Подтверждена")]
    assert all(c.ok for c in check_bookings(good, bookings))

    wrong_status = [header, row(1, "Новая"), row(2, "Новая")]
    [_, rows_check] = check_bookings(wrong_status, bookings)
    assert not rows_check.ok and "wrong status №[2]" in rows_check.details
    assert "Анна" not in rows_check.details  # no client data in the output


def summary_grid(values: dict[tuple[int, int], Any]) -> list[list[Any]]:
    grid: list[list[Any]] = [[] for _ in range(layout.SUMMARY_MASTERS_FIRST_ROW + len(MASTERS))]
    for (row, column), value in values.items():
        grid[row] += [""] * (column + 1 - len(grid[row]))
        grid[row][column] = value
    return grid


def test_summary_values() -> None:
    expected = compute([booking(1), booking(2, BookingStatus.CANCELLED)], MASTERS, TODAY, MSK)
    rows = layout.SUMMARY_PERIOD_ROWS
    cells: dict[tuple[int, int], Any] = {}
    texts_cells: dict[tuple[int, int], Any] = {}
    for period, row in rows.items():
        cells[(row, layout.SummaryCol.BOOKINGS)] = 1
        cells[(row, layout.SummaryCol.REVENUE)] = 2000.0  # Sheets returns floats
    texts_cells[(rows[Period.TODAY], layout.SummaryCol.DATES)] = "02.12"
    texts_cells[(rows[Period.NEXT_7_DAYS], layout.SummaryCol.DATES)] = "с 02.12 по 08.12"
    texts_cells[(rows[Period.MONTH], layout.SummaryCol.DATES)] = "с 01.12 по 31.12"
    first = layout.SUMMARY_MASTERS_FIRST_ROW
    cells.update({(first, 0): "Анна", (first, 1): 1, (first, 2): 2000})
    cells.update({(first + 1, 0): "Дина", (first + 1, 1): 0, (first + 1, 2): 0})

    checks = check_summary(summary_grid(cells), summary_grid(texts_cells), expected, MASTERS, TODAY)
    assert [c for c in checks if not c.ok] == []

    cells[(rows[Period.MONTH], layout.SummaryCol.BOOKINGS)] = 2
    checks = check_summary(summary_grid(cells), summary_grid(texts_cells), expected, MASTERS, TODAY)
    [bad] = [c for c in checks if not c.ok]
    assert bad.label == "«Сводка» Этот месяц, записей"
