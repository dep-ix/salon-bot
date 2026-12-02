"""Demo and testing commands (ADMIN_IDS only, private chat).

/demo_remind <№> [24|2]: sends a reminder now. The sent flags are not changed,
so the real reminder still comes.
/demo_review <№>: asks for a rating now (an old rating of that visit is cleared first).
/demo_reset: wipes all data and fills the bot with fictional demo data (DEMO_MODE only).

A generated booking has no real client chat: its messages go to the admin who typed the command.
"""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.config import AppConfig, Settings
from bot.db.models import NOT_RATABLE_STATUSES, Booking
from bot.filters.admin import IsAdmin
from bot.keyboards.demo import DemoResetCallback, demo_reset_keyboard
from bot.keyboards.main_menu import home_keyboard
from bot.services.admin import AdminService
from bot.services.booking import BookingService
from bot.services.notifications import SendResult, send_reminder, send_review_request
from bot.services.reminders import ReminderKind, kind_for_hours
from bot.services.seed import reset_demo_data
from bot.services.sheets.sync import SheetSync
from bot.views.stats import days_label

logger = logging.getLogger(__name__)

router = Router(name="admin_demo")
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE, IsAdmin())


def parse_args(args: str | None, config: AppConfig) -> tuple[int, ReminderKind] | None:
    """«12» -> (12, first reminder); «12 2» -> (12, second reminder); None if invalid."""
    parts = (args or "").split()
    if not parts or len(parts) > 2 or not all(p.isdigit() for p in parts):
        return None
    hours = int(parts[1]) if len(parts) == 2 else config.reminders.first_hours_before
    kind = kind_for_hours(hours, config.reminders)
    return None if kind is None else (int(parts[0]), kind)


def parse_booking_id(args: str | None) -> int | None:
    parts = (args or "").split()
    return int(parts[0]) if len(parts) == 1 and parts[0].isdigit() else None


def recipient(booking: Booking, admin_id: int) -> int | None:
    """None: the real client. A generated booking goes to the admin instead."""
    return admin_id if booking.generated else None


def sent_template(booking: Booking, result: SendResult, *, to_client: str, to_you: str, failed: str) -> str:
    if result is not SendResult.SENT:
        return failed
    return to_you if booking.generated else to_client


@router.message(Command("demo_remind"))
async def cmd_demo_remind(
    message: Message,
    command: CommandObject,
    bot: Bot,
    config: AppConfig,
    admin_service: AdminService,
) -> None:
    parsed = parse_args(command.args, config)
    if parsed is None or message.from_user is None:
        await message.answer(
            texts.DEMO_REMIND_USAGE.format(second=config.reminders.second_hours_before)
        )
        return
    booking_id, kind = parsed
    booking = await admin_service.booking(booking_id)
    if booking is None:
        await message.answer(texts.DEMO_REMIND_NOT_FOUND.format(id=booking_id))
        return
    result = await send_reminder(
        bot,
        config,
        booking,
        second=kind is ReminderKind.SECOND,
        today=admin_service.today(),
        chat_id=recipient(booking, message.from_user.id),
    )
    template = sent_template(
        booking,
        result,
        to_client=texts.DEMO_REMIND_SENT,
        to_you=texts.DEMO_REMIND_SENT_TO_YOU,
        failed=texts.DEMO_REMIND_FAILED,
    )
    await message.answer(template.format(id=booking_id))


@router.message(Command("demo_review"))
async def cmd_demo_review(
    message: Message,
    command: CommandObject,
    bot: Bot,
    config: AppConfig,
    booking_service: BookingService,
) -> None:
    booking_id = parse_booking_id(command.args)
    if booking_id is None or message.from_user is None:
        await message.answer(texts.DEMO_REVIEW_USAGE)
        return
    booking = await booking_service.get(booking_id)
    if booking is None:
        await message.answer(texts.DEMO_REMIND_NOT_FOUND.format(id=booking_id))
        return
    if booking.status in NOT_RATABLE_STATUSES:
        await message.answer(texts.DEMO_REVIEW_NOT_ALLOWED.format(id=booking_id))
        return
    booking = await booking_service.reset_review(booking_id) or booking
    result = await send_review_request(
        bot, config, booking, chat_id=recipient(booking, message.from_user.id)
    )
    template = sent_template(
        booking,
        result,
        to_client=texts.DEMO_REVIEW_SENT,
        to_you=texts.DEMO_REVIEW_SENT_TO_YOU,
        failed=texts.DEMO_REVIEW_FAILED,
    )
    await message.answer(template.format(id=booking_id))


@router.message(Command("demo_reset"))
async def cmd_demo_reset(message: Message, config: AppConfig, settings: Settings) -> None:
    if not settings.demo_mode:
        await message.answer(texts.DEMO_COMMAND_MODE_OFF)
        return
    await message.answer(
        texts.DEMO_RESET_ASK.format(
            past=days_label(config.demo.past_days), ahead=days_label(config.booking.horizon_days)
        ),
        reply_markup=demo_reset_keyboard(),
    )


@router.callback_query(DemoResetCallback.filter())
async def demo_reset_answer(
    callback: CallbackQuery,
    callback_data: DemoResetCallback,
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
    sheet_sync: SheetSync | None,
) -> None:
    message = callback.message
    await callback.answer()
    if not isinstance(message, Message):
        return
    if not callback_data.confirm:
        await message.edit_text(texts.DEMO_RESET_CANCELLED)
        return
    if not settings.demo_mode:
        await message.edit_text(texts.DEMO_COMMAND_MODE_OFF)
        return
    await message.edit_text(texts.DEMO_RESET_RUNNING)  # also removes the buttons: no double run
    result = await reset_demo_data(booking_service.sessions, config, booking_service.now())
    if sheet_sync is None:
        sheet = texts.DEMO_RESET_SHEET_OFF
    elif await sheet_sync.rebuild():
        sheet = texts.DEMO_RESET_SHEET_OK
    else:
        sheet = texts.DEMO_RESET_SHEET_FAILED
    logger.info("Demo reset by an admin: %s bookings", result.bookings)
    await message.edit_text(
        texts.DEMO_RESET_DONE.format(bookings=result.bookings, clients=result.clients, sheet=sheet),
        reply_markup=home_keyboard(),  # next step for the video: the main menu
    )
