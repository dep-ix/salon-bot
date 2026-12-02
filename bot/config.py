"""Loads secrets from .env and salon settings from config.yaml."""

from __future__ import annotations

import re
from datetime import date, time, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from bot.db.models import COMMENT_COLUMN_LENGTH, BookingStatus

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.yaml"
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"

_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SPREADSHEET_URL_ID = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]+)")


def _parse_hhmm(value: Any) -> time:
    """Accept only quoted "HH:MM" strings (unquoted YAML times become integers)."""
    if isinstance(value, time):
        return value
    if not isinstance(value, str):
        raise ValueError(f'time must be a quoted "HH:MM" string, got {value!r}')
    match = _HHMM.match(value.strip())
    if match is None:
        raise ValueError(f'time must look like "HH:MM", got {value!r}')
    return time(int(match.group(1)), int(match.group(2)))


TimeOfDay = Annotated[time, BeforeValidator(_parse_hhmm)]


class Weekday(StrEnum):
    MON = "mon"
    TUE = "tue"
    WED = "wed"
    THU = "thu"
    FRI = "fri"
    SAT = "sat"
    SUN = "sun"

    @classmethod
    def from_date(cls, day: date) -> Weekday:
        return list(cls)[day.weekday()]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TimeRange(_Strict):
    start: TimeOfDay
    end: TimeOfDay

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.start >= self.end:
            raise ValueError(f"start {self.start} must be before end {self.end}")
        return self

    def contains(self, other: TimeRange) -> bool:
        return self.start <= other.start and other.end <= self.end


class WorkDay(TimeRange):
    break_: TimeRange | None = Field(default=None, alias="break")

    @model_validator(mode="after")
    def _check_break(self) -> Self:
        if self.break_ is not None and not self.contains(self.break_):
            raise ValueError("break must be inside working hours")
        return self


WeekSchedule = dict[Weekday, WorkDay | None]


class Salon(_Strict):
    name: str
    city: str
    address: str
    phone: str
    map_url: HttpUrl
    opening_hours: dict[Weekday, TimeRange | None]


class Locale(_Strict):
    currency: str = Field(min_length=1)
    timezone: str

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone: {value!r}") from exc
        return value

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


class BookingRules(_Strict):
    slot_step_minutes: int = Field(gt=0)
    min_lead_time_minutes: int = Field(ge=0)
    horizon_days: int = Field(gt=0)
    alternatives_count: int = Field(gt=0)
    # Closer than this to the visit, the client cannot move or cancel in the bot.
    cancel_deadline_hours: int = Field(ge=0)

    @property
    def slot_step(self) -> timedelta:
        return timedelta(minutes=self.slot_step_minutes)

    @property
    def cancel_deadline(self) -> timedelta:
        return timedelta(hours=self.cancel_deadline_hours)

    @property
    def min_lead_time(self) -> timedelta:
        return timedelta(minutes=self.min_lead_time_minutes)


class DatabaseConfig(_Strict):
    path: Path

    @property
    def file_path(self) -> Path:
        return self.path if self.path.is_absolute() else PROJECT_ROOT / self.path


class Reviews(_Strict):
    url: HttpUrl
    button_text: str = Field(min_length=1)
    # A confirmed booking with no outcome mark counts as attended this long after it ends.
    auto_attended_after_hours: int = Field(ge=0)
    # «Как всё прошло?» `request_after_hours` after the visit ends, never later than the window.
    request_after_hours: int = Field(ge=0)
    request_window_hours: int = Field(gt=0)
    comment_max_length: int = Field(gt=0, le=COMMENT_COLUMN_LENGTH)

    @property
    def auto_attended_after(self) -> timedelta:
        return timedelta(hours=self.auto_attended_after_hours)

    @property
    def request_after(self) -> timedelta:
        return timedelta(hours=self.request_after_hours)

    @property
    def request_window(self) -> timedelta:
        return timedelta(hours=self.request_window_hours)


class Reminders(_Strict):
    """Two reminders before the visit."""

    first_hours_before: int = Field(gt=0)
    second_hours_before: int = Field(gt=0)
    check_interval_seconds: int = Field(gt=0)

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.first_hours_before <= self.second_hours_before:
            raise ValueError("first_hours_before must be greater than second_hours_before")
        return self

    @property
    def first_before(self) -> timedelta:
        return timedelta(hours=self.first_hours_before)

    @property
    def second_before(self) -> timedelta:
        return timedelta(hours=self.second_hours_before)


class AdminPanel(_Strict):
    schedule_days_back: int = Field(ge=0)  # «📅 Другой день» also shows past days


Share = Annotated[float, Field(ge=0, le=1)]


class DemoSeed(_Strict):
    """Fictional data for /demo_reset and scripts/seed_demo.py, and demo button limits."""

    random_seed: int
    past_days: int = Field(gt=0)
    future_occupancy_min: Share
    future_occupancy_max: Share
    past_occupancy: Share
    rated_share: Share
    unmarked_yesterday: int = Field(ge=0)
    show_button_cooldown_seconds: int = Field(ge=0)

    @model_validator(mode="after")
    def _check_range(self) -> Self:
        if self.future_occupancy_min > self.future_occupancy_max:
            raise ValueError("future_occupancy_min must not be greater than future_occupancy_max")
        return self


