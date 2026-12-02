"""Reviews: the request after the visit, stars, the low rating alert."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, time, timedelta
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
from bot.keyboards.reviews import SKIP, ReviewCallback
from bot.services.booking import BookingRequest, BookingService
from bot.services.reviews import ReviewWorker, is_review_due
from bot.services.slots import at
from tests.conftest import FakeClock, release_root_router
from tests.fake_telegram import FakeSession, TelegramDriver

ADMIN_CHAT = -100777
CLIENT = TelegramDriver.user(1, "Мария")
OTHER = TelegramDriver.user(2, "Олег")
ADMIN = TelegramDriver.user(500, "Дина")
TUESDAY = date(2026, 12, 8)
REQUEST = 4242  # the «Как всё прошло?» message
HOUR = timedelta(hours=1)


def rv(booking_id: int, rating: int) -> str:
    return ReviewCallback(booking_id=booking_id, rating=rating).pack()


def make_settings(monkeypatch: pytest.MonkeyPatch, *, demo: bool) -> Settings:
    monkeypatch.setenv("BOT_TOKEN", "42:TEST")
    monkeypatch.setenv("ADMIN_IDS", str(ADMIN["id"]))
    monkeypatch.setenv("ADMIN_CHAT_ID", str(ADMIN_CHAT))
    monkeypatch.setenv("DEMO_MODE", "true" if demo else "false")
    return Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    return make_settings(monkeypatch, demo=False)


@dataclass
class Env:
    tg: TelegramDriver
    session: FakeSession
    service: BookingService
    sessions: async_sessionmaker[AsyncSession]
    config: AppConfig

    async def visit(self, *, status: BookingStatus = BookingStatus.ATTENDED, **fields: Any) -> Booking:
        booking = await self.service.create(
            BookingRequest(
                telegram_id=CLIENT["id"],
                client_name="Мария",
                client_phone="+79990000001",
                service_id="manicure",
                master_id="dina",
                starts_at=at(TUESDAY, time(12), self.config.locale.tz),
            )
        )
        async with self.sessions() as session, session.begin():
            saved = await repo.get_booking(session, booking.id)
            assert saved is not None
            saved.status = status
            for name, value in fields.items():
                setattr(saved, name, value)
        return await self.get(booking.id)

    async def get(self, booking_id: int) -> Booking:
        async with self.sessions() as session:
            booking = await repo.get_booking(session, booking_id)
        assert booking is not None
        return booking

    def sent_to(self, chat_id: int) -> list[SendMessage]:
        return [m for m in self.session.of(SendMessage) if int(m.chat_id) == chat_id]

    def edits_of(self, message_id: int) -> list[EditMessageText]:
        return [e for e in self.session.of(EditMessageText) if e.message_id == message_id]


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
    yield Env(TelegramDriver(dispatcher, bot), fake, booking_service, sessions, config)
    release_root_router(dispatcher)


# --- when the request is due ---


def test_review_due_times(config: AppConfig) -> None:
    rules = config.reviews
    start = at(TUESDAY, time(12), config.locale.tz)
    booking = Booking(
        starts_at=start, ends_at=start + 90 * timedelta(minutes=1), status=BookingStatus.ATTENDED
    )
    send_at = booking.ends_at + rules.request_after
    assert not is_review_due(booking, rules, send_at - timedelta(minutes=1))
    assert is_review_due(booking, rules, send_at)
    assert is_review_due(booking, rules, send_at + rules.request_window)
    assert not is_review_due(booking, rules, send_at + rules.request_window + HOUR)  # bot was off

    for status in (BookingStatus.NO_SHOW, BookingStatus.CANCELLED, BookingStatus.REJECTED):
        booking.status = status
        assert not is_review_due(booking, rules, send_at)
    booking.status = BookingStatus.ATTENDED
    booking.is_demo = True
    assert not is_review_due(booking, rules, send_at)  # generated: no real chat
    booking.is_demo, booking.rating = False, 5
    assert not is_review_due(booking, rules, send_at)


async def test_worker_sends_once(
    env: Env, config: AppConfig, sessions: async_sessionmaker[AsyncSession], clock: FakeClock
) -> None:
    booking = await env.visit()
    await env.visit(status=BookingStatus.NO_SHOW)
    bot = env.tg.bot
    clock.now = booking.ends_at + config.reviews.request_after + HOUR
    assert await ReviewWorker(bot, config, sessions, clock).check() == 1
    assert await ReviewWorker(bot, config, sessions, clock).check() == 0  # restart
    [request] = env.sent_to(CLIENT["id"])
    assert "Как всё прошло" in request.text
    stars = [b.text for row in request.reply_markup.inline_keyboard for b in row]
    assert stars == ["⭐ 1", "⭐ 2", "⭐ 3", "⭐ 4", "⭐ 5"]


# --- the client's answer ---


async def test_high_rating_shows_the_map_button(env: Env, config: AppConfig) -> None:
    booking = await env.visit()
    await env.tg.press(CLIENT, REQUEST, rv(booking.id, 5))
    screen = env.edits_of(REQUEST)[-1]
    assert "Ваша оценка: 5 из 5" in screen.text
    [[button], [home]] = screen.reply_markup.inline_keyboard
    assert button.url == str(config.reviews.url) and home.text == texts.BTN_TO_MENU
    assert (await env.get(booking.id)).rating == 5
    assert env.sent_to(ADMIN_CHAT) == []  # no alert for a good rating

    await env.tg.press(CLIENT, REQUEST, rv(booking.id, 1))
    assert env.session.last_answer().text == texts.REVIEW_ALREADY_RATED
    assert (await env.get(booking.id)).rating == 5


async def test_low_rating_alert_gets_the_comment(env: Env) -> None:
    booking = await env.visit()
    await env.tg.press(CLIENT, REQUEST, rv(booking.id, 2))
    assert "Расскажите" in env.edits_of(REQUEST)[-1].text
    [alert] = env.sent_to(ADMIN_CHAT)
    assert f"Низкая оценка: 2 из 5, запись №{booking.id}" in alert.text
    assert texts.ADMIN_LOW_RATING_WAITING in alert.text

    await env.tg.text(CLIENT, "Мастер <опоздала> на 20 минут")
    saved = await env.get(booking.id)
    assert saved.review_comment == "Мастер <опоздала> на 20 минут"
    assert "Спасибо" in env.edits_of(REQUEST)[-1].text
    assert saved.review_alert_message_id is not None
    alert_edit = env.edits_of(saved.review_alert_message_id)[-1]
    assert "Комментарий: Мастер &lt;опоздала&gt; на 20 минут" in alert_edit.text

    await env.tg.text(CLIENT, "ещё одно сообщение")  # the comment step is over
    assert (await env.get(booking.id)).review_comment == saved.review_comment


async def test_low_rating_skip(env: Env) -> None:
    booking = await env.visit()
    await env.tg.press(CLIENT, REQUEST, rv(booking.id, 3))
    await env.tg.press(CLIENT, REQUEST, rv(booking.id, SKIP))
    saved = await env.get(booking.id)
    assert saved.review_comment is None
    assert saved.review_alert_message_id is not None
    assert texts.ADMIN_LOW_RATING_NO_COMMENT in env.edits_of(saved.review_alert_message_id)[-1].text


async def test_someone_else_cannot_rate(env: Env) -> None:
    booking = await env.visit()
    await env.tg.press(OTHER, REQUEST, rv(booking.id, 1))
    assert env.session.last_answer().text == texts.REVIEW_NOT_FOUND
    assert (await env.get(booking.id)).rating is None


async def test_cancelled_visit_cannot_be_rated(env: Env) -> None:
    booking = await env.visit(status=BookingStatus.CANCELLED)
    await env.tg.press(CLIENT, REQUEST, rv(booking.id, 5))
    assert env.session.last_answer().text == texts.REVIEW_NOT_FOUND
