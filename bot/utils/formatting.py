"""Russian formatting for prices, dates, times and durations."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, time

from bot import texts
from bot.config import TimeRange, Weekday

NBSP = " "  # keeps "15 000 ₽" on one line
MINUTES_PER_HOUR = 60
PLURAL_ELEVEN = 11
PLURAL_TEENS_FIRST, PLURAL_TEENS_LAST = 12, 14


def format_price(amount: int, currency: str, *, price_from: bool = False) -> str:
    """15000 -> «15 000 ₽»; with price_from -> «от 15 000 ₽»."""
    grouped = f"{amount:,}".replace(",", NBSP)
    price = f"{grouped}{NBSP}{currency}"
    return f"{texts.PRICE_FROM}{NBSP}{price}" if price_from else price


def format_time(value: time) -> str:
    """time(9, 5) -> «09:05»."""
    return value.strftime("%H:%M")


def format_date_long(value: date) -> str:
    """«понедельник, 15 декабря»."""
    weekday = texts.WEEKDAYS_FULL[value.weekday()]
    return f"{weekday}, {format_date_day_month(value)}"


def capitalize_first(text: str) -> str:
    """«вторник, 8 декабря» -> «Вторник, 8 декабря» (a date at the start of a line)."""
    return text[:1].upper() + text[1:]


def format_date_day_month(value: date) -> str:
    """«2 декабря»."""
    return f"{value.day} {texts.MONTHS_GENITIVE[value.month - 1]}"


def format_decimal(value: float) -> str:
    """4.75 -> «4,8» (one digit after the Russian decimal comma)."""
    return f"{value:.1f}".replace(".", ",")


def format_date_short(value: date) -> str:
    """«Пн 15.12», used on date buttons."""
    weekday = texts.WEEKDAYS_SHORT[value.weekday()]
    return f"{weekday} {value:%d.%m}"


def format_duration(minutes: int) -> str:
    """45 -> «45 мин», 60 -> «1 ч», 150 -> «2 ч 30 мин»."""
    hours, rest = divmod(minutes, MINUTES_PER_HOUR)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours}{NBSP}{texts.HOURS_SHORT}")
    if rest or not hours:
        parts.append(f"{rest}{NBSP}{texts.MINUTES_SHORT}")
    return " ".join(parts)


def plural(count: int, forms: tuple[str, str, str]) -> str:
    """Russian plural: plural(2, ("час", "часа", "часов")) -> «часа»."""
    tens, ones = count % 100, count % 10
    if ones == 1 and tens != PLURAL_ELEVEN:
        return forms[0]
    if 2 <= ones <= 4 and not PLURAL_TEENS_FIRST <= tens <= PLURAL_TEENS_LAST:
        return forms[1]
    return forms[2]


def format_time_range(value: TimeRange) -> str:
    """«с 10:00 до 20:00»."""
    return texts.TIME_RANGE.format(start=format_time(value.start), end=format_time(value.end))


def format_opening_hours(hours: Mapping[Weekday, TimeRange | None]) -> list[str]:
    """Groups consecutive days with equal hours: [«пн-сб: с 10:00 до 20:00», «вс: выходной»]."""
    groups: list[tuple[int, int, TimeRange | None]] = []
    for index, day in enumerate(Weekday):
        current = hours.get(day)
        if groups and groups[-1][2] == current:
            first, _, _ = groups[-1]
            groups[-1] = (first, index, current)
        else:
            groups.append((index, index, current))
    return [_format_hours_group(first, last, value) for first, last, value in groups]


def _format_hours_group(first: int, last: int, value: TimeRange | None) -> str:
    days = texts.WEEKDAYS_SHORT_LOWER[first]
    if last != first:
        days = f"{days}-{texts.WEEKDAYS_SHORT_LOWER[last]}"
    hours = format_time_range(value) if value is not None else texts.DAY_OFF
    return f"{days}: {hours}"
