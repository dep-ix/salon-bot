"""Texts of «Мои записи», moving, cancelling and reminders (client side)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from html import escape

from bot import texts
from bot.config import AppConfig
from bot.db.models import Booking, BookingStatus
from bot.services.booking import Moved
from bot.utils.formatting import capitalize_first, format_date_long, format_price, format_time, plural


def _local(moment: datetime, config: AppConfig) -> datetime:
    return moment.astimezone(config.locale.tz)


def _when(moment: datetime, config: AppConfig) -> dict[str, str]:
    local = _local(moment, config)
    return {"date": format_date_long(local.date()), "time": format_time(local.time())}


def summary_line(booking: Booking) -> str:
    """«Маникюр с покрытием, мастер Дина»."""
    return texts.BOOKING_SUMMARY_LINE.format(
        service=escape(booking.service_name), master=escape(booking.master_name)
    )


def my_list_text(bookings: Sequence[Booking]) -> str:
    return "\n\n".join([texts.MY_TITLE, texts.MY_LIST_HINT if bookings else texts.MY_EMPTY])


def too_late_text(config: AppConfig) -> str:
    hours = config.booking.cancel_deadline_hours
    return texts.MY_TOO_LATE.format(
        hours=f"{hours} {plural(hours, texts.HOURS_FORMS)}", phone=escape(config.salon.phone)
    )


def my_card_text(booking: Booking, config: AppConfig, *, can_change: bool) -> str:
    when = _when(booking.starts_at, config)
    status = (
        texts.MY_STATUS_CONFIRMED
        if booking.status is BookingStatus.CONFIRMED
        else texts.MY_STATUS_NEW
    )
    card = "\n".join(
        [
            texts.SUMMARY_SERVICE.format(name=escape(booking.service_name)),
            texts.SUMMARY_MASTER.format(name=escape(booking.master_name)),
            texts.SUMMARY_DATE.format(date=when["date"]),
            texts.SUMMARY_TIME.format(time=when["time"]),
            texts.BOOKING_PRICE.format(
                price=format_price(booking.price, config.locale.currency, price_from=booking.price_from)
            ),
            texts.BOOKING_ADDRESS.format(address=escape(config.salon.address)),
            texts.MY_STATUS_LINE.format(status=status),
        ]
    )
    blocks = [texts.MY_CARD_TITLE.format(id=booking.id), card]
    if not can_change:
        blocks.append(too_late_text(config))
    return "\n\n".join(blocks)


def _move_header(booking: Booking, config: AppConfig) -> str:
    current = texts.MOVE_CURRENT.format(**_when(booking.starts_at, config))
    return "\n\n".join([texts.MOVE_TITLE.format(id=booking.id), f"{summary_line(booking)}\n{current}"])


def move_dates_text(booking: Booking, config: AppConfig) -> str:
    return "\n\n".join([_move_header(booking, config), texts.MOVE_STEP_DATE])


def move_times_text(booking: Booking, config: AppConfig, day: date, *, has_times: bool) -> str:
    chosen = texts.SUMMARY_DATE.format(date=format_date_long(day))
    prompt = texts.MOVE_STEP_TIME if has_times else texts.MOVE_NO_TIMES
    return "\n\n".join([_move_header(booking, config), chosen, prompt])


def move_confirm_text(booking: Booking, config: AppConfig, new_start: datetime) -> str:
    lines = [
        texts.MOVE_WAS.format(**_when(booking.starts_at, config)),
        texts.MOVE_WILL_BE.format(**_when(new_start, config)),
    ]
    return "\n\n".join(
        [texts.MOVE_TITLE.format(id=booking.id), summary_line(booking), "\n".join(lines), texts.MOVE_CONFIRM]
    )


def moved_text(moved: Moved, config: AppConfig) -> str:
    lines = [
        texts.MOVE_WAS.format(**_when(moved.old_starts_at, config)),
        texts.MOVE_NOW.format(**_when(moved.booking.starts_at, config)),
    ]
    return "\n\n".join(
        [texts.MOVE_DONE_TITLE, summary_line(moved.booking), "\n".join(lines), texts.MOVE_DONE_NOTE]
    )


def cancel_confirm_text(booking: Booking, config: AppConfig) -> str:
    when = capitalize_first(texts.CLIENT_WHEN.format(**_when(booking.starts_at, config)))
    return "\n\n".join(
        [texts.MY_CARD_TITLE.format(id=booking.id), f"{summary_line(booking)}\n{when}", texts.CANCEL_CONFIRM]
    )


def cancelled_text(booking: Booking, config: AppConfig) -> str:
    when = capitalize_first(texts.CLIENT_WHEN.format(**_when(booking.starts_at, config)))
    return "\n\n".join([texts.CANCEL_DONE_TITLE, f"{summary_line(booking)}\n{when}", texts.CANCEL_DONE_NOTE])


# --- reminders ---


def _relative_day(day: date, today: date) -> str:
    if day == today:
        return texts.REMINDER_TODAY
    if (day - today).days == 1:
        return texts.REMINDER_TOMORROW
    return capitalize_first(format_date_long(day))


def reminder_text(booking: Booking, config: AppConfig, *, today: date, call_us: bool) -> str:
    start = _local(booking.starts_at, config)
    when = texts.REMINDER_WHEN.format(
        day=_relative_day(start.date(), today), time=format_time(start.time())
    )
    body = "\n".join(
        [when, summary_line(booking), texts.REMINDER_ADDRESS.format(address=escape(config.salon.address))]
    )
    blocks = [texts.REMINDER_TITLE, body]
    if call_us:
        blocks.append(texts.REMINDER_CALL_US.format(phone=escape(config.salon.phone)))
    return "\n\n".join(blocks)


def reminder_answered_text(original: str) -> str:
    return f"{original}\n\n{texts.REMINDER_THANKS}"
