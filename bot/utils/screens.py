"""Shows a "screen" by editing the bot's message instead of sending a new one."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

logger = logging.getLogger(__name__)

NOT_MODIFIED = "message is not modified"
CAPTION_LIMIT = 1024  # Telegram limit for a photo caption (a text message allows 4096)


async def edit_screen(
    bot: Bot,
    chat_id: int,
    message_id: int,
    *,
    is_photo: bool,
    text: str,
    markup: InlineKeyboardMarkup | None,
) -> None:
    """Edits a message's text (or caption, if it is a photo). Ignores "not modified"."""
    try:
        if is_photo:
            await bot.edit_message_caption(
                chat_id=chat_id, message_id=message_id, caption=text, reply_markup=markup
            )
        else:
            await bot.edit_message_text(
                text=text, chat_id=chat_id, message_id=message_id, reply_markup=markup
            )
    except TelegramBadRequest as exc:
        if NOT_MODIFIED not in str(exc):
            raise


async def show_screen(
    callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None
) -> None:
    """Edits the message under the pressed button.

    Falls back to a new message if the old one is no longer accessible, or if it is an old
    photo menu (stage 3 and earlier) and the text does not fit into a photo caption.
    """
    message = callback.message
    bot = callback.bot
    assert bot is not None
    if not isinstance(message, Message) or (message.photo and len(text) > CAPTION_LIMIT):
        await bot.send_message(callback.from_user.id, text, reply_markup=markup)
        return
    await edit_screen(
        bot,
        message.chat.id,
        message.message_id,
        is_photo=bool(message.photo),
        text=text,
        markup=markup,
    )


async def delete_quietly(bot: Bot, chat_id: int, message_id: int) -> None:
    """Deletes a message; a failure (already deleted, too old) is not an error."""
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except TelegramBadRequest as exc:
        logger.debug("Could not delete message %s: %s", message_id, exc)
