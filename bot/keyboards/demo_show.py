"""«🔔 Показать напоминание» and «⭐ Показать запрос отзыва» (DEMO_MODE only).

They sit on a visitor's demo card and on the client's own card in «Мои записи».
The admin group card never gets them.
"""

from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import texts


class DemoShowKind(StrEnum):
    REMINDER = "rm"
    REVIEW = "rv"


class DemoShowCallback(CallbackData, prefix="dms"):
    kind: DemoShowKind
    booking_id: int


LABELS = {
    DemoShowKind.REMINDER: texts.BTN_DEMO_SHOW_REMINDER,
    DemoShowKind.REVIEW: texts.BTN_DEMO_SHOW_REVIEW,
}


def demo_show_rows(booking_id: int) -> list[list[InlineKeyboardButton]]:
    """One button per row: the labels are too long for two in a row."""
    return [
        [
            InlineKeyboardButton(
                text=label, callback_data=DemoShowCallback(kind=kind, booking_id=booking_id).pack()
            )
        ]
        for kind, label in LABELS.items()
    ]


def demo_show_keyboard(booking_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=demo_show_rows(booking_id))
