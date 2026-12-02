"""«🚫 Закрыть время». ADMIN_IDS only.

Master, date, whole day or a time range, a confirm step that lists affected bookings.
Bookings are never cancelled automatically: the admin taps a separate button for that.
"""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters.callback_data import CallbackQueryFilter
from aiogram.types import CallbackQuery

from bot import texts
from bot.config import AppConfig, Master, Settings
from bot.filters.admin import IsAdmin
from bot.handlers.admin.panel import admin_name
from bot.keyboards import admin as kb
from bot.keyboards.admin import AdminCallback, PanelAction
from bot.services.admin import AdminService
from bot.services.notifications import notify_salon_cancelled
from bot.services.slots import Interval, work_day_for
from bot.utils.screens import show_screen
from bot.views import admin as views

router = Router(name="admin_block_time")
router.callback_query.filter(IsAdmin())


def _on(action: PanelAction) -> CallbackQueryFilter:
    return AdminCallback.filter(F.action == action)


async def _show_menu(callback: CallbackQuery, config: AppConfig, admin_service: AdminService) -> None:
    blocks = await admin_service.upcoming_blocks()
    described = []
    for block in blocks:
        master = admin_service.master(block.master_id)
        name = master.name if master is not None else block.master_id
        whole_day = admin_service.is_whole_day(block)
        period = views.block_period_text(block, config, whole_day=whole_day)
        short = views.block_button_period(block, config, whole_day=whole_day)
        described.append((block, name, period, short))
    lines = [texts.BLOCK_LIST_LINE.format(master=name, period=period) for _, name, period, _ in described]
    reopen = [
        (block, texts.BTN_REOPEN.format(master=name, period=short))
        for block, name, _, short in described
    ]
    await show_screen(
        callback, views.block_menu_text(lines), kb.block_menu_keyboard(config.masters, reopen)
    )


async def _master_or_menu(
    callback: CallbackQuery, data: AdminCallback, config: AppConfig, admin_service: AdminService
) -> Master | None:
    master = admin_service.master(data.master)
    if master is None:  # removed from config.yaml meanwhile
        await _show_menu(callback, config, admin_service)
        await callback.answer()
    return master


def _interval(data: AdminCallback, admin_service: AdminService) -> Interval:
    return admin_service.block_interval(
        kb.parse_day(data.day), kb.parse_time(data.start), kb.parse_time(data.end)
    )


@router.callback_query(_on(PanelAction.BLOCK))
async def block_menu(callback: CallbackQuery, config: AppConfig, admin_service: AdminService) -> None:
    await _show_menu(callback, config, admin_service)
    await callback.answer()


@router.callback_query(_on(PanelAction.BLOCK_MASTER))
async def block_choose_day(
    callback: CallbackQuery, callback_data: AdminCallback, config: AppConfig, admin_service: AdminService
) -> None:
    master = await _master_or_menu(callback, callback_data, config, admin_service)
    if master is None:
        return
    days = [(day, work_day_for(master, day) is not None) for day in admin_service.block_days()]
    await show_screen(callback, views.block_days_text(master), kb.block_days_keyboard(master.id, days))
    await callback.answer()


@router.callback_query(_on(PanelAction.BLOCK_DAY_OFF))
async def block_day_off(callback: CallbackQuery) -> None:
    await callback.answer(texts.BLOCK_DAY_OFF_ALERT, show_alert=True)


@router.callback_query(_on(PanelAction.BLOCK_DAY))
async def block_choose_kind(
    callback: CallbackQuery, callback_data: AdminCallback, config: AppConfig, admin_service: AdminService
) -> None:
    master = await _master_or_menu(callback, callback_data, config, admin_service)
    if master is None:
        return
    day = kb.parse_day(callback_data.day)
    await show_screen(
        callback, views.block_kind_text(master, day), kb.block_kind_keyboard(master.id, day)
    )
    await callback.answer()


@router.callback_query(_on(PanelAction.BLOCK_START))
@router.callback_query(_on(PanelAction.BLOCK_END))
async def block_choose_time(
    callback: CallbackQuery, callback_data: AdminCallback, config: AppConfig, admin_service: AdminService
) -> None:
    master = await _master_or_menu(callback, callback_data, config, admin_service)
    if master is None:
        return
    day = kb.parse_day(callback_data.day)
    start = kb.parse_time(callback_data.start) if callback_data.action is PanelAction.BLOCK_END else None
    times = (
        admin_service.block_starts(master, day)
        if start is None
        else admin_service.block_ends(master, day, start)
    )
    await show_screen(
        callback,
        views.block_times_text(master, day, start),
        kb.block_times_keyboard(master.id, day, times, start),
    )
    await callback.answer()


@router.callback_query(_on(PanelAction.BLOCK_CHECK))
async def block_confirm(
    callback: CallbackQuery, callback_data: AdminCallback, config: AppConfig, admin_service: AdminService
) -> None:
    master = await _master_or_menu(callback, callback_data, config, admin_service)
    if master is None:
        return
    affected = await admin_service.overlapping(master.id, _interval(callback_data, admin_service))
    period = views.period_label(kb.parse_time(callback_data.start), kb.parse_time(callback_data.end))
    text = views.block_confirm_text(master, kb.parse_day(callback_data.day), period, affected, config)
    await show_screen(callback, text, kb.block_confirm_keyboard(callback_data))
    await callback.answer()


@router.callback_query(_on(PanelAction.BLOCK_SAVE))
async def block_save(
    callback: CallbackQuery, callback_data: AdminCallback, config: AppConfig, admin_service: AdminService
) -> None:
    master = await _master_or_menu(callback, callback_data, config, admin_service)
    if master is None:
        return
    closed = await admin_service.close_time(master.id, _interval(callback_data, admin_service))
    period = views.period_label(kb.parse_time(callback_data.start), kb.parse_time(callback_data.end))
    day = kb.parse_day(callback_data.day)
    await show_screen(
        callback,
        views.block_saved_text(master, day, period, closed.affected, config),
        kb.block_saved_keyboard(closed.block.id, has_bookings=bool(closed.affected)),
    )
    await callback.answer(texts.BLOCK_SAVED)


@router.callback_query(_on(PanelAction.BLOCK_CANCEL))
async def block_cancel_bookings(
    callback: CallbackQuery,
    callback_data: AdminCallback,
    bot: Bot,
    config: AppConfig,
    settings: Settings,
    admin_service: AdminService,
) -> None:
    name = admin_name(callback)
    cancelled = await admin_service.cancel_for_block(callback_data.item, name)
    if not cancelled:
        await _show_menu(callback, config, admin_service)
        await callback.answer(texts.BLOCK_NOTHING_TO_CANCEL, show_alert=True)
        return
    await show_screen(
        callback, views.block_cancelled_text(len(cancelled)), kb.back_keyboard(PanelAction.BLOCK)
    )
    await callback.answer()
    for booking in cancelled:
        await notify_salon_cancelled(bot, settings, config, booking, name)


@router.callback_query(_on(PanelAction.BLOCK_REOPEN))
async def block_reopen(
    callback: CallbackQuery, callback_data: AdminCallback, config: AppConfig, admin_service: AdminService
) -> None:
    reopened = await admin_service.reopen(callback_data.item)
    await _show_menu(callback, config, admin_service)
    await callback.answer(texts.BLOCK_REOPENED if reopened else texts.BLOCK_NOT_FOUND)
