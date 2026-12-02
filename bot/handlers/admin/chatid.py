"""/chatid — replies with the current chat ID (admins only, any chat)."""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot import texts
from bot.filters.admin import IsAdmin

router = Router(name="admin_chatid")


@router.message(Command("chatid"), IsAdmin())
async def cmd_chatid(message: Message) -> None:
    await message.answer(texts.CHAT_ID.format(chat_id=message.chat.id))
