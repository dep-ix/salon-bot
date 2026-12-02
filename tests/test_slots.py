"""Free-slot calculation: duration, schedules, breaks, overlaps, past time, lead time, any master."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from bot.config import BookingRules, Master, WorkDay
from bot.services.slots import (
    Interval,
    at,
    free_starts_by_master,
    horizon_days,
    master_free_starts,
    nearest_starts,
    pick_master,
)

TZ = ZoneInfo("Europe/Moscow")
DAY = date(2026, 12, 8)  # Tuesday
DAY_BEFORE = datetime(2026, 12, 7, 12, 0, tzinfo=TZ)
RULES = BookingRules(
    slot_step_minutes=30, min_lead_time_minutes=60, horizon_days=14, alternatives_count=3,
    cancel_deadline_hours=2,
)
HOUR = timedelta(hours=1)


def work(start: str, end: str, brk: tuple[str, str] | None = None) -> WorkDay:
    raw: dict[str, Any] = {"start": start, "end": end}
    if brk is not None:
        raw["break"] = {"start": brk[0], "end": brk[1]}
    return WorkDay.model_validate(raw)


def t(value: str, day: date = DAY) -> datetime:
    return at(day, time.fromisoformat(value), TZ)


def times(starts: list[datetime]) -> list[str]:
    return [s.strftime("%H:%M") for s in starts]


def free(
    work_day: WorkDay | None,
    duration: timedelta = HOUR,
    busy: list[Interval] | None = None,
    now: datetime = DAY_BEFORE,
) -> list[str]:
    return times(
        master_free_starts(
            day=DAY,
            work_day=work_day,
            duration=duration,
            busy=busy or [],
            now=now,
            rules=RULES,
            tz=TZ,
        )
    )


def test_service_must_end_before_work_ends() -> None:
    assert free(work("10:00", "12:00"), duration=timedelta(minutes=90)) == ["10:00", "10:30"]


def test_whole_day_on_step_grid() -> None:
    assert free(work("10:00", "13:00")) == ["10:00", "10:30", "11:00", "11:30", "12:00"]


def test_break_is_excluded() -> None:
    result = free(work("10:00", "15:00", ("12:00", "13:00")))
    assert result == ["10:00", "10:30", "11:00", "13:00", "13:30", "14:00"]


def test_existing_booking_blocks_overlapping_starts() -> None:
    busy = [Interval(t("11:00"), t("12:00"))]
    assert free(work("10:00", "14:00"), busy=busy) == ["10:00", "12:00", "12:30", "13:00"]


def test_adjacent_bookings_are_allowed() -> None:
    busy = [Interval(t("10:00"), t("11:00")), Interval(t("12:00"), t("13:00"))]
    assert free(work("10:00", "13:00"), busy=busy) == ["11:00"]


def test_long_service_does_not_fit_in_a_short_gap() -> None:
    busy = [Interval(t("10:00"), t("11:00")), Interval(t("12:00"), t("13:00"))]
    assert free(work("10:00", "13:00"), duration=timedelta(minutes=90), busy=busy) == []


def test_minimum_lead_time() -> None:
    assert free(work("10:00", "14:00"), now=t("11:10")) == ["12:30", "13:00"]


def test_lead_time_boundary_is_inclusive() -> None:
    assert free(work("10:00", "14:00"), now=t("11:00")) == ["12:00", "12:30", "13:00"]


def test_past_day_has_no_slots() -> None:
    assert free(work("10:00", "14:00"), now=t("09:00", DAY + timedelta(days=1))) == []


def test_day_off_has_no_slots() -> None:
    assert free(None) == []


def test_slots_are_in_salon_timezone() -> None:
    first = master_free_starts(
        day=DAY,
        work_day=work("10:00", "12:00"),
        duration=HOUR,
        busy=[],
        now=DAY_BEFORE,
        rules=RULES,
        tz=TZ,
    )[0]
    assert first.astimezone(UTC).hour == 7  # 10:00 Moscow = 07:00 UTC


def test_now_in_other_timezone_is_handled() -> None:
    now_utc = t("11:00").astimezone(UTC)  # same moment, different tz
    assert free(work("10:00", "14:00"), now=now_utc) == ["12:00", "12:30", "13:00"]


def _master(master_id: str, start: str, end: str) -> Master:
    return Master.model_validate(
        {
            "id": master_id,
            "name": master_id,
            "specialization": "",
            "services": ["x"],
            "schedule": {"tue": {"start": start, "end": end}},
        }
    )


def test_any_master_is_the_union_of_masters() -> None:
    masters = [_master("a", "10:00", "12:00"), _master("b", "11:00", "13:00")]
    busy = {"a": [Interval(t("10:00"), t("11:00"))]}
    result = free_starts_by_master(
        day=DAY, masters=masters, duration=HOUR, busy=busy, now=DAY_BEFORE, rules=RULES, tz=TZ
    )
    assert {k.strftime("%H:%M"): v for k, v in result.items()} == {
        "11:00": ["a", "b"],
        "11:30": ["b"],
        "12:00": ["b"],
    }
    assert list(result) == sorted(result)


def test_pick_master_prefers_fewest_bookings() -> None:
    assert pick_master(["a", "b"], {"a": 3, "b": 1}) == "b"


def test_pick_master_tie_uses_config_order() -> None:
    assert pick_master(["a", "b"], {}) == "a"
    assert pick_master(["b", "a"], {"a": 1, "b": 1}) == "b"


def test_nearest_starts() -> None:
    starts = [t("10:00"), t("12:00"), t("13:00"), t("17:00"), t("09:00", DAY + timedelta(days=1))]
    assert times(nearest_starts(starts, t("12:30"), 3)) == ["10:00", "12:00", "13:00"]


def test_horizon_starts_today() -> None:
    days = horizon_days(DAY, 14)
    assert days[0] == DAY
    assert len(days) == 14
    assert days[-1] == DAY + timedelta(days=13)
