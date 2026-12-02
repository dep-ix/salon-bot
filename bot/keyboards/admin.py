"""Keyboards of the admin panel: schedule, visit outcome, closing time (stateless)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import texts
from bot.config import Master
from bot.db.models import BlockedTime, Booking, BookingStatus
from bot.keyboards.layout import fit_words
from bot.services.stats import DEFAULT_STATS_DAYS, STATS_PERIODS
from bot.utils.formatting import format_date_short, format_time
from bot.views.stats import days_label

DAY_COLUMNS = 3
TIME_COLUMNS = 4
DAY_FORMAT = "%Y%m%d"
TIME_FORMAT = "%H%M"

OUTCOME_MARKS = {
    BookingStatus.ATTENDED: texts.OUTCOME_MARK_ATTENDED,
    BookingStatus.NO_SHOW: texts.OUTCOME_MARK_NO_SHOW,
}


class PanelAction(StrEnum):
    PANEL = "panel"
    SCHEDULE = "sch"
    DAY = "day"
    PICK_DAY = "pick"
    OUTCOME = "out"  # item: booking id
    ATTENDED = "yes"
    NO_SHOW = "no"
    BLOCK = "blk"
    BLOCK_MASTER = "bm"
    BLOCK_DAY = "bd"
    BLOCK_DAY_OFF = "bdx"
    BLOCK_START = "bs"
    BLOCK_END = "be"
    BLOCK_CHECK = "bc"
    BLOCK_SAVE = "bsv"
    BLOCK_CANCEL = "bcn"  # item: block id
    BLOCK_REOPEN = "bro"  # item: block id
    STATS = "st"  # item: period length in days


class AdminCallback(CallbackData, prefix="ap"):
    action: PanelAction
    day: str = ""  # YYYYMMDD
    master: str = ""
    start: str = ""  # HHMM; empty start and end = the whole day
    end: str = ""
    item: int = 0


def day_value(day: date) -> str:
    return day.strftime(DAY_FORMAT)


def parse_day(value: str) -> date:
    return datetime.strptime(value, DAY_FORMAT).date()


def time_value(moment: time) -> str:
    return moment.strftime(TIME_FORMAT)


def parse_time(value: str) -> time | None:
    return datetime.strptime(value, TIME_FORMAT).time() if value else None


def _button(text: str, action: PanelAction, **values: str | int) -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=text, callback_data=AdminCallback(action=action, **values).pack()
    )


def _rows(buttons: Sequence[InlineKeyboardButton], columns: int) -> list[list[InlineKeyboardButton]]:
    return [list(buttons[i : i + columns]) for i in range(0, len(buttons), columns)]


def _markup(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def panel_keyboard() -> InlineKeyboardMarkup:
    return _markup(
        [_button(texts.BTN_SCHEDULE, PanelAction.SCHEDULE)],
        [_button(texts.BTN_STATS, PanelAction.STATS, item=DEFAULT_STATS_DAYS)],
        [_button(texts.BTN_BLOCK_TIME, PanelAction.BLOCK)],
    )


def stats_switch_days(current: int) -> int:
    """The other period: 7 days <-> 30 days."""
    return next((days for days in STATS_PERIODS if days != current), current)


def stats_keyboard(current_days: int) -> InlineKeyboardMarkup:
    other = stats_switch_days(current_days)
    return _markup(
        [_button(texts.BTN_STATS_PERIOD.format(days=days_label(other)), PanelAction.STATS, item=other)],
        [_button(texts.BTN_BACK, PanelAction.PANEL)],
    )


# --- schedule ---


def schedule_keyboard(today: date) -> InlineKeyboardMarkup:
    days = [
        (texts.BTN_YESTERDAY, today.fromordinal(today.toordinal() - 1)),
        (texts.BTN_TODAY, today),
        (texts.BTN_TOMORROW, today.fromordinal(today.toordinal() + 1)),
    ]
    return _markup(
        [_button(label, PanelAction.DAY, day=day_value(day)) for label, day in days],
        [_button(texts.BTN_OTHER_DAY, PanelAction.PICK_DAY)],
        [_button(texts.BTN_BACK, PanelAction.PANEL)],
    )


def pick_day_keyboard(days: Sequence[date]) -> InlineKeyboardMarkup:
    buttons = [_button(format_date_short(d), PanelAction.DAY, day=day_value(d)) for d in days]
    return _markup(*_rows(buttons, DAY_COLUMNS), [_button(texts.BTN_BACK, PanelAction.SCHEDULE)])


def day_keyboard(day: date, to_mark: Sequence[Booking], tz: ZoneInfo) -> InlineKeyboardMarkup:
    """One button per visit that has started: it opens «Пришёл / Не пришёл»."""
    rows = []
    for booking in to_mark:
        prefix = texts.OUTCOME_BUTTON.format(
            mark=OUTCOME_MARKS.get(booking.status, texts.OUTCOME_MARK_NONE),
            time=format_time(booking.starts_at.astimezone(tz).time()),
            client="",
        )
        label = fit_words(prefix, booking.client_name)
        rows.append([_button(label, PanelAction.OUTCOME, day=day_value(day), item=booking.id)])
    rows.append([_button(texts.BTN_BACK, PanelAction.SCHEDULE)])
    return _markup(*rows)


def outcome_keyboard(day: date, booking_id: int) -> InlineKeyboardMarkup:
    values: dict[str, str | int] = {"day": day_value(day), "item": booking_id}
    return _markup(
        [
            _button(texts.BTN_ATTENDED, PanelAction.ATTENDED, **values),
            _button(texts.BTN_NO_SHOW, PanelAction.NO_SHOW, **values),
        ],
        [_button(texts.BTN_BACK, PanelAction.DAY, day=day_value(day))],
    )


# --- closing time ---


def block_menu_keyboard(
    masters: Sequence[Master], blocks: Sequence[tuple[BlockedTime, str]]
) -> InlineKeyboardMarkup:
    """Masters to close time for, and a «Открыть» button per closed period."""
    rows = [[_button(m.name, PanelAction.BLOCK_MASTER, master=m.id)] for m in masters]
    rows += [[_button(label, PanelAction.BLOCK_REOPEN, item=block.id)] for block, label in blocks]
    rows.append([_button(texts.BTN_BACK, PanelAction.PANEL)])
    return _markup(*rows)


def block_days_keyboard(master_id: str, days: Sequence[tuple[date, bool]]) -> InlineKeyboardMarkup:
    buttons = [
        _button(format_date_short(day), PanelAction.BLOCK_DAY, master=master_id, day=day_value(day))
        if works
        else _button(
            f"{format_date_short(day)} {texts.DATE_UNAVAILABLE_MARK}", PanelAction.BLOCK_DAY_OFF
        )
        for day, works in days
    ]
    return _markup(*_rows(buttons, DAY_COLUMNS), [_button(texts.BTN_BACK, PanelAction.BLOCK)])


def block_kind_keyboard(master_id: str, day: date) -> InlineKeyboardMarkup:
    values: dict[str, str | int] = {"master": master_id, "day": day_value(day)}
    return _markup(
        [
            _button(texts.BTN_WHOLE_DAY, PanelAction.BLOCK_CHECK, **values),
            _button(texts.BTN_PART_OF_DAY, PanelAction.BLOCK_START, **values),
        ],
        [_button(texts.BTN_BACK, PanelAction.BLOCK_MASTER, master=master_id)],
    )


def block_times_keyboard(
    master_id: str, day: date, times: Sequence[time], start: time | None
) -> InlineKeyboardMarkup:
    """Start times (start is None), then end times."""
    values: dict[str, str | int] = {"master": master_id, "day": day_value(day)}
    if start is None:
        buttons = [
            _button(format_time(t), PanelAction.BLOCK_END, **values, start=time_value(t)) for t in times
        ]
        back = _button(texts.BTN_BACK, PanelAction.BLOCK_DAY, **values)
    else:
        buttons = [
            _button(
                format_time(t), PanelAction.BLOCK_CHECK, **values, start=time_value(start), end=time_value(t)
            )
            for t in times
        ]
        back = _button(texts.BTN_BACK, PanelAction.BLOCK_START, **values)
    return _markup(*_rows(buttons, TIME_COLUMNS), [back])


def block_confirm_keyboard(callback: AdminCallback) -> InlineKeyboardMarkup:
    values: dict[str, str | int] = {
        "master": callback.master,
        "day": callback.day,
        "start": callback.start,
        "end": callback.end,
    }
    back_action = PanelAction.BLOCK_END if callback.start else PanelAction.BLOCK_DAY
    back_values = dict(values, end="") if callback.start else {"master": callback.master, "day": callback.day}
    return _markup(
        [_button(texts.BTN_BLOCK_CONFIRM, PanelAction.BLOCK_SAVE, **values)],
        [_button(texts.BTN_BACK, back_action, **back_values)],
    )


def block_saved_keyboard(block_id: int, *, has_bookings: bool) -> InlineKeyboardMarkup:
    rows = []
    if has_bookings:
        rows.append([_button(texts.BTN_CANCEL_AND_NOTIFY, PanelAction.BLOCK_CANCEL, item=block_id)])
        rows.append([_button(texts.BTN_KEEP_BOOKINGS, PanelAction.BLOCK)])
    else:
        rows.append([_button(texts.BTN_BACK, PanelAction.BLOCK)])
    return _markup(*rows)


def back_keyboard(action: PanelAction) -> InlineKeyboardMarkup:
    return _markup([_button(texts.BTN_BACK, action)])
