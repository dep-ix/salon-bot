"""Builds the text of informational screens from config."""

from __future__ import annotations

from html import escape

from bot import texts
from bot.config import AppConfig
from bot.utils.formatting import format_duration, format_opening_hours, format_price


def greeting_text(config: AppConfig, first_name: str | None) -> str:
    """The /start greeting: the banner caption (short, far below the 1024 limit)."""
    name = escape(first_name) if first_name else texts.GREETING_NAME_FALLBACK
    return texts.GREETING.format(name=name, salon=escape(config.salon.name))


def start_text_without_banner(config: AppConfig, first_name: str | None) -> str:
    return f"{greeting_text(config, first_name)}\n\n{texts.MAIN_MENU_PROMPT}"


def menu_text() -> str:
    """The main menu message: every flow edits it (a text message, up to 4096 characters)."""
    return texts.MAIN_MENU


def services_text(config: AppConfig) -> str:
    blocks = [texts.SERVICES_TITLE]
    for category in config.categories:
        services = config.services_in(category.id)
        if not services:
            continue
        blocks.append(texts.SERVICES_CATEGORY.format(title=escape(category.title)))
        for service in services:
            price = format_price(
                service.price, config.locale.currency, price_from=service.price_from
            )
            blocks.append(
                texts.SERVICES_ITEM.format(
                    name=escape(service.name),
                    price=price,
                    duration=format_duration(service.duration_minutes),
                    description=escape(service.description),
                )
            )
    return "\n\n".join(blocks)


def contacts_text(config: AppConfig) -> str:
    salon = config.salon
    return texts.CONTACTS.format(
        salon=escape(salon.name),
        address=escape(salon.address),
        phone=escape(salon.phone),
        hours="\n".join(format_opening_hours(salon.opening_hours)),
    )
