"""«Мои записи»: list, booking card, move, cancel, and «✅ Приду».

Stateless: every button carries the booking №, every step re-checks it in the database
(owner, status, deadline), so buttons under old messages and reminders stay safe.
"""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot import texts
from bot.config import AppConfig, Settings
from bot.db.models import Booking
from bot.keyboards import manage as kb
from bot.keyboards.main_menu import MenuAction, MenuCallback, next_steps_keyboard
from bot.keyboards.manage import MyAction, MyCallback, ReminderCallback
from bot.services.booking import (
    BookingNotFoundError,
    BookingService,
    DayStatus,
    SlotTakenError,
    TooLateToChangeError,
)
from bot.services.demo import send_demo_card_if_needed
from bot.services.notifications import notify_client_cancelled, notify_moved, notify_will_come
from bot.utils.screens import show_screen
from bot.views import manage as views

router = Router(name="client_my_bookings")
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

DAY_ALERTS = {DayStatus.DAY_OFF: texts.DAY_OFF_ALERT, DayStatus.FULL: texts.DAY_FULL_ALERT}


async def _list_screen(
    booking_service: BookingService, telegram_id: int
) -> tuple[str, InlineKeyboardMarkup]:
    bookings = await booking_service.upcoming_for(telegram_id)
    return views.my_list_text(bookings), kb.my_list_keyboard(bookings, booking_service.config.locale.tz)


@router.message(Command("my"))
async def cmd_my(message: Message, booking_service: BookingService) -> None:
    if message.from_user is None:
        return
    text, markup = await _list_screen(booking_service, message.from_user.id)
    await message.answer(text, reply_markup=markup)


@router.callback_query(MenuCallback.filter(F.action == MenuAction.MY_BOOKINGS))
@router.callback_query(MyCallback.filter(F.action == MyAction.LIST))
async def show_list(callback: CallbackQuery, booking_service: BookingService) -> None:
    await show_screen(callback, *await _list_screen(booking_service, callback.from_user.id))
    await callback.answer()


async def _booking_or_list(
    callback: CallbackQuery, booking_service: BookingService, booking_id: int
) -> Booking | None:
    """The client's active booking, or None after showing the list with a popup."""
    try:
        return await booking_service.client_booking(booking_id, callback.from_user.id)
    except BookingNotFoundError:
        await show_screen(callback, *await _list_screen(booking_service, callback.from_user.id))
        await callback.answer(texts.MY_NOT_FOUND, show_alert=True)
        return None


async def _show_card(
    callback: CallbackQuery, booking_service: BookingService, booking: Booking, *, demo: bool
) -> None:
    can_change = booking_service.can_change(booking)
    await show_screen(
        callback,
        views.my_card_text(booking, booking_service.config, can_change=can_change),
        kb.my_card_keyboard(booking.id, can_change=can_change, demo=demo),
    )


async def _changeable(
    callback: CallbackQuery, booking_service: BookingService, booking_id: int, *, demo: bool
) -> Booking | None:
    """The booking, if it can still be moved or cancelled; otherwise shows why."""
    booking = await _booking_or_list(callback, booking_service, booking_id)
    if booking is None:
        return None
    if not booking_service.can_change(booking):
        await _show_card(callback, booking_service, booking, demo=demo)
        await callback.answer()
        return None
    return booking


