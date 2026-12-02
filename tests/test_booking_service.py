"""BookingService against a real SQLite file: availability, races, statuses, contacts."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig
from bot.db.models import BlockedTime, BookingStatus
from bot.services.booking import (
    BookingRequest,
    BookingService,
    DayStatus,
    SlotTakenError,
)
from bot.services.slots import at
from tests.conftest import FakeClock

TUESDAY = date(2026, 12, 8)
WEDNESDAY = date(2026, 12, 9)
SATURDAY = date(2026, 12, 12)
SUNDAY = date(2026, 12, 13)
PHONE = "+79990004567"


def moment(config: AppConfig, day: date, hhmm: str) -> datetime:
    return at(day, time.fromisoformat(hhmm), config.locale.tz)


def request(
    config: AppConfig,
    day: date,
    hhmm: str,
    *,
    service: str = "women_haircut",
    master: str | None = "anna",
    user: int = 1,
    name: str = "Анна",
) -> BookingRequest:
    return BookingRequest(
        telegram_id=user,
        client_name=name,
        client_phone=PHONE,
        service_id=service,
        master_id=master,
        starts_at=moment(config, day, hhmm),
    )


def hhmm(starts: list[datetime]) -> list[str]:
    return [s.strftime("%H:%M") for s in starts]


async def test_booked_slot_is_not_offered(config: AppConfig, booking_service: BookingService) -> None:
    before = hhmm(await booking_service.times("women_haircut", "anna", TUESDAY))
    assert before[:3] == ["10:00", "10:30", "11:00"]
    assert "14:00" not in before and "13:30" not in before  # break 14:00–15:00

    await booking_service.create(request(config, TUESDAY, "10:30"))

    after = hhmm(await booking_service.times("women_haircut", "anna", TUESDAY))
    assert "10:00" not in after  # would overlap 10:30–11:30
    assert "10:30" not in after and "11:00" not in after
    assert "11:30" in after


async def test_booking_copies_names_and_price(
    config: AppConfig, booking_service: BookingService
) -> None:
    booking = await booking_service.create(request(config, TUESDAY, "10:00", service="coloring"))
    assert booking.status is BookingStatus.NEW
    assert (booking.service_name, booking.master_name) == ("Окрашивание", "Анна")
    assert (booking.price, booking.price_from) == (6500, True)
    assert booking.ends_at - booking.starts_at == config.service("coloring").duration  # type: ignore[union-attr]
    assert booking.client.telegram_id == 1


async def test_same_slot_twice_raises(config: AppConfig, booking_service: BookingService) -> None:
    await booking_service.create(request(config, TUESDAY, "12:00"))
    with pytest.raises(SlotTakenError):
        await booking_service.create(request(config, TUESDAY, "12:00", user=2))


async def test_race_two_clients_same_slot(
    config: AppConfig, booking_service: BookingService
) -> None:
    results = await asyncio.gather(
        booking_service.create(request(config, TUESDAY, "16:00", user=1)),
        booking_service.create(request(config, TUESDAY, "16:00", user=2)),
        return_exceptions=True,
    )
    assert sum(isinstance(r, SlotTakenError) for r in results) == 1
    assert sum(not isinstance(r, BaseException) for r in results) == 1


async def test_any_master_spreads_load_then_runs_out(
    config: AppConfig, booking_service: BookingService
) -> None:
    def manicure(user: int) -> BookingRequest:
        return request(config, WEDNESDAY, "12:00", service="manicure", master=None, user=user)

    first = await booking_service.create(manicure(1))
    second = await booking_service.create(manicure(2))
    assert (first.master_id, second.master_id) == ("dina", "marina")
    with pytest.raises(SlotTakenError):
        await booking_service.create(manicure(3))


async def test_any_master_prefers_less_busy(
    config: AppConfig, booking_service: BookingService
) -> None:
    await booking_service.create(
        request(config, WEDNESDAY, "17:00", service="manicure", master="dina")
    )
    booking = await booking_service.create(
        request(config, WEDNESDAY, "12:00", service="manicure", master=None, user=2)
    )
    assert booking.master_id == "marina"


async def test_rejected_booking_frees_the_slot(
    config: AppConfig, booking_service: BookingService
) -> None:
    booking = await booking_service.create(request(config, TUESDAY, "11:00"))
    decided = await booking_service.decide(booking.id, confirm=False, admin_name="Дина")
    assert decided is not None and decided.status is BookingStatus.REJECTED
    assert decided.status_changed_by == "Дина"
    assert "11:00" in hhmm(await booking_service.times("women_haircut", "anna", TUESDAY))


async def test_decision_happens_only_once(
    config: AppConfig, booking_service: BookingService
) -> None:
    booking = await booking_service.create(request(config, TUESDAY, "11:00"))
    assert await booking_service.decide(booking.id, confirm=True, admin_name="A") is not None
    assert await booking_service.decide(booking.id, confirm=False, admin_name="B") is None
    stored = await booking_service.get(booking.id)
    assert stored is not None and stored.status is BookingStatus.CONFIRMED


async def test_blocked_time_is_respected(
    config: AppConfig,
    booking_service: BookingService,
    sessions: async_sessionmaker[AsyncSession],
    clock: FakeClock,
) -> None:
    async with sessions() as session, session.begin():
        session.add(
            BlockedTime(
                master_id="anna",
                starts_at=moment(config, TUESDAY, "10:00"),
                ends_at=moment(config, TUESDAY, "19:00"),
                created_at=clock.now,
            )
        )
    assert await booking_service.times("women_haircut", "anna", TUESDAY) == []
    days = {d.day: d.status for d in await booking_service.days("women_haircut", "anna")}
    assert days[TUESDAY] is DayStatus.FULL
    with pytest.raises(SlotTakenError):
        await booking_service.create(request(config, TUESDAY, "12:00"))


async def test_days_show_days_off(booking_service: BookingService) -> None:
    days = await booking_service.days("women_haircut", "anna")
    assert len(days) == 14
    statuses = {d.day: d.status for d in days}
    assert statuses[TUESDAY] is DayStatus.AVAILABLE
    assert statuses[SATURDAY] is DayStatus.DAY_OFF  # Anna does not work on Saturday
    assert statuses[SUNDAY] is DayStatus.DAY_OFF


async def test_today_late_evening_is_full(
    config: AppConfig, booking_service: BookingService, clock: FakeClock
) -> None:
    clock.now = moment(config, clock.now.date(), "18:30")
    days = await booking_service.days("women_haircut", "anna")
    assert days[0].status is DayStatus.FULL
    assert await booking_service.times("women_haircut", "anna", days[0].day) == []


async def test_past_slot_cannot_be_booked(
    config: AppConfig, booking_service: BookingService, clock: FakeClock
) -> None:
    clock.now = moment(config, TUESDAY, "12:00")
    with pytest.raises(SlotTakenError):
        await booking_service.create(request(config, TUESDAY, "12:30"))  # inside lead time


async def test_nearest_alternatives(config: AppConfig, booking_service: BookingService) -> None:
    alternatives = await booking_service.nearest(
        "women_haircut", "anna", moment(config, TUESDAY, "12:00")
    )
    assert hhmm(alternatives) == ["11:30", "12:00", "12:30"]


async def test_saved_contact_is_updated(
    config: AppConfig, booking_service: BookingService
) -> None:
    assert await booking_service.saved_contact(1) is None
    await booking_service.create(request(config, TUESDAY, "10:00", name="Анна"))
    await booking_service.create(request(config, TUESDAY, "16:00", name="Аня"))
    contact = await booking_service.saved_contact(1)
    assert contact is not None and (contact.name, contact.phone) == ("Аня", PHONE)
