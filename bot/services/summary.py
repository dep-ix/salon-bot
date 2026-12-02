"""The numbers of the «Сводка» sheet, computed from the database.

The sheet computes the same numbers with its own formulas; `scripts/check_sheets.py`
compares both. Pure functions: "today" is passed in, dates are in the salon timezone.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from bot import texts
from bot.db.models import COUNTED_STATUSES, Booking

NEXT_DAYS = 7  # «Ближайшие 7 дней»: today and the next 6 days
LAST_SHORT_DAYS = 7  # «Последние 7 дней»: the 6 days before today and today
LAST_LONG_DAYS = 30  # «Последние 30 дней»
DAILY_DAYS = 14  # the «Записи по дням» chart: today and the next 13 days
DAY_MONTH_FORMAT = "%d.%m"


class Period(StrEnum):
    TODAY = "today"
    NEXT_7_DAYS = "next_7_days"
    MONTH = "month"
    LAST_7_DAYS = "last_7_days"
    LAST_30_DAYS = "last_30_days"


@dataclass(frozen=True, slots=True)
class DateRange:
    first: date
    last: date

    def __contains__(self, day: object) -> bool:
        return isinstance(day, date) and self.first <= day <= self.last


@dataclass(slots=True)
class Totals:
    bookings: int = 0
    revenue: int = 0

    def add(self, price: int) -> None:
        self.bookings += 1
        self.revenue += price


@dataclass(slots=True)
class Summary:
    periods: dict[Period, Totals] = field(default_factory=lambda: {p: Totals() for p in Period})
    masters: dict[str, Totals] = field(default_factory=dict)  # by master name, next 7 days
    daily: dict[date, int] = field(default_factory=dict)  # bookings per visit day, chart


def period_range(period: Period, today: date) -> DateRange:
    match period:
        case Period.TODAY:
            return DateRange(today, today)
        case Period.NEXT_7_DAYS:
            return DateRange(today, today + timedelta(days=NEXT_DAYS - 1))
        case Period.MONTH:
            last_day = calendar.monthrange(today.year, today.month)[1]
            return DateRange(today.replace(day=1), today.replace(day=last_day))
        case Period.LAST_7_DAYS:
            return DateRange(today - timedelta(days=LAST_SHORT_DAYS - 1), today)
        case Period.LAST_30_DAYS:
            return DateRange(today - timedelta(days=LAST_LONG_DAYS - 1), today)


def period_text(period: Period, today: date) -> str:
    """«02.12» for today, «с 02.12 по 08.12» for longer periods (as the sheet shows it)."""
    dates = period_range(period, today)
    first = dates.first.strftime(DAY_MONTH_FORMAT)
    if dates.first == dates.last:
        return first
    return texts.SHEET_SUMMARY_PERIOD.format(
        start=first, end=dates.last.strftime(DAY_MONTH_FORMAT)
    )


def compute(
    bookings: Iterable[Booking], master_names: Sequence[str], today: date, tz: ZoneInfo
) -> Summary:
    """Counts bookings by visit date. Revenue is the stored price (the minimum one for «от» services)."""
    summary = Summary(
        masters={name: Totals() for name in master_names},
        daily={day: 0 for day in daily_days(today)},
    )
    ranges = {period: period_range(period, today) for period in Period}
    for booking in bookings:
        if booking.status not in COUNTED_STATUSES:
            continue
        visit_day = booking.starts_at.astimezone(tz).date()
        for period, dates in ranges.items():
            if visit_day in dates:
                summary.periods[period].add(booking.price)
        if visit_day in ranges[Period.NEXT_7_DAYS] and booking.master_name in summary.masters:
            summary.masters[booking.master_name].add(booking.price)
        if visit_day in summary.daily:
            summary.daily[visit_day] += 1
    return summary


def daily_days(today: date) -> list[date]:
    return [today + timedelta(days=offset) for offset in range(DAILY_DAYS)]
