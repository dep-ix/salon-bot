"""Fictional demo data for /demo_reset and scripts/seed_demo.py.

`generate()` is pure and deterministic: the same config, seed and day give the same data.
Every client is invented: Russian first names and surnames, phones only in the
+7 999 000-xx-xx range, negative Telegram ids (no real chat), `is_demo=True` bookings.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.config import AppConfig, Master, Service
from bot.db.models import (
    CHANGED_BY_CLIENT,
    BlockedTime,
    Booking,
    BookingStatus,
    Client,
    SheetSyncTask,
)
from bot.services.slots import Interval, at, day_interval, working_intervals

logger = logging.getLogger(__name__)

# --- fictional people ---

FEMALE_NAMES = (
    "Анна", "Мария", "Екатерина", "Ольга", "Елена", "Наталья", "Татьяна", "Ирина",
    "Светлана", "Юлия", "Ксения", "Дарья", "Алина", "Виктория", "Полина", "Анастасия",
    "Марина", "Вероника", "Кристина", "Валерия", "Алёна", "Софья", "Евгения", "Людмила",
    "Надежда", "Оксана", "Яна", "Диана", "Арина", "Галина",
)
FEMALE_SURNAMES = (
    "Иванова", "Смирнова", "Кузнецова", "Попова", "Васильева", "Петрова", "Соколова",
    "Михайлова", "Новикова", "Фёдорова", "Морозова", "Волкова", "Алексеева", "Лебедева",
    "Семёнова", "Егорова", "Павлова", "Козлова", "Степанова", "Николаева", "Орлова",
    "Андреева", "Макарова", "Никитина", "Захарова", "Зайцева", "Соловьёва", "Борисова",
    "Яковлева", "Григорьева", "Романова", "Воробьёва", "Сергеева", "Кириллова", "Белова",
)
MALE_NAMES = (
    "Александр", "Дмитрий", "Максим", "Сергей", "Андрей", "Алексей", "Артём", "Илья",
    "Кирилл", "Михаил", "Никита", "Иван", "Егор", "Роман", "Павел",
)
MALE_SURNAMES = (
    "Иванов", "Смирнов", "Кузнецов", "Попов", "Васильев", "Петров", "Соколов",
    "Михайлов", "Новиков", "Фёдоров", "Морозов", "Волков", "Лебедев", "Егоров", "Орлов",
)
LOW_RATING_COMMENTS = (
    "Пришлось ждать мастера почти 20 минут.",
    "Покрытие начало скалываться через неделю.",
    "Форма бровей получилась не такой, как договаривались.",
    "Стрижка неплохая, но мастер очень торопилась.",
    "Цвет вышел темнее, чем хотелось.",
    "В зале было холодно, а мастер всё время отвлекалась на телефон.",
)

FEMALE_CLIENTS = 110
MALE_CLIENTS = 25
REGULAR_CLIENTS_SHARE = 0.35  # a third of the clients make most of the visits
REGULAR_VISITS_SHARE = 0.6
PHONE_PREFIX = "+7999000"  # +7 999 000-xx-xx: never a real subscriber
PHONE_SUFFIXES = 10_000
MEN_SERVICES = frozenset({"men_haircut"})

# --- statuses ---

PAST_STATUSES: tuple[tuple[BookingStatus, float], ...] = (
    (BookingStatus.ATTENDED, 0.84),
    (BookingStatus.CANCELLED, 0.09),
    (BookingStatus.NO_SHOW, 0.04),
    (BookingStatus.REJECTED, 0.03),
)
FUTURE_CANCELLED_SHARE = 0.04
FUTURE_NEW_SHARE = 0.22  # not confirmed by the admin yet (more of them in the far days)
WILL_COME_SHARE = 0.5  # tomorrow's clients who pressed «✅ Приду»
YESTERDAY_NO_SHOWS = 1
RATINGS: tuple[tuple[int, float], ...] = ((5, 0.76), (4, 0.19), (3, 0.03), (2, 0.015), (1, 0.005))
LOW_RATING_MAX = 3

# --- timing ---

ADMIN_NAME = "Ольга"  # who confirmed the generated bookings
BOOKED_DAYS_AHEAD_MAX = 14  # a booking is made up to two weeks before the visit
WORK_HOURS_FOR_BOOKING = (time(9), time(22))  # clients book in the daytime
REVIEW_DELAY_MINUTES_MAX = 180
CLOSED_DAY_FROM = 5  # one closed day of a master, 5 to 9 days ahead
CLOSED_DAY_TO = 9
CLOSED_DAY_REASON = "отпуск"
OCCUPANCY_JITTER = 0.08


@dataclass(slots=True)
class SeedData:
    clients: list[Client] = field(default_factory=list)
    bookings: list[Booking] = field(default_factory=list)
    blocks: list[BlockedTime] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class SeedResult:
    bookings: int
    clients: int


def generate(config: AppConfig, now: datetime) -> SeedData:
    """Builds the demo data around `now` (salon time)."""
    rng = random.Random(config.demo.random_seed)  # who, when, which status
    timing = random.Random(config.demo.random_seed + 1)  # creation times: depend on the hour
    tz = config.locale.tz
    now = now.astimezone(tz)
    today = now.date()
    data = SeedData()
    women, men = _make_clients(rng, now, data)
    closed = _closed_day(config, today, data, now)
    first = today - timedelta(days=config.demo.past_days)
    for offset in range((today - first).days + config.booking.horizon_days):
        day = first + timedelta(days=offset)
        for master in config.masters:
            if (master.id, day) == closed:
                continue
            for start, service in _fill_day(rng, config, master, day, today):
                client = _pick_client(rng, men if service.id in MEN_SERVICES else women)
                visit = Visit(client, master, service, start)
                data.bookings.append(_booking(rng, timing, config, visit, now))
    _mark_yesterday(rng, data.bookings, today, config)
    _add_ratings(rng, data.bookings, config, now)
    data.bookings.sort(key=lambda b: (b.created_at, b.starts_at))
    return data


async def reset_demo_data(
    sessions: async_sessionmaker[AsyncSession], config: AppConfig, now: datetime
) -> SeedResult:
    """Deletes every booking, client and closed period, then writes the demo data."""
    data = generate(config, now)
    async with sessions() as session, session.begin():
        for table in (SheetSyncTask, Booking, BlockedTime, Client):
            await session.execute(delete(table))
        session.add_all(data.clients)
        session.add_all(data.blocks)
        await session.flush()
        for booking in data.bookings:  # one by one: № grows with the creation time
            session.add(booking)
            await session.flush()
    logger.info("Demo data: %s bookings, %s clients", len(data.bookings), len(data.clients))
    return SeedResult(len(data.bookings), len(data.clients))


# --- clients ---


def _make_clients(rng: random.Random, now: datetime, data: SeedData) -> tuple[list[Client], list[Client]]:
    phones = rng.sample(range(PHONE_SUFFIXES), FEMALE_CLIENTS + MALE_CLIENTS)
    women = _people(rng, FEMALE_NAMES, FEMALE_SURNAMES, FEMALE_CLIENTS)
    men = _people(rng, MALE_NAMES, MALE_SURNAMES, MALE_CLIENTS)
    groups: tuple[list[Client], list[Client]] = ([], [])
    for index, (name, group) in enumerate([*((n, 0) for n in women), *((n, 1) for n in men)]):
        client = Client(
            telegram_id=-(index + 1),  # never a real Telegram user
            name=name,
            phone=f"{PHONE_PREFIX}{phones[index]:04d}",
            created_at=now,
            updated_at=now,
        )
        data.clients.append(client)
        groups[group].append(client)
    return groups


def _people(rng: random.Random, names: Sequence[str], surnames: Sequence[str], count: int) -> list[str]:
    pairs = [f"{n} {s}" for n in names for s in surnames]
    return rng.sample(pairs, count)


def _pick_client(rng: random.Random, clients: Sequence[Client]) -> Client:
    regulars = max(1, int(len(clients) * REGULAR_CLIENTS_SHARE))
    if rng.random() < REGULAR_VISITS_SHARE:
        return rng.choice(clients[:regulars])
    return rng.choice(clients[regulars:] or clients)


# --- schedule ---


def _closed_day(config: AppConfig, today: date, data: SeedData, now: datetime) -> tuple[str, date] | None:
    """One master takes a day off next week: it shows up as closed time."""
    tz = config.locale.tz
    master = config.masters[-1]
    for offset in range(CLOSED_DAY_FROM, CLOSED_DAY_TO + 1):
        day = today + timedelta(days=offset)
        if working_intervals(master, day, tz):
            whole = day_interval(day, tz)
            data.blocks.append(
                BlockedTime(
                    master_id=master.id,
                    starts_at=whole.start,
                    ends_at=whole.end,
                    reason=CLOSED_DAY_REASON,
                    created_at=now - timedelta(days=2),
                )
            )
            return master.id, day
    return None


def _occupancy(rng: random.Random, config: AppConfig, day: date, today: date) -> float:
    demo = config.demo
    if day >= today:
        share = rng.uniform(demo.future_occupancy_min, demo.future_occupancy_max)
        return share / (1 - FUTURE_CANCELLED_SHARE)  # some of them get cancelled
    return min(1.0, max(0.0, demo.past_occupancy + rng.uniform(-OCCUPANCY_JITTER, OCCUPANCY_JITTER)))


def _fill_day(
    rng: random.Random, config: AppConfig, master: Master, day: date, today: date
) -> list[tuple[datetime, Service]]:
    """Visits that fill about the target share of the master's working time, no overlaps."""
    tz = config.locale.tz
    pieces = working_intervals(master, day, tz)
    working = sum((p.end - p.start for p in pieces), timedelta())
    if not pieces:
        return []
    target = working * _occupancy(rng, config, day, today)
    services = [s for s in config.services if s.id in master.services]
    step = config.booking.slot_step
    starts = [
        piece.start + step * index
        for piece in pieces
        for index in range(int((piece.end - piece.start) / step))
    ]
    rng.shuffle(starts)
    taken: list[tuple[Interval, Service]] = []
    booked = timedelta()
    for start in starts:
        if booked >= target:
            break
        for service in rng.sample(services, len(services)):  # the first one that fits
            visit = Interval(start, start + service.duration)
            inside = any(p.start <= visit.start and visit.end <= p.end for p in pieces)
            free = not any(visit.overlaps(other) for other, _ in taken)
            if inside and free and booked + service.duration <= target + step:
                taken.append((visit, service))
                booked += service.duration
                break
    return [(visit.start, service) for visit, service in sorted(taken, key=lambda t: t[0].start)]


