"""Numbers for «📊 Статистика» in the admin panel.

Pure functions: bookings, closed time, "today" and "now" are passed in.
Bookings and revenue use exactly the rule of «Сводка» (`summary.compute`), so the bot
and the sheet always show the same numbers for the same period.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from bot.config import AppConfig, Master
from bot.db.models import COUNTED_STATUSES, BlockedTime, Booking, BookingStatus
from bot.services.reminders import counts_as_attended
from bot.services.slots import Interval, overlap, working_intervals
from bot.services.summary import (
    LAST_LONG_DAYS,
    LAST_SHORT_DAYS,
    DateRange,
    Period,
    Totals,
    compute,
    period_range,
)

PERCENT = 100
# «📊 Статистика» periods by their length in days (the buttons carry the number).
STATS_PERIODS: dict[int, Period] = {
    LAST_SHORT_DAYS: Period.LAST_7_DAYS,
    LAST_LONG_DAYS: Period.LAST_30_DAYS,
}
DEFAULT_STATS_DAYS = LAST_SHORT_DAYS
UPCOMING_PERIOD = Period.NEXT_7_DAYS


def stats_period(days: int) -> Period:
    return STATS_PERIODS.get(days, STATS_PERIODS[DEFAULT_STATS_DAYS])


def stats_fetch_range(period: Period, today: date) -> DateRange:
    """Visit dates the stats need: the period itself and «Ближайшие 7 дней»."""
    dates, upcoming = period_range(period, today), period_range(UPCOMING_PERIOD, today)
    return DateRange(min(dates.first, upcoming.first), max(dates.last, upcoming.last))


@dataclass(frozen=True, slots=True)
class Load:
    """Booked time against working time (master utilization)."""

    booked: timedelta
    working: timedelta

    @property
    def percent(self) -> int:
        if self.working <= timedelta():
            return 0
        return min(PERCENT, round(self.booked / self.working * PERCENT))


@dataclass(frozen=True, slots=True)
class Share:
    part: int
    whole: int

    @property
    def percent(self) -> int:
        return round(self.part / self.whole * PERCENT) if self.whole else 0


@dataclass(frozen=True, slots=True)
class Stats:
    period: Period
    dates: DateRange
    totals: Totals  # bookings and revenue, as in «Сводка»
    top_service: str | None
    masters: dict[str, Load]  # by master name, in config order
    total_load: Load
    cancellations: Share  # cancelled of all bookings of the period
    no_shows: Share  # no-shows of the visits that should have happened
    ratings: list[int]
    upcoming: Totals  # «Ближайшие 7 дней», as in «Сводка»

    @property
    def average_rating(self) -> float | None:
        return sum(self.ratings) / len(self.ratings) if self.ratings else None


def compute_stats(
    bookings: Sequence[Booking],
    blocks: Sequence[BlockedTime],
    config: AppConfig,
    period: Period,
    today: date,
    now: datetime,
) -> Stats:
    tz = config.locale.tz
    dates = period_range(period, today)
    names = [m.name for m in config.masters]
    summary = compute(bookings, names, today, tz)
    in_period = [b for b in bookings if b.starts_at.astimezone(tz).date() in dates]
    counted = [b for b in in_period if b.status in COUNTED_STATUSES]
    loads = {
        m.name: _master_load(m, counted, blocks, dates, config) for m in config.masters
    }
    return Stats(
        period=period,
        dates=dates,
        totals=summary.periods[period],
        top_service=_top_service(counted, config),
        masters=loads,
        total_load=Load(
            sum((load.booked for load in loads.values()), timedelta()),
            sum((load.working for load in loads.values()), timedelta()),
        ),
        cancellations=Share(
            sum(1 for b in in_period if b.status is BookingStatus.CANCELLED), len(in_period)
        ),
        no_shows=_no_shows(in_period, now, config),
        ratings=[b.rating for b in in_period if b.rating is not None],
        upcoming=summary.periods[UPCOMING_PERIOD],
    )


def _top_service(counted: Iterable[Booking], config: AppConfig) -> str | None:
    """The most booked service; on a tie the one listed first in config.yaml."""
    counts = Counter(b.service_id for b in counted)
    if not counts:
        return None
    order = {s.id: index for index, s in enumerate(config.services)}
    best = min(counts, key=lambda sid: (-counts[sid], order.get(sid, len(order))))
    service = config.service(best)
    if service is not None:
        return service.name
    return next(b.service_name for b in counted if b.service_id == best)


def _no_shows(in_period: Iterable[Booking], now: datetime, config: AppConfig) -> Share:
    grace = config.reviews.auto_attended_after
    no_shows = attended = 0
    for booking in in_period:
        if booking.status is BookingStatus.NO_SHOW:
            no_shows += 1
        elif counts_as_attended(booking, now, grace):
            attended += 1
    return Share(no_shows, no_shows + attended)


def _master_load(
    master: Master,
    counted: Iterable[Booking],
    blocks: Iterable[BlockedTime],
    dates: DateRange,
    config: AppConfig,
) -> Load:
    tz = config.locale.tz
    own_blocks = [Interval(b.starts_at, b.ends_at) for b in blocks if b.master_id == master.id]
    working = timedelta()
    day = dates.first
    while day <= dates.last:
        for interval in working_intervals(master, day, tz):
            closed = sum((overlap(interval, block) for block in own_blocks), timedelta())
            working += max(timedelta(), interval.end - interval.start - closed)
        day += timedelta(days=1)
    booked = sum(
        (b.ends_at - b.starts_at for b in counted if b.master_id == master.id), timedelta()
    )
    return Load(booked, working)
