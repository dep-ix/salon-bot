"""«📊 Статистика»: numbers match «Сводка» where they overlap."""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Any

import pytest

from bot.config import AppConfig
from bot.db.models import BlockedTime, Booking, BookingStatus
from bot.services.seed import generate
from bot.services.slots import at
from bot.services.stats import STATS_PERIODS, UPCOMING_PERIOD, compute_stats, stats_period
from bot.services.summary import Period, compute
from bot.views.stats import stats_text
from tests.conftest import MONDAY

TODAY = MONDAY.date()
NOW = MONDAY.replace(hour=15)
TUESDAY_BEFORE = date(2026, 12, 1)  # inside «Последние 7 дней»


def visit(config: AppConfig, **overrides: Any) -> Booking:
    start = at(TUESDAY_BEFORE, time(12), config.locale.tz)
    values: dict[str, Any] = {
        "client_name": "Анна Иванова",
        "client_phone": "+79990000001",
        "service_id": "manicure",
        "service_name": "Маникюр с покрытием",
        "master_id": "dina",
        "master_name": "Дина",
        "starts_at": start,
        "ends_at": start + timedelta(minutes=90),
        "price": 2800,
        "price_from": False,
        "status": BookingStatus.ATTENDED,
        "created_at": start - timedelta(days=2),
    }
    values.update(overrides)
    return Booking(**values)


@pytest.mark.parametrize("days", sorted(STATS_PERIODS))
def test_totals_match_the_summary_sheet(config: AppConfig, days: int) -> None:
    data = generate(config, NOW)
    period = stats_period(days)
    stats = compute_stats(data.bookings, data.blocks, config, period, TODAY, NOW)
    summary = compute(data.bookings, [m.name for m in config.masters], TODAY, config.locale.tz)
    assert stats.totals == summary.periods[period]
    assert stats.upcoming == summary.periods[UPCOMING_PERIOD]
    assert stats.totals.bookings > 0 and stats.average_rating is not None
    assert 0 < stats.total_load.percent <= 100


def test_unknown_period_falls_back_to_a_week() -> None:
    assert stats_period(7) is Period.LAST_7_DAYS
    assert stats_period(30) is Period.LAST_30_DAYS
    assert stats_period(99) is Period.LAST_7_DAYS


def test_shares_and_top_service(config: AppConfig) -> None:
    hour = timedelta(hours=1)
    bookings = [
        visit(config),
        visit(config, starts_at=visit(config).starts_at + 2 * hour, rating=4),
        visit(config, status=BookingStatus.NO_SHOW),
        visit(config, status=BookingStatus.CANCELLED),
        visit(config, service_id="pedicure", service_name="Педикюр", rating=5),
        visit(config, service_id="pedicure", service_name="Педикюр", status=BookingStatus.CANCELLED),
    ]
    stats = compute_stats(bookings, [], config, Period.LAST_7_DAYS, TODAY, NOW)
    assert stats.totals.bookings == 3  # cancelled and no-show are not counted (as in «Сводка»)
    assert (stats.cancellations.part, stats.cancellations.whole) == (2, 6)
    assert (stats.no_shows.part, stats.no_shows.whole) == (1, 4)
    assert stats.no_shows.percent == 25
    assert stats.top_service == "Маникюр с покрытием"
    assert stats.average_rating == 4.5


def test_top_service_tie_goes_to_config_order(config: AppConfig) -> None:
    first, second = config.services[0], config.services[1]
    bookings = [
        visit(config, service_id=s.id, service_name=s.name) for s in (second, first)
    ]
    stats = compute_stats(bookings, [], config, Period.LAST_7_DAYS, TODAY, NOW)
    assert stats.top_service == first.name


def test_utilization_skips_breaks_and_closed_time(config: AppConfig) -> None:
    tz = config.locale.tz
    dina = config.master("dina")
    assert dina is not None
    day_start = at(TUESDAY_BEFORE, time.min, tz)
    whole_week = compute_stats([], [], config, Period.LAST_7_DAYS, TODAY, NOW).masters[dina.name]
    closed = BlockedTime(
        master_id="dina", starts_at=day_start, ends_at=day_start + timedelta(days=1)
    )
    stats = compute_stats([visit(config)], [closed], config, Period.LAST_7_DAYS, TODAY, NOW)
    load = stats.masters[dina.name]
    assert load.booked == timedelta(minutes=90)
    assert timedelta() < load.working < whole_week.working


def test_stats_text(config: AppConfig) -> None:
    stats = compute_stats(
        [visit(config, rating=5), visit(config, rating=4, status=BookingStatus.ATTENDED)],
        [],
        config,
        Period.LAST_7_DAYS,
        TODAY,
        NOW,
    )
    text = stats_text(stats, config)
    assert "Статистика за 7 дней" in text
    assert "с 1 декабря по 7 декабря" in text
    assert "Средняя оценка: 4,5 из 5 (2 оценки)" in text
    assert "Выручка: 5 600 ₽" in text

    empty = stats_text(compute_stats([], [], config, Period.LAST_30_DAYS, TODAY, NOW), config)
    assert "оценок пока нет" in empty and "Статистика за 30 дней" in empty
    assert "Отмены: записей пока нет" in empty and "Неявки: визитов пока нет" in empty
    assert "0 из 0" not in empty
