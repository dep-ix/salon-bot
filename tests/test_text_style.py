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
from bot.db.models import Booking, BookingStatus, Client
from bot.services.sheets import layout
from bot.utils.formatting import format_opening_hours
from bot.views import booking as booking_views
from bot.views import info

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
        "client": Client(telegram_id=555, name="Мария", phone="+79991234567"),
        "client_name": "Мария",
        "client_phone": "+79991234567",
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
    ]
    return samples


def _summary_strings(config: AppConfig) -> Iterator[tuple[str, str]]:
    for row in layout.summary_cells(config.masters, config.locale.currency):
        for cell in row:
            value = cell.get("userEnteredValue", {})
            for key in ("stringValue", "formulaValue"):
                if key in value:
                    yield ("summary cell", value[key])


def _readme() -> list[tuple[str, str]]:
    path = PROJECT_ROOT / "README.md"
    return [("README.md", path.read_text(encoding="utf-8"))] if path.is_file() else []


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


def test_readme_path_is_project_root() -> None:
    assert Path(PROJECT_ROOT, "README.md").is_file()
