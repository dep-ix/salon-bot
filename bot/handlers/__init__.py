"""Collects all routers in the right order."""

from __future__ import annotations

from functools import cache

from aiogram import Router

from bot.handlers.admin import block_time, booking_actions, chatid, panel
from bot.handlers.admin import demo as admin_demo
from bot.handlers.client import booking, menu, my_bookings, reviews, start
from bot.handlers.demo import card as demo_card
from bot.handlers.demo import panel as demo_panel
from bot.handlers.demo import show as demo_show


@cache
def build_root_router() -> Router:
    """Built once: aiogram routers are module-level and can be attached only once."""
    root = Router(name="root")
    root.include_routers(
        chatid.router,
        booking_actions.router,
        demo_card.router,  # ✅/❌ on a demo visitor's copy of the admin card
        demo_show.router,  # «Показать напоминание / запрос отзыва» (demo)
        panel.router,
        block_time.router,
        admin_demo.router,
        panel.no_access_router,  # after every admin router
        start.router,  # commands work at any step of the flow
        reviews.router,
        my_bookings.router,
        demo_panel.router,
        *booking.routers,
        menu.router,
        start.fallback_router,  # must stay last
    )
    return root
