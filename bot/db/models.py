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


# Statuses that occupy the master's time.
BLOCKING_STATUSES: tuple[BookingStatus, ...] = (BookingStatus.NEW, BookingStatus.CONFIRMED)


class Base(DeclarativeBase):
    pass


class Client(Base):
    """The last name and phone a Telegram user booked with."""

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

    client: Mapped[Client] = relationship(lazy="joined")


class BlockedTime(Base):
    """Time when a master does not take clients (sick day, break). Managed in stage 3."""

    __tablename__ = "blocked_times"
    __table_args__ = (Index("ix_blocked_master_time", "master_id", "starts_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    master_id: Mapped[str] = mapped_column(String(ID_COLUMN_LENGTH))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    reason: Mapped[str | None] = mapped_column(String(NAME_COLUMN_LENGTH))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
