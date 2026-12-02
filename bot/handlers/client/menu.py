"""Main menu buttons."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery

from bot.config import AppConfig
from bot.keyboards.main_menu import (
    MenuAction,
    MenuCallback,
    back_to_menu_keyboard,
    main_menu_keyboard,
)
from bot.utils.screens import show_screen
from bot.views.info import contacts_text, greeting_text, services_text

router = Router(name="client_menu")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

@router.callback_query(MenuCallback.filter(F.action == MenuAction.HOME))
async def show_home(callback: CallbackQuery, config: AppConfig) -> None:
    await show_screen(
        callback, greeting_text(config, callback.from_user.first_name), main_menu_keyboard()
    )
    await callback.answer()


@router.callback_query(MenuCallback.filter(F.action == MenuAction.SERVICES))
async def show_services(callback: CallbackQuery, config: AppConfig) -> None:
    await show_screen(callback, services_text(config), back_to_menu_keyboard())
    await callback.answer()


@router.callback_query(MenuCallback.filter(F.action == MenuAction.CONTACTS))
async def show_contacts(callback: CallbackQuery, config: AppConfig) -> None:
    await show_screen(callback, contacts_text(config), back_to_menu_keyboard())
    await callback.answer()
