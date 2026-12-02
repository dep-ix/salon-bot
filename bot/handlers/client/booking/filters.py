"""Accepts only buttons under the current flow message (old messages are stale)."""

from __future__ import annotations

from aiogram.filters import Filter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.services.draft import Key


class IsFlowMessage(Filter):
    async def __call__(self, callback: CallbackQuery, state: FSMContext) -> bool:
        if not isinstance(callback.message, Message):
            return False
        data = await state.get_data()
        return callback.message.message_id == data.get(Key.FLOW_MESSAGE)
