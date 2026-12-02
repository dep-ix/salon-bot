"""Collects all routers in the right order."""

from __future__ import annotations

from functools import cache

from aiogram import Router

from bot.handlers.admin import booking_actions, chatid
from bot.handlers.client import booking, menu, start


@cache
def build_root_router() -> Router:
    """Built once: aiogram routers are module-level and can be attached only once."""
    root = Router(name="root")
    root.include_routers(
        chatid.router,
        booking_actions.router,
        start.router,  # commands work at any step of the flow
        *booking.routers,
        menu.router,
        start.fallback_router,  # must stay last
    )
    return root
