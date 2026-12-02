"""Text of «📊 Статистика» (admin panel and the demo view)."""

from __future__ import annotations

from html import escape

from bot import texts
from bot.config import AppConfig
from bot.services.stats import Share, Stats
from bot.services.summary import DateRange
from bot.utils.formatting import format_date_day_month, format_decimal, format_price, plural


def days_label(days: int) -> str:
    """«7 дней», «30 дней»."""
    return f"{days} {plural(days, texts.DAYS_FORMS)}"


def _dates(dates: DateRange) -> str:
    return texts.STATS_DATES.format(
        start=format_date_day_month(dates.first), end=format_date_day_month(dates.last)
    )


def _share(template: str, empty: str, share: Share) -> str:
    if share.whole == 0:
        return empty
    return template.format(percent=share.percent, part=share.part, whole=share.whole)


def _rating(stats: Stats) -> str:
    average = stats.average_rating
    if average is None:
        return texts.STATS_NO_RATING
    count = len(stats.ratings)
    return texts.STATS_RATING.format(
        average=format_decimal(average), count=count, word=plural(count, texts.RATINGS_FORMS)
    )


def stats_text(stats: Stats, config: AppConfig) -> str:
    currency = config.locale.currency
    days = (stats.dates.last - stats.dates.first).days + 1
    top = (
        texts.STATS_TOP_SERVICE.format(name=escape(stats.top_service))
        if stats.top_service
        else texts.STATS_NO_TOP_SERVICE
    )
    numbers = "\n".join(
        [
            texts.STATS_BOOKINGS.format(count=stats.totals.bookings),
            texts.STATS_REVENUE.format(amount=format_price(stats.totals.revenue, currency)),
            top,
            _share(texts.STATS_CANCELLED, texts.STATS_NO_CANCELLED, stats.cancellations),
            _share(texts.STATS_NO_SHOWS, texts.STATS_NO_NO_SHOWS, stats.no_shows),
            _rating(stats),
        ]
    )
    loads = "\n".join(
        [
            texts.STATS_LOAD_TITLE,
            *(
                texts.STATS_LOAD_LINE.format(name=escape(name), percent=load.percent)
                for name, load in stats.masters.items()
            ),
            texts.STATS_LOAD_TOTAL.format(percent=stats.total_load.percent),
        ]
    )
    upcoming = "\n".join(
        [
            texts.STATS_UPCOMING_TITLE,
            texts.STATS_UPCOMING.format(
                count=stats.upcoming.bookings,
                amount=format_price(stats.upcoming.revenue, currency),
            ),
        ]
    )
    title = f"{texts.STATS_TITLE.format(days=days_label(days))}\n{_dates(stats.dates)}"
    return "\n\n".join([title, numbers, loads, upcoming, texts.STATS_NOTE])
