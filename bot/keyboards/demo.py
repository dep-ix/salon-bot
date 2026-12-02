"""Keyboards of the demo admin view (read-only: schedule and stats)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import texts
from bot.keyboards.admin import DAY_COLUMNS, day_value, stats_switch_days
from bot.keyboards.main_menu import MenuAction, MenuCallback
from bot.services.stats import DEFAULT_STATS_DAYS
from bot.utils.formatting import format_date_short
from bot.views.stats import days_label


class DemoAction(StrEnum):
    PANEL = "p"
    SCHEDULE = "s"
    PICK_DAY = "pick"
    DAY = "d"  # day: YYYYMMDD
    STATS = "st"  # item: period length in days


class DemoCallback(CallbackData, prefix="dm"):
    action: DemoAction
    day: str = ""
    item: int = 0


def _button(text: str, action: DemoAction, **values: str | int) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=DemoCallback(action=action, **values).pack())


def _markup(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def demo_panel_keyboard() -> InlineKeyboardMarkup:
    home = InlineKeyboardButton(
        text=texts.BTN_BACK, callback_data=MenuCallback(action=MenuAction.HOME).pack()
    )
    return _markup(
        [_button(texts.BTN_SCHEDULE, DemoAction.SCHEDULE)],
        [_button(texts.BTN_STATS, DemoAction.STATS, item=DEFAULT_STATS_DAYS)],
        [home],
    )


def demo_schedule_keyboard(today: date) -> InlineKeyboardMarkup:
    days = [
        (texts.BTN_YESTERDAY, today - timedelta(days=1)),
        (texts.BTN_TODAY, today),
        (texts.BTN_TOMORROW, today + timedelta(days=1)),
    ]
    return _markup(
        [_button(label, DemoAction.DAY, day=day_value(day)) for label, day in days],
        [_button(texts.BTN_OTHER_DAY, DemoAction.PICK_DAY)],
        [_button(texts.BTN_BACK, DemoAction.PANEL)],
    )


def demo_pick_day_keyboard(days: Sequence[date]) -> InlineKeyboardMarkup:
    buttons = [_button(format_date_short(d), DemoAction.DAY, day=day_value(d)) for d in days]
    rows = [buttons[i : i + DAY_COLUMNS] for i in range(0, len(buttons), DAY_COLUMNS)]
    return _markup(*rows, [_button(texts.BTN_BACK, DemoAction.SCHEDULE)])


def demo_back_keyboard(action: DemoAction) -> InlineKeyboardMarkup:
    return _markup([_button(texts.BTN_BACK, action)])


def demo_stats_keyboard(current_days: int) -> InlineKeyboardMarkup:
    other = stats_switch_days(current_days)
    return _markup(
        [_button(texts.BTN_STATS_PERIOD.format(days=days_label(other)), DemoAction.STATS, item=other)],
        [_button(texts.BTN_BACK, DemoAction.PANEL)],
    )


class DemoResetCallback(CallbackData, prefix="drs"):
    """/demo_reset confirmation (admins only)."""

    confirm: bool


def demo_reset_keyboard() -> InlineKeyboardMarkup:
    return _markup(
        [
            InlineKeyboardButton(
                text=texts.BTN_DEMO_RESET_CONFIRM,
                callback_data=DemoResetCallback(confirm=True).pack(),
            )
        ],
        [
            InlineKeyboardButton(
                text=texts.BTN_CANCEL, callback_data=DemoResetCallback(confirm=False).pack()
            )
        ],
    )
