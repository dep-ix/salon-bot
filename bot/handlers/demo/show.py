"""«🔔 Показать напоминание» and «⭐ Показать запрос отзыва» (DEMO_MODE only).

The message goes to the person who pressed, right away, and only for their own
booking. It is the same message as /demo_remind (24 h) and /demo_review; the
review request clears an old rating first, so a take can be recorded again.
"""

from __future__ import annotations

from aiogram import Bot, Router
from aiogram.types import CallbackQuery

from bot import texts
from bot.config import AppConfig, Settings
from bot.db.models import NOT_RATABLE_STATUSES, Booking
from bot.keyboards.demo_show import DemoShowCallback, DemoShowKind
from bot.services.booking import BookingService
from bot.services.demo import PressLimiter
from bot.services.notifications import SendResult, send_reminder, send_review_request

router = Router(name="demo_show")


def refusal(booking: Booking | None, user_id: int, *, demo: bool) -> str | None:
    """Why the button does nothing, or None when the message may be sent."""
    if not demo:
        return texts.DEMO_MODE_OFF
    if booking is None or booking.client.telegram_id != user_id:
        return texts.DEMO_SHOW_ONLY_OWN
    if booking.status in NOT_RATABLE_STATUSES:
        return texts.DEMO_SHOW_NOT_ACTIVE
    return None


async def _send(
    bot: Bot, config: AppConfig, booking_service: BookingService, booking: Booking, kind: DemoShowKind
) -> SendResult:
    if kind is DemoShowKind.REMINDER:
        return await send_reminder(bot, config, booking, second=False, today=booking_service.today())
    booking = await booking_service.reset_review(booking.id) or booking
    return await send_review_request(bot, config, booking)


@router.callback_query(DemoShowCallback.filter())
async def show_demo_message(
    callback: CallbackQuery,
    callback_data: DemoShowCallback,
    bot: Bot,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
    demo_limiter: PressLimiter,
) -> None:
    booking = await booking_service.get(callback_data.booking_id)
    reason = refusal(booking, callback.from_user.id, demo=settings.demo_mode)
    if reason is not None or booking is None:
        await callback.answer(reason, show_alert=True)
        return
    if not demo_limiter.allow(booking.id):
        await callback.answer(texts.DEMO_SHOW_WAIT, show_alert=True)
        return
    result = await _send(bot, config, booking_service, booking, callback_data.kind)
    if result is SendResult.SENT:
        await callback.answer(texts.DEMO_SHOW_SENT)
    else:
        await callback.answer(texts.DEMO_SHOW_FAILED, show_alert=True)
