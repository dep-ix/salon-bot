"""/start, /help, /my and the fallback for unknown messages (private chats)."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import FSInputFile, Message

from bot import texts
from bot.config import AppConfig
from bot.handlers.client.booking.screen import close_phone_prompt
from bot.keyboards.main_menu import main_menu_keyboard
from bot.views.info import greeting_text

router = Router(name="client_start")
router.message.filter(F.chat.type == ChatType.PRIVATE)

fallback_router = Router(name="client_fallback")
fallback_router.message.filter(F.chat.type == ChatType.PRIVATE)


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot, state: FSMContext, config: AppConfig) -> None:
    await close_phone_prompt(bot, state)
    await state.clear()
    first_name = message.from_user.first_name if message.from_user else None
    text = greeting_text(config, first_name)
    banner = config.assets.banner_path
    if banner.is_file():
        await message.answer_photo(
            FSInputFile(banner), caption=text, reply_markup=main_menu_keyboard()
        )
    else:
        await message.answer(text, reply_markup=main_menu_keyboard())


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(texts.HELP)


@router.message(Command("my"))
async def cmd_my(message: Message) -> None:
    await message.answer(texts.MY_BOOKINGS_COMING_SOON)


@fallback_router.message()
async def unknown_message(message: Message) -> None:
    await message.answer(texts.UNKNOWN_MESSAGE)
