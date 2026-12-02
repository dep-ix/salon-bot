"""Fills the bot with fictional demo data (the same as /demo_reset in Telegram).

Run from the project folder (stop the bot first):
    .venv\\Scripts\\python.exe -m scripts.seed_demo --yes

It deletes every booking, client and closed period, writes the demo data for the past
`demo.past_days` days and the next `booking.horizon_days` days, then rewrites the
«Записи» sheet if Google Sheets is configured. It works only with DEMO_MODE=true.
Only counts are printed: never names, phones or secrets.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime

from bot.config import load_config, load_settings
from bot.db.engine import create_engine, create_session_factory, init_db
from bot.services.seed import reset_demo_data
from bot.services.sheets.sync import build_sheet_sync

EXIT_REFUSED = 2
EXIT_SHEET_FAILED = 1


async def main() -> int:
    config = load_config()
    settings = load_settings()
    if not settings.demo_mode:
        print("DEMO_MODE is false in .env: demo data is not written.")
        return EXIT_REFUSED
    engine = create_engine(config.database.file_path)
    try:
        await init_db(engine)
        sessions = create_session_factory(engine)
        result = await reset_demo_data(sessions, config, datetime.now(config.locale.tz))
        print(f"Database: {result.bookings} bookings, {result.clients} clients.")
        sheet_sync = build_sheet_sync(config, settings, sessions)
        if sheet_sync is None:
            print("Google Sheets is not configured: the sheet was not changed.")
            return 0
        if not await sheet_sync.rebuild():
            print(f"Google Sheets update failed: {sheet_sync.last_error}")
            return EXIT_SHEET_FAILED
        print("Google Sheets: «Записи» rewritten, «Сводка» updated.")
        return 0
    finally:
        await engine.dispose()


def run() -> None:
    parser = argparse.ArgumentParser(description="Replace all data with fictional demo data.")
    parser.add_argument(
        "--yes", action="store_true", help="confirm: all bookings and clients will be deleted"
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not args.yes:
        print("This deletes ALL bookings and clients. Run again with --yes to confirm.")
        sys.exit(EXIT_REFUSED)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    # Tracebacks may contain request URLs; the short secret-free reason is printed instead.
    logging.getLogger("bot.services.sheets.sync").setLevel(logging.CRITICAL)
    sys.exit(asyncio.run(main()))


if __name__ == "__main__":
    run()