class Assets(_Strict):
    banner: Path
    avatar: Path

    @property
    def banner_path(self) -> Path:
        return _from_root(self.banner)

    @property
    def avatar_path(self) -> Path:
        return _from_root(self.avatar)


def _from_root(path: Path) -> Path:
    return path if path.is_absolute() else PROJECT_ROOT / path


class LoggingConfig(_Strict):
    level: str = "INFO"
    file: Path
    max_bytes: int = Field(gt=0)
    backup_count: int = Field(ge=0)


HexColor = Annotated[str, Field(pattern=_HEX_COLOR.pattern)]


class SheetColors(_Strict):
    header: HexColor
    header_text: HexColor
    status: dict[str, HexColor]

    @field_validator("status")
    @classmethod
    def _check_statuses(cls, value: dict[str, str]) -> dict[str, str]:
        missing = {s.value for s in BookingStatus} - value.keys()
        unknown = value.keys() - {s.value for s in BookingStatus}
        if missing or unknown:
            raise ValueError(
                f"status colors: missing {sorted(missing)}, unknown {sorted(unknown)}"
            )
        return value


class GoogleSheetsConfig(_Strict):
    locale: str = Field(min_length=2)
    retry_interval_seconds: int = Field(gt=0)
    request_timeout_seconds: int = Field(gt=0)
    batch_size: int = Field(gt=0)
    colors: SheetColors


class Category(_Strict):
    id: str
    title: str
    emoji: str


class Service(_Strict):
    id: str
    category: str
    name: str
    price: int = Field(ge=0)
    price_from: bool = False
    duration_minutes: int = Field(gt=0)
    description: str

    @property
    def duration(self) -> timedelta:
        return timedelta(minutes=self.duration_minutes)


class Master(_Strict):
    id: str
    name: str
    specialization: str
    services: list[str] = Field(min_length=1)
    schedule: WeekSchedule


class AppConfig(_Strict):
    salon: Salon
    locale: Locale
    booking: BookingRules
    database: DatabaseConfig
    reviews: Reviews
    reminders: Reminders
    admin: AdminPanel
    demo: DemoSeed
    assets: Assets
    logging: LoggingConfig
    google_sheets: GoogleSheetsConfig
    categories: list[Category] = Field(min_length=1)
    services: list[Service] = Field(min_length=1)
    masters: list[Master] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        _require_unique("category", [c.id for c in self.categories])
        _require_unique("service", [s.id for s in self.services])
        _require_unique("master", [m.id for m in self.masters])

        category_ids = {c.id for c in self.categories}
        for service in self.services:
            if service.category not in category_ids:
                raise ValueError(f"service {service.id!r}: unknown category {service.category!r}")

        service_ids = {s.id for s in self.services}
        for master in self.masters:
            unknown = set(master.services) - service_ids
            if unknown:
                raise ValueError(f"master {master.id!r}: unknown services {sorted(unknown)}")
            self._check_master_inside_salon_hours(master)
        return self

    def _check_master_inside_salon_hours(self, master: Master) -> None:
        for day, work_day in master.schedule.items():
            if work_day is None:
                continue
            salon_day = self.salon.opening_hours.get(day)
            if salon_day is None or not salon_day.contains(work_day):
                raise ValueError(
                    f"master {master.id!r}: {day.value} hours are outside salon opening hours"
                )

    def services_in(self, category_id: str) -> list[Service]:
        return [s for s in self.services if s.category == category_id]

    def category(self, category_id: str) -> Category | None:
        return next((c for c in self.categories if c.id == category_id), None)

    def service(self, service_id: str) -> Service | None:
        return next((s for s in self.services if s.id == service_id), None)

    def master(self, master_id: str) -> Master | None:
        return next((m for m in self.masters if m.id == master_id), None)

    def masters_for(self, service_id: str) -> list[Master]:
        """Masters who do the service, in config order."""
        return [m for m in self.masters if service_id in m.services]


def _require_unique(kind: str, ids: list[str]) -> None:
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"duplicate {kind} ids: {duplicates}")


def _split_ids(value: Any) -> Any:
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, int):
        return [value]
    return value


def _spreadsheet_id(value: Any) -> Any:
    """Accepts a bare ID or the full spreadsheet URL copied from the browser."""
    if isinstance(value, str):
        match = _SPREADSHEET_URL_ID.search(value)
        return match.group(1) if match else value.strip()
    return value


def _empty_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


class Settings(BaseSettings):
    """Secrets and deployment settings from .env (never log these values)."""

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_PATH, env_file_encoding="utf-8", extra="ignore"
    )

    bot_token: SecretStr
    admin_ids: Annotated[list[int], NoDecode, BeforeValidator(_split_ids)] = Field(
        default_factory=list
    )
    admin_chat_id: Annotated[int | None, BeforeValidator(_empty_to_none)] = None
    google_credentials_file: Path = Path("credentials.json")
    spreadsheet_id: Annotated[str, BeforeValidator(_spreadsheet_id)] = ""
    demo_mode: bool = True

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids

    @property
    def credentials_path(self) -> Path:
        path = self.google_credentials_file
        return path if path.is_absolute() else PROJECT_ROOT / path


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    with path.open(encoding="utf-8") as file:
        raw = yaml.safe_load(file)
    return AppConfig.model_validate(raw)


def load_settings() -> Settings:
    return Settings()  # values come from the environment
