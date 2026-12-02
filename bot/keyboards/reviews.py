"""Keyboards of the review request (stateless: the booking № is in every button)."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import texts
from bot.config import AppConfig
from bot.keyboards.main_menu import home_keyboard

RATINGS = range(1, 6)
SKIP = 0  # «Пропустить» the comment


class ReviewCallback(CallbackData, prefix="rv"):
    booking_id: int
    rating: int  # 1..5, or SKIP


def rating_keyboard(booking_id: int) -> InlineKeyboardMarkup:
    row = [
        InlineKeyboardButton(
            text=texts.BTN_RATING.format(rating=rating),
            callback_data=ReviewCallback(booking_id=booking_id, rating=rating).pack(),
        )
        for rating in RATINGS
    ]
    return InlineKeyboardMarkup(inline_keyboard=[row])


def yandex_keyboard(config: AppConfig) -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(text=config.reviews.button_text, url=str(config.reviews.url))
    return InlineKeyboardMarkup(inline_keyboard=[[button], *home_keyboard().inline_keyboard])


def skip_keyboard(booking_id: int) -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(
        text=texts.BTN_SKIP, callback_data=ReviewCallback(booking_id=booking_id, rating=SKIP).pack()
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])
