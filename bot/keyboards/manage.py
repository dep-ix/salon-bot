"""Keyboards of «Мои записи» and reminders.

Stateless: every button carries the booking № (and the chosen day/time), and every
handler re-checks it in the database. Old messages and reminders keep working.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import texts
from bot.db.models import Booking
from bot.keyboards.main_menu import MenuAction, MenuCallback
from bot.keyboards.demo_show import demo_show_rows
from bot.keyboards.layout import fit_words
from bot.services.booking import DayAvailability, DayStatus
from bot.utils.formatting import format_date_short, format_time

DATE_COLUMNS = 3
TIME_COLUMNS = 4
DAY_FORMAT = "%Y%m%d"
SLOT_FORMAT = "%Y%m%d%H%M"


class MyAction(StrEnum):
    LIST = "list"
    OPEN = "open"
    MOVE = "mv"  # choose a new date
    MOVE_DAY = "mvd"  # value: day -> choose a time
    MOVE_DAY_UNAVAILABLE = "mvx"  # value: DayStatus
    MOVE_TIME = "mvt"  # value: slot -> confirm screen
    MOVE_OK = "mvok"  # value: slot
    CANCEL = "cn"
    CANCEL_OK = "cnok"


class MyCallback(CallbackData, prefix="my"):
    action: MyAction
    booking_id: int = 0
    value: str = ""


class ReminderCallback(CallbackData, prefix="rm"):
    booking_id: int


def _button(text: str, action: MyAction, booking_id: int = 0, value: str = "") -> InlineKeyboardButton:
    data = MyCallback(action=action, booking_id=booking_id, value=value).pack()
    return InlineKeyboardButton(text=text, callback_data=data)


def _menu_button(text: str, action: MenuAction) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=MenuCallback(action=action).pack())


def _rows(buttons: Sequence[InlineKeyboardButton], columns: int) -> list[list[InlineKeyboardButton]]:
    return [list(buttons[i : i + columns]) for i in range(0, len(buttons), columns)]


def format_day_value(day: date) -> str:
    return day.strftime(DAY_FORMAT)


def parse_day_value(value: str) -> date:
    return datetime.strptime(value, DAY_FORMAT).date()


def format_slot_value(moment: datetime) -> str:
    return moment.strftime(SLOT_FORMAT)


def parse_slot_value(value: str, tz: ZoneInfo) -> datetime:
    return datetime.strptime(value, SLOT_FORMAT).replace(tzinfo=tz)


def my_list_keyboard(bookings: Sequence[Booking], tz: ZoneInfo) -> InlineKeyboardMarkup:
    rows = []
    for booking in bookings:
        start = booking.starts_at.astimezone(tz)
        prefix = texts.MY_BOOKING_BUTTON.format(
            date=format_date_short(start.date()), time=format_time(start.time()), service=""
        )
        label = fit_words(prefix, booking.service_name)  # the full name is in the message
        rows.append([_button(label, MyAction.OPEN, booking.id)])
    rows.append([_menu_button(texts.BTN_BOOK, MenuAction.BOOK)])
    rows.append([_menu_button(texts.BTN_BACK, MenuAction.HOME)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def my_card_keyboard(booking_id: int, *, can_change: bool, demo: bool = False) -> InlineKeyboardMarkup:
    rows = []
    if can_change:
        rows.append(
            [
                _button(texts.BTN_MOVE, MyAction.MOVE, booking_id),
                _button(texts.BTN_CANCEL_BOOKING, MyAction.CANCEL, booking_id),
            ]
        )
    if demo:  # for every user in DEMO_MODE, admins included
        rows.extend(demo_show_rows(booking_id))
    rows.append([_button(texts.BTN_BACK, MyAction.LIST)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def move_dates_keyboard(booking_id: int, days: Sequence[DayAvailability]) -> InlineKeyboardMarkup:
    buttons = []
    for item in days:
        label = format_date_short(item.day)
        if item.status is DayStatus.AVAILABLE:
            buttons.append(_button(label, MyAction.MOVE_DAY, booking_id, format_day_value(item.day)))
        else:
            buttons.append(
                _button(
                    f"{label} {texts.DATE_UNAVAILABLE_MARK}",
                    MyAction.MOVE_DAY_UNAVAILABLE,
                    booking_id,
                    item.status.value,
                )
            )
    rows = _rows(buttons, DATE_COLUMNS)
    rows.append([_button(texts.BTN_BACK, MyAction.OPEN, booking_id)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def move_times_keyboard(booking_id: int, starts: Sequence[datetime]) -> InlineKeyboardMarkup:
    buttons = [
        _button(format_time(s.timetz()), MyAction.MOVE_TIME, booking_id, format_slot_value(s))
        for s in starts
    ]
    rows = _rows(buttons, TIME_COLUMNS)
    rows.append([_button(texts.BTN_BACK, MyAction.MOVE, booking_id)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def move_confirm_keyboard(booking_id: int, new_start: datetime) -> InlineKeyboardMarkup:
    day = format_day_value(new_start.date())
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_button(texts.BTN_MOVE_CONFIRM, MyAction.MOVE_OK, booking_id, format_slot_value(new_start))],
            [_button(texts.BTN_BACK, MyAction.MOVE_DAY, booking_id, day)],
        ]
    )


def moved_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_button(texts.BTN_MY_BOOKINGS_LIST, MyAction.LIST)],
            [_menu_button(texts.BTN_TO_MENU, MenuAction.HOME)],
        ]
    )


def cancel_confirm_keyboard(booking_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_button(texts.BTN_CANCEL_CONFIRM, MyAction.CANCEL_OK, booking_id)],
            [_button(texts.BTN_BACK, MyAction.OPEN, booking_id)],
        ]
    )


def cancelled_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_menu_button(texts.BTN_BOOK, MenuAction.BOOK)],
            [_menu_button(texts.BTN_TO_MENU, MenuAction.HOME)],
        ]
    )


def reminder_keyboard(booking_id: int, *, with_changes: bool) -> InlineKeyboardMarkup:
    """24 h: «Приду», «Перенести», «Отменить»; 2 h: only «Приду»."""
    rows = [
        [
            InlineKeyboardButton(
                text=texts.BTN_WILL_COME,
                callback_data=ReminderCallback(booking_id=booking_id).pack(),
            )
        ]
    ]
    if with_changes:
        rows.append(
            [
                _button(texts.BTN_MOVE, MyAction.MOVE, booking_id),
                _button(texts.BTN_CANCEL_BOOKING, MyAction.CANCEL, booking_id),
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)
