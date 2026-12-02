"""Collects all routers in the right order."""

from __future__ import annotations

from aiogram import Router

from bot.handlers.admin import chatid
from bot.handlers.client import menu, start


def build_root_router() -> Router:
    root = Router(name="root")
    root.include_routers(
        chatid.router,
        start.router,
        menu.router,
        start.fallback_router,  # must stay last
    )
    return root
