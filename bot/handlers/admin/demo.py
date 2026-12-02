"""/demo_remind <№> [24|2]: sends a reminder now, for testing and the demo video.

ADMIN_IDS only, private chat. The sent flags are not changed, so the real reminder still comes.
"""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from bot import texts
from bot.config import AppConfig
from bot.filters.admin import IsAdmin
from bot.services.admin import AdminService
from bot.services.notifications import SendResult, send_reminder
from bot.services.reminders import ReminderKind, kind_for_hours

router = Router(name="admin_demo")
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())


def parse_args(args: str | None, config: AppConfig) -> tuple[int, ReminderKind] | None:
    """«12» -> (12, first reminder); «12 2» -> (12, second reminder); None if invalid."""
    parts = (args or "").split()
    if not parts or len(parts) > 2 or not all(p.isdigit() for p in parts):
        return None
    hours = int(parts[1]) if len(parts) == 2 else config.reminders.first_hours_before
    kind = kind_for_hours(hours, config.reminders)
    return None if kind is None else (int(parts[0]), kind)


@router.message(Command("demo_remind"))
async def cmd_demo_remind(
    message: Message,
    command: CommandObject,
    bot: Bot,
    config: AppConfig,
    admin_service: AdminService,
) -> None:
    parsed = parse_args(command.args, config)
    if parsed is None:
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
        bot, config, booking, second=kind is ReminderKind.SECOND, today=admin_service.today()
    )
    template = texts.DEMO_REMIND_SENT if result is SendResult.SENT else texts.DEMO_REMIND_FAILED
    await message.answer(template.format(id=booking_id))
