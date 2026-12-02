"""Booking steps 7–9: confirmation card, slot re-check, notifications."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from bot import texts
from bot.config import AppConfig, Settings
from bot.handlers.client.booking.filters import IsFlowMessage
from bot.handlers.client.booking.screen import BookingFlow, FlowScreen
from bot.keyboards.booking import (
    BookingAction,
    BookingCallback,
    Step,
    parse_slot_value,
)
from bot.keyboards.main_menu import next_steps_keyboard
from bot.services.booking import BookingRequest, BookingService, SlotTakenError
from bot.services.demo import send_demo_card_if_needed
from bot.services.draft import Key, load_draft
from bot.services.notifications import send_admin_card
from bot.views.booking import created_text

logger = logging.getLogger(__name__)

router = Router(name="booking_confirm")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE, IsFlowMessage())

# Fields cleared by «✏️ Изменить» (the name/phone pair is kept).
SELECTION_KEYS = (Key.CATEGORY, Key.SERVICE, Key.MASTER, Key.DAY, Key.START)


@router.callback_query(BookingFlow.confirm, BookingCallback.filter(F.action == BookingAction.CONFIRM))
async def confirm_booking(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    screen = FlowScreen(bot, state, config, booking_service, callback.from_user)
    draft = load_draft(await state.get_data(), config)
    starts_at = draft.starts_at(config)
    if draft.service is None or starts_at is None or not draft.has_contact:
        await screen.show(Step.CATEGORY)
        await callback.answer()
        return
    assert draft.name is not None and draft.phone is not None

    request = BookingRequest(
        telegram_id=callback.from_user.id,
        client_name=draft.name,
        client_phone=draft.phone,
        service_id=draft.service.id,
        master_id=draft.master_id,
        starts_at=starts_at,
    )
    try:
        booking = await booking_service.create(request)
    except SlotTakenError:
        await screen.show(Step.SLOT_TAKEN)
        await callback.answer()
        return

    await screen.finish(created_text(booking, config), next_steps_keyboard())
    await callback.answer()
    message_id = await send_admin_card(bot, settings, config, booking)
    if message_id is not None:
        await booking_service.set_admin_message(booking.id, message_id)
    await send_demo_card_if_needed(
        bot, config, settings, booking_service, booking, callback.from_user.id
    )


@router.callback_query(BookingFlow.confirm, BookingCallback.filter(F.action == BookingAction.EDIT))
async def edit_booking(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    await state.update_data({key: None for key in SELECTION_KEYS})
    await FlowScreen(bot, state, config, booking_service, callback.from_user).show(Step.CATEGORY)
    await callback.answer()


@router.callback_query(
    BookingFlow.taken, BookingCallback.filter(F.action == BookingAction.ALTERNATIVE)
)
async def choose_alternative(
    callback: CallbackQuery,
    callback_data: BookingCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    slot = parse_slot_value(callback_data.value)
    await state.update_data(
        {Key.DAY: slot.date().isoformat(), Key.START: slot.strftime("%H:%M")}
    )
    await FlowScreen(bot, state, config, booking_service, callback.from_user).show(Step.CONFIRM)
    await callback.answer()


stale_router = Router(name="booking_stale")


@stale_router.callback_query(BookingCallback.filter())
async def stale_button(callback: CallbackQuery) -> None:
    """Buttons of a finished flow or an old message."""
    await callback.answer(texts.STALE_BUTTON, show_alert=True)
