"""Database queries. Functions take an open session; the caller owns the transaction."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from datetime import datetime
from enum import StrEnum

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import (
    BLOCKING_STATUSES,
    REVIEWABLE_STATUSES,
    ERROR_COLUMN_LENGTH,
    BlockedTime,
    Booking,
    BookingStatus,
    Client,
    SheetSyncTask,
)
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
    session: AsyncSession,
    master_ids: Collection[str],
    start: datetime,
    end: datetime,
    exclude_booking_id: int | None = None,
) -> dict[str, list[Interval]]:
    """Active bookings and blocked time of the masters overlapping [start, end).

    `exclude_booking_id`: a booking being moved does not block its own new time.
    """
    busy: dict[str, list[Interval]] = defaultdict(list)
    bookings = await session.execute(
        select(Booking.master_id, Booking.starts_at, Booking.ends_at).where(
            Booking.master_id.in_(master_ids),
            Booking.status.in_(BLOCKING_STATUSES),
            Booking.starts_at < end,
            Booking.ends_at > start,
            Booking.id != (exclude_booking_id if exclude_booking_id is not None else -1),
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


async def all_bookings(session: AsyncSession) -> list[Booking]:
    return list(await session.scalars(select(Booking).order_by(Booking.id)))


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


async def upcoming_client_bookings(
    session: AsyncSession, telegram_id: int, now: datetime
) -> list[Booking]:
    """Active bookings of a Telegram user that have not started yet, soonest first."""
    return list(
        await session.scalars(
            select(Booking)
            .join(Client, Booking.client_id == Client.id)
            .where(
                Client.telegram_id == telegram_id,
                Booking.status.in_(BLOCKING_STATUSES),
                Booking.starts_at > now,
            )
            .order_by(Booking.starts_at)
        )
    )


async def bookings_overlapping(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    *,
    statuses: Collection[BookingStatus],
    master_id: str | None = None,
) -> list[Booking]:
    """Bookings with the given statuses overlapping [start, end), by start time."""
    query = select(Booking).where(
        Booking.status.in_(statuses), Booking.starts_at < end, Booking.ends_at > start
    )
    if master_id is not None:
        query = query.where(Booking.master_id == master_id)
    return list(await session.scalars(query.order_by(Booking.starts_at, Booking.id)))


# --- reminders ---


class ReminderColumn(StrEnum):
    FIRST = "reminder_first_sent_at"
    SECOND = "reminder_second_sent_at"


async def reminder_candidates(session: AsyncSession, now: datetime, until: datetime) -> list[Booking]:
    """Active bookings starting in (now, until]: the only ones a reminder can be due for."""
    return list(
        await session.scalars(
            select(Booking)
            .where(
                Booking.status.in_(BLOCKING_STATUSES),
                Booking.starts_at > now,
                Booking.starts_at <= until,
                Booking.is_demo.is_not(True),  # generated clients have no Telegram chat
            )
            .order_by(Booking.starts_at)
        )
    )


async def claim_reminder(
    session: AsyncSession, booking_id: int, column: ReminderColumn, now: datetime
) -> bool:
    """Marks the reminder as sent, only if nobody did it before (no duplicates)."""
    sent_at = getattr(Booking, column.value)
    result = await session.execute(
        update(Booking)
        .where(Booking.id == booking_id, sent_at.is_(None), Booking.status.in_(BLOCKING_STATUSES))
        .values({column.value: now})
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def release_reminder(session: AsyncSession, booking_id: int, column: ReminderColumn) -> None:
    """Clears the mark after a failed send, so the next check tries again."""
    await session.execute(update(Booking).where(Booking.id == booking_id).values({column.value: None}))


# --- reviews (stage 4) ---


async def review_candidates(
    session: AsyncSession, ended_after: datetime, ended_before: datetime
) -> list[Booking]:
    """Real visits that ended in [ended_after, ended_before] and were not asked yet."""
    return list(
        await session.scalars(
            select(Booking)
            .where(
                Booking.status.in_(REVIEWABLE_STATUSES),
                Booking.ends_at >= ended_after,
                Booking.ends_at <= ended_before,
                Booking.review_requested_at.is_(None),
                Booking.rating.is_(None),
                Booking.is_demo.is_not(True),
            )
            .order_by(Booking.ends_at)
        )
    )


async def claim_review_request(session: AsyncSession, booking_id: int, now: datetime) -> bool:
    """Marks the review request as sent, only if nobody did it before (no duplicates)."""
    result = await session.execute(
        update(Booking)
        .where(Booking.id == booking_id, Booking.review_requested_at.is_(None))
        .values(review_requested_at=now)
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def release_review_request(session: AsyncSession, booking_id: int) -> None:
    await session.execute(
        update(Booking).where(Booking.id == booking_id).values(review_requested_at=None)
    )


# --- closed time ---


async def add_block(
    session: AsyncSession, master_id: str, start: datetime, end: datetime, now: datetime
) -> BlockedTime:
    block = BlockedTime(master_id=master_id, starts_at=start, ends_at=end, created_at=now)
    session.add(block)
    await session.flush()
    return block


async def get_block(session: AsyncSession, block_id: int) -> BlockedTime | None:
    return await session.get(BlockedTime, block_id)


async def delete_block(session: AsyncSession, block_id: int) -> bool:
    result = await session.execute(delete(BlockedTime).where(BlockedTime.id == block_id))
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def blocks_overlapping(
    session: AsyncSession, start: datetime, end: datetime, master_id: str | None = None
) -> list[BlockedTime]:
    query = select(BlockedTime).where(BlockedTime.starts_at < end, BlockedTime.ends_at > start)
    if master_id is not None:
        query = query.where(BlockedTime.master_id == master_id)
    return list(await session.scalars(query.order_by(BlockedTime.starts_at, BlockedTime.id)))


# --- Google Sheets sync queue ---


async def enqueue_sheet_sync(session: AsyncSession, booking_id: int, now: datetime) -> None:
    """Adds the booking to the queue, or bumps its revision if it is already queued."""
    statement = sqlite_insert(SheetSyncTask).values(booking_id=booking_id, queued_at=now)
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[SheetSyncTask.booking_id],
            set_={"revision": SheetSyncTask.revision + 1, "queued_at": now},
        )
    )


async def enqueue_all_bookings(session: AsyncSession, now: datetime) -> int:
    """Queues every booking (used when the sheet is created from scratch)."""
    booking_ids = list(await session.scalars(select(Booking.id).order_by(Booking.id)))
    for booking_id in booking_ids:
        await enqueue_sheet_sync(session, booking_id, now)
    return len(booking_ids)


async def pending_sheet_syncs(session: AsyncSession, limit: int) -> list[tuple[Booking, int]]:
    """The oldest queued bookings with the queued revision."""
    rows = await session.execute(
        select(Booking, SheetSyncTask.revision)
        .join(SheetSyncTask, SheetSyncTask.booking_id == Booking.id)
        .order_by(SheetSyncTask.queued_at, SheetSyncTask.booking_id)
        .limit(limit)
    )
    return [(booking, revision) for booking, revision in rows]


async def finish_sheet_syncs(session: AsyncSession, sent: dict[int, int]) -> None:
    """Removes queue rows that were sent, unless the booking changed again meanwhile."""
    if not sent:
        return
    await session.execute(
        delete(SheetSyncTask).where(
            or_(
                *(
                    and_(SheetSyncTask.booking_id == booking_id, SheetSyncTask.revision == revision)
                    for booking_id, revision in sent.items()
                )
            )
        )
    )


async def fail_sheet_syncs(session: AsyncSession, booking_ids: Collection[int], error: str) -> None:
    await session.execute(
        update(SheetSyncTask)
        .where(SheetSyncTask.booking_id.in_(booking_ids))
        .values(attempts=SheetSyncTask.attempts + 1, last_error=error[:ERROR_COLUMN_LENGTH])
    )


async def sheet_sync_queue_size(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(SheetSyncTask)) or 0
