"""Database queries. Functions take an open session; the caller owns the transaction."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import BLOCKING_STATUSES, BlockedTime, Booking, BookingStatus, Client
from bot.services.slots import Interval


async def get_client(session: AsyncSession, telegram_id: int) -> Client | None:
    return await session.scalar(select(Client).where(Client.telegram_id == telegram_id))


async def upsert_client(
    session: AsyncSession, telegram_id: int, name: str, phone: str, now: datetime
) -> Client:
    client = await get_client(session, telegram_id)
    if client is None:
        client = Client(
            telegram_id=telegram_id, name=name, phone=phone, created_at=now, updated_at=now
        )
        session.add(client)
    else:
        client.name, client.phone, client.updated_at = name, phone, now
    await session.flush()
    return client


async def busy_intervals(
    session: AsyncSession, master_ids: Collection[str], start: datetime, end: datetime
) -> dict[str, list[Interval]]:
    """Active bookings and blocked time of the masters overlapping [start, end)."""
    busy: dict[str, list[Interval]] = defaultdict(list)
    bookings = await session.execute(
        select(Booking.master_id, Booking.starts_at, Booking.ends_at).where(
            Booking.master_id.in_(master_ids),
            Booking.status.in_(BLOCKING_STATUSES),
            Booking.starts_at < end,
            Booking.ends_at > start,
        )
    )
    blocks = await session.execute(
        select(BlockedTime.master_id, BlockedTime.starts_at, BlockedTime.ends_at).where(
            BlockedTime.master_id.in_(master_ids),
            BlockedTime.starts_at < end,
            BlockedTime.ends_at > start,
        )
    )
    for master_id, starts_at, ends_at in [*bookings.all(), *blocks.all()]:
        busy[master_id].append(Interval(starts_at, ends_at))
    return busy


async def count_bookings(
    session: AsyncSession, master_ids: Collection[str], start: datetime, end: datetime
) -> dict[str, int]:
    """Number of active bookings per master that start in [start, end)."""
    rows = await session.execute(
        select(Booking.master_id, func.count())
        .where(
            Booking.master_id.in_(master_ids),
            Booking.status.in_(BLOCKING_STATUSES),
            Booking.starts_at >= start,
            Booking.starts_at < end,
        )
        .group_by(Booking.master_id)
    )
    return {master_id: count for master_id, count in rows}


async def get_booking(session: AsyncSession, booking_id: int) -> Booking | None:
    return await session.get(Booking, booking_id)


async def change_status(
    session: AsyncSession,
    booking_id: int,
    *,
    expected: BookingStatus,
    new: BookingStatus,
    changed_by: str,
    now: datetime,
) -> bool:
    """Atomic compare-and-set: changes the status only if it is still `expected`."""
    result = await session.execute(
        update(Booking)
        .where(Booking.id == booking_id, Booking.status == expected)
        .values(status=new, status_changed_by=changed_by, updated_at=now)
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def set_admin_message_id(session: AsyncSession, booking_id: int, message_id: int) -> None:
    await session.execute(
        update(Booking).where(Booking.id == booking_id).values(admin_message_id=message_id)
    )
