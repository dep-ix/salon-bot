"""How the Google Sheet looks: columns, cell values, formatting and «Сводка» formulas.

Pure functions that build Sheets API `batchUpdate` requests; nothing here talks to Google.
Values are written as numbers and plain strings (never parsed by Sheets), so a client name
like "=SUM(…)" stays text, and dates work in formulas whatever the spreadsheet locale is.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import IntEnum
from string import Formatter, ascii_uppercase
from typing import Any
from zoneinfo import ZoneInfo

from bot import texts
from bot.config import AppConfig, GoogleSheetsConfig, Master
from bot.db.models import COUNTED_STATUSES, Booking
from bot.services.summary import DAILY_DAYS, LAST_LONG_DAYS, LAST_SHORT_DAYS, NEXT_DAYS, Period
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


# Pixels. Each header must fit on one line next to the filter button (about 25 px).
COLUMN_WIDTHS: dict[Col, int] = {
    Col.ID: 60,
    Col.CREATED: 140,
    Col.CLIENT: 160,
    Col.PHONE: 150,
    Col.SERVICE: 250,
    Col.MASTER: 110,
    Col.DATE: 100,
    Col.TIME: 90,
    Col.PRICE: 110,
    Col.STATUS: 150,
    Col.RATING: 100,
    Col.COMMENT: 280,
}
BOOKINGS_INITIAL_ROWS = 1000
SUMMARY_INITIAL_ROWS = 50
HEADER_ROWS = 1
TITLE_FONT_SIZE = 14
NOTE_TEXT_COLOR = "#666666"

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
        Col.RATING: _empty() if booking.rating is None else _number(
            booking.rating, "NUMBER", INTEGER_PATTERN
        ),
        Col.COMMENT: _text(booking.review_comment) if booking.review_comment else _empty(),
    }
    return SheetRow(booking.id, [cells[col] for col in Col])


# --- finding rows by № ---


def as_booking_id(value: object) -> int | None:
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
        booking_id = as_booking_id(value) if index >= HEADER_ROWS else None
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
        "wrapStrategy": "OVERFLOW_CELL",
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
    """Colors the whole row by its status (new yellow, confirmed green, and so on)."""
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
                                {"userEnteredValue": status_formula(texts.SHEET_STATUSES[s])}
                            ],
                        },
                        "format": {"backgroundColor": rgb(color)},
                    },
                },
            }
        }
        for position, (s, color) in enumerate(sheets.colors.status.items())
    ]


def status_formula(label: str) -> str:
    """=$J2="Новая": true for rows whose status is `label`."""
    return f'={_STATUS_CELL}="{label}"'


_STATUS_CELL = f"${column_letter(Col.STATUS)}{HEADER_ROWS + 1}"  # 1-based first data row
_STATUS_RULE = re.compile(rf'^={re.escape(_STATUS_CELL)}="[^"]*"$')


def bot_rule_indexes(rules: Sequence[dict[str, Any]]) -> list[int]:
    """Positions of the bot's own status color rules among a sheet's conditional formats.

    They are found by their formula, so the owner's own rules are never touched.
    """
    found = []
    for index, rule in enumerate(rules):
        condition = rule.get("booleanRule", {}).get("condition", {})
        values = condition.get("values") or [{}]
        formula = str(values[0].get("userEnteredValue", ""))
        if condition.get("type") == "CUSTOM_FORMULA" and _STATUS_RULE.match(formula):
            found.append(index)
    return found


def _header_request(sheet_id: int, sheets: GoogleSheetsConfig) -> Request:
    return {
        "updateCells": {
            "start": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 0},
            "rows": [{"values": _header_cells(texts.SHEET_COLUMNS, sheets)}],
            "fields": STYLED_FIELDS,
        }
    }


def bookings_format_requests(
    sheet_id: int, sheets: GoogleSheetsConfig, existing_rules: Sequence[dict[str, Any]]
) -> list[Request]:
    """Re-applied on every start: header, widths and the bot's status colors.

    Booking rows, the filter and the owner's own color rules are not touched.
    """
    deletes = [
        {"deleteConditionalFormatRule": {"sheetId": sheet_id, "index": index}}
        for index in sorted(bot_rule_indexes(existing_rules), reverse=True)
    ]
    return [
        _header_request(sheet_id, sheets),
        *_column_widths(sheet_id, (COLUMN_WIDTHS[col] for col in Col)),
        *deletes,
        *status_rules(sheet_id, sheets),
    ]


def bookings_setup_requests(sheet_id: int, sheets: GoogleSheetsConfig) -> list[Request]:
    """A new sheet: header, frozen first row, column widths, filter and status colors."""
    return [
        _header_request(sheet_id, sheets),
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


class SummaryCol(IntEnum):
    """Columns of the period table."""

    LABEL = 0
    DATES = 1
    BOOKINGS = 2
    REVENUE = 3


class MasterCol(IntEnum):
    """Columns of the per-master table."""

    NAME = 0
    BOOKINGS = 1
    REVENUE = 2


class DailyCol(IntEnum):
    """Columns of the «Записи по дням» table (the data of the chart)."""

    DAY = 5
    BOOKINGS = 6


# 0-based row positions in «Сводка» (scripts/check_sheets.py reads the same cells).
SUMMARY_PERIODS_HEADER_ROW = 3
SUMMARY_PERIOD_ROWS: dict[Period, int] = {
    period: SUMMARY_PERIODS_HEADER_ROW + 1 + offset
    for offset, period in enumerate(
        (Period.TODAY, Period.NEXT_7_DAYS, Period.MONTH, Period.LAST_7_DAYS, Period.LAST_30_DAYS)
    )
}
SUMMARY_MASTERS_TITLE_ROW = max(SUMMARY_PERIOD_ROWS.values()) + 2
SUMMARY_MASTERS_HEADER_ROW = SUMMARY_MASTERS_TITLE_ROW + 1
SUMMARY_MASTERS_FIRST_ROW = SUMMARY_MASTERS_HEADER_ROW + 1
SUMMARY_DAILY_TITLE_ROW = SUMMARY_PERIODS_HEADER_ROW - 1
SUMMARY_DAILY_HEADER_ROW = SUMMARY_PERIODS_HEADER_ROW
SUMMARY_DAILY_FIRST_ROW = SUMMARY_DAILY_HEADER_ROW + 1
SUMMARY_CHART_GAP_ROWS = 2  # empty rows between the masters table and the chart

# Columns A..G: periods and masters (A-D), a narrow gap (E), «Записи по дням» (F-G).
SUMMARY_WIDTHS = (250, 160, 110, 140, 40, 120, 100)
SUMMARY_COLUMNS = len(SUMMARY_WIDTHS)
CHART_WIDTH_PIXELS = sum(SUMMARY_WIDTHS[: len(SummaryCol)])
CHART_HEIGHT_PIXELS = 320

SUMMARY_PERIOD_LABELS: dict[Period, str] = {
    Period.TODAY: texts.SHEET_SUMMARY_TODAY,
    Period.NEXT_7_DAYS: texts.SHEET_SUMMARY_NEXT_7_DAYS,
    Period.MONTH: texts.SHEET_SUMMARY_MONTH,
    Period.LAST_7_DAYS: texts.SHEET_SUMMARY_LAST_7_DAYS,
    Period.LAST_30_DAYS: texts.SHEET_SUMMARY_LAST_30_DAYS,
}
# First and last visit date of each period, as spreadsheet expressions.
_PERIOD_BOUNDS: dict[Period, tuple[str, str]] = {
    Period.TODAY: ("TODAY()", "TODAY()"),
    Period.NEXT_7_DAYS: ("TODAY()", f"TODAY()+{NEXT_DAYS - 1}"),
    Period.MONTH: (f"EOMONTH(TODAY(){ARG}-1)+1", f"EOMONTH(TODAY(){ARG}0)"),
    Period.LAST_7_DAYS: (f"TODAY()-{LAST_SHORT_DAYS - 1}", "TODAY()"),
    Period.LAST_30_DAYS: (f"TODAY()-{LAST_LONG_DAYS - 1}", "TODAY()"),
}
SUMMARY_PERIODS_HEADER = (
    texts.SHEET_SUMMARY_PERIOD_HEADER,
    texts.SHEET_SUMMARY_DATES_HEADER,
    texts.SHEET_SUMMARY_BOOKINGS_HEADER,
    texts.SHEET_SUMMARY_REVENUE_HEADER,
)
SUMMARY_MASTER_HEADER = (
    texts.SHEET_SUMMARY_MASTER,
    texts.SHEET_SUMMARY_BOOKINGS_HEADER,
    texts.SHEET_SUMMARY_REVENUE_HEADER,
)
SUMMARY_DAILY_HEADER = (texts.SHEET_SUMMARY_DAY_HEADER, texts.SHEET_SUMMARY_BOOKINGS_HEADER)
SHEET_DAY_MONTH = "dd.mm"  # TEXT() pattern, matches summary.DAY_MONTH_FORMAT
WEEKDAY_MONDAY_FIRST = 2  # WEEKDAY(date; 2): Monday = 1


@dataclass(frozen=True, slots=True)
class _Ranges:
    """Whole-column references into «Записи», e.g. 'Записи'!$G:$G."""

    sheet: str

    def __call__(self, col: Col) -> str:
        letter = column_letter(col)
        return f"{quote_sheet(self.sheet)}!${letter}:${letter}"


def _counted(func: str, criteria: str, ranges: _Ranges, sum_col: Col | None = None) -> str:
    """COUNTIFS/SUMIFS over the counted statuses, added together."""
    prefix = f"{ranges(sum_col)}{ARG}" if sum_col is not None else ""
    status = ranges(Col.STATUS)
    parts = [
        f'{func}({prefix}{criteria}{ARG}{status}{ARG}"{texts.SHEET_STATUSES[s.value]}")'
        for s in COUNTED_STATUSES
    ]
    return "=" + "+".join(parts)


def _period_criteria(period: Period, ranges: _Ranges) -> str:
    dates = ranges(Col.DATE)
    first, last = _PERIOD_BOUNDS[period]
    return f'{dates}{ARG}">="&{first}{ARG}{dates}{ARG}"<="&{last}'


def _as_day_month(expression: str) -> str:
    return f'TEXT({expression}{ARG}"{SHEET_DAY_MONTH}")'


def _quoted(literal: str) -> str:
    return '"' + literal.replace('"', '""') + '"'


def template_formula(template: str, **parts: str) -> str:
    """'с {start} по {end}' -> '="с "&<start>&" по "&<end>' (texts stay in texts.py)."""
    pieces: list[str] = []
    for literal, name, _, _ in Formatter().parse(template):
        if literal:
            pieces.append(_quoted(literal))
        if name is not None:
            pieces.append(parts[name])
    return "=" + "&".join(pieces)


def period_dates_formula(period: Period) -> str:
    """«02.12» for one day, «с 02.12 по 08.12» for longer periods."""
    first, last = _PERIOD_BOUNDS[period]
    if first == last:
        return "=" + _as_day_month(first)
    return template_formula(
        texts.SHEET_SUMMARY_PERIOD, start=_as_day_month(first), end=_as_day_month(last)
    )


def _day_expression(offset: int) -> str:
    return f"TODAY()+{offset}" if offset else "TODAY()"


def daily_label_formula(offset: int) -> str:
    """«Ср 02.12»: the weekday comes from texts.py, so it does not depend on the locale."""
    day = _day_expression(offset)
    weekdays = ARG.join(_quoted(name) for name in texts.WEEKDAYS_SHORT)
    weekday = f"CHOOSE(WEEKDAY({day}{ARG}{WEEKDAY_MONDAY_FIRST}){ARG}{weekdays})"
    return template_formula(texts.SHEET_SUMMARY_DAY, weekday=weekday, date=_as_day_month(day))


def summary_cells(masters: Sequence[Master], currency: str) -> list[list[Cell]]:
    """The «Сводка» grid from A1 (header rows are styled by summary_requests())."""
    ranges = _Ranges(texts.SHEET_BOOKINGS)
    money = price_pattern(currency, price_from=False)

    def count(criteria: str) -> Cell:
        return _formula(_counted("COUNTIFS", criteria, ranges))

    def revenue(criteria: str) -> Cell:
        formula = _counted("SUMIFS", criteria, ranges, Col.PRICE)
        return {**_formula(formula), **_number_format("CURRENCY", money)}

    rows = max(SUMMARY_MASTERS_FIRST_ROW + len(masters), SUMMARY_DAILY_FIRST_ROW + DAILY_DAYS)
    grid: list[list[Cell]] = [[] for _ in range(rows)]
    grid[0] = [_styled_text(texts.SHEET_SUMMARY_TITLE, {"bold": True, "fontSize": TITLE_FONT_SIZE})]
    grid[1] = [
        _styled_text(texts.SHEET_SUMMARY_NOTE, {"italic": True, "foregroundColor": rgb(NOTE_TEXT_COLOR)})
    ]
    grid[SUMMARY_PERIODS_HEADER_ROW] = [_text(title) for title in SUMMARY_PERIODS_HEADER]
    for period, row in SUMMARY_PERIOD_ROWS.items():
        criteria = _period_criteria(period, ranges)
        grid[row] = [
            _text(SUMMARY_PERIOD_LABELS[period]),
            _formula(period_dates_formula(period)),
            count(criteria),
            revenue(criteria),
        ]
    grid[SUMMARY_MASTERS_TITLE_ROW] = [_styled_text(texts.SHEET_SUMMARY_MASTERS_TITLE, {"bold": True})]
    grid[SUMMARY_MASTERS_HEADER_ROW] = [_text(title) for title in SUMMARY_MASTER_HEADER]
    next_days = _period_criteria(Period.NEXT_7_DAYS, ranges)
    for offset, master in enumerate(masters):
        a1_row = SUMMARY_MASTERS_FIRST_ROW + offset + 1
        criteria = f"{ranges(Col.MASTER)}{ARG}$A{a1_row}{ARG}{next_days}"
        grid[SUMMARY_MASTERS_FIRST_ROW + offset] = [
            _text(master.name), count(criteria), revenue(criteria)
        ]
    _place(grid, SUMMARY_DAILY_TITLE_ROW, DailyCol.DAY, [
        _styled_text(texts.SHEET_SUMMARY_DAILY_TITLE, {"bold": True})
    ])
    _place(grid, SUMMARY_DAILY_HEADER_ROW, DailyCol.DAY, [_text(t) for t in SUMMARY_DAILY_HEADER])
    for offset in range(DAILY_DAYS):
        criteria = f"{ranges(Col.DATE)}{ARG}{_day_expression(offset)}"
        _place(grid, SUMMARY_DAILY_FIRST_ROW + offset, DailyCol.DAY, [
            _formula(daily_label_formula(offset)), count(criteria)
        ])
    return grid


def _place(grid: list[list[Cell]], row: int, column: int, cells: Sequence[Cell]) -> None:
    """Puts cells into a grid row starting at `column`, padding with empty cells."""
    line = grid[row]
    line.extend(_empty() for _ in range(column + len(cells) - len(line)))
    line[column : column + len(cells)] = list(cells)


def _number_format(kind: str, pattern: str) -> Cell:
    return {"userEnteredFormat": {"numberFormat": {"type": kind, "pattern": pattern}}}


def _styled_text(value: str, text_format: dict[str, Any]) -> Cell:
    return {**_text(value), "userEnteredFormat": {"textFormat": text_format}}


def summary_requests(sheet_id: int, config: AppConfig) -> list[Request]:
    """Rewrites «Сводка» completely (it only holds formulas, so this is safe)."""
    sheets = config.google_sheets
    grid = summary_cells(config.masters, config.locale.currency)
    grid[SUMMARY_PERIODS_HEADER_ROW][: len(SUMMARY_PERIODS_HEADER)] = _header_cells(
        SUMMARY_PERIODS_HEADER, sheets
    )
    grid[SUMMARY_MASTERS_HEADER_ROW][: len(SUMMARY_MASTER_HEADER)] = _header_cells(
        SUMMARY_MASTER_HEADER, sheets
    )
    _place(grid, SUMMARY_DAILY_HEADER_ROW, DailyCol.DAY, _header_cells(SUMMARY_DAILY_HEADER, sheets))
    return [
        _summary_grid_size(sheet_id),
        {"updateCells": {"range": {"sheetId": sheet_id}, "fields": STYLED_FIELDS}},  # clear
        {
            "updateCells": {
                "start": {"sheetId": sheet_id, "rowIndex": 0, "columnIndex": 0},
                "rows": [{"values": row} for row in grid],
                "fields": STYLED_FIELDS,
            }
        },
        *_column_widths(sheet_id, SUMMARY_WIDTHS),
        daily_chart_request(sheet_id, len(config.masters), sheets),
    ]


def _summary_grid_size(sheet_id: int) -> Request:
    """An older «Сводка» had only 4 columns: the daily table needs more."""
    return {
        "updateSheetProperties": {
            "properties": {
                "sheetId": sheet_id,
                "gridProperties": {"rowCount": SUMMARY_INITIAL_ROWS, "columnCount": SUMMARY_COLUMNS},
            },
            "fields": "gridProperties.rowCount,gridProperties.columnCount",
        }
    }


def _daily_range(sheet_id: int, col: DailyCol) -> dict[str, Any]:
    return {
        "sourceRange": {
            "sources": [
                {
                    "sheetId": sheet_id,
                    "startRowIndex": SUMMARY_DAILY_FIRST_ROW,
                    "endRowIndex": SUMMARY_DAILY_FIRST_ROW + DAILY_DAYS,
                    "startColumnIndex": col,
                    "endColumnIndex": col + 1,
                }
            ]
        }
    }


def chart_anchor_row(master_count: int) -> int:
    return SUMMARY_MASTERS_FIRST_ROW + master_count + SUMMARY_CHART_GAP_ROWS


def daily_chart_request(sheet_id: int, master_count: int, sheets: GoogleSheetsConfig) -> Request:
    """A column chart «Записи по дням» under the masters table, in the brand color."""
    return {
        "addChart": {
            "chart": {
                "spec": {
                    "title": texts.SHEET_SUMMARY_CHART_TITLE,
                    "basicChart": {
                        "chartType": "COLUMN",
                        "legendPosition": "NO_LEGEND",
                        "headerCount": 0,
                        "axis": [{"position": "BOTTOM_AXIS"}, {"position": "LEFT_AXIS"}],
                        "domains": [{"domain": _daily_range(sheet_id, DailyCol.DAY)}],
                        "series": [
                            {
                                "series": _daily_range(sheet_id, DailyCol.BOOKINGS),
                                "targetAxis": "LEFT_AXIS",
                                "colorStyle": {"rgbColor": rgb(sheets.colors.header)},
                                "dataLabel": {"type": "DATA", "placement": "OUTSIDE_END"},
                            }
                        ],
                    },
                },
                "position": {
                    "overlayPosition": {
                        "anchorCell": {
                            "sheetId": sheet_id,
                            "rowIndex": chart_anchor_row(master_count),
                            "columnIndex": 0,
                        },
                        "widthPixels": CHART_WIDTH_PIXELS,
                        "heightPixels": CHART_HEIGHT_PIXELS,
                    }
                },
            }
        }
    }


def own_chart_ids(charts: Sequence[dict[str, Any]]) -> list[int]:
    """The bot's own «Записи по дням» charts on «Сводка» (found by title)."""
    return [
        int(chart["chartId"])
        for chart in charts
        if chart.get("spec", {}).get("title") == texts.SHEET_SUMMARY_CHART_TITLE and "chartId" in chart
    ]


def delete_chart_request(chart_id: int) -> Request:
    return {"deleteEmbeddedObject": {"objectId": chart_id}}


# --- the default empty sheet of a new spreadsheet ---

DEFAULT_SHEET_TITLES = ("Лист1", "Sheet1")


def delete_sheet_request(sheet_id: int) -> Request:
    return {"deleteSheet": {"sheetId": sheet_id}}
