"""Messages to the admin group and to clients. A failed send never breaks a booking change."""

from __future__ import annotations

import logging
from datetime import date
from enum import StrEnum

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import InlineKeyboardMarkup

from bot import texts
from bot.config import AppConfig, Settings
from bot.db.models import Booking
from bot.keyboards.booking import admin_card_keyboard, book_again_keyboard
from bot.keyboards.manage import reminder_keyboard
from bot.services.booking import Moved
from bot.views.booking import (
    CardTimes,
    admin_card_text,
    admin_card_with_line,
    admin_note_text,
    admin_time_line,
    client_decision_text,
    client_salon_cancelled_text,
)
from bot.views.manage import reminder_text

logger = logging.getLogger(__name__)

TEMPORARY_ERRORS = (TelegramNetworkError, TelegramServerError, TelegramRetryAfter)


class SendResult(StrEnum):
    SENT = "sent"
    RETRY = "retry"  # a network problem: try again later
    GIVE_UP = "give_up"  # the client blocked the bot, the chat does not exist, ...


async def send_admin_card(
    bot: Bot, settings: Settings, config: AppConfig, booking: Booking
) -> int | None:
    """Sends the booking card (new or moved) to ADMIN_CHAT_ID. Returns the message id."""
    return await send_admin_text(
        bot, settings, admin_card_text(booking, config), admin_card_keyboard(booking.id)
    )


async def send_admin_text(
    bot: Bot, settings: Settings, text: str, markup: InlineKeyboardMarkup | None = None
) -> int | None:
    if settings.admin_chat_id is None:
        logger.warning("ADMIN_CHAT_ID is empty: admin notification not sent")
        return None
    try:
        message = await bot.send_message(settings.admin_chat_id, text, reply_markup=markup)
    except TelegramAPIError:
        logger.exception("Could not send a message to the admin group")
        return None
    return message.message_id


async def close_admin_card(
    bot: Bot, settings: Settings, message_id: int | None, text: str
) -> None:
    """Rewrites an old card without buttons (it can no longer be confirmed)."""
    if message_id is None or settings.admin_chat_id is None:
        return
    try:
        await bot.edit_message_text(
            text=text, chat_id=settings.admin_chat_id, message_id=message_id, reply_markup=None
        )
    except TelegramAPIError as exc:
        logger.warning("Could not update admin card %s: %s", message_id, exc)


async def send_to_client(
    bot: Bot, telegram_id: int, text: str, markup: InlineKeyboardMarkup | None = None
) -> SendResult:
    try:
        await bot.send_message(telegram_id, text, reply_markup=markup)
    except TEMPORARY_ERRORS as exc:
        logger.warning("Message to a client not sent, will retry: %s", exc)
        return SendResult.RETRY
    except (TelegramForbiddenError, TelegramBadRequest) as exc:
        logger.warning("Message to a client not sent: %s", exc)
        return SendResult.GIVE_UP
    except TelegramAPIError:
        logger.exception("Message to a client not sent")
        return SendResult.GIVE_UP
    return SendResult.SENT


async def notify_client_decision(
    bot: Bot, config: AppConfig, booking: Booking, *, confirmed: bool
) -> None:
    markup = None if confirmed else book_again_keyboard()
    text = client_decision_text(booking, config, confirmed=confirmed)
    await send_to_client(bot, booking.client.telegram_id, text, markup)


# --- client changes ---


async def notify_moved(
    bot: Bot, settings: Settings, config: AppConfig, moved: Moved
) -> int | None:
    """Closes the old card and sends a new one with ✅/❌. Returns the new card id."""
    booking = moved.booking
    old_times = CardTimes(moved.old_starts_at, moved.old_ends_at, moved.old_previous_starts_at)
    old_card = admin_card_with_line(booking, config, texts.ADMIN_MOVED_LINE, old_times)
    await close_admin_card(bot, settings, moved.old_admin_message_id, old_card)
    return await send_admin_card(bot, settings, config, booking)


async def notify_client_cancelled(
    bot: Bot, settings: Settings, config: AppConfig, booking: Booking, old_message_id: int | None
) -> None:
    card = admin_card_with_line(booking, config, texts.ADMIN_CANCELLED_LINE)
    await close_admin_card(bot, settings, old_message_id, card)
    await send_admin_text(bot, settings, admin_note_text(texts.ADMIN_CLIENT_CANCELLED, booking, config))


async def notify_will_come(
    bot: Bot, settings: Settings, config: AppConfig, booking: Booking
) -> None:
    await send_admin_text(bot, settings, admin_note_text(texts.ADMIN_WILL_COME, booking, config))


# --- salon changes ---


async def notify_salon_cancelled(
    bot: Bot, settings: Settings, config: AppConfig, booking: Booking, admin_name: str
) -> SendResult:
    line = admin_time_line(texts.ADMIN_SALON_CANCELLED_LINE, admin_name, booking.updated_at, config)
    await close_admin_card(
        bot, settings, booking.admin_message_id, admin_card_with_line(booking, config, line)
    )
    return await send_to_client(
        bot,
        booking.client.telegram_id,
        client_salon_cancelled_text(booking, config),
        book_again_keyboard(),
    )


# --- reminders ---


async def send_reminder(
    bot: Bot, config: AppConfig, booking: Booking, *, second: bool, today: date
) -> SendResult:
    """24 h: «Приду», «Перенести», «Отменить». 2 h: «Приду» and the salon phone."""
    text = reminder_text(booking, config, today=today, call_us=second)
    markup = reminder_keyboard(booking.id, with_changes=not second)
    return await send_to_client(bot, booking.client.telegram_id, text, markup)
