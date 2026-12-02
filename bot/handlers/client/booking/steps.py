"""Booking steps 1–4: category, service, master, date, time; plus Back and Cancel."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.config import AppConfig, Settings
from bot.handlers.client.booking.filters import IsFlowMessage
from bot.handlers.client.booking.screen import BookingFlow, FlowScreen
from bot.keyboards.booking import BookingAction, BookingCallback, Step
from bot.keyboards.main_menu import MenuAction, MenuCallback
from bot.services.booking import BookingService, DayStatus
from bot.services.draft import Key, choice_update

entry_router = Router(name="booking_entry")
entry_router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

router = Router(name="booking_steps")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE, IsFlowMessage())

DAY_ALERTS = {DayStatus.DAY_OFF: texts.DAY_OFF_ALERT, DayStatus.FULL: texts.DAY_FULL_ALERT}


def _screen(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> FlowScreen:
    return FlowScreen(bot, state, config, booking_service, callback.from_user)


@entry_router.callback_query(MenuCallback.filter(F.action == MenuAction.BOOK))
async def start_booking(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    message = callback.message
    # Too old to edit, or an old photo menu (a caption is limited to 1024 characters):
    # the flow starts in a new text message.
    if not isinstance(message, Message) or message.photo:
        message = await bot.send_message(callback.from_user.id, texts.BOOKING_TITLE)
    await _screen(callback, bot, state, config, booking_service).start(message)
    await callback.answer()


async def _choose(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
    key: Key,
    value: str,
    next_step: Step,
) -> None:
    await state.update_data(choice_update(key, value))
    await _screen(callback, bot, state, config, booking_service).show(next_step)
    await callback.answer()


@router.callback_query(
    BookingFlow.category, BookingCallback.filter(F.action == BookingAction.CATEGORY)
)
async def choose_category(
    callback: CallbackQuery,
    callback_data: BookingCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    await _choose(
        callback, bot, state, config, booking_service, Key.CATEGORY, callback_data.value, Step.SERVICE
    )


@router.callback_query(BookingFlow.service, BookingCallback.filter(F.action == BookingAction.SERVICE))
async def choose_service(
    callback: CallbackQuery,
    callback_data: BookingCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    await _choose(
        callback, bot, state, config, booking_service, Key.SERVICE, callback_data.value, Step.MASTER
    )


@router.callback_query(BookingFlow.master, BookingCallback.filter(F.action == BookingAction.MASTER))
async def choose_master(
    callback: CallbackQuery,
    callback_data: BookingCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    await _choose(
        callback, bot, state, config, booking_service, Key.MASTER, callback_data.value, Step.DATE
    )


@router.callback_query(BookingFlow.date, BookingCallback.filter(F.action == BookingAction.DATE))
async def choose_date(
    callback: CallbackQuery,
    callback_data: BookingCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    await _choose(
        callback, bot, state, config, booking_service, Key.DAY, callback_data.value, Step.TIME
    )


@router.callback_query(
    BookingFlow.date, BookingCallback.filter(F.action == BookingAction.DAY_UNAVAILABLE)
)
async def unavailable_date(callback: CallbackQuery, callback_data: BookingCallback) -> None:
    alert = DAY_ALERTS.get(DayStatus(callback_data.value), texts.DAY_FULL_ALERT)
    await callback.answer(alert, show_alert=True)


@router.callback_query(BookingFlow.time, BookingCallback.filter(F.action == BookingAction.TIME))
async def choose_time(
    callback: CallbackQuery,
    callback_data: BookingCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    value = callback_data.value  # "HHMM"
    start = f"{value[:2]}:{value[2:]}"
    await _choose(callback, bot, state, config, booking_service, Key.START, start, Step.CONTACT)


@router.callback_query(
    StateFilter(BookingFlow), BookingCallback.filter(F.action == BookingAction.BACK)
)
async def go_back(
    callback: CallbackQuery,
    callback_data: BookingCallback,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    try:
        target = Step(callback_data.value)
    except ValueError:
        target = Step.CATEGORY
    screen = _screen(callback, bot, state, config, booking_service)
    if target is Step.MENU:
        await screen.cancel(demo=settings.demo_mode)
    else:
        await screen.show(target)
    await callback.answer()


@router.callback_query(
    StateFilter(BookingFlow), BookingCallback.filter(F.action == BookingAction.CANCEL)
)
async def cancel_flow(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    await _screen(callback, bot, state, config, booking_service).cancel(demo=settings.demo_mode)
    await callback.answer(texts.FLOW_CANCELLED)
