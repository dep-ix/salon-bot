"""Every keyboard fits a phone screen: no label is cut off with «...» (Part 2 polish)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, time, timedelta

from aiogram.types import InlineKeyboardMarkup

from bot import texts
from bot.config import AppConfig
from bot.db.models import BlockedTime, Booking, BookingStatus
from bot.keyboards import admin as admin_kb
from bot.keyboards import booking as booking_kb
from bot.keyboards import demo as demo_kb
from bot.keyboards import demo_show as demo_show_kb
from bot.keyboards import main_menu as menu_kb
from bot.keyboards import manage as manage_kb
from bot.keyboards import reviews as reviews_kb
from bot.keyboards.booking import Step
from bot.keyboards.layout import columns_for, fit_words, fits, label_width
from bot.services.booking import DayAvailability, DayStatus
from bot.services.slots import at
from bot.views.admin import block_button_period

DAY = date(2026, 12, 8)
LONG_NAME = "Анастасия-Виктория Константинопольская"


def visit(config: AppConfig, service_index: int, client: str = LONG_NAME) -> Booking:
    service = config.services[service_index]
    start = at(DAY, time(14), config.locale.tz)
    return Booking(
        id=1000 + service_index,
        client_name=client,
        service_id=service.id,
        service_name=service.name,
        master_id="dina",
        master_name="Дина",
        starts_at=start,
        ends_at=start + service.duration,
        status=BookingStatus.CONFIRMED,
    )


def all_keyboards(config: AppConfig) -> Iterator[tuple[str, InlineKeyboardMarkup]]:
    tz = config.locale.tz
    days = [DAY + timedelta(days=i) for i in range(14)]
    starts = [at(DAY, time(10), tz) + timedelta(minutes=30 * i) for i in range(20)]
    availability = [DayAvailability(d, list(DayStatus)[i % len(DayStatus)]) for i, d in enumerate(days)]
    bookings = [visit(config, i) for i in range(len(config.services))]
    block = BlockedTime(id=7, master_id="marina", starts_at=starts[3], ends_at=starts[9])
    for demo in (True, False):
        yield "main menu", menu_kb.main_menu_keyboard(demo=demo)
    yield "contacts", menu_kb.contacts_keyboard("https://yandex.ru/maps/")
    yield "services", menu_kb.services_keyboard()
    yield "next steps", menu_kb.next_steps_keyboard()
    yield "book again", menu_kb.book_again_keyboard()
    yield "home", menu_kb.home_keyboard()

    yield "categories", booking_kb.categories_keyboard(config.categories)
    for category in config.categories:
        yield "services", booking_kb.services_keyboard(config.services_in(category.id))
    for service in config.services:
        yield "masters", booking_kb.masters_keyboard(config.masters_for(service.id))
    yield "dates", booking_kb.dates_keyboard(availability)
    yield "times", booking_kb.times_keyboard(starts)
    yield "contact", booking_kb.contact_keyboard()
    yield "name", booking_kb.name_keyboard("Анастасия", Step.PHONE)
    yield "phone", booking_kb.phone_keyboard()
    yield "confirm", booking_kb.confirm_keyboard()
    yield "slot taken", booking_kb.slot_taken_keyboard(starts[:3])
    yield "admin card", booking_kb.admin_card_keyboard(1)
    yield "demo card", booking_kb.demo_card_keyboard(1)

    yield "my list", manage_kb.my_list_keyboard(bookings, tz)
    for can_change in (True, False):
        for demo in (True, False):
            yield "my card", manage_kb.my_card_keyboard(1, can_change=can_change, demo=demo)
    yield "demo show", demo_show_kb.demo_show_keyboard(1)
    yield "move dates", manage_kb.move_dates_keyboard(1, availability)
    yield "move times", manage_kb.move_times_keyboard(1, starts)
    yield "move confirm", manage_kb.move_confirm_keyboard(1, starts[0])
    yield "moved", manage_kb.moved_keyboard()
    yield "cancel confirm", manage_kb.cancel_confirm_keyboard(1)
    yield "cancelled", manage_kb.cancelled_keyboard()
    for with_changes in (True, False):
        yield "reminder", manage_kb.reminder_keyboard(1, with_changes=with_changes)

    yield "panel", admin_kb.panel_keyboard()
    for period in (7, 30):
        yield "stats", admin_kb.stats_keyboard(period)
        yield "demo stats", demo_kb.demo_stats_keyboard(period)
    yield "schedule", admin_kb.schedule_keyboard(DAY)
    yield "pick day", admin_kb.pick_day_keyboard(days)
    yield "day", admin_kb.day_keyboard(DAY, bookings, tz)
    yield "outcome", admin_kb.outcome_keyboard(DAY, 1)
    for whole_day in (True, False):
        label = texts.BTN_REOPEN.format(
            master="Марина", period=block_button_period(block, config, whole_day=whole_day)
        )
        yield "block menu", admin_kb.block_menu_keyboard(config.masters, [(block, label)])
    yield "block days", admin_kb.block_days_keyboard("dina", [(d, d.weekday() < 6) for d in days])
    yield "block kind", admin_kb.block_kind_keyboard("dina", DAY)
    times = [s.time() for s in starts]
    yield "block start", admin_kb.block_times_keyboard("dina", DAY, times, None)
    yield "block end", admin_kb.block_times_keyboard("dina", DAY, times, times[0])
    for has_bookings in (True, False):
        yield "block saved", admin_kb.block_saved_keyboard(1, has_bookings=has_bookings)

    yield "demo panel", demo_kb.demo_panel_keyboard()
    yield "demo schedule", demo_kb.demo_schedule_keyboard(DAY)
    yield "demo pick day", demo_kb.demo_pick_day_keyboard(days)
    yield "demo reset", demo_kb.demo_reset_keyboard()

    yield "rating", reviews_kb.rating_keyboard(1)
    yield "yandex", reviews_kb.yandex_keyboard(config)
    yield "skip", reviews_kb.skip_keyboard(1)


def test_every_button_fits_its_row(config: AppConfig) -> None:
    problems = [
        f"{name}: «{button.text}» ({label_width(button.text)} letters, {len(row)} in a row)"
        for name, markup in all_keyboards(config)
        for row in markup.inline_keyboard
        for button in row
        if not fits(button.text, len(row))
    ]
    assert not problems, "\n".join(problems)


def test_long_rows_have_at_most_two_buttons(config: AppConfig) -> None:
    for name, markup in all_keyboards(config):
        for row in markup.inline_keyboard:
            if any(label_width(b.text) > label_width(texts.BTN_TOMORROW) for b in row):
                assert len(row) <= 2 or all(fits(b.text, len(row)) for b in row), name


def test_label_width() -> None:
    assert label_width("← Назад") == 7
    assert label_width("💇\u200d♀️ Волосы") == 9  # one emoji made of several characters
    assert label_width("✏️ Изменить") == 11


def test_fit_words_cuts_whole_words() -> None:
    prefix = "Вт 08.12, 12:00, "
    assert fit_words(prefix, "Маникюр с покрытием") == "Вт 08.12, 12:00, Маникюр с покрытием"
    assert fit_words(prefix, "Коррекция и окрашивание бровей") == "Вт 08.12, 12:00, Коррекция"
    assert fit_words("❔ 14:00 ", "Константинопольская" * 3) == "❔ 14:00"


def test_columns_for() -> None:
    assert columns_for(["💅 Ногти", "💇 Волосы"], 2) == 2
    assert columns_for(["💅 Ногти", "✨ Брови и ресницы"], 2) == 1


def test_my_list_button_keeps_the_start_of_the_service(config: AppConfig) -> None:
    longest = max(range(len(config.services)), key=lambda i: len(config.services[i].name))
    markup = manage_kb.my_list_keyboard([visit(config, longest)], config.locale.tz)
    label = markup.inline_keyboard[0][0].text
    assert label.startswith("Вт 08.12, 14:00, ") and fits(label, 1)
