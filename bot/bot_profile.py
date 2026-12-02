"""Sets the bot description, short description and command menu via the Bot API."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeDefault

from bot import texts
from bot.config import AppConfig, Settings

logger = logging.getLogger(__name__)


def build_description(config: AppConfig, settings: Settings) -> str:
    text = texts.BOT_DESCRIPTION.format(salon=config.salon.name, city=config.salon.city)
    if settings.demo_mode:
        text = f"{text}\n\n{texts.BOT_DESCRIPTION_DEMO}"
    return text


def build_short_description(config: AppConfig, settings: Settings) -> str:
    text = texts.BOT_SHORT_DESCRIPTION.format(salon=config.salon.name)
    if settings.demo_mode:
        text = f"{text} {texts.BOT_SHORT_DESCRIPTION_DEMO}"
    return text


def build_commands() -> list[BotCommand]:
    return [
        BotCommand(command="start", description=texts.COMMAND_START),
        BotCommand(command="my", description=texts.COMMAND_MY),
        BotCommand(command="help", description=texts.COMMAND_HELP),
    ]


async def setup_bot_profile(bot: Bot, config: AppConfig, settings: Settings) -> None:
    """Updates only what changed, to avoid Bot API rate limits on every restart."""
    description = build_description(config, settings)
    if (await bot.get_my_description()).description != description:
        await bot.set_my_description(description)
        logger.info("Bot description updated")

    short_description = build_short_description(config, settings)
    if (await bot.get_my_short_description()).short_description != short_description:
        await bot.set_my_short_description(short_description)
        logger.info("Bot short description updated")

    commands = build_commands()
    if await bot.get_my_commands() != commands:
        await bot.set_my_commands(commands, scope=BotCommandScopeDefault())
        logger.info("Bot commands updated")
