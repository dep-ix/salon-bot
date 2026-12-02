"""Global error handler: log the traceback, tell the user, never crash.

Registered on the Dispatcher itself (dp.errors), so it sees errors from every router.
"""

from __future__ import annotations

import logging

from aiogram.types import ErrorEvent

from bot import texts

logger = logging.getLogger(__name__)


async def on_error(event: ErrorEvent) -> bool:
    logger.error(
        "Unhandled error in update %s", event.update.update_id, exc_info=event.exception
    )
    try:
        await _notify_user(event)
    except Exception:  # the error message itself must never crash the bot
        logger.exception("Could not send the error message to the user")
    return True


async def _notify_user(event: ErrorEvent) -> None:
    update = event.update
    if update.callback_query is not None:
        await update.callback_query.answer(texts.ERROR_GENERIC, show_alert=True)
    elif update.message is not None:
        await update.message.answer(texts.ERROR_GENERIC)
