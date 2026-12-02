"""Stage 3 end to end through the real dispatcher: «Мои записи», reminders, admin panel."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.methods import EditMessageText, SendMessage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot import texts
from bot.__main__ import build_dispatcher
from bot.config import AppConfig, Settings
from bot.db import repository as repo
from bot.db.models import Booking, BookingStatus
from bot.keyboards.admin import AdminCallback, PanelAction
from bot.keyboards.main_menu import MenuAction, MenuCallback
from bot.keyboards.manage import MyAction, MyCallback, ReminderCallback
from bot.services.booking import BookingRequest, BookingService
from bot.services.slots import at
from tests.conftest import FakeClock, release_root_router
from tests.fake_telegram import FakeSession, TelegramDriver

ADMIN_CHAT = -100777
CLIENT = TelegramDriver.user(1, "Мария")
OTHER = TelegramDriver.user(2, "Олег")
ADMIN = TelegramDriver.user(500, "Дина")
TUESDAY = date(2026, 12, 8)
OLD_CARD = 777
SCREEN = 4242  # the message the client presses buttons under


def my(action: MyAction, booking_id: int = 0, value: str = "") -> str:
    return MyCallback(action=action, booking_id=booking_id, value=value).pack()


def ap(action: PanelAction, **values: Any) -> str:
    return AdminCallback(action=action, **values).pack()


@dataclass
class Env:
    tg: TelegramDriver
    session: FakeSession
    service: BookingService
    sessions: async_sessionmaker[AsyncSession]
    config: AppConfig
    clock: FakeClock

    async def book(self, hhmm: str = "12:00", user: dict[str, Any] = CLIENT, day: date = TUESDAY) -> Booking:
        booking = await self.service.create(
            BookingRequest(
                telegram_id=user["id"],
                client_name=user["first_name"],
                client_phone="+79991234567",
                service_id="manicure",
                master_id="dina",
                starts_at=self.at(hhmm, day),
            )
        )
        await self.service.set_admin_message(booking.id, OLD_CARD)
        return booking

    def at(self, hhmm: str, day: date = TUESDAY) -> datetime:
        return at(day, time.fromisoformat(hhmm), self.config.locale.tz)

    async def get(self, booking_id: int) -> Booking:
        async with self.sessions() as session:
            booking = await repo.get_booking(session, booking_id)
        assert booking is not None
        return booking

    def sent_to(self, chat_id: int) -> list[SendMessage]:
        return [m for m in self.session.of(SendMessage) if int(m.chat_id) == chat_id]

    def edits_of(self, message_id: int) -> list[EditMessageText]:
        return [e for e in self.session.of(EditMessageText) if e.message_id == message_id]

    def _screen_edit(self) -> EditMessageText:
        return self.edits_of(SCREEN)[-1]

    def screen(self) -> str:
        return self._screen_edit().text

    def buttons(self) -> list[tuple[str, str]]:
        markup = self._screen_edit().reply_markup
        if markup is None:
            return []
        return [(b.text, b.callback_data or "") for row in markup.inline_keyboard for b in row]

    def button(self, text_part: str) -> str:
        return next(data for text, data in self.buttons() if text_part in text)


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
    clock: FakeClock,
) -> AsyncIterator[Env]:
    fake = FakeSession()
    bot = Bot("42:TEST", session=fake, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dispatcher = build_dispatcher(config, settings, booking_service)
    yield Env(TelegramDriver(dispatcher, bot), fake, booking_service, sessions, config, clock)
    release_root_router(dispatcher)


# --- «Мои записи» ---


async def test_my_command_lists_upcoming_bookings(env: Env) -> None:
    await env.tg.text(CLIENT, "/my")
    assert texts.MY_EMPTY in env.sent_to(CLIENT["id"])[-1].text

    booking = await env.book()
    await env.tg.press(CLIENT, SCREEN, MenuCallback(action=MenuAction.MY_BOOKINGS).pack())
    assert texts.MY_LIST_HINT in env.screen()
    assert ("Вт 08.12, 12:00, Маникюр с покрытием", my(MyAction.OPEN, booking.id)) in env.buttons()

    await env.tg.press(CLIENT, SCREEN, my(MyAction.OPEN, booking.id))
    card = env.screen()
    assert f"Запись №{booking.id}" in card and texts.MY_STATUS_NEW in card
    assert [t for t, _ in env.buttons()] == [texts.BTN_MOVE, texts.BTN_CANCEL_BOOKING, texts.BTN_BACK]


async def test_someone_elses_booking_is_hidden(env: Env) -> None:
    booking = await env.book()
    await env.tg.press(OTHER, SCREEN, my(MyAction.OPEN, booking.id))
    assert env.session.last_answer().text == texts.MY_NOT_FOUND
    await env.tg.press(OTHER, SCREEN, my(MyAction.CANCEL_OK, booking.id))
    assert (await env.get(booking.id)).status is BookingStatus.NEW


async def test_move_flow(env: Env) -> None:
    booking = await env.book("12:00")
    await env.tg.press(CLIENT, SCREEN, my(MyAction.MOVE, booking.id))
    assert "Выберите новую дату" in env.screen()

    await env.tg.press(CLIENT, SCREEN, my(MyAction.MOVE_DAY, booking.id, "20261208"))
    assert "Выберите новое время" in env.screen()
    await env.tg.press(CLIENT, SCREEN, env.button("16:00"))
    confirm = env.screen()
    assert "Было: вторник, 8 декабря, 12:00" in confirm
    assert "Станет: вторник, 8 декабря, 16:00" in confirm

    await env.tg.press(CLIENT, SCREEN, env.button(texts.BTN_MOVE_CONFIRM))
    assert "Запись перенесена" in env.screen()
    moved = await env.get(booking.id)
    assert moved.starts_at == env.at("16:00") and moved.status is BookingStatus.NEW

    old_card = env.edits_of(OLD_CARD)[-1]
    assert texts.ADMIN_MOVED_LINE in old_card.text and "Вторник, 8 декабря, с 12:00 до 13:30" in old_card.text
    assert old_card.reply_markup is None
    new_card = env.sent_to(ADMIN_CHAT)[-1]
    assert f"Перенос записи №{booking.id}" in new_card.text
    assert "Было: вторник, 8 декабря, 12:00" in new_card.text
    assert "Стало: вторник, 8 декабря, с 16:00 до 17:30" in new_card.text
    assert moved.admin_message_id == env.session.sent[-1].message_id


async def test_move_to_a_just_taken_time(env: Env) -> None:
    booking = await env.book("12:00")
    await env.book("16:00", user=OTHER)
    await env.tg.press(CLIENT, SCREEN, my(MyAction.MOVE_OK, booking.id, "202612081630"))
    assert env.session.last_answer().text == texts.MOVE_SLOT_TAKEN
    assert (await env.get(booking.id)).starts_at == env.at("12:00")


async def test_cancel_flow(env: Env) -> None:
    booking = await env.book()
    await env.tg.press(CLIENT, SCREEN, my(MyAction.CANCEL, booking.id))
    assert texts.CANCEL_CONFIRM in env.screen()
    await env.tg.press(CLIENT, SCREEN, my(MyAction.CANCEL_OK, booking.id))
    assert "Запись отменена" in env.screen()
    assert (await env.get(booking.id)).status is BookingStatus.CANCELLED
    assert texts.ADMIN_CANCELLED_LINE in env.edits_of(OLD_CARD)[-1].text
    assert f"Клиент отменил запись №{booking.id}" in env.sent_to(ADMIN_CHAT)[-1].text

    notes = len(env.sent_to(ADMIN_CHAT))
    await env.tg.press(CLIENT, SCREEN, my(MyAction.CANCEL_OK, booking.id))  # double tap
    assert env.session.last_answer().text == texts.MY_NOT_FOUND
    assert len(env.sent_to(ADMIN_CHAT)) == notes


async def test_too_late_shows_the_phone(env: Env) -> None:
    booking = await env.book("12:00")
    env.clock.now = env.at("10:30")
    await env.tg.press(CLIENT, SCREEN, my(MyAction.OPEN, booking.id))
    card = env.screen()
    assert env.config.salon.phone in card and "за 2 часа" in card
    assert [t for t, _ in env.buttons()] == [texts.BTN_BACK]

    await env.tg.press(CLIENT, SCREEN, my(MyAction.CANCEL_OK, booking.id))  # an old button
    assert (await env.get(booking.id)).status is BookingStatus.NEW


async def test_will_come_from_a_reminder(env: Env) -> None:
    booking = await env.book()
    data = ReminderCallback(booking_id=booking.id).pack()
    await env.tg.press(CLIENT, SCREEN, data)
    assert env.session.last_answer().text == texts.WILL_COME_DONE
    assert texts.REMINDER_THANKS in env.edits_of(SCREEN)[-1].text
    assert f"Клиент придёт, запись №{booking.id}" in env.sent_to(ADMIN_CHAT)[-1].text
    notes = len(env.sent_to(ADMIN_CHAT))
    await env.tg.press(CLIENT, SCREEN, data)
    assert len(env.sent_to(ADMIN_CHAT)) == notes  # noted once


# --- admin panel ---


async def test_admin_panel_is_admin_only(env: Env) -> None:
    await env.tg.text(OTHER, "/admin")
    assert env.sent_to(OTHER["id"])[-1].text == texts.COMMAND_ADMIN_ONLY
    await env.tg.press(OTHER, SCREEN, ap(PanelAction.SCHEDULE))
    assert env.session.last_answer().text == texts.ADMIN_NO_ACCESS

    await env.tg.text(ADMIN, "/admin")
    assert texts.BTN_SCHEDULE in str(env.sent_to(ADMIN["id"])[-1].reply_markup)


async def test_schedule_and_outcome(env: Env) -> None:
    booking = await env.book("12:00")
    await env.service.confirm_visit(booking.id, CLIENT["id"])
    await env.tg.press(ADMIN, SCREEN, ap(PanelAction.DAY, day="20261208"))
    day = env.screen()
    assert "12:00 Мария, Маникюр с покрытием (ждёт подтверждения) 👍" in day
    assert "<b>Анна</b>\nзаписей нет" in day
    assert "Марина" not in day  # does not work on Tuesdays
    assert [t for t, _ in env.buttons()] == [texts.BTN_BACK]  # nothing to mark yet

    env.clock.now = env.at("13:00")
    await env.tg.press(ADMIN, SCREEN, ap(PanelAction.DAY, day="20261208"))
    await env.tg.press(ADMIN, SCREEN, env.button("12:00 Мария"))
    assert texts.OUTCOME_QUESTION in env.screen()
    await env.tg.press(ADMIN, SCREEN, env.button(texts.BTN_ATTENDED))
    assert env.session.last_answer().text == texts.OUTCOME_SAVED_ATTENDED
    assert (await env.get(booking.id)).status is BookingStatus.ATTENDED
    assert "(визит состоялся)" in env.screen()


async def test_close_time_with_bookings(env: Env) -> None:
    booking = await env.book("12:00")
    whole_day: dict[str, Any] = {"master": "dina", "day": "20261208"}
    await env.tg.press(ADMIN, SCREEN, ap(PanelAction.BLOCK_CHECK, **whole_day))
    confirm = env.screen()
    assert texts.BLOCK_HAS_BOOKINGS in confirm and "12:00 Мария" in confirm

    await env.tg.press(ADMIN, SCREEN, ap(PanelAction.BLOCK_SAVE, **whole_day))
    assert (await env.get(booking.id)).status is BookingStatus.NEW  # never automatic
    await env.tg.press(ADMIN, SCREEN, env.button(texts.BTN_CANCEL_AND_NOTIFY))
    assert texts.BLOCK_CANCELLED.format(count=1) in env.screen()
    cancelled = await env.get(booking.id)
    assert cancelled.status is BookingStatus.CANCELLED and cancelled.status_changed_by == "Дина"
    assert "мастер не сможет вас принять" in env.sent_to(CLIENT["id"])[-1].text
    assert "Отменено салоном (Дина, " in env.edits_of(OLD_CARD)[-1].text

    await env.tg.press(ADMIN, SCREEN, ap(PanelAction.BLOCK))
    menu = env.screen()
    assert "Дина: вт 08.12, весь день" in menu
    await env.tg.press(ADMIN, SCREEN, env.button("🔓 Дина"))
    assert env.session.last_answer().text == texts.BLOCK_REOPENED


async def test_close_part_of_day_flow(env: Env) -> None:
    await env.tg.press(ADMIN, SCREEN, ap(PanelAction.BLOCK_MASTER, master="anna"))
    await env.tg.press(ADMIN, SCREEN, env.button("Вт 08.12"))
    await env.tg.press(ADMIN, SCREEN, env.button(texts.BTN_PART_OF_DAY))
    await env.tg.press(ADMIN, SCREEN, env.button("16:00"))
    assert "Время: с 16:00" in env.screen()
    await env.tg.press(ADMIN, SCREEN, env.button("17:30"))
    assert "Время: с 16:00 до 17:30" in env.screen()
    assert texts.BLOCK_CONFIRM in env.screen()
    await env.tg.press(ADMIN, SCREEN, env.button(texts.BTN_BLOCK_CONFIRM))
    assert env.session.last_answer().text == texts.BLOCK_SAVED
    free = await env.service.times("women_haircut", "anna", TUESDAY)
    assert env.at("16:00") not in free and env.at("15:00") in free


async def test_demo_remind(env: Env) -> None:
    booking = await env.book()
    await env.tg.text(ADMIN, f"/demo_remind {booking.id}")
    reminder = env.sent_to(CLIENT["id"])[-1]
    assert "Напоминаем о записи" in reminder.text
    assert texts.DEMO_REMIND_SENT.format(id=booking.id) == env.sent_to(ADMIN["id"])[-1].text

    await env.tg.text(ADMIN, f"/demo_remind {booking.id} 2")
    second = env.sent_to(CLIENT["id"])[-1]
    assert env.config.salon.phone in second.text
    assert (await env.get(booking.id)).reminder_first_sent_at is None  # flags untouched

    await env.tg.text(ADMIN, "/demo_remind abc")
    assert "/demo_remind 12" in env.sent_to(ADMIN["id"])[-1].text
    await env.tg.text(ADMIN, "/demo_remind 999")
    assert env.sent_to(ADMIN["id"])[-1].text == texts.DEMO_REMIND_NOT_FOUND.format(id=999)