@router.callback_query(MyCallback.filter(F.action == MyAction.OPEN))
async def open_booking(
    callback: CallbackQuery,
    callback_data: MyCallback,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    booking = await _booking_or_list(callback, booking_service, callback_data.booking_id)
    if booking is None:
        return
    await _show_card(callback, booking_service, booking, demo=settings.demo_mode)
    await callback.answer()


# --- move ---


@router.callback_query(MyCallback.filter(F.action == MyAction.MOVE))
async def move_choose_date(
    callback: CallbackQuery,
    callback_data: MyCallback,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    booking = await _changeable(callback, booking_service, callback_data.booking_id, demo=settings.demo_mode)
    if booking is None:
        return
    days = await booking_service.move_days(booking)
    await show_screen(
        callback,
        views.move_dates_text(booking, booking_service.config),
        kb.move_dates_keyboard(booking.id, days),
    )
    await callback.answer()


@router.callback_query(MyCallback.filter(F.action == MyAction.MOVE_DAY_UNAVAILABLE))
async def move_unavailable_date(callback: CallbackQuery, callback_data: MyCallback) -> None:
    try:
        alert = DAY_ALERTS.get(DayStatus(callback_data.value), texts.DAY_FULL_ALERT)
    except ValueError:
        alert = texts.DAY_FULL_ALERT
    await callback.answer(alert, show_alert=True)


async def _show_times(
    callback: CallbackQuery, booking_service: BookingService, booking: Booking, day_value: str
) -> None:
    day = kb.parse_day_value(day_value)
    starts = await booking_service.move_times(booking, day)
    await show_screen(
        callback,
        views.move_times_text(booking, booking_service.config, day, has_times=bool(starts)),
        kb.move_times_keyboard(booking.id, starts),
    )


@router.callback_query(MyCallback.filter(F.action == MyAction.MOVE_DAY))
async def move_choose_time(
    callback: CallbackQuery,
    callback_data: MyCallback,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    booking = await _changeable(callback, booking_service, callback_data.booking_id, demo=settings.demo_mode)
    if booking is None:
        return
    await _show_times(callback, booking_service, booking, callback_data.value)
    await callback.answer()


@router.callback_query(MyCallback.filter(F.action == MyAction.MOVE_TIME))
async def move_confirm(
    callback: CallbackQuery,
    callback_data: MyCallback,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    booking = await _changeable(callback, booking_service, callback_data.booking_id, demo=settings.demo_mode)
    if booking is None:
        return
    config = booking_service.config
    new_start = kb.parse_slot_value(callback_data.value, config.locale.tz)
    await show_screen(
        callback,
        views.move_confirm_text(booking, config, new_start),
        kb.move_confirm_keyboard(booking.id, new_start),
    )
    await callback.answer()


@router.callback_query(MyCallback.filter(F.action == MyAction.MOVE_OK))
async def move_save(
    callback: CallbackQuery,
    callback_data: MyCallback,
    bot: Bot,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    new_start = kb.parse_slot_value(callback_data.value, config.locale.tz)
    try:
        moved = await booking_service.reschedule(
            callback_data.booking_id, callback.from_user.id, new_start
        )
    except BookingNotFoundError:
        await _booking_or_list(callback, booking_service, callback_data.booking_id)
        return
    except TooLateToChangeError:
        await _changeable(callback, booking_service, callback_data.booking_id, demo=settings.demo_mode)
        return
    except SlotTakenError:
        booking = await _booking_or_list(callback, booking_service, callback_data.booking_id)
        if booking is not None:
            await _show_times(callback, booking_service, booking, kb.format_day_value(new_start.date()))
            await callback.answer(texts.MOVE_SLOT_TAKEN, show_alert=True)
        return

    await show_screen(callback, views.moved_text(moved, config), kb.moved_keyboard())
    await callback.answer()
    message_id = await notify_moved(bot, settings, config, moved)
    if message_id is not None:
        await booking_service.set_admin_message(moved.booking.id, message_id)
    await send_demo_card_if_needed(
        bot, config, settings, booking_service, moved.booking, callback.from_user.id
    )


# --- cancel ---


@router.callback_query(MyCallback.filter(F.action == MyAction.CANCEL))
async def cancel_ask(
    callback: CallbackQuery,
    callback_data: MyCallback,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    booking = await _changeable(callback, booking_service, callback_data.booking_id, demo=settings.demo_mode)
    if booking is None:
        return
    await show_screen(
        callback,
        views.cancel_confirm_text(booking, booking_service.config),
        kb.cancel_confirm_keyboard(booking.id),
    )
    await callback.answer()


@router.callback_query(MyCallback.filter(F.action == MyAction.CANCEL_OK))
async def cancel_save(
    callback: CallbackQuery,
    callback_data: MyCallback,
    bot: Bot,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    try:
        booking = await booking_service.cancel_by_client(callback_data.booking_id, callback.from_user.id)
    except BookingNotFoundError:
        await _booking_or_list(callback, booking_service, callback_data.booking_id)
        return
    except TooLateToChangeError:
        await _changeable(callback, booking_service, callback_data.booking_id, demo=settings.demo_mode)
        return
    await show_screen(callback, views.cancelled_text(booking, config), kb.cancelled_keyboard())
    await callback.answer()
    await notify_client_cancelled(bot, settings, config, booking, booking.admin_message_id)


# --- «✅ Приду» from a reminder ---


@router.callback_query(ReminderCallback.filter())
async def will_come(
    callback: CallbackQuery,
    callback_data: ReminderCallback,
    bot: Bot,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    try:
        booking, first_tap = await booking_service.confirm_visit(
            callback_data.booking_id, callback.from_user.id
        )
    except BookingNotFoundError:
        await callback.answer(texts.MY_NOT_FOUND, show_alert=True)
        return
    message = callback.message
    if isinstance(message, Message) and message.text is not None:
        await message.edit_text(
            views.reminder_answered_text(message.html_text), reply_markup=next_steps_keyboard()
        )
    await callback.answer(texts.WILL_COME_DONE)
    if first_tap:
        await notify_will_come(bot, settings, config, booking)
