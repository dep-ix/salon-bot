"""Demo mode: what a visitor may see of the admin side.

Privacy is enforced here, before any view gets the data: a booking that is neither
generated demo data nor the viewer's own loses the client's name and phone.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import timedelta

from aiogram import Bot

from bot import texts
from bot.config import AppConfig, Settings
from bot.db.models import Booking
from bot.services.admin import DaySchedule
from bot.services.booking import BookingService
from bot.services.notifications import send_demo_card


def visible_to(booking: Booking, viewer_id: int) -> bool:
    return booking.generated or booking.client.telegram_id == viewer_id


def hidden_copy(booking: Booking) -> Booking:
    """A detached copy without the client: only time, master, service and status."""
    return Booking(
        id=booking.id,
        client_name=texts.DEMO_HIDDEN_CLIENT,
        client_phone="",
        service_id=booking.service_id,
        service_name=booking.service_name,
        master_id=booking.master_id,
        master_name=booking.master_name,
        starts_at=booking.starts_at,
        ends_at=booking.ends_at,
        price=booking.price,
        price_from=booking.price_from,
        status=booking.status,
        client_confirmed_at=booking.client_confirmed_at,
    )


def mask_for_viewer(bookings: Sequence[Booking], viewer_id: int) -> list[Booking]:
    return [b if visible_to(b, viewer_id) else hidden_copy(b) for b in bookings]


def masked_schedule(schedule: DaySchedule, viewer_id: int) -> tuple[DaySchedule, bool]:
    """The day schedule a demo visitor sees, and whether something was hidden."""
    hidden = any(not visible_to(b, viewer_id) for b in schedule.bookings)
    masked = DaySchedule(schedule.day, mask_for_viewer(schedule.bookings, viewer_id), schedule.blocks)
    return masked, hidden


def wants_demo_card(settings: Settings, user_id: int) -> bool:
    """Demo visitors (not the real admins) get a copy of the admin card."""
    return settings.demo_mode and not settings.is_admin(user_id)


async def send_demo_card_if_needed(
    bot: Bot,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
    booking: Booking,
    user_id: int,
) -> None:
    if not wants_demo_card(settings, user_id):
        return
    message_id = await send_demo_card(bot, config, booking)
    if message_id is not None:
        await booking_service.set_demo_message(booking.id, message_id)


class PressLimiter:
    """One press per key (booking №) per `cooldown`: «Показать ...» buttons.

    Kept in memory: a restart only forgets who pressed in the last few seconds.
    """

    def __init__(self, cooldown: timedelta, clock: Callable[[], float] = time.monotonic) -> None:
        self._cooldown = cooldown.total_seconds()
        self._clock = clock
        self._last: dict[int, float] = {}

    def allow(self, key: int) -> bool:
        now = self._clock()
        last = self._last.get(key)
        if last is not None and now - last < self._cooldown:
            return False
        self._last = {k: t for k, t in self._last.items() if now - t < self._cooldown}
        self._last[key] = now
        return True
