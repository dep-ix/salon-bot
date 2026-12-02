from __future__ import annotations

import copy
from datetime import date, time
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from bot.config import DEFAULT_CONFIG_PATH, AppConfig, Settings, Weekday, load_config


@pytest.fixture
def raw_config() -> dict[str, Any]:
    with DEFAULT_CONFIG_PATH.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def test_real_config_is_valid() -> None:
    config = load_config()
    assert config.locale.currency == "₽"
    assert config.locale.timezone == "Europe/Moscow"
    assert [m.name for m in config.masters] == ["Анна", "Дина", "Марина"]
    assert config.reviews.button_text == "Оставить отзыв на Яндекс Картах"
    assert config.salon.opening_hours[Weekday.SUN] is None


def test_master_break_is_parsed() -> None:
    anna = load_config().masters[0]
    monday = anna.schedule[Weekday.MON]
    assert monday is not None and monday.break_ is not None
    assert monday.break_.start == time(14, 0)


def test_unquoted_yaml_time_is_rejected(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    raw["salon"]["opening_hours"]["mon"]["start"] = 600  # what YAML makes of 10:00
    with pytest.raises(ValidationError, match="HH:MM"):
        AppConfig.model_validate(raw)


def test_unknown_service_in_master_is_rejected(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    raw["masters"][0]["services"].append("massage")
    with pytest.raises(ValidationError, match="unknown services"):
        AppConfig.model_validate(raw)


def test_unknown_category_is_rejected(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    raw["services"][0]["category"] = "spa"
    with pytest.raises(ValidationError, match="unknown category"):
        AppConfig.model_validate(raw)


def test_master_outside_salon_hours_is_rejected(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    raw["masters"][0]["schedule"]["sun"] = {"start": "10:00", "end": "18:00"}
    with pytest.raises(ValidationError, match="outside salon opening hours"):
        AppConfig.model_validate(raw)


def test_break_outside_work_hours_is_rejected(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    raw["masters"][0]["schedule"]["mon"]["break"] = {"start": "19:00", "end": "20:00"}
    with pytest.raises(ValidationError, match="break must be inside"):
        AppConfig.model_validate(raw)


def test_bad_timezone_is_rejected(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    raw["locale"]["timezone"] = "Moscow/Nowhere"
    with pytest.raises(ValidationError, match="unknown timezone"):
        AppConfig.model_validate(raw)


def test_currency_and_timezone_are_switchable(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    raw["locale"] = {"currency": "₸", "timezone": "Asia/Almaty"}
    config = AppConfig.model_validate(raw)
    assert config.locale.currency == "₸"
    assert config.locale.tz.key == "Asia/Almaty"


def test_weekday_from_date() -> None:
    assert Weekday.from_date(date(2026, 12, 7)) is Weekday.MON
    assert Weekday.from_date(date(2026, 12, 13)) is Weekday.SUN


def test_settings_parse_admin_ids_and_empty_chat_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:test")
    monkeypatch.setenv("ADMIN_IDS", " 111, 222 ,")
    monkeypatch.setenv("ADMIN_CHAT_ID", "")
    monkeypatch.setenv("DEMO_MODE", "false")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.admin_ids == [111, 222]
    assert settings.admin_chat_id is None
    assert settings.demo_mode is False
    assert settings.is_admin(222) and not settings.is_admin(333)


def test_settings_parse_negative_group_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:test")
    monkeypatch.setenv("ADMIN_IDS", "111")
    monkeypatch.setenv("ADMIN_CHAT_ID", "-1001234567890")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.admin_ids == [111]
    assert settings.admin_chat_id == -1001234567890


def test_bad_sheet_color_is_rejected(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    raw["google_sheets"]["colors"]["header"] = "lavender"
    with pytest.raises(ValidationError, match="google_sheets.colors.header"):
        AppConfig.model_validate(raw)


def test_every_status_needs_a_sheet_color(raw_config: dict[str, Any]) -> None:
    raw = copy.deepcopy(raw_config)
    del raw["google_sheets"]["colors"]["status"]["no_show"]
    with pytest.raises(ValidationError, match=r"missing \['no_show'\]"):
        AppConfig.model_validate(raw)