# --- bookings ---


@dataclass(frozen=True, slots=True)
class Visit:
    client: Client
    master: Master
    service: Service
    start: datetime


def _booking(
    rng: random.Random, timing: random.Random, config: AppConfig, visit: Visit, now: datetime
) -> Booking:
    client, master, service, start = visit.client, visit.master, visit.service, visit.start
    status = _status(rng, start, now, config)
    created = _created_at(timing, start, now, config, status)
    booking = Booking(
        client=client,
        client_name=client.name,
        client_phone=client.phone,
        service_id=service.id,
        service_name=service.name,
        master_id=master.id,
        master_name=master.name,
        starts_at=start,
        ends_at=start + service.duration,
        price=service.price,
        price_from=service.price_from,
        status=status,
        status_changed_by=_changed_by(status),
        created_at=created,
        updated_at=created,
        is_demo=True,
    )
    tomorrow = now.date() + timedelta(days=1)
    if (
        status is BookingStatus.CONFIRMED
        and start.astimezone(config.locale.tz).date() == tomorrow
        and timing.random() < WILL_COME_SHARE
    ):
        booking.client_confirmed_at = now - timedelta(minutes=timing.randint(10, 300))
    return booking


def _status(rng: random.Random, start: datetime, now: datetime, config: AppConfig) -> BookingStatus:
    today = now.date()
    day = start.astimezone(config.locale.tz).date()
    if day < today:
        return _weighted(rng, PAST_STATUSES)
    # Both numbers are always drawn: the data of a day does not depend on the hour of the reset.
    cancel_roll, new_roll = rng.random(), rng.random()
    if start <= now:
        return BookingStatus.CONFIRMED  # today's earlier visits: not marked yet
    if cancel_roll < FUTURE_CANCELLED_SHARE:
        return BookingStatus.CANCELLED
    far = (day - today).days / max(1, config.booking.horizon_days)
    return BookingStatus.NEW if new_roll < FUTURE_NEW_SHARE * (0.5 + far) else BookingStatus.CONFIRMED


