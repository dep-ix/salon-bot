"""Texts of the booking flow, admin cards and client notifications."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from html import escape

from bot import texts
from bot.config import AppConfig, Master, Service
from bot.db.models import Booking
from bot.services.draft import Draft
from bot.utils.contacts import format_phone, mask_phone
from bot.utils.formatting import (
    capitalize_first,
    format_date_long,
    format_duration,
    format_price,
    format_time,
)


def _screen(draft: Draft, config: AppConfig, *body: str) -> str:
    summary = summary_lines(draft, config)
    blocks = [texts.BOOKING_TITLE]
    if summary:
        blocks.append("\n".join(summary))
    blocks.extend(part for part in body if part)
    return "\n\n".join(blocks)


def summary_lines(draft: Draft, config: AppConfig) -> list[str]:
    lines: list[str] = []
    if draft.service is not None:
        lines.append(texts.SUMMARY_SERVICE.format(name=escape(draft.service.name)))
    if draft.master_chosen:
        lines.append(texts.SUMMARY_MASTER.format(name=master_label(draft.master)))
    if draft.day is not None:
        lines.append(texts.SUMMARY_DATE.format(date=format_date_long(draft.day)))
    if draft.start is not None:
        lines.append(texts.SUMMARY_TIME.format(time=format_time(draft.start)))
    return lines


def master_label(master: Master | None) -> str:
    return escape(master.name) if master is not None else texts.SUMMARY_ANY_MASTER


def service_price(service: Service, config: AppConfig) -> str:
    return format_price(service.price, config.locale.currency, price_from=service.price_from)


def category_text(draft: Draft, config: AppConfig) -> str:
    return _screen(draft, config, texts.STEP_CATEGORY)


def service_text(draft: Draft, config: AppConfig, services: Sequence[Service]) -> str:
    items = "\n\n".join(
        texts.SERVICES_ITEM.format(
            name=escape(s.name),
            price=service_price(s, config),
            duration=format_duration(s.duration_minutes),
            description=escape(s.description),
        )
        for s in services
    )
    return _screen(draft, config, items, texts.STEP_SERVICE)


def master_text(draft: Draft, config: AppConfig, masters: Sequence[Master]) -> str:
    items = "\n".join(
        texts.MASTER_LINE.format(name=escape(m.name), specialization=escape(m.specialization))
        for m in masters
    )
    return _screen(draft, config, items, texts.STEP_MASTER)


def date_text(draft: Draft, config: AppConfig) -> str:
    return _screen(draft, config, texts.STEP_DATE)


def time_text(draft: Draft, config: AppConfig, *, has_times: bool) -> str:
    return _screen(draft, config, texts.STEP_TIME if has_times else texts.NO_TIMES)


def contact_text(draft: Draft, config: AppConfig) -> str:
    assert draft.name is not None and draft.phone is not None
    question = texts.STEP_CONTACT.format(name=escape(draft.name), phone=mask_phone(draft.phone))
    return _screen(draft, config, question)


def name_text(draft: Draft, config: AppConfig, *, has_profile_name: bool, error: bool) -> str:
    prompt = texts.STEP_NAME_WITH_PROFILE if has_profile_name else texts.STEP_NAME
    return _screen(draft, config, texts.NAME_INVALID if error else "", prompt)


def phone_text(draft: Draft, config: AppConfig, *, error: bool) -> str:
    return _screen(draft, config, texts.PHONE_INVALID if error else "", texts.STEP_PHONE)


def booking_card(
    config: AppConfig,
    *,
    service_name: str,
    master_name: str,
    day: date,
    start: str,
    price: str,
    name: str,
    phone: str,
) -> str:
    return texts.BOOKING_CARD.format(
        service=escape(service_name),
        master=master_name,
        date=format_date_long(day),
        time=start,
        price=price,
        address=escape(config.salon.address),
        name=escape(name),
        phone=format_phone(phone),
    )


def confirm_text(draft: Draft, config: AppConfig) -> str:
    assert draft.service and draft.day and draft.start and draft.name and draft.phone
    card = booking_card(
        config,
        service_name=draft.service.name,
        master_name=master_label(draft.master),
        day=draft.day,
        start=format_time(draft.start),
        price=service_price(draft.service, config),
        name=draft.name,
        phone=draft.phone,
    )
    return "\n\n".join([texts.BOOKING_TITLE, texts.STEP_CONFIRM, card])


def _local(moment: datetime, config: AppConfig) -> datetime:
    return moment.astimezone(config.locale.tz)


def _booking_price(booking: Booking, config: AppConfig) -> str:
    return format_price(booking.price, config.locale.currency, price_from=booking.price_from)


def created_text(booking: Booking, config: AppConfig) -> str:
    start = _local(booking.starts_at, config)
    card = booking_card(
        config,
        service_name=booking.service_name,
        master_name=escape(booking.master_name),
        day=start.date(),
        start=format_time(start.time()),
        price=_booking_price(booking, config),
        name=booking.client_name,
        phone=booking.client_phone,
    )
    return texts.BOOKING_CREATED.format(card=card)


def slot_taken_text(draft: Draft, config: AppConfig, *, has_alternatives: bool) -> str:
    message = texts.SLOT_TAKEN if has_alternatives else texts.SLOT_TAKEN_NONE
    return "\n\n".join([texts.BOOKING_TITLE, message])


@dataclass(frozen=True, slots=True)
class CardTimes:
    """The visit time shown on an admin card (an old card keeps the old time)."""

    starts_at: datetime
    ends_at: datetime
    previous_starts_at: datetime | None


def card_times(booking: Booking) -> CardTimes:
    return CardTimes(booking.starts_at, booking.ends_at, booking.previous_starts_at)


def admin_card_text(booking: Booking, config: AppConfig, times: CardTimes | None = None) -> str:
    """A new booking card, or a moved booking card with the old and the new time."""
    times = times or card_times(booking)
    start = _local(times.starts_at, config)
    end = _local(times.ends_at, config)
    day = format_date_long(start.date())
    values = {
        "id": booking.id,
        "client": escape(booking.client_name),
        "phone": format_phone(booking.client_phone),
        "service": escape(booking.service_name),
        "master": escape(booking.master_name),
        "date": day,
        "start": format_time(start.time()),
        "end": format_time(end.time()),
        "price": _booking_price(booking, config),
    }
    if times.previous_starts_at is None:  # the date starts a line here: «Вторник, 8 декабря»
        return texts.ADMIN_NEW_BOOKING.format(**dict(values, date=capitalize_first(day)))
    previous = _local(times.previous_starts_at, config)
    return texts.ADMIN_MOVED_BOOKING.format(
        **values,
        old_date=format_date_long(previous.date()),
        old_time=format_time(previous.time()),
    )


def admin_card_with_line(
    booking: Booking, config: AppConfig, line: str, times: CardTimes | None = None
) -> str:
    return f"{admin_card_text(booking, config, times)}\n\n{line}"


def admin_note_text(title: str, booking: Booking, config: AppConfig) -> str:
    """A short note to the admin group: cancellation, «Приду»."""
    start = _local(booking.starts_at, config)
    body = texts.ADMIN_NOTE_BODY.format(
        client=escape(booking.client_name),
        phone=format_phone(booking.client_phone),
        service=escape(booking.service_name),
        master=escape(booking.master_name),
        date=capitalize_first(format_date_long(start.date())),
        time=format_time(start.time()),
    )
    return f"{title.format(id=booking.id)}\n\n{body}"


def admin_time_line(template: str, admin_name: str, moment: datetime, config: AppConfig) -> str:
    """«❌ Отменено салоном (Дина, 12:41)»."""
    return template.format(admin=escape(admin_name), time=format_time(_local(moment, config).time()))


def admin_decided_text(
    booking: Booking, config: AppConfig, *, confirmed: bool, admin_name: str, decided_at: datetime
) -> str:
    template = texts.ADMIN_CONFIRMED_LINE if confirmed else texts.ADMIN_REJECTED_LINE
    line = admin_time_line(template, admin_name, decided_at, config)
    return admin_card_with_line(booking, config, line)


def client_summary(booking: Booking, config: AppConfig) -> str:
    start = _local(booking.starts_at, config)
    return texts.CLIENT_BOOKING_SUMMARY.format(
        service=escape(booking.service_name),
        master=escape(booking.master_name),
        date=capitalize_first(format_date_long(start.date())),
        time=format_time(start.time()),
    )


def client_salon_cancelled_text(booking: Booking, config: AppConfig) -> str:
    return texts.CLIENT_SALON_CANCELLED.format(summary=client_summary(booking, config))


def client_decision_text(booking: Booking, config: AppConfig, *, confirmed: bool) -> str:
    summary = client_summary(booking, config)
    if confirmed:
        return texts.CLIENT_CONFIRMED.format(summary=summary, address=escape(config.salon.address))
    return texts.CLIENT_REJECTED.format(summary=summary)
