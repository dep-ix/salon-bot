"""Demo mode: privacy, the demo card, the demo commands and buttons."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.methods import EditMessageText, SendMessage, SendPhoto
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot import texts
from bot.__main__ import build_dispatcher
from bot.config import AppConfig, Settings
from bot.db import repository as repo
from bot.db.models import Booking, BookingStatus
from bot.keyboards.booking import AdminAction, DemoCardCallback, admin_card_keyboard
from bot.keyboards.demo import DemoAction, DemoCallback, DemoResetCallback
from bot.keyboards.demo_show import DemoShowCallback, DemoShowKind
from bot.keyboards.main_menu import MenuAction, MenuCallback
from bot.keyboards.manage import MyAction, MyCallback
from bot.services.booking import BookingRequest, BookingService
from bot.services.demo import PressLimiter, send_demo_card_if_needed
from bot.services.notifications import SendResult, send_to_client
from bot.services.seed import reset_demo_data
from bot.services.slots import at
from bot.views import info
from tests.conftest import MONDAY, release_root_router
from tests.fake_telegram import FakeSession, TelegramDriver

ADMIN_CHAT = -100777
VISITOR = TelegramDriver.user(1, "Мария")
STRANGER = TelegramDriver.user(2, "Олег")
ADMIN = TelegramDriver.user(500, "Дина")
TUESDAY = date(2026, 12, 8)
WEDNESDAY = date(2026, 12, 9)
SCREEN = 4242
STRANGER_NAME = "Олег Секретов"
STRANGER_PHONE = "+79990000077"
SHOW_LABELS = [texts.BTN_DEMO_SHOW_REMINDER, texts.BTN_DEMO_SHOW_REVIEW]


@dataclass
class Env:
    tg: TelegramDriver
    session: FakeSession
    service: BookingService
    sessions: async_sessionmaker[AsyncSession]
    config: AppConfig
    settings: Settings

    async def book(
        self,
        user: dict[str, Any],
        name: str,
        phone: str,
        hhmm: str | None = None,
        *,
        day: date = TUESDAY,
        last: bool = False,
    ) -> Booking:
        """At `hhmm`, or at the first (last) free time of the day after the demo data filled it."""
        if hhmm is None:
            free = await self.service.times("manicure", "dina", day)
            starts_at = free[-1] if last else free[0]
        else:
            starts_at = at(TUESDAY, time.fromisoformat(hhmm), self.config.locale.tz)
        return await self.service.create(
            BookingRequest(
                telegram_id=user["id"],
                client_name=name,
                client_phone=phone,
                service_id="manicure",
                master_id="dina",
                starts_at=starts_at,
            )
        )

    async def get(self, booking_id: int) -> Booking:
        async with self.sessions() as session:
            booking = await repo.get_booking(session, booking_id)
        assert booking is not None
        return booking

    async def generated(self) -> list[Booking]:
        await reset_demo_data(self.sessions, self.config, MONDAY)
        async with self.sessions() as session:
            return await repo.all_bookings(session)

    def sent_to(self, chat_id: int) -> list[SendMessage]:
        return [m for m in self.session.of(SendMessage) if int(m.chat_id) == chat_id]

    def edits_of(self, message_id: int) -> list[EditMessageText]:
        return [e for e in self.session.of(EditMessageText) if e.message_id == message_id]

    def screen(self) -> str:
        return self.edits_of(SCREEN)[-1].text

    def buttons(self) -> list[str]:
        markup = self.edits_of(SCREEN)[-1].reply_markup
        return [b.text for row in markup.inline_keyboard for b in row] if markup else []


def make_settings(monkeypatch: pytest.MonkeyPatch, *, demo: bool) -> Settings:
    monkeypatch.setenv("BOT_TOKEN", "42:TEST")
    monkeypatch.setenv("ADMIN_IDS", str(ADMIN["id"]))
    monkeypatch.setenv("ADMIN_CHAT_ID", str(ADMIN_CHAT))
    monkeypatch.setenv("DEMO_MODE", "true" if demo else "false")
    return Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.fixture(params=[True], ids=["demo"])
def settings(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Settings:
    return make_settings(monkeypatch, demo=request.param)


@pytest.fixture
async def env(
    config: AppConfig,
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    clock: Any,
) -> AsyncIterator[Env]:
    service = BookingService(config, sessions, clock=clock, admin_ids=settings.admin_ids)
    fake = FakeSession()
    bot = Bot("42:TEST", session=fake, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dispatcher = build_dispatcher(config, settings, service)
    yield Env(TelegramDriver(dispatcher, bot), fake, service, sessions, config, settings)
    release_root_router(dispatcher)


def dm(action: DemoAction, **values: Any) -> str:
    return DemoCallback(action=action, **values).pack()


# --- /start and the menu button ---

CAPTION_LIMIT = 1024


async def test_start_sends_the_banner_then_the_menu(env: Env) -> None:
    assert env.config.assets.banner_path.is_file(), "run scripts.make_banner"
    long_name = TelegramDriver.user(3, "Анастасия" * 20)
    await env.tg.text(long_name, "/start")
    [photo] = env.session.of(SendPhoto)
    assert photo.caption is not None and len(photo.caption) < CAPTION_LIMIT
    assert "«Лаванда»" in photo.caption and photo.reply_markup is None
    menu = env.sent_to(3)[-1]
    assert menu.text == info.menu_text(demo=True)
    assert texts.MAIN_MENU_DEMO_HINT in menu.text
    buttons = [b.text for row in menu.reply_markup.inline_keyboard for b in row]
    assert texts.BTN_DEMO_ADMIN in buttons


def test_start_text_without_a_banner(config: AppConfig) -> None:
    text = info.start_text_without_banner(config, "Мария", demo=False)
    assert info.greeting_text(config, "Мария") in text and texts.MAIN_MENU_PROMPT in text
    assert texts.MAIN_MENU_DEMO_HINT not in text
    assert texts.MAIN_MENU_DEMO_HINT in info.start_text_without_banner(config, None, demo=True)



async def test_menu_has_the_demo_button(env: Env) -> None:
    await env.tg.press(VISITOR, SCREEN, MenuCallback(action=MenuAction.HOME).pack())
    assert texts.BTN_DEMO_ADMIN in env.buttons()


@pytest.mark.parametrize("settings", [False], indirect=True, ids=["real"])
async def test_no_demo_button_in_a_real_salon(env: Env) -> None:
    await env.tg.press(VISITOR, SCREEN, MenuCallback(action=MenuAction.HOME).pack())
    assert texts.BTN_DEMO_ADMIN not in env.buttons()
    await env.tg.press(VISITOR, SCREEN, MenuCallback(action=MenuAction.DEMO_ADMIN).pack())
    assert env.session.last_answer().text == texts.DEMO_MODE_OFF


# --- privacy ---


async def test_schedule_hides_other_real_clients(env: Env) -> None:
    examples = await env.generated()
    own = await env.book(VISITOR, "Мария Новикова", "+79990000011", day=WEDNESDAY)
    await env.book(STRANGER, STRANGER_NAME, STRANGER_PHONE, day=WEDNESDAY, last=True)

    await env.tg.press(VISITOR, SCREEN, MenuCallback(action=MenuAction.DEMO_ADMIN).pack())
    assert env.buttons() == [texts.BTN_SCHEDULE, texts.BTN_STATS, texts.BTN_BACK]
    await env.tg.press(VISITOR, SCREEN, dm(DemoAction.DAY, day=WEDNESDAY.strftime("%Y%m%d")))
    screen = env.screen()
    assert own.client_name in screen
    assert STRANGER_NAME not in screen and "Секретов" not in screen
    assert STRANGER_PHONE not in screen and "0077" not in screen
    assert texts.DEMO_HIDDEN_CLIENT in screen and texts.DEMO_HIDDEN_LEGEND in screen
    example = next(
        b for b in examples if b.starts_at.date() == WEDNESDAY and b.status is not BookingStatus.CANCELLED
    )
    assert example.client_name in screen  # fictional demo clients are shown
    assert env.buttons() == [texts.BTN_BACK]  # read-only: no «Пришёл / Не пришёл»

    await env.tg.press(VISITOR, SCREEN, dm(DemoAction.STATS, item=30))
    stats = env.screen()
    assert STRANGER_NAME not in stats and own.client_name not in stats
    assert "Статистика за 30 дней" in stats


# --- the demo card ---


async def test_demo_card_works_only_for_its_client(env: Env) -> None:
    booking = await env.book(VISITOR, "Мария", "+79990000011", "18:00")
    await env.service.set_admin_message(booking.id, 777)
    await send_demo_card_if_needed(env.tg.bot, env.config, env.settings, env.service, booking, VISITOR["id"])
    [card] = env.sent_to(VISITOR["id"])
    assert texts.DEMO_CARD_HEADER in card.text and f"№{booking.id}" in card.text
    assert card.reply_markup is not None
    labels = [b.text for row in card.reply_markup.inline_keyboard for b in row]
    assert labels == [texts.BTN_ADMIN_CONFIRM, texts.BTN_ADMIN_REJECT, *SHOW_LABELS]
    card_id = (await env.get(booking.id)).demo_message_id
    assert card_id is not None
    confirm = DemoCardCallback(action=AdminAction.CONFIRM, booking_id=booking.id).pack()

    await env.tg.press(STRANGER, card_id, confirm, chat_id=STRANGER["id"])
    assert env.session.last_answer().text == texts.DEMO_ONLY_OWN
    assert (await env.get(booking.id)).status is BookingStatus.NEW

    await env.tg.press(VISITOR, card_id, confirm)
    decided = await env.get(booking.id)
    assert decided.status is BookingStatus.CONFIRMED
    assert decided.status_changed_by == texts.DEMO_DECIDER_NAME
    assert texts.DEMO_DECIDER_NAME in env.edits_of(777)[-1].text  # the real admin card follows
    closed = env.edits_of(card_id)[-1].reply_markup  # no ✅/❌, the demo buttons stay
    assert closed is not None
    assert [b.text for row in closed.inline_keyboard for b in row] == SHOW_LABELS
    assert "подтверждена" in env.sent_to(VISITOR["id"])[-1].text.lower()

    await env.tg.press(VISITOR, card_id, confirm)  # the first tap won
    assert env.session.last_answer().text == texts.ADMIN_ALREADY_DECIDED


async def test_admins_get_no_demo_card(env: Env) -> None:
    booking = await env.book(ADMIN, "Дина", "+79990000012", "18:00")
    await send_demo_card_if_needed(env.tg.bot, env.config, env.settings, env.service, booking, ADMIN["id"])
    assert env.sent_to(ADMIN["id"]) == []


# --- demo commands ---


async def test_demo_review_goes_to_the_admin_for_a_generated_booking(env: Env) -> None:
    examples = await env.generated()
    rated = next(b for b in examples if b.rating is not None)
    await env.tg.text(ADMIN, f"/demo_review {rated.id}")
    [request, report] = env.sent_to(ADMIN["id"])
    assert "Как всё прошло" in request.text
    assert report.text == texts.DEMO_REVIEW_SENT_TO_YOU.format(id=rated.id)
    assert (await env.get(rated.id)).rating is None  # cleared for a new take

    real = await env.book(VISITOR, "Мария", "+79990000011")
    await env.tg.text(ADMIN, f"/demo_review {real.id}")
    assert "Как всё прошло" in env.sent_to(VISITOR["id"])[-1].text
    assert env.sent_to(ADMIN["id"])[-1].text == texts.DEMO_REVIEW_SENT.format(id=real.id)


async def test_demo_remind_goes_to_the_admin_for_a_generated_booking(env: Env) -> None:
    examples = await env.generated()
    future = next(b for b in examples if b.status is BookingStatus.CONFIRMED and b.starts_at > MONDAY)
    await env.tg.text(ADMIN, f"/demo_remind {future.id}")
    [reminder, report] = env.sent_to(ADMIN["id"])
    assert "Напоминаем о записи" in reminder.text
    assert report.text == texts.DEMO_REMIND_SENT_TO_YOU.format(id=future.id)


async def test_demo_review_refuses_a_cancelled_booking(env: Env) -> None:
    examples = await env.generated()
    cancelled = next(b for b in examples if b.status is BookingStatus.CANCELLED)
    await env.tg.text(ADMIN, f"/demo_review {cancelled.id}")
    assert env.sent_to(ADMIN["id"])[-1].text == texts.DEMO_REVIEW_NOT_ALLOWED.format(id=cancelled.id)


async def test_demo_reset_asks_first(env: Env) -> None:
    real = await env.book(VISITOR, "Проверка", "+79990000011", "18:00")
    await env.tg.text(ADMIN, "/demo_reset")
    ask = env.sent_to(ADMIN["id"])[-1]
    assert "Заполнить бота демо-данными" in ask.text
    await env.tg.press(ADMIN, SCREEN, DemoResetCallback(confirm=False).pack())
    assert env.screen() == texts.DEMO_RESET_CANCELLED
    assert (await env.get(real.id)).client_name == "Проверка"

    await env.tg.press(ADMIN, SCREEN, DemoResetCallback(confirm=True).pack())
    assert "Демо-данные готовы" in env.screen() and texts.DEMO_RESET_SHEET_OFF in env.screen()
    assert env.buttons() == [texts.BTN_TO_MENU]  # no dead end
    async with env.sessions() as session:
        bookings = await repo.all_bookings(session)
    assert bookings and all(b.generated for b in bookings)


async def test_demo_commands_are_admin_only(env: Env) -> None:
    for command in ("/demo_reset", "/demo_review 1"):
        await env.tg.text(VISITOR, command)
        assert env.sent_to(VISITOR["id"])[-1].text == texts.COMMAND_ADMIN_ONLY
    await env.tg.press(VISITOR, SCREEN, DemoResetCallback(confirm=True).pack())
    async with env.sessions() as session:
        assert await repo.all_bookings(session) == []


@pytest.mark.parametrize("settings", [False], indirect=True, ids=["real"])
async def test_demo_reset_refused_in_a_real_salon(env: Env) -> None:
    await env.tg.text(ADMIN, "/demo_reset")
    assert env.sent_to(ADMIN["id"])[-1].text == texts.DEMO_COMMAND_MODE_OFF


async def test_generated_clients_get_no_messages(env: Env) -> None:
    examples = await env.generated()
    booking = next(b for b in examples if b.status is BookingStatus.CONFIRMED and b.starts_at > MONDAY)
    result = await send_to_client(env.tg.bot, booking.client.telegram_id, "Тест")
    assert result is SendResult.GIVE_UP and env.session.of(SendMessage) == []


# --- «Показать напоминание» and «Показать запрос отзыва» ---


def show(kind: DemoShowKind, booking_id: int) -> str:
    return DemoShowCallback(kind=kind, booking_id=booking_id).pack()


def open_card(booking_id: int) -> str:
    return MyCallback(action=MyAction.OPEN, booking_id=booking_id).pack()


async def test_show_buttons_send_to_the_one_who_pressed(env: Env) -> None:
    own = await env.book(VISITOR, "Мария", "+79990000011", "18:00")
    await env.tg.press(VISITOR, SCREEN, open_card(own.id))
    assert [b for b in env.buttons() if b in SHOW_LABELS] == SHOW_LABELS

    await env.tg.press(STRANGER, SCREEN, show(DemoShowKind.REMINDER, own.id), chat_id=STRANGER["id"])
    assert env.session.last_answer().text == texts.DEMO_SHOW_ONLY_OWN
    assert env.sent_to(STRANGER["id"]) == []

    await env.tg.press(VISITOR, SCREEN, show(DemoShowKind.REMINDER, own.id))
    assert env.session.last_answer().text == texts.DEMO_SHOW_SENT
    reminder = env.sent_to(VISITOR["id"])[-1]
    assert texts.REMINDER_TITLE in reminder.text and reminder.reply_markup is not None

    await env.tg.press(VISITOR, SCREEN, show(DemoShowKind.REVIEW, own.id))  # within 10 seconds
    assert env.session.last_answer().text == texts.DEMO_SHOW_WAIT
    assert env.sent_to(VISITOR["id"])[-1] is reminder


async def test_show_review_request_clears_an_old_rating(env: Env) -> None:
    own = await env.book(VISITOR, "Мария", "+79990000011", "18:00")
    async with env.sessions() as session, session.begin():
        booking = await repo.get_booking(session, own.id)
        assert booking is not None
        booking.rating = 2
    await env.tg.press(VISITOR, SCREEN, show(DemoShowKind.REVIEW, own.id))
    assert "Как всё прошло" in env.sent_to(VISITOR["id"])[-1].text
    assert (await env.get(own.id)).rating is None


async def test_admins_get_the_show_buttons_for_their_own_booking(env: Env) -> None:
    own = await env.book(ADMIN, "Дина", "+79990000012", "18:00")
    await env.tg.press(ADMIN, SCREEN, open_card(own.id), chat_id=ADMIN["id"])
    assert [b for b in env.buttons() if b in SHOW_LABELS] == SHOW_LABELS
    await env.tg.press(ADMIN, SCREEN, show(DemoShowKind.REVIEW, own.id), chat_id=ADMIN["id"])
    assert "Как всё прошло" in env.sent_to(ADMIN["id"])[-1].text

    examples = await env.generated()  # not their own: a generated booking
    await env.tg.press(ADMIN, SCREEN, show(DemoShowKind.REMINDER, examples[0].id), chat_id=ADMIN["id"])
    assert env.session.last_answer().text == texts.DEMO_SHOW_ONLY_OWN


async def test_show_buttons_refuse_a_cancelled_booking(env: Env) -> None:
    own = await env.book(VISITOR, "Мария", "+79990000011", "18:00")
    await env.service.cancel_by_client(own.id, VISITOR["id"])
    await env.tg.press(VISITOR, SCREEN, show(DemoShowKind.REMINDER, own.id))
    assert env.session.last_answer().text == texts.DEMO_SHOW_NOT_ACTIVE
    assert env.sent_to(VISITOR["id"]) == []


def test_admin_group_card_has_no_show_buttons() -> None:
    labels = [b.text for row in admin_card_keyboard(1).inline_keyboard for b in row]
    assert labels == [texts.BTN_ADMIN_CONFIRM, texts.BTN_ADMIN_REJECT]


@pytest.mark.parametrize("settings", [False], indirect=True, ids=["real"])
async def test_no_show_buttons_in_a_real_salon(env: Env) -> None:
    own = await env.book(VISITOR, "Мария", "+79990000011", "18:00")
    await env.tg.press(VISITOR, SCREEN, open_card(own.id))
    assert not set(env.buttons()) & set(SHOW_LABELS)
    await env.tg.press(VISITOR, SCREEN, show(DemoShowKind.REMINDER, own.id))
    assert env.session.last_answer().text == texts.DEMO_MODE_OFF
    assert env.sent_to(VISITOR["id"]) == []


def test_press_limiter_allows_one_press_per_booking() -> None:
    now = [100.0]
    limiter = PressLimiter(timedelta(seconds=10), clock=lambda: now[0])
    assert limiter.allow(1) and limiter.allow(2)
    assert not limiter.allow(1)
    now[0] += 9.9
    assert not limiter.allow(1)
    now[0] += 0.1
    assert limiter.allow(1)
