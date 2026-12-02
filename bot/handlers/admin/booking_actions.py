"""✅/❌ on the booking card in the admin group."""

from __future__ import annotations

from aiogram import Bot, Router
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.config import AppConfig, Settings
from bot.keyboards.booking import AdminAction, AdminBookingCallback
from bot.services.booking import BookingService
from bot.services.notifications import close_demo_card, notify_client_decision
from bot.views.booking import admin_decided_text

router = Router(name="admin_booking_actions")


@router.callback_query(AdminBookingCallback.filter())
async def decide_booking(
    callback: CallbackQuery,
    callback_data: AdminBookingCallback,
    bot: Bot,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    if not settings.is_admin(callback.from_user.id):
        await callback.answer(texts.ADMIN_NO_ACCESS, show_alert=True)
        return

    confirmed = callback_data.action is AdminAction.CONFIRM
    admin_name = callback.from_user.first_name or texts.ADMIN_NAME_FALLBACK
    booking = await booking_service.decide(
        callback_data.booking_id, confirm=confirmed, admin_name=admin_name
    )
    if booking is None:
        await callback.answer(texts.ADMIN_ALREADY_DECIDED, show_alert=True)
        return

    card = admin_decided_text(
        booking, config, confirmed=confirmed, admin_name=admin_name, decided_at=booking.updated_at
    )
    if isinstance(callback.message, Message):
        await callback.message.edit_text(card, reply_markup=None)
    await close_demo_card(bot, booking, booking.demo_message_id, card)  # the visitor's copy
    await callback.answer(texts.ADMIN_DONE_CONFIRMED if confirmed else texts.ADMIN_DONE_REJECTED)
    await notify_client_decision(bot, config, booking, confirmed=confirmed)
