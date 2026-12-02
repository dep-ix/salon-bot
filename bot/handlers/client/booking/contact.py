"""Booking steps 5–6: saved contact question, name, phone."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import AppConfig
from bot.handlers.client.booking.filters import IsFlowMessage
from bot.handlers.client.booking.screen import BookingFlow, FlowScreen
from bot.keyboards.booking import BookingAction, BookingCallback, Step
from bot.services.booking import BookingService
from bot.services.draft import Key
from bot.utils.contacts import normalize_name, normalize_phone
from bot.utils.screens import delete_quietly

router = Router(name="booking_contact")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE, IsFlowMessage())
router.message.filter(F.chat.type == ChatType.PRIVATE)


@router.callback_query(
    BookingFlow.contact, BookingCallback.filter(F.action == BookingAction.USE_CONTACT)
)
async def use_saved_contact(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    await FlowScreen(bot, state, config, booking_service, callback.from_user).show(Step.CONFIRM)
    await callback.answer()


@router.callback_query(
    BookingFlow.contact, BookingCallback.filter(F.action == BookingAction.CHANGE_CONTACT)
)
async def change_contact(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    await FlowScreen(bot, state, config, booking_service, callback.from_user).show(Step.NAME)
    await callback.answer()


@router.callback_query(
    BookingFlow.name, BookingCallback.filter(F.action == BookingAction.PROFILE_NAME)
)
async def use_profile_name(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    screen = FlowScreen(bot, state, config, booking_service, callback.from_user)
    name = normalize_name(callback.from_user.first_name)
    if name is None:
        await screen.show(Step.NAME, error=True)
    else:
        await state.update_data({Key.PENDING_NAME: name})
        await screen.show(Step.PHONE)
    await callback.answer()


@router.message(BookingFlow.name, F.text)
async def enter_name(
    message: Message,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    assert message.from_user is not None
    await delete_quietly(bot, message.chat.id, message.message_id)
    screen = FlowScreen(bot, state, config, booking_service, message.from_user)
    name = normalize_name(message.text)
    if name is None:
        await screen.show(Step.NAME, error=True)
        return
    await state.update_data({Key.PENDING_NAME: name})
    await screen.show(Step.PHONE)


@router.message(BookingFlow.phone, F.contact | F.text)
async def enter_phone(
    message: Message,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    assert message.from_user is not None
    raw = message.contact.phone_number if message.contact else message.text
    await delete_quietly(bot, message.chat.id, message.message_id)
    screen = FlowScreen(bot, state, config, booking_service, message.from_user)
    phone = normalize_phone(raw or "")
    if phone is None:
        await screen.show(Step.PHONE, error=True)
        return
    data = await state.get_data()
    name = data.get(Key.PENDING_NAME) or data.get(Key.NAME)
    await state.update_data({Key.NAME: name, Key.PHONE: phone, Key.PENDING_NAME: None})
    await screen.show(Step.CONFIRM)


@router.message(StateFilter(BookingFlow))
async def stray_message(message: Message, bot: Bot) -> None:
    """Buttons drive the flow; anything typed at a button step is removed to keep the chat clean."""
    await delete_quietly(bot, message.chat.id, message.message_id)
