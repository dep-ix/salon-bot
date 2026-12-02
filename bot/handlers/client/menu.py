"""Main menu buttons."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery

from bot.config import AppConfig, Settings
from bot.keyboards.main_menu import (
    MenuAction,
    MenuCallback,
    services_keyboard,
    contacts_keyboard,
    main_menu_keyboard,
)
from bot.utils.screens import show_screen
from bot.views.info import contacts_text, menu_text, services_text

router = Router(name="client_menu")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


@router.callback_query(MenuCallback.filter(F.action == MenuAction.HOME))
async def show_home(callback: CallbackQuery, settings: Settings) -> None:
    await show_screen(
        callback, menu_text(demo=settings.demo_mode), main_menu_keyboard(demo=settings.demo_mode)
    )
    await callback.answer()


@router.callback_query(MenuCallback.filter(F.action == MenuAction.SERVICES))
async def show_services(callback: CallbackQuery, config: AppConfig) -> None:
    await show_screen(callback, services_text(config), services_keyboard())
    await callback.answer()


@router.callback_query(MenuCallback.filter(F.action == MenuAction.CONTACTS))
async def show_contacts(callback: CallbackQuery, config: AppConfig) -> None:
    await show_screen(callback, contacts_text(config), contacts_keyboard(str(config.salon.map_url)))
    await callback.answer()
