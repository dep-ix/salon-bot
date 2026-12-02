"""Texts of the review request, the answers to the client and the low rating alert."""

from __future__ import annotations

from enum import StrEnum
from html import escape

from bot import texts
from bot.config import AppConfig
from bot.db.models import Booking
from bot.utils.formatting import format_date_day_month
from bot.views.booking import admin_note_text
from bot.views.manage import summary_line

HIGH_RATING_FROM = 4  # 4 and 5 stars: thanks and the Yandex Maps button


class CommentState(StrEnum):
    WAITING = "waiting"
    GIVEN = "given"
    SKIPPED = "skipped"


def is_high(rating: int) -> bool:
    return rating >= HIGH_RATING_FROM


def review_request_text(booking: Booking, config: AppConfig) -> str:
    day = format_date_day_month(booking.starts_at.astimezone(config.locale.tz).date())
    return texts.REVIEW_REQUEST.format(date=day, summary=summary_line(booking))


def _rating_line(rating: int) -> str:
    return texts.REVIEW_YOUR_RATING.format(rating=rating)


def rated_text(rating: int) -> str:
    """The answer right after a tap on the stars."""
    template = texts.REVIEW_THANKS_HIGH if is_high(rating) else texts.REVIEW_ASK_COMMENT
    return template.format(rating=_rating_line(rating))


def comment_thanks_text(rating: int) -> str:
    return texts.REVIEW_COMMENT_THANKS.format(rating=_rating_line(rating))


def skipped_text(rating: int, config: AppConfig) -> str:
    return texts.REVIEW_SKIPPED.format(rating=_rating_line(rating), phone=escape(config.salon.phone))


def low_rating_alert_text(booking: Booking, config: AppConfig, state: CommentState) -> str:
    """The urgent note to the admin group (hear about an unhappy client first)."""
    # admin_note_text() fills in {id} itself.
    title = texts.ADMIN_LOW_RATING.format(rating=booking.rating, id="{id}")
    match state:
        case CommentState.WAITING:
            comment = texts.ADMIN_LOW_RATING_WAITING
        case CommentState.GIVEN:
            comment = texts.ADMIN_LOW_RATING_COMMENT.format(comment=escape(booking.review_comment or ""))
        case CommentState.SKIPPED:
            comment = texts.ADMIN_LOW_RATING_NO_COMMENT
    return "\n\n".join([admin_note_text(title, booking, config), comment, texts.ADMIN_LOW_RATING_HINT])


def demo_copy_text(header: str, text: str, hint: str | None = None) -> str:
    """An admin message shown to a demo visitor in their own chat."""
    top = header if hint is None else f"{header}\n{hint}"
    return f"{top}\n\n{text}"
