"""Smoke tests: screens build from the real config, the dispatcher assembles."""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from bot import texts
from bot.__main__ import build_dispatcher
from bot.bot_profile import build_commands, build_description, build_short_description
from bot.config import DEFAULT_CONFIG_PATH, AppConfig, Settings, load_config
from bot.views.info import contacts_text, greeting_text, services_text

DESCRIPTION_LIMIT = 512
SHORT_DESCRIPTION_LIMIT = 120
MESSAGE_LIMIT = 4096


@pytest.fixture
def config() -> AppConfig:
    return load_config()


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("BOT_TOKEN", "123:test")
    monkeypatch.setenv("ADMIN_IDS", "111")
    monkeypatch.setenv("DEMO_MODE", "true")
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_greeting_escapes_html(config: AppConfig) -> None:
    text = greeting_text(config, "<Аня>")
    assert "&lt;Аня&gt;" in text
    assert "«Лаванда»" in text


def test_greeting_without_name(config: AppConfig) -> None:
    assert texts.GREETING_NAME_FALLBACK in greeting_text(config, None)


def test_services_text_lists_every_service(config: AppConfig) -> None:
    text = services_text(config)
    for service in config.services:
        assert service.name in text
    assert "от 6 500 ₽" in text
    assert len(text) < MESSAGE_LIMIT


def test_contacts_text(config: AppConfig) -> None:
    text = contacts_text(config)
    assert config.salon.phone in text
    assert "пн–сб: 10:00–20:00" in text
    assert "вс: выходной" in text


def test_bot_profile_texts_fit_limits(config: AppConfig, settings: Settings) -> None:
    description = build_description(config, settings)
    short = build_short_description(config, settings)
    assert len(description) <= DESCRIPTION_LIMIT
    assert len(short) <= SHORT_DESCRIPTION_LIMIT
    assert texts.BOT_DESCRIPTION_DEMO in description
    assert [c.command for c in build_commands()] == ["start", "my", "help"]


def test_bot_profile_without_demo(config: AppConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:test")
    monkeypatch.setenv("DEMO_MODE", "false")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert texts.BOT_DESCRIPTION_DEMO not in build_description(config, settings)


def test_dispatcher_builds(config: AppConfig, settings: Settings) -> None:
    dispatcher = build_dispatcher(config, settings)
    assert dispatcher["config"] is config
    assert dispatcher["settings"] is settings


def test_yaml_times_are_quoted() -> None:
    """Unquoted 10:00 in YAML silently becomes the integer 600."""
    raw: Any = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
    assert isinstance(raw["salon"]["opening_hours"]["mon"]["start"], str)
