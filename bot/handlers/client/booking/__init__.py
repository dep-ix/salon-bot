"""Booking flow routers, in the order they must be included."""

from __future__ import annotations

from bot.handlers.client.booking import confirm, contact, steps

routers = (
    steps.entry_router,
    steps.router,
    contact.router,
    confirm.router,
    confirm.stale_router,  # after all flow handlers
)
