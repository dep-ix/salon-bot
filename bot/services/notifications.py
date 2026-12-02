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
from bot.db.models import NOT_RATABLE_STATUSES, Booking
from bot.keyboards.booking import admin_card_keyboard, demo_card_keyboard
from bot.keyboards.demo_show import demo_show_keyboard
from bot.keyboards.main_menu import book_again_keyboard, next_steps_keyboard
from bot.keyboards.manage import reminder_keyboard
from bot.keyboards.reviews import rating_keyboard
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
from bot.views.reviews import (
    CommentState,
    demo_copy_text,
    low_rating_alert_text,
    review_request_text,
)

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
    await _edit_quietly(bot, settings.admin_chat_id, message_id, text)


async def _edit_quietly(
    bot: Bot, chat_id: int, message_id: int, text: str, markup: InlineKeyboardMarkup | None = None
) -> None:
    try:
        await bot.edit_message_text(
            text=text, chat_id=chat_id, message_id=message_id, reply_markup=markup
        )
    except TelegramAPIError as exc:
        logger.warning("Could not update card %s: %s", message_id, exc)


# --- demo mode: the admin card copy in the visitor's own chat ---


async def send_demo_card(bot: Bot, config: AppConfig, booking: Booking) -> int | None:
    """Shows a demo visitor how the admin sees their booking, with working ✅/❌."""
    text = demo_copy_text(
        texts.DEMO_CARD_HEADER, admin_card_text(booking, config), texts.DEMO_CARD_HINT
    )
    try:
        message = await bot.send_message(
            booking.client.telegram_id, text, reply_markup=demo_card_keyboard(booking.id)
        )
    except TelegramAPIError as exc:
        logger.warning("Demo card not sent: %s", exc)
        return None
    return message.message_id


async def close_demo_card(
    bot: Bot, booking: Booking, message_id: int | None, card_text: str
) -> None:
    """The demo copy follows the real card: same text, no ✅/❌.

    While the booking is active it keeps «Показать напоминание / запрос отзыва».
    """
    if message_id is None:
        return
    text = demo_copy_text(texts.DEMO_CARD_HEADER, card_text)
    active = booking.status not in NOT_RATABLE_STATUSES
    markup = demo_show_keyboard(booking.id) if active else None
    await _edit_quietly(bot, booking.client.telegram_id, message_id, text, markup)


async def close_cards(
    bot: Bot,
    settings: Settings,
    booking: Booking,
    card_text: str,
    *,
    admin_message_id: int | None,
    demo_message_id: int | None,
) -> None:
    await close_admin_card(bot, settings, admin_message_id, card_text)
    await close_demo_card(bot, booking, demo_message_id, card_text)


async def send_to_client(
    bot: Bot, telegram_id: int, text: str, markup: InlineKeyboardMarkup | None = None
) -> SendResult:
    if telegram_id < 0:  # a generated demo client: there is no chat to write to
        logger.debug("Message to a demo client skipped")
        return SendResult.GIVE_UP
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
    markup = next_steps_keyboard() if confirmed else book_again_keyboard()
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
    await close_cards(
        bot,
        settings,
        booking,
        old_card,
        admin_message_id=moved.old_admin_message_id,
        demo_message_id=moved.old_demo_message_id,
    )
    return await send_admin_card(bot, settings, config, booking)


async def notify_client_cancelled(
    bot: Bot, settings: Settings, config: AppConfig, booking: Booking, old_message_id: int | None
) -> None:
    card = admin_card_with_line(booking, config, texts.ADMIN_CANCELLED_LINE)
    await close_cards(
        bot,
        settings,
        booking,
        card,
        admin_message_id=old_message_id,
        demo_message_id=booking.demo_message_id,
    )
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
    await close_cards(
        bot,
        settings,
        booking,
        admin_card_with_line(booking, config, line),
        admin_message_id=booking.admin_message_id,
        demo_message_id=booking.demo_message_id,
    )
    return await send_to_client(
        bot,
        booking.client.telegram_id,
        client_salon_cancelled_text(booking, config),
        book_again_keyboard(),
    )


# --- reminders ---


async def send_reminder(
    bot: Bot,
    config: AppConfig,
    booking: Booking,
    *,
    second: bool,
    today: date,
    chat_id: int | None = None,
) -> SendResult:
    """24 h: «Приду», «Перенести», «Отменить». 2 h: «Приду» and the salon phone.

    `chat_id`: another recipient (/demo_remind for a generated booking goes to the admin).
    """
    text = reminder_text(booking, config, today=today, call_us=second)
    markup = reminder_keyboard(booking.id, with_changes=not second)
    return await send_to_client(bot, chat_id or booking.client.telegram_id, text, markup)


# --- reviews (stage 4) ---


async def send_review_request(
    bot: Bot, config: AppConfig, booking: Booking, *, chat_id: int | None = None
) -> SendResult:
    """«Как всё прошло?» with ⭐1..5 (`chat_id` as in send_reminder)."""
    return await send_to_client(
        bot,
        chat_id or booking.client.telegram_id,
        review_request_text(booking, config),
        rating_keyboard(booking.id),
    )


async def send_low_rating_alert(
    bot: Bot, settings: Settings, config: AppConfig, booking: Booking
) -> int | None:
    text = low_rating_alert_text(booking, config, CommentState.WAITING)
    return await send_admin_text(bot, settings, text)


async def finish_low_rating_alert(
    bot: Bot,
    settings: Settings,
    config: AppConfig,
    booking: Booking,
    state: CommentState,
    *,
    demo_chat_id: int | None,
) -> None:
    """Adds the comment (or «не стал писать») to the alert; in demo mode shows it to the visitor."""
    text = low_rating_alert_text(booking, config, state)
    if booking.review_alert_message_id is not None:
        await close_admin_card(bot, settings, booking.review_alert_message_id, text)
    else:
        await send_admin_text(bot, settings, text)
    if demo_chat_id is not None:
        await send_to_client(bot, demo_chat_id, demo_copy_text(texts.DEMO_ALERT_HEADER, text))
