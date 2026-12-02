"""Collects all routers in the right order."""

from __future__ import annotations

from functools import cache

from aiogram import Router

from bot.handlers.admin import block_time, booking_actions, chatid, demo, panel
from bot.handlers.client import booking, menu, my_bookings, start


@cache
def build_root_router() -> Router:
    """Built once: aiogram routers are module-level and can be attached only once."""
    root = Router(name="root")
    root.include_routers(
        chatid.router,
        booking_actions.router,
        panel.router,
        block_time.router,
        demo.router,
        panel.no_access_router,  # after every admin router
        start.router,  # commands work at any step of the flow
        my_bookings.router,
        *booking.routers,
        menu.router,
        start.fallback_router,  # must stay last
    )
    return root
