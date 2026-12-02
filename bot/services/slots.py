"""Free-slot calculation. Pure functions: no database, no Telegram, "now" is passed in."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from bot.config import BookingRules, Master, Weekday, WorkDay


@dataclass(frozen=True, slots=True)
class Interval:
    """Half-open time interval [start, end) with timezone-aware datetimes."""

    start: datetime
    end: datetime

    def overlaps(self, other: Interval) -> bool:
        return self.start < other.end and other.start < self.end


def at(day: date, moment: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, moment, tzinfo=tz)


def day_interval(day: date, tz: ZoneInfo) -> Interval:
    return Interval(at(day, time.min, tz), at(day + timedelta(days=1), time.min, tz))


def horizon_days(today: date, days: int) -> list[date]:
    """`days` dates starting today."""
    return [today + timedelta(days=offset) for offset in range(days)]


def work_day_for(master: Master, day: date) -> WorkDay | None:
    return master.schedule.get(Weekday.from_date(day))


def working_intervals(master: Master, day: date, tz: ZoneInfo) -> list[Interval]:
    """The master's working time on `day` without the break (empty on a day off)."""
    work_day = work_day_for(master, day)
    if work_day is None:
        return []
    start, end = at(day, work_day.start, tz), at(day, work_day.end, tz)
    if work_day.break_ is None:
        return [Interval(start, end)]
    return [
        Interval(start, at(day, work_day.break_.start, tz)),
        Interval(at(day, work_day.break_.end, tz), end),
    ]


def overlap(first: Interval, second: Interval) -> timedelta:
    """Length of the common part of two intervals (zero if they do not overlap)."""
    return max(timedelta(), min(first.end, second.end) - max(first.start, second.start))


def master_free_starts(
    *,
    day: date,
    work_day: WorkDay | None,
    duration: timedelta,
    busy: Iterable[Interval],
    now: datetime,
    rules: BookingRules,
    tz: ZoneInfo,
) -> list[datetime]:
    """Start times on `day` when the whole service fits into the master's free time."""
    if work_day is None:
        return []
    blocked = list(busy)
    if work_day.break_ is not None:
        blocked.append(
            Interval(at(day, work_day.break_.start, tz), at(day, work_day.break_.end, tz))
        )
    earliest = now + rules.min_lead_time
    day_end = at(day, work_day.end, tz)

    starts: list[datetime] = []
    start = at(day, work_day.start, tz)
    while start + duration <= day_end:
        candidate = Interval(start, start + duration)
        if start >= earliest and not any(candidate.overlaps(b) for b in blocked):
            starts.append(start)
        start += rules.slot_step
    return starts


def free_starts_by_master(
    *,
    day: date,
    masters: Sequence[Master],
    duration: timedelta,
    busy: Mapping[str, Sequence[Interval]],
    now: datetime,
    rules: BookingRules,
    tz: ZoneInfo,
) -> dict[datetime, list[str]]:
    """Every free start time on `day` -> ids of masters free then (in `masters` order).

    With one master this is that master's slots; with several it is "any master".
    """
    result: dict[datetime, list[str]] = {}
    for master in masters:
        starts = master_free_starts(
            day=day,
            work_day=work_day_for(master, day),
            duration=duration,
            busy=busy.get(master.id, ()),
            now=now,
            rules=rules,
            tz=tz,
        )
        for start in starts:
            result.setdefault(start, []).append(master.id)
    return dict(sorted(result.items()))


def pick_master(candidates: Sequence[str], load: Mapping[str, int]) -> str:
    """«Любой мастер»: fewest bookings that day; on a tie, the first one in config order."""
    if not candidates:
        raise ValueError("no candidates to pick from")
    return min(enumerate(candidates), key=lambda item: (load.get(item[1], 0), item[0]))[1]


def nearest_starts(
    starts: Iterable[datetime], target: datetime, limit: int
) -> list[datetime]:
    """The `limit` start times closest to `target`, in chronological order."""
    closest = sorted(starts, key=lambda start: (abs(start - target), start))[:limit]
    return sorted(closest)