def _changed_by(status: BookingStatus) -> str | None:
    if status is BookingStatus.NEW:
        return None
    if status is BookingStatus.CANCELLED:
        return CHANGED_BY_CLIENT
    return ADMIN_NAME


def _created_at(
    rng: random.Random, start: datetime, now: datetime, config: AppConfig, status: BookingStatus
) -> datetime:
    """A few hours to two weeks before the visit, in the daytime, never in the future."""
    tz = config.locale.tz
    if status is BookingStatus.NEW:
        latest_day = now.date()
        earliest_day = latest_day - timedelta(days=2)
    else:
        latest_day = min(now.date(), (start - config.booking.min_lead_time).astimezone(tz).date())
        earliest_day = latest_day - timedelta(days=rng.randint(0, BOOKED_DAYS_AHEAD_MAX))
    day = earliest_day + timedelta(days=rng.randint(0, (latest_day - earliest_day).days))
    first, last = WORK_HOURS_FOR_BOOKING
    minute = rng.randint(first.hour * 60, last.hour * 60 - 1)
    moment = at(day, time(minute // 60, minute % 60), tz)
    limit = min(now, start - config.booking.min_lead_time)
    return moment if moment <= limit else limit - timedelta(minutes=rng.randint(5, 90))


def _mark_yesterday(rng: random.Random, bookings: list[Booking], today: date, config: AppConfig) -> None:
    """The last working day (yesterday, or Saturday on a Monday): mostly «Визит состоялся»,
    one no-show, one cancellation and a few visits left «Подтверждена», so the admin
    can try «Пришёл / Не пришёл»."""
    tz = config.locale.tz
    past_days = [d for d in (b.starts_at.astimezone(tz).date() for b in bookings) if d < today]
    if not past_days:
        return
    last_day = max(past_days)
    visits = [
        b
        for b in bookings
        if b.starts_at.astimezone(tz).date() == last_day and b.status is not BookingStatus.REJECTED
    ]
    rng.shuffle(visits)
    cancelled = next((b for b in visits if b.status is BookingStatus.CANCELLED), None)
    unmarked = config.demo.unmarked_yesterday
    for index, booking in enumerate(b for b in visits if b is not cancelled):
        if index < unmarked:
            booking.status = BookingStatus.CONFIRMED
        elif index < unmarked + YESTERDAY_NO_SHOWS:
            booking.status = BookingStatus.NO_SHOW
        else:
            booking.status = BookingStatus.ATTENDED
        booking.status_changed_by = ADMIN_NAME


def _add_ratings(rng: random.Random, bookings: list[Booking], config: AppConfig, now: datetime) -> None:
    for booking in bookings:
        if booking.status is not BookingStatus.ATTENDED or rng.random() >= config.demo.rated_share:
            continue
        asked = booking.ends_at + config.reviews.request_after
        rated = asked + timedelta(minutes=rng.randint(1, REVIEW_DELAY_MINUTES_MAX))
        rating = _weighted(rng, RATINGS)
        comment = rng.choice(LOW_RATING_COMMENTS)
        if rated > now:
            continue
        booking.rating = rating
        booking.review_requested_at = asked
        booking.rated_at = rated
        if rating <= LOW_RATING_MAX:
            booking.review_comment = comment


def _weighted[T](rng: random.Random, options: Sequence[tuple[T, float]]) -> T:
    values = [value for value, _ in options]
    weights = [weight for _, weight in options]
    return rng.choices(values, weights=weights)[0]
