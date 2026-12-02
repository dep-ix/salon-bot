"""End-to-end booking flow through the real dispatcher, with a fake Telegram connection."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.methods import EditMessageText, SendMessage
from aiogram.types import ReplyKeyboardMarkup, ReplyKeyboardRemove
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot import texts
from bot.__main__ import build_dispatcher
from bot.config import AppConfig, Settings
from bot.db.models import Booking, BookingStatus
from bot.keyboards.booking import (
    AdminAction,
    AdminBookingCallback,
    BookingAction,
    BookingCallback,
    Step,
)
from bot.keyboards.main_menu import MenuAction, MenuCallback
from bot.services.booking import BookingRequest, BookingService
from tests.conftest import release_root_router
from tests.fake_telegram import FakeSession, TelegramDriver

ADMIN_CHAT = -100777
CLIENT = TelegramDriver.user(1, "Анна")
OTHER_CLIENT = TelegramDriver.user(2, "Олег")
ADMIN = TelegramDriver.user(500, "Дина")
PHONE = "+79990004567"


def bk(action: BookingAction, value: str = "") -> str:
    return BookingCallback(action=action, value=value).pack()


@dataclass
class Env:
    tg: TelegramDriver
    session: FakeSession
    service: BookingService
    sessions: async_sessionmaker[AsyncSession]

    async def start(self, user: dict[str, Any] = CLIENT) -> int:
        """/start, returns the menu message id (the future flow message)."""
        await self.tg.text(user, "/start")
        return self.session.sent[-1].message_id

    async def pick_until_time(
        self, flow: int, user: dict[str, Any] = CLIENT, master: str = "dina"
    ) -> str:
        """Category → service → master → first free date → first free time. Returns the time."""
        await self.tg.press(user, flow, MenuCallback(action=MenuAction.BOOK).pack())
        await self.tg.press(user, flow, bk(BookingAction.CATEGORY, "nails"))
        await self.tg.press(user, flow, bk(BookingAction.SERVICE, "manicure"))
        await self.tg.press(user, flow, bk(BookingAction.MASTER, master))
        date_value = next(
            data for _, data in self.session.last_buttons() if data.startswith("bk:day:")
        )
        await self.tg.press(user, flow, date_value)
        time_button = next(
            (text, data)
            for text, data in self.session.last_buttons()
            if data.startswith("bk:time:")
        )
        await self.tg.press(user, flow, time_button[1])
        return time_button[0]

    async def bookings(self) -> list[Booking]:
        async with self.sessions() as db:
            return list((await db.scalars(select(Booking).order_by(Booking.id))).unique())

    async def count(self) -> int:
        async with self.sessions() as db:
            return int(await db.scalar(select(func.count()).select_from(Booking)) or 0)


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("BOT_TOKEN", "42:TEST")
    monkeypatch.setenv("ADMIN_IDS", str(ADMIN["id"]))
    monkeypatch.setenv("ADMIN_CHAT_ID", str(ADMIN_CHAT))
    monkeypatch.setenv("DEMO_MODE", "false")  # demo mode has its own tests
    return Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.fixture
async def env(
    config: AppConfig,
    settings: Settings,
    booking_service: BookingService,
    sessions: async_sessionmaker[AsyncSession],
) -> AsyncIterator[Env]:
    fake = FakeSession()
    bot = Bot("42:TEST", session=fake, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dispatcher = build_dispatcher(config, settings, booking_service)
    yield Env(TelegramDriver(dispatcher, bot), fake, booking_service, sessions)
    release_root_router(dispatcher)


async def test_first_booking_end_to_end(env: Env) -> None:
    flow = await env.start()
    chosen_time = await env.pick_until_time(flow)

    # New client: no saved contact -> name step with the profile-name button.
    assert "Как к вам обращаться" in env.session.last_screen()
    assert "Мастер: " in env.session.last_screen()  # the summary above each step
    assert ("Анна", bk(BookingAction.PROFILE_NAME)) in env.session.last_buttons()

    typed = await env.tg.text(CLIENT, "Анна")
    assert typed in env.session.deleted_ids()  # chat stays clean
    assert "номер телефона" in env.session.last_screen()
    prompt = env.session.of(SendMessage)[-1]
    assert isinstance(prompt.reply_markup, ReplyKeyboardMarkup)

    shared = await env.tg.contact(CLIENT, "79990004567")
    assert shared in env.session.deleted_ids()
    assert env.session.sent[-2].message_id in env.session.deleted_ids()  # prompt removed
    assert any(isinstance(m.reply_markup, ReplyKeyboardRemove) for m in env.session.of(SendMessage))
    screen = env.session.last_screen()
    assert texts.STEP_CONFIRM in screen
    assert "+7 999 000-45-67" in screen and chosen_time in screen and "2 800 ₽" in screen

    await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))
    assert "Запись создана" in env.session.last_screen()
    admin_card = env.session.of(SendMessage)[-1]
    assert int(admin_card.chat_id) == ADMIN_CHAT
    assert "Новая запись №1" in admin_card.text and "+7 999 000-45-67" in admin_card.text

    (booking,) = await env.bookings()
    assert booking.status is BookingStatus.NEW
    assert booking.admin_message_id == env.session.sent[-1].message_id


async def test_double_tap_on_confirm_creates_one_booking(env: Env) -> None:
    flow = await env.start()
    await env.pick_until_time(flow)
    await env.tg.text(CLIENT, "Анна")
    await env.tg.text(CLIENT, "8 999 000 45 67")
    await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))
    await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))
    assert await env.count() == 1
    assert env.session.last_answer().text == texts.STALE_BUTTON


async def test_five_bookings_in_a_row_and_taken_slots_disappear(env: Env) -> None:
    flow = await env.start()
    booked: list[str] = []
    for index in range(5):
        chosen = await env.pick_until_time(flow)
        assert chosen not in booked  # a taken slot is never offered again
        if index == 0:
            await env.tg.text(CLIENT, "Анна")
            await env.tg.text(CLIENT, "+7 999 000-45-67")
        else:  # returning client
            assert "Записать на имя Анна, +7 9** ***-45-67?" in env.session.last_screen()
            await env.tg.press(CLIENT, flow, bk(BookingAction.USE_CONTACT))
        await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))
        assert "Запись создана" in env.session.last_screen()
        booked.append(chosen)
    assert await env.count() == 5


async def test_returning_client_can_change_contact(env: Env) -> None:
    flow = await env.start()
    await env.pick_until_time(flow)
    await env.tg.text(CLIENT, "Анна")
    await env.tg.text(CLIENT, PHONE)
    await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))

    await env.pick_until_time(flow)
    await env.tg.press(CLIENT, flow, bk(BookingAction.CHANGE_CONTACT))
    await env.tg.text(CLIENT, "Мария")
    await env.tg.text(CLIENT, "8 999 000 11 22")
    assert "Мария, +7 999 000-11-22" in env.session.last_screen()
    await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))
    contact = await env.service.saved_contact(CLIENT["id"])
    assert contact is not None and contact.name == "Мария"


async def test_invalid_phone_asks_again(env: Env) -> None:
    flow = await env.start()
    await env.pick_until_time(flow)
    await env.tg.text(CLIENT, "Анна")
    await env.tg.text(CLIENT, "+1 555 123 4567")
    assert texts.PHONE_INVALID in env.session.last_screen()
    await env.tg.text(CLIENT, "abc")
    assert texts.PHONE_INVALID in env.session.last_screen()
    await env.tg.text(CLIENT, "89990004567")
    assert texts.STEP_CONFIRM in env.session.last_screen()


async def test_invalid_name_asks_again(env: Env) -> None:
    flow = await env.start()
    await env.pick_until_time(flow)
    await env.tg.text(CLIENT, "А1")
    assert texts.NAME_INVALID in env.session.last_screen()


async def test_slot_taken_offers_alternatives(env: Env, config: AppConfig) -> None:
    flow = await env.start()
    await env.pick_until_time(flow)
    await env.tg.text(CLIENT, "Анна")
    await env.tg.text(CLIENT, PHONE)

    # Somebody else books the same slot while the client looks at the card.
    bookings_before = await env.count()
    chosen_at = (await env.service.times("manicure", "dina", _first_offered_day(env)))[0]
    await env.service.create(
        BookingRequest(
            telegram_id=OTHER_CLIENT["id"],
            client_name="Олег",
            client_phone="+79990001122",
            service_id="manicure",
            master_id="dina",
            starts_at=chosen_at,
        )
    )
    await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))
    assert texts.SLOT_TAKEN in env.session.last_screen()
    alternatives = [d for _, d in env.session.last_buttons() if d.startswith("bk:alt:")]
    assert len(alternatives) == config.booking.alternatives_count

    await env.tg.press(CLIENT, flow, alternatives[0])
    assert texts.STEP_CONFIRM in env.session.last_screen()
    await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))
    assert "Запись создана" in env.session.last_screen()
    assert await env.count() == bookings_before + 2


def _first_offered_day(env: Env) -> date:
    """The date pick_until_time() chose: the first available date button."""
    prefix = bk(BookingAction.DATE, "")
    for call in env.session.of(EditMessageText):
        if call.reply_markup is None:
            continue
        for row in call.reply_markup.inline_keyboard:
            for button in row:
                data = button.callback_data or ""
                if data.startswith(prefix):
                    return date.fromisoformat(data.removeprefix(prefix))
    raise AssertionError("no date buttons were shown")


async def test_back_and_cancel(env: Env) -> None:
    flow = await env.start()
    await env.pick_until_time(flow)
    await env.tg.press(CLIENT, flow, bk(BookingAction.BACK, Step.TIME))
    assert texts.STEP_TIME in env.session.last_screen()
    await env.tg.press(CLIENT, flow, bk(BookingAction.BACK, Step.DATE))
    assert texts.STEP_DATE in env.session.last_screen()
    await env.tg.press(CLIENT, flow, bk(BookingAction.CANCEL))
    assert "Выберите, что вас интересует" in env.session.last_screen()
    # Buttons of the finished flow no longer work.
    await env.tg.press(CLIENT, flow, bk(BookingAction.CATEGORY, "nails"))
    assert env.session.last_answer().text == texts.STALE_BUTTON


async def test_back_from_first_step_returns_to_menu(env: Env) -> None:
    flow = await env.start()
    await env.tg.press(CLIENT, flow, MenuCallback(action=MenuAction.BOOK).pack())
    await env.tg.press(CLIENT, flow, bk(BookingAction.BACK, Step.MENU))
    assert "Выберите, что вас интересует" in env.session.last_screen()


async def test_day_off_button_shows_alert(env: Env) -> None:
    flow = await env.start()
    await env.tg.press(CLIENT, flow, MenuCallback(action=MenuAction.BOOK).pack())
    await env.tg.press(CLIENT, flow, bk(BookingAction.CATEGORY, "nails"))
    await env.tg.press(CLIENT, flow, bk(BookingAction.SERVICE, "manicure"))
    await env.tg.press(CLIENT, flow, bk(BookingAction.MASTER, "dina"))
    day_off = next(
        (text, data)
        for text, data in env.session.last_buttons()
        if data == bk(BookingAction.DAY_UNAVAILABLE, "day_off")
    )
    assert day_off[0].endswith(texts.DATE_UNAVAILABLE_MARK)
    await env.tg.press(CLIENT, flow, day_off[1])
    answer = env.session.last_answer()
    assert answer.text == texts.DAY_OFF_ALERT and answer.show_alert


async def _book_once(env: Env) -> int:
    flow = await env.start()
    await env.pick_until_time(flow)
    await env.tg.text(CLIENT, "Анна")
    await env.tg.text(CLIENT, PHONE)
    await env.tg.press(CLIENT, flow, bk(BookingAction.CONFIRM))
    return env.session.sent[-1].message_id  # the admin card


async def test_admin_confirms_and_client_is_notified(env: Env) -> None:
    card = await _book_once(env)
    data = AdminBookingCallback(action=AdminAction.CONFIRM, booking_id=1).pack()

    await env.tg.press(OTHER_CLIENT, card, data, chat_id=ADMIN_CHAT)  # not an admin
    assert env.session.last_answer().text == texts.ADMIN_NO_ACCESS
    assert (await env.bookings())[0].status is BookingStatus.NEW

    await env.tg.press(ADMIN, card, data, chat_id=ADMIN_CHAT)
    assert "✅ Подтверждено (Дина, " in env.session.last_screen()  # who decided, and when
    assert env.session.last_buttons() == []
    to_client = env.session.of(SendMessage)[-1]
    assert int(to_client.chat_id) == CLIENT["id"]
    assert "Запись подтверждена" in to_client.text

    await env.tg.press(ADMIN, card, data, chat_id=ADMIN_CHAT)  # second tap
    assert env.session.last_answer().text == texts.ADMIN_ALREADY_DECIDED
    assert (await env.bookings())[0].status is BookingStatus.CONFIRMED


async def test_admin_rejects_and_slot_is_free_again(env: Env) -> None:
    card = await _book_once(env)
    booking = (await env.bookings())[0]
    data = AdminBookingCallback(action=AdminAction.REJECT, booking_id=booking.id).pack()
    await env.tg.press(ADMIN, card, data, chat_id=ADMIN_CHAT)
    assert "❌ Отклонено (Дина, " in env.session.last_screen()
    to_client = env.session.of(SendMessage)[-1]
    assert "не смог подтвердить" in to_client.text
    assert to_client.reply_markup is not None  # «📅 Записаться» button
    local_start = booking.starts_at.astimezone(env.service.now().tzinfo)
    free = await env.service.times("manicure", "dina", local_start.date())
    assert booking.starts_at in free
