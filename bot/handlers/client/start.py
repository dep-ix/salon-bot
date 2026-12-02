"""/start, /help and the fallback for unknown messages (private chats). /my is in my_bookings."""

from __future__ import annotations

from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import FSInputFile, Message

from bot import texts
from bot.config import AppConfig, Settings
from bot.handlers.client.booking.screen import close_phone_prompt
from bot.keyboards.main_menu import main_menu_keyboard
from bot.views.info import greeting_text, menu_text, start_text_without_banner

router = Router(name="client_start")
router.message.filter(F.chat.type == ChatType.PRIVATE)

fallback_router = Router(name="client_fallback")
fallback_router.message.filter(F.chat.type == ChatType.PRIVATE)


# Telegram file_id of the uploaded banner: later /start messages do not upload it again.
_banner_ids: dict[tuple[Path, float], str] = {}


@router.message(CommandStart())
async def cmd_start(
    message: Message, bot: Bot, state: FSMContext, config: AppConfig, settings: Settings
) -> None:
    """Banner with the greeting, then the menu as a separate text message.

    Every flow edits the menu message, so screens are never limited by the
    1024-character photo caption.
    """
    await close_phone_prompt(bot, state)
    await state.clear()
    first_name = message.from_user.first_name if message.from_user else None
    menu = main_menu_keyboard(demo=settings.demo_mode)
    banner = config.assets.banner_path
    if not banner.is_file():
        await message.answer(
            start_text_without_banner(config, first_name, demo=settings.demo_mode), reply_markup=menu
        )
        return
    await _send_banner(message, banner, greeting_text(config, first_name))
    await message.answer(menu_text(demo=settings.demo_mode), reply_markup=menu)


async def _send_banner(message: Message, banner: Path, caption: str) -> None:
    key = (banner, banner.stat().st_mtime)
    sent = await message.answer_photo(_banner_ids.get(key) or FSInputFile(banner), caption=caption)
    if sent.photo:
        _banner_ids[key] = sent.photo[-1].file_id


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(texts.HELP)


@fallback_router.message()
async def unknown_message(message: Message) -> None:
    await message.answer(texts.UNKNOWN_MESSAGE)
