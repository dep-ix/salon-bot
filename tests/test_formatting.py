from __future__ import annotations

from datetime import date, time

import pytest

from bot.config import TimeRange, Weekday
from bot.utils.formatting import (
    NBSP,
    capitalize_first,
    format_date_long,
    format_date_short,
    format_duration,
    format_opening_hours,
    format_price,
    format_time,
)


def _plain(text: str) -> str:
    return text.replace(NBSP, " ")


@pytest.mark.parametrize(
    ("amount", "expected"),
    [(0, "0 ₽"), (900, "900 ₽"), (2800, "2 800 ₽"), (15000, "15 000 ₽"), (1250000, "1 250 000 ₽")],
)
def test_format_price(amount: int, expected: str) -> None:
    assert _plain(format_price(amount, "₽")) == expected


def test_format_price_from_and_other_currency() -> None:
    assert _plain(format_price(6500, "₽", price_from=True)) == "от 6 500 ₽"
    assert _plain(format_price(15000, "₸")) == "15 000 ₸"


def test_price_does_not_break_across_lines() -> None:
    assert " " not in format_price(15000, "₽", price_from=True)


def test_format_time() -> None:
    assert format_time(time(14, 0)) == "14:00"
    assert format_time(time(9, 5)) == "09:05"


def test_format_date_long() -> None:
    assert format_date_long(date(2025, 12, 15)) == "понедельник, 15 декабря"
    assert format_date_long(date(2026, 3, 1)) == "воскресенье, 1 марта"
    assert capitalize_first(format_date_long(date(2026, 3, 1))) == "Воскресенье, 1 марта"


def test_format_date_short() -> None:
    assert format_date_short(date(2025, 12, 15)) == "Пн 15.12"
    assert format_date_short(date(2026, 1, 3)) == "Сб 03.01"


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(45, "45 мин"), (60, "1 ч"), (90, "1 ч 30 мин"), (150, "2 ч 30 мин")],
)
def test_format_duration(minutes: int, expected: str) -> None:
    assert _plain(format_duration(minutes)) == expected


def _hours(start: str, end: str) -> TimeRange:
    return TimeRange.model_validate({"start": start, "end": end})


def test_opening_hours_grouped() -> None:
    regular = _hours("10:00", "20:00")
    hours: dict[Weekday, TimeRange | None] = {
        day: regular for day in Weekday if day is not Weekday.SUN
    }
    hours[Weekday.SUN] = None
    assert format_opening_hours(hours) == ["пн-сб: с 10:00 до 20:00", "вс: выходной"]


def test_opening_hours_mixed_days() -> None:
    hours: dict[Weekday, TimeRange | None] = {
        Weekday.MON: _hours("10:00", "20:00"),
        Weekday.TUE: _hours("10:00", "20:00"),
        Weekday.WED: _hours("12:00", "18:00"),
        Weekday.THU: _hours("10:00", "20:00"),
    }
    assert format_opening_hours(hours) == [
        "пн-вт: с 10:00 до 20:00",
        "ср: с 12:00 до 18:00",
        "чт: с 10:00 до 20:00",
        "пт-вс: выходной",
    ]
