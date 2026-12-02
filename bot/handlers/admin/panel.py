"""/admin panel, the day schedule and the visit outcome. ADMIN_IDS only."""

from __future__ import annotations

from datetime import date

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.config import AppConfig
from bot.filters.admin import IsAdmin
from bot.keyboards import admin as kb
from bot.keyboards.admin import AdminCallback, PanelAction
from bot.services.admin import AdminService
from bot.utils.screens import show_screen
from bot.views import admin as views
from bot.views.stats import stats_text

router = Router(name="admin_panel")
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())
router.callback_query.filter(IsAdmin())

# Buttons and commands of the panel pressed or sent by someone who is not an admin.
no_access_router = Router(name="admin_no_access")


def admin_name(callback: CallbackQuery) -> str:
    return callback.from_user.first_name or texts.ADMIN_NAME_FALLBACK


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    await message.answer(views.panel_text(), reply_markup=kb.panel_keyboard())


@router.callback_query(AdminCallback.filter(F.action == PanelAction.PANEL))
async def show_panel(callback: CallbackQuery) -> None:
    await show_screen(callback, views.panel_text(), kb.panel_keyboard())
    await callback.answer()


@router.callback_query(AdminCallback.filter(F.action == PanelAction.SCHEDULE))
async def show_schedule_menu(callback: CallbackQuery, admin_service: AdminService) -> None:
    await show_screen(callback, views.schedule_text(), kb.schedule_keyboard(admin_service.today()))
    await callback.answer()


@router.callback_query(AdminCallback.filter(F.action == PanelAction.STATS))
async def show_stats(
    callback: CallbackQuery,
    callback_data: AdminCallback,
    config: AppConfig,
    admin_service: AdminService,
) -> None:
    stats = await admin_service.stats(callback_data.item)
    days = (stats.dates.last - stats.dates.first).days + 1
    await show_screen(callback, stats_text(stats, config), kb.stats_keyboard(days))
    await callback.answer()


@router.callback_query(AdminCallback.filter(F.action == PanelAction.PICK_DAY))
async def pick_day(callback: CallbackQuery, admin_service: AdminService) -> None:
    await show_screen(
        callback, views.schedule_text(), kb.pick_day_keyboard(admin_service.schedule_days())
    )
    await callback.answer()


async def _show_day(
    callback: CallbackQuery, admin_service: AdminService, config: AppConfig, day: date
) -> None:
    schedule = await admin_service.day_schedule(day)
    to_mark = [b for b in schedule.bookings if admin_service.can_mark_outcome(b)]
    whole_days = {b.id for b in schedule.blocks if admin_service.is_whole_day(b)}
    text = views.day_schedule_text(schedule, config, whole_days, has_marks=bool(to_mark))
    await show_screen(callback, text, kb.day_keyboard(day, to_mark, config.locale.tz))


@router.callback_query(AdminCallback.filter(F.action == PanelAction.DAY))
async def show_day(
    callback: CallbackQuery,
    callback_data: AdminCallback,
    config: AppConfig,
    admin_service: AdminService,
) -> None:
    await _show_day(callback, admin_service, config, kb.parse_day(callback_data.day))
    await callback.answer()


@router.callback_query(AdminCallback.filter(F.action == PanelAction.OUTCOME))
async def show_outcome(
    callback: CallbackQuery,
    callback_data: AdminCallback,
    config: AppConfig,
    admin_service: AdminService,
) -> None:
    day = kb.parse_day(callback_data.day)
    booking = await admin_service.booking(callback_data.item)
    if booking is None or not admin_service.can_mark_outcome(booking):
        await _show_day(callback, admin_service, config, day)
        await callback.answer(texts.OUTCOME_NOT_YET, show_alert=True)
        return
    await show_screen(
        callback, views.outcome_text(booking, config), kb.outcome_keyboard(day, booking.id)
    )
    await callback.answer()


@router.callback_query(AdminCallback.filter(F.action.in_({PanelAction.ATTENDED, PanelAction.NO_SHOW})))
async def save_outcome(
    callback: CallbackQuery,
    callback_data: AdminCallback,
    config: AppConfig,
    admin_service: AdminService,
) -> None:
    attended = callback_data.action is PanelAction.ATTENDED
    booking = await admin_service.set_outcome(
        callback_data.item, attended=attended, admin_name=admin_name(callback)
    )
    await _show_day(callback, admin_service, config, kb.parse_day(callback_data.day))
    if booking is None:
        await callback.answer(texts.OUTCOME_NOT_YET, show_alert=True)
        return
    await callback.answer(texts.OUTCOME_SAVED_ATTENDED if attended else texts.OUTCOME_SAVED_NO_SHOW)


@no_access_router.callback_query(AdminCallback.filter())
async def no_access_button(callback: CallbackQuery) -> None:
    await callback.answer(texts.ADMIN_NO_ACCESS, show_alert=True)


@no_access_router.message(Command("admin", "demo_remind", "demo_review", "demo_reset"), F.chat.type == ChatType.PRIVATE)
async def no_access_command(message: Message) -> None:
    await message.answer(texts.COMMAND_ADMIN_ONLY)
