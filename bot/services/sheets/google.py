"""The real Google Sheets connection (gspread, service account).

Methods are blocking: SheetSync runs them in a worker thread.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Sequence
from pathlib import Path

import gspread
from gspread import Client, Spreadsheet
from gspread.exceptions import APIError, SpreadsheetNotFound

from bot import texts
from bot.config import AppConfig
from bot.services.sheets import layout
from bot.services.sheets.layout import Request, SheetRow

SCOPES = ("https://www.googleapis.com/auth/spreadsheets",)
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404
HTTP_TOO_MANY_REQUESTS = 429
MAX_SHEET_ID = 2**31 - 1
ID_COLUMN = layout.column_letter(layout.Col.ID)


class GoogleBookingSheet:
    def __init__(self, credentials_path: Path, spreadsheet_id: str, config: AppConfig) -> None:
        self._credentials_path = credentials_path
        self._spreadsheet_id = spreadsheet_id
        self._config = config
        self._client: Client | None = None
        self._spreadsheet: Spreadsheet | None = None
        self._bookings_sheet_id: int | None = None

    def prepare(self) -> bool:
        """Creates missing sheets and rewrites «Сводка». True if «Записи» was just created."""
        spreadsheet = self._open()
        existing = {ws.title: ws.id for ws in spreadsheet.worksheets()}
        free_ids = _free_sheet_ids(set(existing.values()))
        requests: list[Request] = [
            layout.spreadsheet_settings_request(
                self._config.locale.timezone, self._config.google_sheets.locale
            )
        ]

        bookings_id = existing.get(texts.SHEET_BOOKINGS)
        created = bookings_id is None
        if bookings_id is None:
            bookings_id = next(free_ids)
            requests += [
                layout.add_sheet_request(
                    bookings_id,
                    texts.SHEET_BOOKINGS,
                    index=0,
                    rows=layout.BOOKINGS_INITIAL_ROWS,
                    columns=len(layout.Col),
                ),
                *layout.bookings_setup_requests(bookings_id, self._config.google_sheets),
            ]

        summary_id = existing.get(texts.SHEET_SUMMARY)
        if summary_id is None:
            summary_id = next(free_ids)
            requests.append(
                layout.add_sheet_request(
                    summary_id,
                    texts.SHEET_SUMMARY,
                    index=1,
                    rows=layout.SUMMARY_INITIAL_ROWS,
                    columns=len(layout.SUMMARY_WIDTHS),
                )
            )
        requests += layout.summary_requests(summary_id, self._config)

        # One batchUpdate is atomic: either the whole setup is applied or nothing.
        spreadsheet.batch_update({"requests": requests})
        self._bookings_sheet_id = bookings_id
        return created

    def upsert(self, rows: Sequence[SheetRow]) -> None:
        """Writes the rows: the same row for a known №, a new row otherwise."""
        if not rows:
            return
        spreadsheet = self._open()
        if self._bookings_sheet_id is None:
            raise RuntimeError("prepare() must be called first")
        # Read the № column on every sync: the owner may sort or filter the sheet.
        response = spreadsheet.values_get(
            f"{layout.quote_sheet(texts.SHEET_BOOKINGS)}!{ID_COLUMN}:{ID_COLUMN}",
            params={"valueRenderOption": "UNFORMATTED_VALUE", "majorDimension": "COLUMNS"},
        )
        columns = response.get("values") or [[]]
        id_column = columns[0]
        requests = layout.upsert_requests(self._bookings_sheet_id, id_column, rows)
        spreadsheet.batch_update({"requests": requests})

    def _open(self) -> Spreadsheet:
        if self._spreadsheet is None:
            client = gspread.service_account(
                filename=self._credentials_path, scopes=list(SCOPES)
            )
            client.set_timeout(self._config.google_sheets.request_timeout_seconds)
            self._client = client
            self._spreadsheet = client.open_by_key(self._spreadsheet_id)
        return self._spreadsheet


def _free_sheet_ids(taken: set[int]) -> itertools.filterfalse[int]:
    """Random sheet ids that are not used in the spreadsheet yet."""
    candidates = (random.randint(1, MAX_SHEET_ID) for _ in itertools.count())
    return itertools.filterfalse(taken.__contains__, candidates)


def explain_error(exc: BaseException) -> str:
    """A short, secret-free hint for the log."""
    if isinstance(exc, FileNotFoundError):
        return "credentials file not found: check GOOGLE_CREDENTIALS_FILE in .env"
    if isinstance(exc, SpreadsheetNotFound):
        return "spreadsheet not found: check SPREADSHEET_ID in .env"
    if isinstance(exc, PermissionError):
        return (
            "no access to the spreadsheet: share it with the service account "
            "(client_email in the credentials file) as Editor"
        )
    if isinstance(exc, APIError):
        hints = {
            HTTP_FORBIDDEN: "no access: share the spreadsheet with the service account as Editor",
            HTTP_NOT_FOUND: "not found: check SPREADSHEET_ID in .env",
            HTTP_TOO_MANY_REQUESTS: "Google rate limit, will retry",
        }
        return f"Google API error {exc.code}: {hints.get(exc.code, exc.error.get('message', ''))}"
    return f"{type(exc).__name__}: {exc}"
