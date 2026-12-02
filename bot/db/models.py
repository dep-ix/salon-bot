"""SQLite tables. All datetimes are timezone-aware in Python and stored as UTC."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, Index, String
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

NAME_COLUMN_LENGTH = 64
PHONE_COLUMN_LENGTH = 16
STATUS_COLUMN_LENGTH = 16
ID_COLUMN_LENGTH = 32
ERROR_COLUMN_LENGTH = 255
COMMENT_COLUMN_LENGTH = 1000


class UTCDateTime(TypeDecorator[datetime]):
    """Stores aware datetimes as naive UTC; returns aware UTC datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetimes are not allowed, use timezone-aware ones")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class BookingStatus(StrEnum):
    NEW = "new"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"
    ATTENDED = "attended"  # the admin marked «Пришёл»


# Statuses that occupy the master's time: rejected and cancelled bookings free it.
BLOCKING_STATUSES: tuple[BookingStatus, ...] = (BookingStatus.NEW, BookingStatus.CONFIRMED)

# Statuses whose visit outcome the admin can mark once the visit has started.
OUTCOME_STATUSES: tuple[BookingStatus, ...] = (
    BookingStatus.NEW,
    BookingStatus.CONFIRMED,
    BookingStatus.ATTENDED,
    BookingStatus.NO_SHOW,
)

# Statuses a visit can be rated in: attended, or confirmed and not marked.
REVIEWABLE_STATUSES: tuple[BookingStatus, ...] = (BookingStatus.CONFIRMED, BookingStatus.ATTENDED)

# Statuses that can never be rated (/demo_review refuses them).
NOT_RATABLE_STATUSES: tuple[BookingStatus, ...] = (BookingStatus.REJECTED, BookingStatus.CANCELLED)

# `status_changed_by` when the client changed the booking themselves.
CHANGED_BY_CLIENT = "client"

# Statuses counted in «Сводка» and in the stats.
COUNTED_STATUSES: tuple[BookingStatus, ...] = (
    BookingStatus.NEW,
    BookingStatus.CONFIRMED,
    BookingStatus.ATTENDED,
)


class Base(DeclarativeBase):
    pass


class Client(Base):
    """The last name and phone a Telegram user booked with: offered again next time."""

    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    name: Mapped[str] = mapped_column(String(NAME_COLUMN_LENGTH))
    phone: Mapped[str] = mapped_column(String(PHONE_COLUMN_LENGTH))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Booking(Base):
    """Names and price are copied at booking time, so later config edits don't change history."""

    __tablename__ = "bookings"
    __table_args__ = (Index("ix_bookings_master_time", "master_id", "starts_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    client_name: Mapped[str] = mapped_column(String(NAME_COLUMN_LENGTH))
    client_phone: Mapped[str] = mapped_column(String(PHONE_COLUMN_LENGTH))
    service_id: Mapped[str] = mapped_column(String(ID_COLUMN_LENGTH))
    service_name: Mapped[str] = mapped_column(String(NAME_COLUMN_LENGTH))
    master_id: Mapped[str] = mapped_column(String(ID_COLUMN_LENGTH))
    master_name: Mapped[str] = mapped_column(String(NAME_COLUMN_LENGTH))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    price: Mapped[int]
    price_from: Mapped[bool] = mapped_column(default=False)
    status: Mapped[BookingStatus] = mapped_column(
        Enum(
            BookingStatus,
            native_enum=False,
            length=STATUS_COLUMN_LENGTH,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        default=BookingStatus.NEW,
    )
    status_changed_by: Mapped[str | None] = mapped_column(String(NAME_COLUMN_LENGTH))
    admin_message_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    # Stage 3. New columns must be nullable: init_db() adds them to an existing database.
    rescheduled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    previous_starts_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # before the move
    reminder_first_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    reminder_second_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    client_confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # «✅ Приду»
    # Stage 4: demo data and reviews.
    is_demo: Mapped[bool | None] = mapped_column(default=False)  # generated by the demo seeding
    demo_message_id: Mapped[int | None] = mapped_column(BigInteger)  # admin card copy (demo)
    review_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    rating: Mapped[int | None]
    review_comment: Mapped[str | None] = mapped_column(String(COMMENT_COLUMN_LENGTH))
    rated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    review_alert_message_id: Mapped[int | None] = mapped_column(BigInteger)

    @property
    def generated(self) -> bool:
        """A fictional booking made by the demo seeding (its client has no real Telegram chat)."""
        return bool(self.is_demo)

    @property
    def made_at(self) -> datetime:
        """When the current visit time was chosen (creation or the last move)."""
        return self.rescheduled_at or self.created_at

    client: Mapped[Client] = relationship(lazy="joined")


class BlockedTime(Base):
    """Time when a master does not take clients (sick day, break)."""

    __tablename__ = "blocked_times"
    __table_args__ = (Index("ix_blocked_master_time", "master_id", "starts_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    master_id: Mapped[str] = mapped_column(String(ID_COLUMN_LENGTH))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    reason: Mapped[str | None] = mapped_column(String(NAME_COLUMN_LENGTH))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class SheetSyncTask(Base):
    """A booking whose row in Google Sheets must be written (outbox pattern).

    It is added in the same transaction as the booking change, so a change is never lost.
    `revision` grows on every new change: a sync only removes the revision it sent.
    """

    __tablename__ = "sheet_sync_queue"

    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(default=1)
    attempts: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(String(ERROR_COLUMN_LENGTH))
    queued_at: Mapped[datetime] = mapped_column(UTCDateTime)
