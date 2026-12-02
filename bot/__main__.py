"""Entry point: python -m bot"""

from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import suppress
from datetime import timedelta

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import SimpleEventIsolation
from pydantic import ValidationError

from bot.bot_profile import setup_bot_profile
from bot.config import AppConfig, Settings, load_config, load_settings
from bot.db.engine import create_engine, create_session_factory, init_db
from bot.handlers import build_root_router
from bot.handlers.errors import on_error
from bot.logging_setup import setup_logging
from bot.services.admin import AdminService
from bot.services.booking import BookingService
from bot.services.demo import PressLimiter
from bot.services import reminders as reminder_jobs
from bot.services import reviews as review_jobs
from bot.services.reminders import ReminderWorker
from bot.services.reviews import ReviewWorker
from bot.services.scheduler import BackgroundJobs
from bot.services.sheets.sync import SheetSync, build_sheet_sync

logger = logging.getLogger("bot")


def build_dispatcher(
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
    sheet_sync: SheetSync | None = None,
) -> Dispatcher:
    # Event isolation: updates of one user are handled one at a time,
    # so a double tap can never run the same step twice in parallel.
    dispatcher = Dispatcher(
        events_isolation=SimpleEventIsolation(),
        config=config,
        settings=settings,
        booking_service=booking_service,
        admin_service=AdminService(booking_service),
        sheet_sync=sheet_sync,
        demo_limiter=PressLimiter(timedelta(seconds=config.demo.show_button_cooldown_seconds)),
    )
    dispatcher.errors.register(on_error)
    dispatcher.include_router(build_root_router())
    return dispatcher


async def run() -> None:
    config = load_config()
    settings = load_settings()
    setup_logging(config.logging)

    if not settings.admin_ids:
        logger.warning("ADMIN_IDS is empty: admin commands are disabled")
    if settings.admin_chat_id is None:
        logger.warning("ADMIN_CHAT_ID is empty: admin notifications are disabled")

    engine = create_engine(config.database.file_path)
    await init_db(engine)
    sessions = create_session_factory(engine)
    sheet_sync = build_sheet_sync(config, settings, sessions)
    booking_service = BookingService(
        config,
        sessions,
        on_change=sheet_sync.wake if sheet_sync else None,
        admin_ids=settings.admin_ids,
    )

    bot = Bot(
        token=settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = build_dispatcher(config, settings, booking_service, sheet_sync)
    sync_task = asyncio.create_task(sheet_sync.run()) if sheet_sync else None
    jobs = BackgroundJobs(config.locale.tz)
    every = config.reminders.check_interval_seconds
    jobs.add(reminder_jobs.JOB_ID, ReminderWorker(bot, config, sessions).check, every)
    jobs.add(review_jobs.JOB_ID, ReviewWorker(bot, config, sessions).check, every)
    try:
        me = await bot.get_me()
        logger.info("Starting @%s (salon: %s)", me.username, config.salon.name)
        await setup_bot_profile(bot, config, settings)
        jobs.start()  # reads due reminders and reviews from the database: restarts are safe
        await dispatcher.start_polling(bot)
    finally:
        jobs.stop()
        if sync_task is not None:
            sync_task.cancel()
            with suppress(asyncio.CancelledError):
                await sync_task
        await bot.session.close()
        await engine.dispose()
        logger.info("Bot stopped")


def main() -> None:
    try:
        asyncio.run(run())
    except ValidationError as exc:
        # include_input=False: never print values from .env (they may be secrets)
        print(f"Settings error ({exc.title}). Check .env and config.yaml:", file=sys.stderr)
        for error in exc.errors(include_input=False, include_url=False):
            location = ".".join(str(part) for part in error["loc"])
            print(f"  - {location}: {error['msg']}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
