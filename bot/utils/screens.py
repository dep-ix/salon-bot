"""Shows a "screen" by editing the bot's message instead of sending a new one."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

NOT_MODIFIED = "message is not modified"


async def show_screen(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup) -> None:
    """Edits the message under the pressed button (text or photo caption).

    Falls back to a new message if the old one is no longer accessible.
    """
    message = callback.message
    if not isinstance(message, Message):
        if callback.bot is not None:
            await callback.bot.send_message(callback.from_user.id, text, reply_markup=markup)
        return
    try:
        if message.photo:
            await message.edit_caption(caption=text, reply_markup=markup)
        else:
            await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as exc:
        if NOT_MODIFIED not in str(exc):
            raise
