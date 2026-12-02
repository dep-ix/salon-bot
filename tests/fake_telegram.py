"""A fake Telegram connection: records every Bot API call, sends nothing."""

from __future__ import annotations

import itertools
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    DeleteMessage,
    EditMessageCaption,
    EditMessageText,
    SendMessage,
    SendPhoto,
    TelegramMethod,
)
from aiogram.types import Chat, Message

BOT_ID = 42
GROUP_CHAT_TYPE = "supergroup"


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod[Any]] = []
        self.sent: list[Message] = []
        self._message_ids = itertools.count(1000)

    async def close(self) -> None:
        pass

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes, None]:
        yield b""

    async def make_request(
        self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None
    ) -> Any:
        self.calls.append(method)
        if isinstance(method, SendMessage | SendPhoto):
            assert method.chat_id is not None
            chat_id = int(method.chat_id)
            chat_type = "private" if chat_id > 0 else GROUP_CHAT_TYPE
            message = Message(
                message_id=next(self._message_ids),
                date=datetime.now(UTC),
                chat=Chat(id=chat_id, type=chat_type),
                text=getattr(method, "text", None),
            )
            self.sent.append(message)
            return message
        return True

    # --- helpers for assertions ---

    def of(self, kind: type[TelegramMethod[Any]]) -> list[Any]:
        return [call for call in self.calls if isinstance(call, kind)]

    def _last_edit(self) -> EditMessageText | EditMessageCaption:
        # Search by position: identical screens compare equal, so .index() can't be used.
        for call in reversed(self.calls):
            if isinstance(call, EditMessageText | EditMessageCaption):
                return call
        raise AssertionError("no screen was edited")

    def last_screen(self) -> str:
        last = self._last_edit()
        return (last.text if isinstance(last, EditMessageText) else last.caption) or ""

    def last_buttons(self) -> list[tuple[str, str]]:
        """(text, callback_data) of the last edited screen's inline keyboard."""
        markup = self._last_edit().reply_markup
        if markup is None:
            return []
        return [
            (button.text, button.callback_data or "")
            for row in markup.inline_keyboard
            for button in row
        ]

    def last_answer(self) -> AnswerCallbackQuery:
        return self.of(AnswerCallbackQuery)[-1]

    def deleted_ids(self) -> set[int]:
        return {call.message_id for call in self.of(DeleteMessage)}


class TelegramDriver:
    """Feeds raw updates into the dispatcher like Telegram would."""

    def __init__(self, dispatcher: Dispatcher, bot: Bot) -> None:
        self.dispatcher = dispatcher
        self.bot = bot
        self._update_ids = itertools.count(1)
        self._user_message_ids = itertools.count(1)

    @staticmethod
    def user(user_id: int, first_name: str) -> dict[str, Any]:
        return {"id": user_id, "is_bot": False, "first_name": first_name}

    @staticmethod
    def _chat(chat_id: int) -> dict[str, Any]:
        return {"id": chat_id, "type": "private" if chat_id > 0 else GROUP_CHAT_TYPE}

    async def _feed(self, update: dict[str, Any]) -> None:
        update["update_id"] = next(self._update_ids)
        await self.dispatcher.feed_raw_update(self.bot, update)

    async def message(self, user: dict[str, Any], **content: Any) -> int:
        message_id = next(self._user_message_ids)
        await self._feed(
            {
                "message": {
                    "message_id": message_id,
                    "date": int(datetime.now(UTC).timestamp()),
                    "chat": self._chat(user["id"]),
                    "from": user,
                    **content,
                }
            }
        )
        return message_id

    async def text(self, user: dict[str, Any], text: str) -> int:
        entities = (
            [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
            if text.startswith("/")
            else []
        )
        return await self.message(user, text=text, entities=entities)

    async def contact(self, user: dict[str, Any], phone: str) -> int:
        return await self.message(
            user,
            contact={"phone_number": phone, "first_name": user["first_name"], "user_id": user["id"]},
        )

    async def press(
        self, user: dict[str, Any], message_id: int, data: str, chat_id: int | None = None
    ) -> None:
        await self._feed(
            {
                "callback_query": {
                    "id": str(next(self._update_ids)),
                    "from": user,
                    "chat_instance": "test",
                    "data": data,
                    "message": {
                        "message_id": message_id,
                        "date": int(datetime.now(UTC).timestamp()),
                        "chat": self._chat(chat_id if chat_id is not None else user["id"]),
                        "from": {"id": BOT_ID, "is_bot": True, "first_name": "Bot"},
                        "text": "…",
                    },
                }
            }
        )
