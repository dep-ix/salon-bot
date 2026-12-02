"""Texts of the admin panel: schedule, visit outcome, closing time."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time
from html import escape

from bot import texts
from bot.config import AppConfig, Master
from bot.db.models import BlockedTime, Booking
from bot.services.admin import DaySchedule
from bot.services.slots import work_day_for
from bot.utils.contacts import format_phone
from bot.utils.formatting import (
    capitalize_first,
    format_date_long,
    format_date_short,
    format_time,
    format_time_range,
)


def _local(moment: datetime, config: AppConfig) -> datetime:
    return moment.astimezone(config.locale.tz)


def _time(moment: datetime, config: AppConfig) -> str:
    return format_time(_local(moment, config).time())


def panel_text() -> str:
    return texts.ADMIN_PANEL


def schedule_text() -> str:
    return f"{texts.SCHEDULE_TITLE}\n\n{texts.SCHEDULE_PICK}"


def booking_line(booking: Booking, config: AppConfig, template: str = texts.SCHEDULE_BOOKING) -> str:
    line = template.format(
        time=_time(booking.starts_at, config),
        client=escape(booking.client_name),
        service=escape(booking.service_name),
        status=texts.SCHEDULE_STATUSES.get(booking.status.value, ""),
    )
    if booking.client_confirmed_at is not None:
        line = f"{line} {texts.SCHEDULE_WILL_COME_MARK}"
    return line


def _block_line(block: BlockedTime, config: AppConfig, *, whole_day: bool) -> str:
    if whole_day:
        return texts.SCHEDULE_BLOCK_DAY
    return texts.SCHEDULE_BLOCK.format(start=_time(block.starts_at, config), end=_time(block.ends_at, config))


def _master_lines(
    master: Master, schedule: DaySchedule, config: AppConfig, whole_days: set[int]
) -> list[str] | None:
    bookings = [b for b in schedule.bookings if b.master_id == master.id]
    blocks = [b for b in schedule.blocks if b.master_id == master.id]
    works = work_day_for(master, schedule.day) is not None
    if not (works or bookings or blocks):
        return None
    items: list[tuple[datetime, str]] = [(b.starts_at, booking_line(b, config)) for b in bookings]
    items += [(b.starts_at, _block_line(b, config, whole_day=b.id in whole_days)) for b in blocks]
    lines = [line for _, line in sorted(items, key=lambda item: item[0])]
    if not lines:
        lines = [texts.SCHEDULE_FREE if works else texts.SCHEDULE_DAY_OFF]
    return [texts.SCHEDULE_MASTER.format(name=escape(master.name)), *lines]


def day_schedule_text(
    schedule: DaySchedule, config: AppConfig, whole_days: set[int], *, has_marks: bool
) -> str:
    blocks = [texts.SCHEDULE_DAY_TITLE.format(date=format_date_long(schedule.day))]
    for master in config.masters:
        lines = _master_lines(master, schedule, config, whole_days)
        if lines is not None:
            blocks.append("\n".join(lines))
    if any(b.client_confirmed_at is not None for b in schedule.bookings):
        blocks.append(texts.SCHEDULE_LEGEND)
    if has_marks:
        blocks.append(texts.SCHEDULE_MARK_HINT)
    return "\n\n".join(blocks)


def outcome_text(booking: Booking, config: AppConfig) -> str:
    start = _local(booking.starts_at, config)
    span = texts.TIME_RANGE.format(start=format_time(start.time()), end=_time(booking.ends_at, config))
    lines = [  # date and time first, like the admin card (Part 2: easy to scan)
        texts.OUTCOME_WHEN.format(date=capitalize_first(format_date_long(start.date())), time=span),
        texts.BOOKING_SUMMARY_LINE.format(
            service=escape(booking.service_name), master=escape(booking.master_name)
        ),
        texts.CLIENT_LINE.format(
            client=escape(booking.client_name), phone=format_phone(booking.client_phone)
        ),
        texts.MY_STATUS_LINE.format(status=texts.SCHEDULE_STATUSES.get(booking.status.value, "")),
    ]
    title = texts.OUTCOME_TITLE.format(id=booking.id)
    return "\n\n".join([title, "\n".join(lines), texts.OUTCOME_QUESTION])


# --- closing time ---


def block_period_text(block: BlockedTime, config: AppConfig, *, whole_day: bool) -> str:
    """«пт 05.12, с 14:00 до 16:00» or «пт 05.12, весь день»."""
    day = format_date_short(_local(block.starts_at, config).date()).lower()  # mid-line: «Дина: пт 05.12»
    if whole_day:
        return texts.CLIENT_WHEN.format(date=day, time=texts.BLOCK_WHOLE_DAY)
    span = texts.TIME_RANGE.format(start=_time(block.starts_at, config), end=_time(block.ends_at, config))
    return texts.CLIENT_WHEN.format(date=day, time=span)


def block_button_period(block: BlockedTime, config: AppConfig, *, whole_day: bool) -> str:
    """Short form for the 🔓 button: «пт 05.12, с 14:00» or «пт 05.12, весь день»."""
    day = format_date_short(_local(block.starts_at, config).date()).lower()
    start = texts.BLOCK_FROM.format(start=_time(block.starts_at, config))
    return texts.CLIENT_WHEN.format(date=day, time=texts.BLOCK_WHOLE_DAY if whole_day else start)


def block_menu_text(lines: Sequence[str]) -> str:
    listing = "\n".join([texts.BLOCK_LIST_TITLE, *lines]) if lines else texts.BLOCK_LIST_EMPTY
    return "\n\n".join([texts.BLOCK_TITLE, texts.BLOCK_INTRO, listing, texts.BLOCK_PICK_MASTER])


def _block_header(master: Master, day: date | None = None, period: str | None = None) -> str:
    lines = [texts.BLOCK_MASTER_LINE.format(name=escape(master.name))]
    if day is not None:
        lines.append(texts.BLOCK_DATE_LINE.format(date=format_date_long(day)))
        work_day = work_day_for(master, day)
        if work_day is not None and period is None:
            lines.append(texts.BLOCK_HOURS_LINE.format(hours=format_time_range(work_day)))
    if period is not None:
        lines.append(texts.BLOCK_TIME_LINE.format(time=period))
    return "\n\n".join([texts.BLOCK_TITLE, "\n".join(lines)])


def block_days_text(master: Master) -> str:
    return f"{_block_header(master)}\n\n{texts.BLOCK_PICK_DATE}"


def block_kind_text(master: Master, day: date) -> str:
    return f"{_block_header(master, day)}\n\n{texts.BLOCK_PICK_KIND}"


def block_times_text(master: Master, day: date, start: time | None) -> str:
    prompt = texts.BLOCK_PICK_START if start is None else texts.BLOCK_PICK_END
    period = None if start is None else texts.BLOCK_FROM.format(start=format_time(start))
    return f"{_block_header(master, day, period)}\n\n{prompt}"


def period_label(start: time | None, end: time | None) -> str:
    if start is None or end is None:
        return texts.BLOCK_WHOLE_DAY
    return texts.TIME_RANGE.format(start=format_time(start), end=format_time(end))


def _booking_lines(bookings: Sequence[Booking], config: AppConfig) -> str:
    return "\n".join(booking_line(b, config, texts.BLOCK_BOOKING_LINE) for b in bookings)


def block_confirm_text(
    master: Master, day: date, period: str, bookings: Sequence[Booking], config: AppConfig
) -> str:
    parts = [_block_header(master, day, period)]
    if bookings:
        parts += [f"{texts.BLOCK_HAS_BOOKINGS}\n{_booking_lines(bookings, config)}", texts.BLOCK_BOOKINGS_STAY]
    parts.append(texts.BLOCK_CONFIRM)
    return "\n\n".join(parts)


def block_saved_text(
    master: Master, day: date, period: str, bookings: Sequence[Booking], config: AppConfig
) -> str:
    header = _block_header(master, day, period).replace(texts.BLOCK_TITLE, texts.BLOCK_SAVED_TITLE)
    parts = [header]
    if bookings:
        parts += [f"{texts.BLOCK_STILL_BOOKED}\n{_booking_lines(bookings, config)}", texts.BLOCK_ASK_CANCEL]
    return "\n\n".join(parts)


def block_cancelled_text(count: int) -> str:
    return "\n\n".join([texts.BLOCK_SAVED_TITLE, texts.BLOCK_CANCELLED.format(count=count)])
