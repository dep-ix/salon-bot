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


def menu_button(text: str, action: MenuAction) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=MenuCallback(action=action).pack())


def services_keyboard() -> InlineKeyboardMarkup:
    """«Услуги и цены»: the natural next step is to book."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [menu_button(texts.BTN_BOOK, MenuAction.BOOK)],
            [menu_button(texts.BTN_BACK, MenuAction.HOME)],
        ]
    )


def next_steps_keyboard() -> InlineKeyboardMarkup:
    """Under a final message about an existing booking: «Мои записи» and the menu."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                menu_button(texts.BTN_MY_BOOKINGS, MenuAction.MY_BOOKINGS),
                menu_button(texts.BTN_TO_MENU, MenuAction.HOME),
            ]
        ]
    )


def book_again_keyboard() -> InlineKeyboardMarkup:
    """Under a message that a booking did not happen: book again, or the menu."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                menu_button(texts.BTN_BOOK, MenuAction.BOOK),
                menu_button(texts.BTN_TO_MENU, MenuAction.HOME),
            ]
        ]
    )


def home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[menu_button(texts.BTN_TO_MENU, MenuAction.HOME)]])
