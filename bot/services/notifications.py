"""Messages to the admin group and to clients. A failed send never breaks the booking."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot.config import AppConfig, Settings
from bot.db.models import Booking
from bot.keyboards.booking import admin_card_keyboard, book_again_keyboard
from bot.views.booking import admin_card_text, client_decision_text

logger = logging.getLogger(__name__)


async def send_admin_card(
    bot: Bot, settings: Settings, config: AppConfig, booking: Booking
) -> int | None:
    """Sends the new-booking card to ADMIN_CHAT_ID. Returns the message id."""
    if settings.admin_chat_id is None:
        logger.warning("ADMIN_CHAT_ID is empty: booking #%s card not sent", booking.id)
        return None
    try:
        message = await bot.send_message(
            settings.admin_chat_id,
            admin_card_text(booking, config),
            reply_markup=admin_card_keyboard(booking.id),
        )
    except TelegramAPIError:
        logger.exception("Could not send booking #%s card to the admin group", booking.id)
        return None
    return message.message_id


async def notify_client_decision(
    bot: Bot, config: AppConfig, booking: Booking, *, confirmed: bool
) -> None:
    markup = None if confirmed else book_again_keyboard()
    try:
        await bot.send_message(
            booking.client.telegram_id,
            client_decision_text(booking, config, confirmed=confirmed),
            reply_markup=markup,
        )
    except TelegramAPIError:
        logger.warning("Could not notify the client about booking #%s", booking.id)
