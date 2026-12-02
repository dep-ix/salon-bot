"""Main menu and simple navigation keyboards."""

from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot import texts

MENU_COLUMNS = 1


class MenuAction(StrEnum):
    BOOK = "book"
    SERVICES = "services"
    MY_BOOKINGS = "my"
    CONTACTS = "contacts"
    HOME = "home"
    DEMO_ADMIN = "demo"


class MenuCallback(CallbackData, prefix="menu"):
    action: MenuAction


def main_menu_keyboard(*, demo: bool) -> InlineKeyboardMarkup:
    """`demo`: adds «👀 Как это видит администратор» (DEMO_MODE=true)."""
    builder = InlineKeyboardBuilder()
    builder.button(text=texts.BTN_BOOK, callback_data=MenuCallback(action=MenuAction.BOOK))
    builder.button(text=texts.BTN_SERVICES, callback_data=MenuCallback(action=MenuAction.SERVICES))
    builder.button(
        text=texts.BTN_MY_BOOKINGS, callback_data=MenuCallback(action=MenuAction.MY_BOOKINGS)
    )
    builder.button(text=texts.BTN_CONTACTS, callback_data=MenuCallback(action=MenuAction.CONTACTS))
    if demo:
        builder.button(
            text=texts.BTN_DEMO_ADMIN, callback_data=MenuCallback(action=MenuAction.DEMO_ADMIN)
        )
    builder.adjust(MENU_COLUMNS)
    return builder.as_markup()


def contacts_keyboard(map_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=texts.BTN_MAP, url=map_url)],
            [
                InlineKeyboardButton(
                    text=texts.BTN_BACK, callback_data=MenuCallback(action=MenuAction.HOME).pack()
                )
            ],
        ]
    )


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=texts.BTN_BACK, callback_data=MenuCallback(action=MenuAction.HOME))
    return builder.as_markup()
