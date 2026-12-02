"""How the Google Sheet looks: columns, cell values, formatting and «Сводка» formulas.

Pure functions that build Sheets API `batchUpdate` requests; nothing here talks to Google.
Values are written as numbers and plain strings (never parsed by Sheets), so a client name
like "=SUM(…)" stays text, and dates work in formulas whatever the spreadsheet locale is.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import IntEnum
from string import ascii_uppercase
from typing import Any
from zoneinfo import ZoneInfo

from bot import texts
from bot.config import AppConfig, GoogleSheetsConfig, Master
from bot.db.models import Booking, BookingStatus
from bot.utils.contacts import format_phone

Cell = dict[str, Any]  # Sheets API CellData
Request = dict[str, Any]  # one request of spreadsheets.batchUpdate


class Col(IntEnum):
    """Columns of the «Записи» sheet, in order (titles are texts.SHEET_COLUMNS)."""

    ID = 0
    CREATED = 1
    CLIENT = 2
    PHONE = 3
    SERVICE = 4
    MASTER = 5
    DATE = 6
    TIME = 7
    PRICE = 8
    STATUS = 9
    RATING = 10
    COMMENT = 11


COLUMN_WIDTHS: dict[Col, int] = {  # pixels
    Col.ID: 50,
    Col.CREATED: 130,
    Col.CLIENT: 150,
    Col.PHONE: 140,
    Col.SERVICE: 230,
    Col.MASTER: 90,
    Col.DATE: 95,
    Col.TIME: 65,
    Col.PRICE: 100,
    Col.STATUS: 120,
    Col.RATING: 70,
    Col.COMMENT: 280,
}
SUMMARY_WIDTHS = (230, 150, 190, 170)  # columns A–D of «Сводка»
BOOKINGS_INITIAL_ROWS = 1000
SUMMARY_INITIAL_ROWS = 50
HEADER_ROWS = 1
TITLE_FONT_SIZE = 14
NOTE_TEXT_COLOR = "#666666"

# Statuses that count in «Сводка» (they hold the master's time).
ACTIVE_STATUSES = (BookingStatus.NEW, BookingStatus.CONFIRMED)

# Function argument separator. «;» works in every locale: locales with a decimal
# comma (ru_RU) require it, and comma locales (en_US) accept it.
ARG = ";"

SHEETS_EPOCH = date(1899, 12, 30)  # day 0 of spreadsheet date serial numbers
SECONDS_PER_DAY = 24 * 60 * 60

DATE_PATTERN = "dd.mm.yyyy"
TIME_PATTERN = "hh:mm"
DATE_TIME_PATTERN = "dd.mm.yyyy hh:mm"
INTEGER_PATTERN = "0"

ROW_FIELDS = "userEnteredValue,userEnteredFormat.numberFormat"
STYLED_FIELDS = "userEnteredValue,userEnteredFormat"

if len(Col) != len(texts.SHEET_COLUMNS):
    raise RuntimeError("Col and texts.SHEET_COLUMNS must have the same columns")


@dataclass(frozen=True, slots=True)
class SheetRow:
    booking_id: int
    cells: list[Cell]


# --- values ---


def date_serial(value: date) -> int:
    return (value - SHEETS_EPOCH).days


def time_serial(value: timedelta) -> float:
    return value.total_seconds() / SECONDS_PER_DAY


def datetime_serial(value: datetime, tz: ZoneInfo) -> float:
    local = value.astimezone(tz)
    since_midnight = timedelta(hours=local.hour, minutes=local.minute, seconds=local.second)
    return date_serial(local.date()) + time_serial(since_midnight)


def price_pattern(currency: str, *, price_from: bool) -> str:
    """'#,##0 "₽"' — the spreadsheet locale decides the thousands separator."""
    pattern = f'#,##0 "{currency}"'
    return f'"{texts.PRICE_FROM} "{pattern}' if price_from else pattern


def _text(value: str) -> Cell:
    return {"userEnteredValue": {"stringValue": value}}


def _number(value: float, kind: str, pattern: str) -> Cell:
    return {
        "userEnteredValue": {"numberValue": value},
        "userEnteredFormat": {"numberFormat": {"type": kind, "pattern": pattern}},
    }


def _formula(value: str) -> Cell:
    return {"userEnteredValue": {"formulaValue": value}}


def _empty() -> Cell:
    return {}


def booking_row(booking: Booking, config: AppConfig) -> SheetRow:
    tz = config.locale.tz
    starts_at = booking.starts_at.astimezone(tz)
    start_time = timedelta(hours=starts_at.hour, minutes=starts_at.minute)
    currency = config.locale.currency
    cells: dict[Col, Cell] = {
        Col.ID: _number(booking.id, "NUMBER", INTEGER_PATTERN),
        Col.CREATED: _number(
            datetime_serial(booking.created_at, tz), "DATE_TIME", DATE_TIME_PATTERN
        ),
        Col.CLIENT: _text(booking.client_name),
        Col.PHONE: _text(format_phone(booking.client_phone)),
        Col.SERVICE: _text(booking.service_name),
        Col.MASTER: _text(booking.master_name),
        Col.DATE: _number(date_serial(starts_at.date()), "DATE", DATE_PATTERN),
        Col.TIME: _number(time_serial(start_time), "TIME", TIME_PATTERN),
        Col.PRICE: _number(
            booking.price, "CURRENCY", price_pattern(currency, price_from=booking.price_from)
        ),
        Col.STATUS: _text(texts.SHEET_STATUSES[booking.status.value]),
        Col.RATING: _empty(),  # filled by reviews (stage 4)
        Col.COMMENT: _empty(),
    }
    return SheetRow(booking.id, [cells[col] for col in Col])


# --- finding rows by № ---


def _as_booking_id(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def row_index_by_id(id_column: Sequence[object]) -> dict[int, int]:
    """№ -> 0-based row index. The header is skipped; the first match wins."""
    found: dict[int, int] = {}
    for index, value in enumerate(id_column):
        booking_id = _as_booking_id(value) if index >= HEADER_ROWS else None
        if booking_id is not None:
            found.setdefault(booking_id, index)
    return found


def upsert_requests(
    sheet_id: int, id_column: Sequence[object], rows: Sequence[SheetRow]
) -> list[Request]:
    """Existing bookings update their own row (found by №); new ones are appended."""
    existing = row_index_by_id(id_column)
    requests: list[Request] = []
    new_rows: list[SheetRow] = []
    for row in rows:
        index = existing.get(row.booking_id)
        if index is None:
            new_rows.append(row)
            continue
        requests.append(
            {
                "updateCells": {
                    "start": {"sheetId": sheet_id, "rowIndex": index, "columnIndex": 0},
                    "rows": [{"values": row.cells}],
                    "fields": ROW_FIELDS,
                }
            }
        )
    if new_rows:
        requests.append(
            {
                "appendCells": {
                    "sheetId": sheet_id,
                    "rows": [{"values": row.cells} for row in new_rows],
                    "fields": ROW_FIELDS,
                }
            }
        )
    return requests


# --- spreadsheet and sheet setup ---


def rgb(hex_color: str) -> dict[str, float]:
    """'#6E5A9E' -> Sheets API Color."""
    red, green, blue = (int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return {"red": red, "green": green, "blue": blue}


def spreadsheet_settings_request(timezone: str, locale: str) -> Request:
    """TODAY() in «Сводка» must use the salon timezone."""
    return {
        "updateSpreadsheetProperties": {
            "properties": {"timeZone": timezone, "locale": locale},
            "fields": "timeZone,locale",
        }
    }


def add_sheet_request(sheet_id: int, title: str, index: int, rows: int, columns: int) -> Request:
    return {
        "addSheet": {
            "properties": {
                "sheetId": sheet_id,
                "title": title,
                "index": index,
                "gridProperties": {"rowCount": rows, "columnCount": columns},
            }
        }
    }


def _header_format(sheets: GoogleSheetsConfig) -> dict[str, Any]:
    return {
        "backgroundColor": rgb(sheets.colors.header),
        "textFormat": {"bold": True, "foregroundColor": rgb(sheets.colors.header_text)},
        "horizontalAlignment": "CENTER",
        "verticalAlignment": "MIDDLE",
        "wrapStrategy": "WRAP",
    }


def _header_cells(titles: Iterable[str], sheets: GoogleSheetsConfig) -> list[Cell]:
    style = _header_format(sheets)
    return [{**_text(title), "userEnteredFormat": style} for title in titles]


def _column_widths(sheet_id: int, widths: Iterable[int]) -> list[Request]:
    return [
        {
            "updateDimensionProperties": {
                "range": {
                    "sheetId": sheet_id,
                    "dimension": "COLUMNS",
                    "startIndex": index,
                    "endIndex": index + 1,
                },
                "properties": {"pixelSize": width},
                "fields": "pixelSize",
            }
        }
        for index, width in enumerate(widths)
    ]


def column_letter(col: Col) -> str:
    return ascii_uppercase[col]


def quote_sheet(title: str) -> str:
    """Sheet name for A1 references: 'Записи'."""
    return "'" + title.replace("'", "''") + "'"


def status_rules(sheet_id: int, sheets: GoogleSheetsConfig) -> list[Request]:
    """Colors the whole row by its status (new — yellow, confirmed — green, …)."""
    first_data_row = HEADER_ROWS + 1  # 1-based row number used in the formula
    status_cell = f"${column_letter(Col.STATUS)}{first_data_row}"
    return [
        {
            "addConditionalFormatRule": {
                "index": position,
                "rule": {
                    "ranges": [
                        {
                            "sheetId": sheet_id,
                            "startRowIndex": HEADER_ROWS,
                            "startColumnIndex": 0,
                            "endColumnIndex": len(Col),
                        }
                    ],
                    "booleanRule": {
                        "condition": {
                            "type": "CUSTOM_FORMULA",
                            "values": [
                                {"userEnteredValue": f'={status_cell}="{texts.SHEET_STATUSES[s]}"'}
                            ],
                        },
                        "format": {"backgroundColor": rgb(color)},
                    },
                },
            }
        }
        for position, (s, color) in enumerate(sheets.colors.status.items())
    ]


def bookings_setup_requests(sheet_id: int, sheets: GoogleSheetsConfig) -> list[Request]:
    """Header, frozen first row, column widths, filter and status colors."""
    return [
        {
            "updateCells": {
                "start": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 0},
                "rows": [{"values": _header_cells(texts.SHEET_COLUMNS, sheets)}],
                "fields": STYLED_FIELDS,
            }
        },
        {
            "updateSheetProperties": {
                "properties": {
                    "sheetId": sheet_id,
                    "gridProperties": {"frozenRowCount": HEADER_ROWS},
                },
                "fields": "gridProperties.frozenRowCount",
            }
        },
        *_column_widths(sheet_id, (COLUMN_WIDTHS[col] for col in Col)),
        {"setBasicFilter": {"filter": {"range": {"sheetId": sheet_id}}}},
        *status_rules(sheet_id, sheets),
    ]


# --- «Сводка» ---


@dataclass(frozen=True, slots=True)
class _Ranges:
    """Whole-column references into «Записи», e.g. 'Записи'!$G:$G."""

    sheet: str

    def __call__(self, col: Col) -> str:
        letter = column_letter(col)
        return f"{quote_sheet(self.sheet)}!${letter}:${letter}"


TODAY_CELL = "$B$4"
WEEK_START_CELL = "$B$5"
WEEK_END_CELL = "$C$5"
MASTERS_FIRST_ROW = 12  # 1-based row of the first master


def _active(func: str, criteria: str, ranges: _Ranges, sum_col: Col | None = None) -> str:
    """COUNTIFS/SUMIFS over the active statuses, added together."""
    prefix = f"{ranges(sum_col)}{ARG}" if sum_col is not None else ""
    status = ranges(Col.STATUS)
    parts = [
        f'{func}({prefix}{criteria}{ARG}{status}{ARG}"{texts.SHEET_STATUSES[s.value]}")'
        for s in ACTIVE_STATUSES
    ]
    return "=" + "+".join(parts)


def _today(ranges: _Ranges) -> str:
    return f"{ranges(Col.DATE)}{ARG}{TODAY_CELL}"


def _week(ranges: _Ranges) -> str:
    dates = ranges(Col.DATE)
    return f'{dates}{ARG}">="&{WEEK_START_CELL}{ARG}{dates}{ARG}"<="&{WEEK_END_CELL}'


def _master(ranges: _Ranges, row: int) -> str:
    return f"{ranges(Col.MASTER)}{ARG}$A{row}"


def summary_cells(masters: Sequence[Master], currency: str) -> list[list[Cell]]:
    """The «Сводка» grid from A1. Row numbers match TODAY_CELL, WEEK_*_CELL, MASTERS_FIRST_ROW."""
    ranges = _Ranges(texts.SHEET_BOOKINGS)
    money = price_pattern(currency, price_from=False)

    def count(criteria: str) -> Cell:
        return _formula(_active("COUNTIFS", criteria, ranges))

    def revenue(criteria: str) -> Cell:
        formula = _active("SUMIFS", criteria, ranges, Col.PRICE)
        return {**_formula(formula), **_number_format("CURRENCY", money)}

    def as_date(formula: str) -> Cell:
        return {**_formula(formula), **_number_format("DATE", DATE_PATTERN)}

    week_start = f"=TODAY()-WEEKDAY(TODAY(){ARG}2)+1"  # Monday
    grid: list[list[Cell]] = [
        [_styled_text(texts.SHEET_SUMMARY_TITLE, {"bold": True, "fontSize": TITLE_FONT_SIZE})],
        [_styled_text(texts.SHEET_SUMMARY_NOTE, {"italic": True, "foregroundColor": rgb(NOTE_TEXT_COLOR)})],
        [],
        [_text(texts.SHEET_SUMMARY_TODAY), as_date("=TODAY()")],
        [_text(texts.SHEET_SUMMARY_WEEK), as_date(week_start), as_date(f"={WEEK_START_CELL}+6")],
        [],
        [_text(texts.SHEET_SUMMARY_BOOKINGS_TODAY), count(_today(ranges))],
        [_text(texts.SHEET_SUMMARY_BOOKINGS_WEEK), count(_week(ranges))],
        [_text(texts.SHEET_SUMMARY_REVENUE_WEEK), revenue(_week(ranges))],
        [],
        [],  # master table header, styled by summary_requests()
    ]
    for offset, master in enumerate(masters):
        row = MASTERS_FIRST_ROW + offset
        by_master = _master(ranges, row)
        grid.append(
            [
                _text(master.name),
                count(f"{by_master}{ARG}{_today(ranges)}"),
                count(f"{by_master}{ARG}{_week(ranges)}"),
                revenue(f"{by_master}{ARG}{_week(ranges)}"),
            ]
        )
    return grid


SUMMARY_MASTER_HEADER = (
    texts.SHEET_SUMMARY_MASTER,
    texts.SHEET_SUMMARY_BOOKINGS_TODAY,
    texts.SHEET_SUMMARY_BOOKINGS_WEEK,
    texts.SHEET_SUMMARY_REVENUE_WEEK,
)


def _number_format(kind: str, pattern: str) -> Cell:
    return {"userEnteredFormat": {"numberFormat": {"type": kind, "pattern": pattern}}}


def _styled_text(value: str, text_format: dict[str, Any]) -> Cell:
    return {**_text(value), "userEnteredFormat": {"textFormat": text_format}}


def summary_requests(sheet_id: int, config: AppConfig) -> list[Request]:
    """Rewrites «Сводка» completely (it only holds formulas, so this is safe)."""
    grid = summary_cells(config.masters, config.locale.currency)
    grid[MASTERS_FIRST_ROW - 2] = _header_cells(SUMMARY_MASTER_HEADER, config.google_sheets)
    return [
        {"updateCells": {"range": {"sheetId": sheet_id}, "fields": STYLED_FIELDS}},  # clear
        {
            "updateCells": {
                "start": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 0},
                "rows": [{"values": row} for row in grid],
                "fields": STYLED_FIELDS,
            }
        },
        *_column_widths(sheet_id, SUMMARY_WIDTHS),
    ]
