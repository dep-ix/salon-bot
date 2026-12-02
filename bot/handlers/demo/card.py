"""✅/❌ on the admin card copy a demo visitor gets for their own booking."""

from __future__ import annotations

from aiogram import Bot, Router
from aiogram.types import CallbackQuery

from bot import texts
from bot.config import AppConfig, Settings
from bot.keyboards.booking import AdminAction, DemoCardCallback
from bot.services.booking import BookingService
from bot.services.notifications import close_cards, notify_client_decision
from bot.views.booking import admin_decided_text

router = Router(name="demo_card")


@router.callback_query(DemoCardCallback.filter())
async def decide_own_booking(
    callback: CallbackQuery,
    callback_data: DemoCardCallback,
    bot: Bot,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
) -> None:
    user = callback.from_user
    booking = await booking_service.get(callback_data.booking_id)
    is_admin = settings.is_admin(user.id)
    if booking is None:
        await callback.answer(texts.ADMIN_ALREADY_DECIDED, show_alert=True)
        return
    if not is_admin and (not settings.demo_mode or booking.client.telegram_id != user.id):
        await callback.answer(texts.DEMO_ONLY_OWN, show_alert=True)
        return

    confirmed = callback_data.action is AdminAction.CONFIRM
    decider = (user.first_name or texts.ADMIN_NAME_FALLBACK) if is_admin else texts.DEMO_DECIDER_NAME
    decided = await booking_service.decide(booking.id, confirm=confirmed, admin_name=decider)
    if decided is None:
        await callback.answer(texts.ADMIN_ALREADY_DECIDED, show_alert=True)
        return

    card = admin_decided_text(
        decided, config, confirmed=confirmed, admin_name=decider, decided_at=decided.updated_at
    )
    # The real card in the admin group and this copy show the same result.
    await close_cards(
        bot,
        settings,
        decided,
        card,
        admin_message_id=decided.admin_message_id,
        demo_message_id=decided.demo_message_id,
    )
    await callback.answer(texts.ADMIN_DONE_CONFIRMED if confirmed else texts.ADMIN_DONE_REJECTED)
    await notify_client_decision(bot, config, decided, confirmed=confirmed)
