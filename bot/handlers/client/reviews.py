"""«Как всё прошло?»: stars, the Yandex Maps button, «что пошло не так» (stage 4)."""

from __future__ import annotations

from typing import Any

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.config import AppConfig, Settings
from bot.db.models import Booking
from bot.keyboards.main_menu import home_keyboard
from bot.keyboards.reviews import RATINGS, SKIP, ReviewCallback, skip_keyboard, yandex_keyboard
from bot.services.booking import BookingNotFoundError, BookingService
from bot.services.notifications import finish_low_rating_alert, send_low_rating_alert
from bot.utils.screens import edit_screen, show_screen
from bot.views.reviews import (
    CommentState,
    comment_thanks_text,
    is_high,
    rated_text,
    skipped_text,
)

router = Router(name="client_reviews")
router.message.filter(F.chat.type == ChatType.PRIVATE)

REVIEW_BOOKING = "review_booking"
REVIEW_MESSAGE = "review_message"


class ReviewFlow(StatesGroup):
    comment = State()


def _demo_chat(settings: Settings, user_id: int) -> int | None:
    """In demo mode a visitor also sees the alert the admin gets."""
    return user_id if settings.demo_mode and not settings.is_admin(user_id) else None


async def _end_comment_step(state: FSMContext, data: dict[str, Any]) -> None:
    await state.set_state(None)
    await state.set_data({k: v for k, v in data.items() if k not in (REVIEW_BOOKING, REVIEW_MESSAGE)})


@router.callback_query(ReviewCallback.filter(F.rating.in_(set(RATINGS))))
async def rate(
    callback: CallbackQuery,
    callback_data: ReviewCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    user_id = callback.from_user.id
    try:
        rated = await booking_service.rate(callback_data.booking_id, user_id, callback_data.rating)
    except BookingNotFoundError:
        await callback.answer(texts.REVIEW_NOT_FOUND, show_alert=True)
        return
    if not rated.first:
        await callback.answer(texts.REVIEW_ALREADY_RATED, show_alert=True)
        return

    booking = rated.booking
    rating = callback_data.rating
    if is_high(rating):
        await show_screen(callback, rated_text(rating), yandex_keyboard(config))
        await callback.answer(texts.REVIEW_SAVED)
        return

    await show_screen(callback, rated_text(rating), skip_keyboard(booking.id))
    await state.set_state(ReviewFlow.comment)
    message_id = callback.message.message_id if isinstance(callback.message, Message) else None
    await state.update_data({REVIEW_BOOKING: booking.id, REVIEW_MESSAGE: message_id})
    await callback.answer(texts.REVIEW_SAVED)
    alert_id = await send_low_rating_alert(bot, settings, config, booking)
    if alert_id is not None:
        await booking_service.set_review_alert(booking.id, alert_id)


@router.callback_query(ReviewCallback.filter(F.rating == SKIP))
async def skip_comment(
    callback: CallbackQuery,
    callback_data: ReviewCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    user_id = callback.from_user.id
    booking = await booking_service.get(callback_data.booking_id)
    if booking is None or booking.rating is None or not booking_service.is_owner(booking, user_id):
        await callback.answer(texts.REVIEW_NOT_FOUND, show_alert=True)
        return
    data = await state.get_data()
    waiting = data.get(REVIEW_BOOKING) == booking.id and booking.review_comment is None
    await show_screen(callback, skipped_text(booking.rating, config), home_keyboard())
    await callback.answer()
    if waiting:  # a second tap or an old button changes nothing else
        await _end_comment_step(state, data)
        await finish_low_rating_alert(
            bot, settings, config, booking, CommentState.SKIPPED, demo_chat_id=_demo_chat(settings, user_id)
        )


@router.message(ReviewFlow.comment, F.text, ~F.text.startswith("/"))
async def comment(
    message: Message,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    assert message.from_user is not None and message.text is not None
    user_id = message.from_user.id
    data = await state.get_data()
    await _end_comment_step(state, data)
    booking = await booking_service.save_comment(data.get(REVIEW_BOOKING, 0), user_id, message.text)
    if booking is None:
        await message.answer(texts.UNKNOWN_MESSAGE)
        return
    await _thank(bot, message.chat.id, data.get(REVIEW_MESSAGE), booking)
    await finish_low_rating_alert(
        bot, settings, config, booking, CommentState.GIVEN, demo_chat_id=_demo_chat(settings, user_id)
    )


async def _thank(bot: Bot, chat_id: int, message_id: int | None, booking: Booking) -> None:
    """Edits the question into «Спасибо, что рассказали» (or answers with a new message)."""
    assert booking.rating is not None
    text = comment_thanks_text(booking.rating)
    if message_id is None:
        await bot.send_message(chat_id, text, reply_markup=home_keyboard())
        return
    await edit_screen(bot, chat_id, message_id, is_photo=False, text=text, markup=home_keyboard())


@router.message(ReviewFlow.comment, ~F.text)
async def comment_not_text(message: Message) -> None:
    await message.answer(texts.REVIEW_COMMENT_TEXT_ONLY)
