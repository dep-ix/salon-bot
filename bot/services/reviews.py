"""«Как всё прошло?» after the visit (stage 4).

Restart-safe like the reminders: every check reads due visits from the database, marks the
request as sent (compare-and-set) and only then sends it. A network error clears the mark.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig, Reviews
from bot.db import repository as repo
from bot.db.models import Booking
from bot.services.notifications import SendResult, send_review_request
from bot.services.reminders import counts_as_attended

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]
JOB_ID = "reviews"


def is_review_due(booking: Booking, rules: Reviews, now: datetime) -> bool:
    """`request_after_hours` after the visit ended, not later than the window, visit happened."""
    if booking.generated or booking.rating is not None or booking.review_requested_at is not None:
        return False
    send_at = booking.ends_at + rules.request_after
    if not send_at <= now <= send_at + rules.request_window:
        return False
    return counts_as_attended(booking, now, rules.auto_attended_after)


class ReviewWorker:
    def __init__(
        self,
        bot: Bot,
        config: AppConfig,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock | None = None,
    ) -> None:
        self._bot = bot
        self._config = config
        self._rules = config.reviews
        self._sessions = sessions
        self._clock = clock or (lambda: datetime.now(config.locale.tz))

    async def check(self) -> int:
        """Sends every due review request. Returns how many were sent."""
        try:
            return await self._check()
        except Exception:  # a background job must survive any error
            logger.exception("Review check failed")
            return 0

    async def _check(self) -> int:
        now = self._clock()
        latest_end = now - self._rules.request_after
        earliest_end = latest_end - self._rules.request_window
        async with self._sessions() as session:
            candidates = await repo.review_candidates(session, earliest_end, latest_end)
        sent = 0
        for booking in candidates:
            if is_review_due(booking, self._rules, now) and await self._send(booking, now):
                sent += 1
        return sent

    async def _send(self, booking: Booking, now: datetime) -> bool:
        async with self._sessions() as session, session.begin():
            if not await repo.claim_review_request(session, booking.id, now):
                return False
        result = await send_review_request(self._bot, self._config, booking)
        if result is SendResult.RETRY:
            async with self._sessions() as session, session.begin():
                await repo.release_review_request(session, booking.id)
            return False
        logger.info("Review request for booking #%s: %s", booking.id, result.value)
        return result is SendResult.SENT
