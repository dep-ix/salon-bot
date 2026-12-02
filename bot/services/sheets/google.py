"""The real Google Sheets connection (gspread, service account).

Methods are blocking: SheetSync runs them in a worker thread.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
METADATA_FIELDS = (
    "sheets(properties(sheetId,title),conditionalFormats,charts(chartId,spec(title)))"
)


@dataclass(frozen=True, slots=True)
class _SheetInfo:
    id: int
    rules: list[dict[str, Any]]  # conditional format rules, in order
    charts: list[dict[str, Any]]


def _sheets_by_title(metadata: Mapping[str, Any]) -> dict[str, _SheetInfo]:
    return {
        sheet["properties"]["title"]: _SheetInfo(
            id=sheet["properties"].get("sheetId", 0),  # the API omits a zero id
            rules=list(sheet.get("conditionalFormats", [])),
            charts=list(sheet.get("charts", [])),
        )
        for sheet in metadata.get("sheets", [])
    }


class GoogleBookingSheet:
    def __init__(self, credentials_path: Path, spreadsheet_id: str, config: AppConfig) -> None:
        self._credentials_path = credentials_path
        self._spreadsheet_id = spreadsheet_id
        self._config = config
        self._client: Client | None = None
        self._spreadsheet: Spreadsheet | None = None
        self._bookings_sheet_id: int | None = None

    def prepare(self) -> bool:
        """Creates missing sheets, re-applies the «Записи» look, rewrites «Сводка».

        Returns True if «Записи» was just created.
        """
        spreadsheet = self._open()
        sheets = _sheets_by_title(spreadsheet.fetch_sheet_metadata(params={"fields": METADATA_FIELDS}))
        free_ids = _free_sheet_ids({sheet.id for sheet in sheets.values()})
        sheets_config = self._config.google_sheets
        requests: list[Request] = [
            layout.spreadsheet_settings_request(self._config.locale.timezone, sheets_config.locale)
        ]

        bookings = sheets.get(texts.SHEET_BOOKINGS)
        created = bookings is None
        if bookings is None:
            bookings_id = next(free_ids)
            requests += [
                layout.add_sheet_request(
                    bookings_id,
                    texts.SHEET_BOOKINGS,
                    index=0,
                    rows=layout.BOOKINGS_INITIAL_ROWS,
                    columns=len(layout.Col),
                ),
                *layout.bookings_setup_requests(bookings_id, sheets_config),
            ]
        else:
            bookings_id = bookings.id
            requests += layout.bookings_format_requests(bookings_id, sheets_config, bookings.rules)

        summary = sheets.get(texts.SHEET_SUMMARY)
        if summary is None:
            summary_id = next(free_ids)
            requests.append(
                layout.add_sheet_request(
                    summary_id,
                    texts.SHEET_SUMMARY,
                    index=1,
                    rows=layout.SUMMARY_INITIAL_ROWS,
                    columns=layout.SUMMARY_COLUMNS,
                )
            )
        else:
            summary_id = summary.id
            # The chart is added again below; the old one would stay on top of it.
            requests += [
                layout.delete_chart_request(chart_id)
                for chart_id in layout.own_chart_ids(summary.charts)
            ]
        requests += layout.summary_requests(summary_id, self._config)
        requests += [
            layout.delete_sheet_request(sheet.id) for sheet in self._empty_default_sheets(sheets)
        ]

        # One batchUpdate is atomic: either the whole setup is applied or nothing.
        spreadsheet.batch_update({"requests": requests})
        self._bookings_sheet_id = bookings_id
        return created

    def _empty_default_sheets(self, sheets: dict[str, _SheetInfo]) -> list[_SheetInfo]:
        """«Лист1» of a new spreadsheet, if it holds nothing.

        Our two sheets always exist after prepare(), so deleting it never leaves zero sheets.
        """
        spreadsheet = self._open()
        empty = []
        for title in layout.DEFAULT_SHEET_TITLES:
            sheet = sheets.get(title)
            if sheet is None or title in (texts.SHEET_BOOKINGS, texts.SHEET_SUMMARY):
                continue
            response = spreadsheet.values_get(
                layout.quote_sheet(title), params={"valueRenderOption": "FORMULA"}
            )
            if not response.get("values"):
                empty.append(sheet)
        return empty

    def read_values(self, title: str, *, formatted: bool) -> list[list[Any]]:
        """Values of a whole sheet (used by scripts/check_sheets.py)."""
        option = "FORMATTED_VALUE" if formatted else "UNFORMATTED_VALUE"
        response = self._open().values_get(
            layout.quote_sheet(title), params={"valueRenderOption": option}
        )
        values: list[list[Any]] = response.get("values") or []
        return values

    def sheet_titles(self) -> list[str]:
        metadata = self._open().fetch_sheet_metadata(params={"fields": METADATA_FIELDS})
        return list(_sheets_by_title(metadata))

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

    def replace_all(self, rows: Sequence[SheetRow]) -> None:
        """Clears every row under the header and writes `rows` in batches (demo reset).

        The header, filter, widths and color rules stay: only cell values are cleared.
        """
        spreadsheet = self._open()
        if self._bookings_sheet_id is None:
            raise RuntimeError("prepare() must be called first")
        first_data_row = layout.HEADER_ROWS + 1
        last_column = layout.column_letter(max(layout.Col))
        data = f"{layout.quote_sheet(texts.SHEET_BOOKINGS)}!{ID_COLUMN}{first_data_row}:{last_column}"
        spreadsheet.values_batch_clear(body={"ranges": [data]})
        size = self._config.google_sheets.batch_size
        for start in range(0, len(rows), size):
            requests = layout.upsert_requests(self._bookings_sheet_id, [], rows[start : start + size])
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
