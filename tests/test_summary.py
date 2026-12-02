"""«Сводка» numbers computed from the database."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from bot.db.models import Booking, BookingStatus
from bot.services.summary import Period, compute, period_range, period_text

MSK = ZoneInfo("Europe/Moscow")
TODAY = date(2026, 12, 2)  # Wednesday


def booking(day: date, hour: int = 12, **overrides: Any) -> Booking:
    starts_at = datetime(day.year, day.month, day.day, hour, tzinfo=MSK)
    values: dict[str, Any] = {
        "master_name": "Анна",
        "starts_at": starts_at,
        "ends_at": starts_at + timedelta(hours=1),
        "price": 1000,
        "status": BookingStatus.NEW,
    }
    values.update(overrides)
    return Booking(**values)


def test_period_ranges() -> None:
    assert period_range(Period.TODAY, TODAY).first == TODAY
    week = period_range(Period.NEXT_7_DAYS, TODAY)
    assert (week.first, week.last) == (TODAY, date(2026, 12, 8))
    month = period_range(Period.MONTH, TODAY)
    assert (month.first, month.last) == (date(2026, 12, 1), date(2026, 12, 31))
    february = period_range(Period.MONTH, date(2028, 2, 10))
    assert february.last == date(2028, 2, 29)


def test_period_texts() -> None:
    assert period_text(Period.TODAY, TODAY) == "02.12"
    assert period_text(Period.NEXT_7_DAYS, TODAY) == "с 02.12 по 08.12"
    assert period_text(Period.MONTH, TODAY) == "с 01.12 по 31.12"
    assert period_text(Period.NEXT_7_DAYS, date(2026, 12, 29)) == "с 29.12 по 04.01"


def test_counts_by_visit_date_and_status() -> None:
    bookings = [
        booking(TODAY, price=2800),
        booking(TODAY, status=BookingStatus.ATTENDED, price=3000),
        booking(TODAY, status=BookingStatus.CANCELLED),
        booking(TODAY, status=BookingStatus.REJECTED),
        booking(TODAY, status=BookingStatus.NO_SHOW),
        booking(TODAY + timedelta(days=6), status=BookingStatus.CONFIRMED, master_name="Дина"),
        booking(TODAY + timedelta(days=7)),  # outside the 7 days, inside the month
        booking(date(2026, 12, 1)),  # yesterday: month only
        booking(date(2027, 1, 1)),  # next month
    ]
    summary = compute(bookings, ["Анна", "Дина", "Марина"], TODAY, MSK)
    assert (summary.periods[Period.TODAY].bookings, summary.periods[Period.TODAY].revenue) == (2, 5800)
    assert summary.periods[Period.NEXT_7_DAYS].bookings == 3
    assert summary.periods[Period.MONTH].bookings == 5
    assert summary.masters["Анна"].bookings == 2
    assert summary.masters["Дина"].revenue == 1000
    assert summary.masters["Марина"].bookings == 0


def test_visit_date_uses_salon_timezone() -> None:
    late = datetime(2026, 12, 2, 23, 30, tzinfo=MSK)  # 20:30 UTC on the same day
    early = datetime(2026, 12, 3, 0, 30, tzinfo=MSK)  # still 2 December in UTC
    summary = compute(
        [booking(TODAY, starts_at=late), booking(TODAY, starts_at=early.astimezone(ZoneInfo("UTC")))],
        ["Анна"],
        TODAY,
        MSK,
    )
    assert summary.periods[Period.TODAY].bookings == 1
