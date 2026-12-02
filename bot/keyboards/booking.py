"""Keyboards of the booking flow and the admin booking card."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot import texts
from bot.config import Category, Master, Service
from bot.keyboards.main_menu import MenuAction, MenuCallback
from bot.services.booking import DayAvailability, DayStatus
from bot.services.draft import ANY_MASTER
from bot.utils.formatting import format_date_short, format_time

CATEGORY_COLUMNS = 2
DATE_COLUMNS = 3
TIME_COLUMNS = 4  # free slots in a grid, 4 per row
SLOT_VALUE_FORMAT = "%Y%m%d%H%M"
TIME_VALUE_FORMAT = "%H%M"


class Step(StrEnum):
    MENU = "menu"  # leaves the flow (Back on the first step)
    CATEGORY = "category"
    SERVICE = "service"
    MASTER = "master"
    DATE = "date"
    TIME = "time"
    CONTACT = "contact"
    NAME = "name"
    PHONE = "phone"
    CONFIRM = "confirm"
    SLOT_TAKEN = "taken"


class BookingAction(StrEnum):
    CATEGORY = "cat"
    SERVICE = "svc"
    MASTER = "mst"
    DATE = "day"
    DAY_UNAVAILABLE = "dayx"
    TIME = "time"
    USE_CONTACT = "yes"
    CHANGE_CONTACT = "chg"
    PROFILE_NAME = "pname"
    CONFIRM = "ok"
    EDIT = "edit"
    ALTERNATIVE = "alt"
    BACK = "back"
    CANCEL = "cancel"


class BookingCallback(CallbackData, prefix="bk"):
    action: BookingAction
    value: str = ""


class AdminAction(StrEnum):
    CONFIRM = "ok"
    REJECT = "no"


class AdminBookingCallback(CallbackData, prefix="adm"):
    action: AdminAction
    booking_id: int


class DemoCardCallback(CallbackData, prefix="dmc"):
    """✅/❌ on the admin card copy a demo visitor gets for their own booking."""

    action: AdminAction
    booking_id: int


def _button(text: str, action: BookingAction, value: str = "") -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=text, callback_data=BookingCallback(action=action, value=value).pack()
    )


def _nav_row(back_to: Step | None) -> list[InlineKeyboardButton]:
    row = [_button(texts.BTN_CANCEL, BookingAction.CANCEL)]
    if back_to is not None:
        row.insert(0, _button(texts.BTN_BACK, BookingAction.BACK, back_to))
    return row


def _grid(
    buttons: Sequence[InlineKeyboardButton], columns: int, back_to: Step | None
) -> InlineKeyboardMarkup:
    rows = [list(buttons[i : i + columns]) for i in range(0, len(buttons), columns)]
    rows.append(_nav_row(back_to))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def categories_keyboard(categories: Sequence[Category]) -> InlineKeyboardMarkup:
    buttons = [
        _button(f"{c.emoji} {c.title}", BookingAction.CATEGORY, c.id) for c in categories
    ]
    return _grid(buttons, CATEGORY_COLUMNS, Step.MENU)


def services_keyboard(services: Sequence[Service]) -> InlineKeyboardMarkup:
    buttons = [_button(s.name, BookingAction.SERVICE, s.id) for s in services]
    return _grid(buttons, 1, Step.CATEGORY)


def masters_keyboard(masters: Sequence[Master]) -> InlineKeyboardMarkup:
    buttons = [_button(texts.BTN_ANY_MASTER, BookingAction.MASTER, ANY_MASTER)]
    buttons += [_button(m.name, BookingAction.MASTER, m.id) for m in masters]
    return _grid(buttons, 1, Step.SERVICE)


def dates_keyboard(days: Sequence[DayAvailability]) -> InlineKeyboardMarkup:
    buttons = []
    for item in days:
        label = format_date_short(item.day)
        if item.status is DayStatus.AVAILABLE:
            buttons.append(_button(label, BookingAction.DATE, item.day.isoformat()))
        else:
            buttons.append(
                _button(
                    f"{label} {texts.DATE_UNAVAILABLE_MARK}",
                    BookingAction.DAY_UNAVAILABLE,
                    item.status.value,
                )
            )
    return _grid(buttons, DATE_COLUMNS, Step.MASTER)


def times_keyboard(starts: Sequence[datetime]) -> InlineKeyboardMarkup:
    buttons = [
        _button(format_time(s.timetz()), BookingAction.TIME, s.strftime(TIME_VALUE_FORMAT))
        for s in starts
    ]
    return _grid(buttons, TIME_COLUMNS, Step.DATE)


def contact_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        _button(texts.BTN_YES, BookingAction.USE_CONTACT),
        _button(texts.BTN_CHANGE_CONTACT, BookingAction.CHANGE_CONTACT),
    ]
    return _grid(buttons, 2, Step.TIME)


def name_keyboard(profile_name: str | None, back_to: Step) -> InlineKeyboardMarkup:
    buttons = [_button(profile_name, BookingAction.PROFILE_NAME)] if profile_name else []
    return _grid(buttons, 1, back_to)


def phone_keyboard() -> InlineKeyboardMarkup:
    return _grid([], 1, Step.NAME)


def phone_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=texts.BTN_SEND_PHONE, request_contact=True)]],
        resize_keyboard=True,
        input_field_placeholder=texts.PHONE_PLACEHOLDER,
    )


def confirm_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        _button(texts.BTN_CONFIRM, BookingAction.CONFIRM),
        _button(texts.BTN_EDIT, BookingAction.EDIT),
    ]
    return _grid(buttons, 2, Step.CONTACT)


def slot_taken_keyboard(alternatives: Sequence[datetime]) -> InlineKeyboardMarkup:
    buttons = [
        _button(
            texts.ALT_SLOT_BUTTON.format(
                date=format_date_short(s.date()), time=format_time(s.timetz())
            ),
            BookingAction.ALTERNATIVE,
            s.strftime(SLOT_VALUE_FORMAT),
        )
        for s in alternatives
    ]
    buttons.append(_button(texts.BTN_OTHER_DATE, BookingAction.BACK, Step.DATE))
    return _grid(buttons, 1, None)


def created_keyboard() -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(
        text=texts.BTN_TO_MENU, callback_data=MenuCallback(action=MenuAction.HOME).pack()
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def book_again_keyboard() -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(
        text=texts.BTN_BOOK, callback_data=MenuCallback(action=MenuAction.BOOK).pack()
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def admin_card_keyboard(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=texts.BTN_ADMIN_CONFIRM,
        callback_data=AdminBookingCallback(action=AdminAction.CONFIRM, booking_id=booking_id),
    )
    builder.button(
        text=texts.BTN_ADMIN_REJECT,
        callback_data=AdminBookingCallback(action=AdminAction.REJECT, booking_id=booking_id),
    )
    return builder.as_markup()


def demo_card_keyboard(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=texts.BTN_ADMIN_CONFIRM,
        callback_data=DemoCardCallback(action=AdminAction.CONFIRM, booking_id=booking_id),
    )
    builder.button(
        text=texts.BTN_ADMIN_REJECT,
        callback_data=DemoCardCallback(action=AdminAction.REJECT, booking_id=booking_id),
    )
    return builder.as_markup()


def parse_slot_value(value: str) -> datetime:
    """Naive local datetime from an ALTERNATIVE button value."""
    return datetime.strptime(value, SLOT_VALUE_FORMAT)


def parse_day_value(value: str) -> date:
    return date.fromisoformat(value)
