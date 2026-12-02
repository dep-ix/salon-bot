"""What the client has chosen so far, kept in FSM data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum
from typing import Any

from bot.config import AppConfig, Category, Master, Service
from bot.services.slots import at

ANY_MASTER = "any"


class Key(StrEnum):
    FLOW_CHAT = "flow_chat_id"
    FLOW_MESSAGE = "flow_message_id"
    FLOW_IS_PHOTO = "flow_is_photo"
    PHONE_PROMPT = "phone_prompt_id"
    CATEGORY = "category_id"
    SERVICE = "service_id"
    MASTER = "master_id"  # master id or ANY_MASTER
    DAY = "day"  # ISO date
    START = "start"  # "HH:MM"
    NAME = "name"  # name + phone: the contact pair used for the booking
    PHONE = "phone"
    PENDING_NAME = "pending_name"  # typed name waiting for the phone step


# Choosing something earlier in the flow invalidates everything after it.
DOWNSTREAM: dict[Key, tuple[Key, ...]] = {
    Key.CATEGORY: (Key.SERVICE, Key.MASTER, Key.DAY, Key.START),
    Key.SERVICE: (Key.MASTER, Key.DAY, Key.START),
    Key.MASTER: (Key.DAY, Key.START),
    Key.DAY: (Key.START,),
}


def choice_update(key: Key, value: Any) -> dict[str, Any]:
    update: dict[str, Any] = {key: value}
    update.update({later: None for later in DOWNSTREAM.get(key, ())})
    return update


@dataclass(frozen=True, slots=True)
class Draft:
    category: Category | None
    service: Service | None
    master_chosen: bool
    master: Master | None  # None with master_chosen=True means "any free master"
    day: date | None
    start: time | None
    name: str | None
    phone: str | None

    @property
    def master_id(self) -> str | None:
        return self.master.id if self.master is not None else None

    @property
    def has_contact(self) -> bool:
        return bool(self.name and self.phone)

    def starts_at(self, config: AppConfig) -> datetime | None:
        if self.day is None or self.start is None:
            return None
        return at(self.day, self.start, config.locale.tz)


def load_draft(data: dict[str, Any], config: AppConfig) -> Draft:
    master_value = data.get(Key.MASTER)
    day = data.get(Key.DAY)
    start = data.get(Key.START)
    return Draft(
        category=config.category(data[Key.CATEGORY]) if data.get(Key.CATEGORY) else None,
        service=config.service(data[Key.SERVICE]) if data.get(Key.SERVICE) else None,
        master_chosen=master_value is not None,
        master=config.master(master_value) if master_value not in (None, ANY_MASTER) else None,
        day=date.fromisoformat(day) if day else None,
        start=time.fromisoformat(start) if start else None,
        name=data.get(Key.NAME),
        phone=data.get(Key.PHONE),
    )
