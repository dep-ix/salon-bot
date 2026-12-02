"""Text style rules of the project: no dashes, bullets, middle dots, arrows or stock phrases.

Checks every string in bot/texts.py and real rendered samples of every user-facing view
(bot texts, admin cards, sheet headers and notes, bot description, README).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bot import texts
from bot.bot_profile import build_commands, build_description, build_short_description
from bot.config import PROJECT_ROOT, AppConfig, Settings
from bot.db.models import BlockedTime, Booking, BookingStatus, Client
from bot.services.admin import DaySchedule
from bot.services import seed
from bot.services.booking import Moved
from bot.services.demo import mask_for_viewer
from bot.services.seed import generate
from bot.services.stats import compute_stats
from bot.services.summary import Period
from bot.services.sheets import layout
from bot.utils.formatting import format_opening_hours, plural
from bot.views import admin as admin_views
from bot.views import booking as booking_views
from bot.views import info
from bot.views import manage as manage_views
from bot.views import reviews as review_views
from bot.views.stats import stats_text

BANNED_CHARACTERS = {
    "—": "em dash",
    "–": "en dash",
    "·": "middle dot",
    "•": "bullet",
    "→": "arrow",
    "⟶": "arrow",
    "←": "arrow (only «← Назад» may have it)",
}
ALLOWED_WITH_ARROW = (texts.BTN_BACK,)
STOCK_PHRASES = ("Отлично!", "Готово!", "Превосходно", "Рады видеть", "Супер!")

STARTS_AT = datetime(2026, 12, 8, 11, 0, tzinfo=UTC)  # Tuesday 14:00 Moscow


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, tuple | list):
        for item in value:
            yield from _strings(item)


def texts_module_strings() -> list[tuple[str, str]]:
    return [
        (name, text)
        for name, value in vars(texts).items()
        if name.isupper()
        for text in _strings(value)
    ]


def sample_booking(**overrides: Any) -> Booking:
    values: dict[str, Any] = {
        "id": 12,
        "client": Client(telegram_id=555, name="Мария", phone="+79990004567"),
        "client_name": "Мария",
        "client_phone": "+79990004567",
        "service_id": "manicure",
        "service_name": "Маникюр с покрытием",
        "master_id": "dina",
        "master_name": "Дина",
        "starts_at": STARTS_AT,
        "ends_at": STARTS_AT + timedelta(minutes=90),
        "price": 2800,
        "price_from": False,
        "status": BookingStatus.NEW,
        "created_at": STARTS_AT - timedelta(days=2),
        "updated_at": STARTS_AT - timedelta(days=2),
    }
    values.update(overrides)
    return Booking(**values)


def rendered_samples(config: AppConfig, settings: Settings) -> list[tuple[str, str]]:
    """Real output of the views. Add every new user-facing view here."""
    booking = sample_booking()
    decided_at = STARTS_AT - timedelta(days=1)
    samples: list[tuple[str, str]] = [
        ("description", build_description(config, settings)),
        ("short description", build_short_description(config, settings)),
        *((f"command {c.command}", c.description) for c in build_commands()),
        ("greeting", info.greeting_text(config, "Мария")),
        ("services", info.services_text(config)),
        ("contacts", info.contacts_text(config)),
        ("opening hours", "\n".join(format_opening_hours(config.salon.opening_hours))),
        ("booking created", booking_views.created_text(booking, config)),
        ("admin card", booking_views.admin_card_text(booking, config)),
        *(
            (
                f"admin decided {confirmed}",
                booking_views.admin_decided_text(
                    booking, config, confirmed=confirmed, admin_name="Дина", decided_at=decided_at
                ),
            )
            for confirmed in (True, False)
        ),
        *(
            (
                f"client decision {confirmed}",
                booking_views.client_decision_text(booking, config, confirmed=confirmed),
            )
            for confirmed in (True, False)
        ),
        *(("sheet column", title) for title in texts.SHEET_COLUMNS),
        *(("sheet status", title) for title in texts.SHEET_STATUSES.values()),
        *_summary_strings(config),
        *_stage3_samples(config, booking),
        *_stage4_samples(config, booking),
    ]
    return samples


def _stage4_samples(config: AppConfig, booking: Booking) -> Iterator[tuple[str, str]]:
    """Menu, reviews, low rating alert, stats, demo view and demo commands."""
    for demo in (True, False):
        yield ("start without banner", info.start_text_without_banner(config, "Мария", demo=demo))
        yield ("menu", info.menu_text(demo=demo))
    yield ("review request", review_views.review_request_text(booking, config))
    for rating in range(1, 6):
        yield ("rated", review_views.rated_text(rating))
        yield ("comment thanks", review_views.comment_thanks_text(rating))
        yield ("skipped", review_views.skipped_text(rating, config))
    rated = sample_booking(rating=2, review_comment="Пришлось ждать мастера почти 20 минут.")
    for state in review_views.CommentState:
        alert = review_views.low_rating_alert_text(rated, config, state)
        yield ("low rating alert", alert)
        yield ("demo alert copy", review_views.demo_copy_text(texts.DEMO_ALERT_HEADER, alert))
    card = booking_views.admin_card_text(booking, config)
    yield ("demo card", review_views.demo_copy_text(texts.DEMO_CARD_HEADER, card, texts.DEMO_CARD_HINT))
    today = STARTS_AT.date()
    seeded = generate(config, STARTS_AT)
    for period in (Period.LAST_7_DAYS, Period.LAST_30_DAYS):
        stats = compute_stats(seeded.bookings, seeded.blocks, config, period, today, STARTS_AT)
        yield ("stats", stats_text(stats, config))
    yield ("stats empty", stats_text(compute_stats([], [], config, Period.LAST_7_DAYS, today, STARTS_AT), config))
    hidden = DaySchedule(today, mask_for_viewer([booking], viewer_id=1), [])
    yield ("demo day", admin_views.day_schedule_text(hidden, config, set(), has_marks=False))
    yield ("demo reset ask", texts.DEMO_RESET_ASK.format(past=30, ahead=14))
    for sheet in (texts.DEMO_RESET_SHEET_OK, texts.DEMO_RESET_SHEET_FAILED, texts.DEMO_RESET_SHEET_OFF):
        yield ("demo reset done", texts.DEMO_RESET_DONE.format(bookings=436, clients=135, sheet=sheet))
    yield ("sheet comment", layout.booking_row(rated, config).cells[layout.Col.COMMENT]["userEnteredValue"]["stringValue"])
    for comment in seed.LOW_RATING_COMMENTS:
        yield ("seed comment", comment)


def _stage3_samples(config: AppConfig, booking: Booking) -> Iterator[tuple[str, str]]:
    """«Мои записи», reminders, admin notes, schedule, outcome, closing time."""
    moved_booking = sample_booking(
        starts_at=STARTS_AT + timedelta(days=1),
        ends_at=STARTS_AT + timedelta(days=1, minutes=90),
        previous_starts_at=STARTS_AT,
        client_confirmed_at=STARTS_AT - timedelta(hours=3),
    )
    moved = Moved(moved_booking, STARTS_AT, STARTS_AT + timedelta(minutes=90), None, 1)
    today = STARTS_AT.date()
    yield ("my list", manage_views.my_list_text([booking]))
    yield ("my list empty", manage_views.my_list_text([]))
    for can_change in (True, False):
        yield (f"my card {can_change}", manage_views.my_card_text(booking, config, can_change=can_change))
    yield ("move dates", manage_views.move_dates_text(booking, config))
    for has_times in (True, False):
        yield ("move times", manage_views.move_times_text(booking, config, today, has_times=has_times))
    yield ("move confirm", manage_views.move_confirm_text(booking, config, moved_booking.starts_at))
    yield ("moved", manage_views.moved_text(moved, config))
    yield ("cancel confirm", manage_views.cancel_confirm_text(booking, config))
    yield ("cancelled", manage_views.cancelled_text(booking, config))
    for days_before in (0, 1, 3):
        for call_us in (True, False):
            reminder = manage_views.reminder_text(
                booking, config, today=today - timedelta(days=days_before), call_us=call_us
            )
            yield ("reminder", reminder)
            yield ("reminder answered", manage_views.reminder_answered_text(reminder))
    yield ("moved admin card", booking_views.admin_card_text(moved_booking, config))
    for line in (texts.ADMIN_MOVED_LINE, texts.ADMIN_CANCELLED_LINE):
        yield ("closed admin card", booking_views.admin_card_with_line(booking, config, line))
    yield (
        "salon cancelled card",
        booking_views.admin_card_with_line(
            booking,
            config,
            booking_views.admin_time_line(texts.ADMIN_SALON_CANCELLED_LINE, "Дина", STARTS_AT, config),
        ),
    )
    for title in (texts.ADMIN_CLIENT_CANCELLED, texts.ADMIN_WILL_COME):
        yield ("admin note", booking_views.admin_note_text(title, booking, config))
    yield ("client salon cancelled", booking_views.client_salon_cancelled_text(booking, config))
    yield from _admin_samples(config, booking, moved_booking)


def _admin_samples(
    config: AppConfig, booking: Booking, confirmed: Booking
) -> Iterator[tuple[str, str]]:
    master = config.masters[0]
    day = STARTS_AT.date()
    block = BlockedTime(id=3, master_id="dina", starts_at=STARTS_AT, ends_at=STARTS_AT + timedelta(hours=2))
    schedule = DaySchedule(day, [booking, confirmed], [block])
    yield ("panel", admin_views.panel_text())
    yield ("schedule", admin_views.schedule_text())
    for has_marks in (True, False):
        yield ("day", admin_views.day_schedule_text(schedule, config, set(), has_marks=has_marks))
    yield ("day whole", admin_views.day_schedule_text(schedule, config, {block.id}, has_marks=False))
    for status in (BookingStatus.NEW, BookingStatus.ATTENDED, BookingStatus.NO_SHOW):
        yield ("outcome", admin_views.outcome_text(sample_booking(status=status), config))
    for whole_day in (True, False):
        yield ("block period", admin_views.block_period_text(block, config, whole_day=whole_day))
    yield ("block menu", admin_views.block_menu_text(["Дина: пт 05.12, весь день"]))
    yield ("block menu empty", admin_views.block_menu_text([]))
    yield ("block days", admin_views.block_days_text(master))
    yield ("block kind", admin_views.block_kind_text(master, day))
    yield ("block start", admin_views.block_times_text(master, day, None))
    yield ("block end", admin_views.block_times_text(master, day, STARTS_AT.time()))
    period = admin_views.period_label(None, None)
    for bookings in ([], [booking]):
        yield ("block confirm", admin_views.block_confirm_text(master, day, period, bookings, config))
        yield ("block saved", admin_views.block_saved_text(master, day, period, bookings, config))
    yield ("block cancelled", admin_views.block_cancelled_text(2))


def _summary_strings(config: AppConfig) -> Iterator[tuple[str, str]]:
    for row in layout.summary_cells(config.masters, config.locale.currency):
        for cell in row:
            value = cell.get("userEnteredValue", {})
            for key in ("stringValue", "formulaValue"):
                if key in value:
                    yield ("summary cell", value[key])


# Files a salon owner or a client reads (the README is shown to clients).
DOCUMENTS = ("README.md", "docs/README.md", ".env.example", "LICENSE")


def _readme() -> list[tuple[str, str]]:
    paths = [PROJECT_ROOT / name for name in DOCUMENTS]
    return [(path.name, path.read_text(encoding="utf-8")) for path in paths if path.is_file()]


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("BOT_TOKEN", "123:test")
    monkeypatch.setenv("DEMO_MODE", "true")
    return Settings(_env_file=None)  # type: ignore[call-arg]


def _problems(source: str, text: str) -> list[str]:
    problems = []
    cleaned = text
    for allowed in ALLOWED_WITH_ARROW:
        cleaned = cleaned.replace(allowed, "")
    for char, name in BANNED_CHARACTERS.items():
        if char in cleaned:
            problems.append(f"{source}: {name} {char!r} in {text!r}")
    for phrase in STOCK_PHRASES:
        if phrase in text:
            problems.append(f"{source}: stock phrase {phrase!r} in {text!r}")
    return problems


def test_texts_module_follows_text_style() -> None:
    problems = [p for name, text in texts_module_strings() for p in _problems(name, text)]
    assert not problems, "\n".join(problems)


def test_rendered_views_follow_text_style(config: AppConfig, settings: Settings) -> None:
    samples = rendered_samples(config, settings) + _readme()
    problems = [p for source, text in samples for p in _problems(source, text)]
    assert not problems, "\n".join(problems)


def test_the_check_catches_banned_characters() -> None:
    assert _problems("x", "Запись — завтра")
    assert _problems("x", "14:00 → 16:00")
    assert _problems("x", "Анна · 12:41")
    assert _problems("x", "← В главное меню")
    assert _problems("x", "Отлично! Записали")
    assert not _problems("x", texts.BTN_BACK)
    assert not _problems("x", "Запись перенесена с 14:00 на 16:00")


def test_plural() -> None:
    forms = ("запись", "записи", "записей")
    assert [plural(n, forms) for n in (1, 2, 5, 11, 21, 22, 25, 111)] == [
        "запись", "записи", "записей", "записей", "запись", "записи", "записей", "записей",
    ]


def test_readme_path_is_project_root() -> None:
    assert Path(PROJECT_ROOT, "README.md").is_file()  # the README style check reads it from here
