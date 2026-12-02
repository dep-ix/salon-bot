"""«👀 Как это видит администратор»: a read-only admin view for demo visitors."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery

from bot import texts
from bot.config import AppConfig, Settings
from bot.keyboards import demo as kb
from bot.keyboards.admin import parse_day
from bot.keyboards.demo import DemoAction, DemoCallback
from bot.keyboards.main_menu import MenuAction, MenuCallback
from bot.services.admin import AdminService
from bot.services.demo import masked_schedule
from bot.utils.screens import show_screen
from bot.views import admin as admin_views
from bot.views.stats import stats_text

router = Router(name="demo_panel")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


async def _demo_off(callback: CallbackQuery, settings: Settings) -> bool:
    if settings.demo_mode:
        return False
    await callback.answer(texts.DEMO_MODE_OFF, show_alert=True)
    return True


@router.callback_query(MenuCallback.filter(F.action == MenuAction.DEMO_ADMIN))
@router.callback_query(DemoCallback.filter(F.action == DemoAction.PANEL))
async def show_panel(callback: CallbackQuery, settings: Settings) -> None:
    if await _demo_off(callback, settings):
        return
    await show_screen(callback, texts.DEMO_PANEL, kb.demo_panel_keyboard())
    await callback.answer()


@router.callback_query(DemoCallback.filter(F.action == DemoAction.SCHEDULE))
async def show_schedule_menu(
    callback: CallbackQuery, settings: Settings, admin_service: AdminService
) -> None:
    if await _demo_off(callback, settings):
        return
    await show_screen(
        callback, admin_views.schedule_text(), kb.demo_schedule_keyboard(admin_service.today())
    )
    await callback.answer()


@router.callback_query(DemoCallback.filter(F.action == DemoAction.PICK_DAY))
async def pick_day(callback: CallbackQuery, settings: Settings, admin_service: AdminService) -> None:
    if await _demo_off(callback, settings):
        return
    await show_screen(
        callback, admin_views.schedule_text(), kb.demo_pick_day_keyboard(admin_service.schedule_days())
    )
    await callback.answer()


@router.callback_query(DemoCallback.filter(F.action == DemoAction.DAY))
async def show_day(
    callback: CallbackQuery,
    callback_data: DemoCallback,
    config: AppConfig,
    settings: Settings,
    admin_service: AdminService,
) -> None:
    if await _demo_off(callback, settings):
        return
    schedule = await admin_service.day_schedule(parse_day(callback_data.day))
    masked, hidden = masked_schedule(schedule, callback.from_user.id)
    whole_days = {b.id for b in masked.blocks if admin_service.is_whole_day(b)}
    text = admin_views.day_schedule_text(masked, config, whole_days, has_marks=False)
    if hidden:
        text = f"{text}\n\n{texts.DEMO_HIDDEN_LEGEND}"
    await show_screen(callback, text, kb.demo_back_keyboard(DemoAction.SCHEDULE))
    await callback.answer()


@router.callback_query(DemoCallback.filter(F.action == DemoAction.STATS))
async def show_stats(
    callback: CallbackQuery,
    callback_data: DemoCallback,
    config: AppConfig,
    settings: Settings,
    admin_service: AdminService,
) -> None:
    """Only totals and percentages: no client data."""
    if await _demo_off(callback, settings):
        return
    stats = await admin_service.stats(callback_data.item)
    days = (stats.dates.last - stats.dates.first).days + 1
    await show_screen(callback, stats_text(stats, config), kb.demo_stats_keyboard(days))
    await callback.answer()
