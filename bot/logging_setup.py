"""Logging to console and to a rotating file."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from bot.config import PROJECT_ROOT, LoggingConfig

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def setup_logging(config: LoggingConfig) -> None:
    log_file = config.file if config.file.is_absolute() else PROJECT_ROOT / config.file
    log_file.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(LOG_FORMAT)
    console = logging.StreamHandler(sys.stdout)
    file = RotatingFileHandler(
        log_file,
        maxBytes=config.max_bytes,
        backupCount=config.backup_count,
        encoding="utf-8",
    )
    for handler in (console, file):
        handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(config.level.upper())
    root.handlers[:] = [console, file]
