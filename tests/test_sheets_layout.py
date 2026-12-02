"""The Google Sheet layout: cell values, row lookup by №, formatting and «Сводка» formulas."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from bot import texts
from bot.config import AppConfig
from bot.db.models import Booking, BookingStatus
from bot.services.sheets import layout
from bot.services.sheets.layout import Col, SheetRow
from bot.services.summary import Period

TUESDAY_14_00_MSK = datetime(2026, 12, 8, 11, 0, tzinfo=UTC)
CREATED_MSK = datetime(2026, 12, 7, 6, 30, tzinfo=UTC)  # 09:30 Moscow


def make_booking(**overrides: Any) -> Booking:
    values: dict[str, Any] = {
        "id": 7,
        "client_name": "Анна",
        "client_phone": "+79991234567",
        "service_id": "women_haircut",
        "service_name": "Женская стрижка",
        "master_id": "anna",
        "master_name": "Анна",
        "starts_at": TUESDAY_14_00_MSK,
        "ends_at": TUESDAY_14_00_MSK + timedelta(hours=1),
        "price": 3000,
        "price_from": False,
        "status": BookingStatus.NEW,
        "created_at": CREATED_MSK,
        "updated_at": CREATED_MSK,
    }
    values.update(overrides)
    return Booking(**values)


def value(cell: dict[str, Any]) -> Any:
    entered = cell.get("userEnteredValue", {})
    return next(iter(entered.values()), None)


def pattern(cell: dict[str, Any]) -> str:
    return str(cell["userEnteredFormat"]["numberFormat"]["pattern"])


def test_serial_numbers_match_spreadsheet_dates() -> None:
    assert layout.date_serial(date(1899, 12, 31)) == 1
    assert layout.date_serial(date(2026, 12, 8)) == 46364
    assert layout.time_serial(timedelta(hours=14)) == pytest.approx(14 / 24)


def test_booking_row_values(config: AppConfig) -> None:
    row = layout.booking_row(make_booking(), config)
    cells = dict(zip(Col, row.cells, strict=True))
    assert row.booking_id == 7
    assert value(cells[Col.ID]) == 7
    assert value(cells[Col.CREATED]) == pytest.approx(46363 + 9.5 / 24)  # 07.12 09:30 Moscow
    assert pattern(cells[Col.CREATED]) == "dd.mm.yyyy hh:mm"
    assert value(cells[Col.CLIENT]) == "Анна"
    assert value(cells[Col.PHONE]) == "+7 999 123-45-67"
    assert value(cells[Col.SERVICE]) == "Женская стрижка"
    assert value(cells[Col.MASTER]) == "Анна"
    assert value(cells[Col.DATE]) == 46364
    assert value(cells[Col.TIME]) == pytest.approx(14 / 24)  # Moscow time, not UTC
    assert value(cells[Col.PRICE]) == 3000
    assert pattern(cells[Col.PRICE]) == '#,##0 "₽"'
    assert value(cells[Col.STATUS]) == "Новая"
    assert cells[Col.RATING] == {} and cells[Col.COMMENT] == {}


def test_price_from_and_statuses(config: AppConfig) -> None:
    row = layout.booking_row(make_booking(price=6500, price_from=True), config)
    assert pattern(row.cells[Col.PRICE]) == '"от "#,##0 "₽"'
    for status, label in [
        (BookingStatus.CONFIRMED, "Подтверждена"),
        (BookingStatus.REJECTED, "Отклонена"),
        (BookingStatus.CANCELLED, "Отменена"),
        (BookingStatus.NO_SHOW, "Неявка"),
    ]:
        assert value(layout.booking_row(make_booking(status=status), config).cells[Col.STATUS]) == label


def test_client_text_is_never_a_formula(config: AppConfig) -> None:
    row = layout.booking_row(make_booking(client_name="=IMPORTXML(1)"), config)
    assert row.cells[Col.CLIENT]["userEnteredValue"] == {"stringValue": "=IMPORTXML(1)"}


def test_row_index_by_id() -> None:
    column: list[object] = ["№", 3, "5", 7.0, "", "x", 3, True]
    assert layout.row_index_by_id(column) == {3: 1, 5: 2, 7: 3}


def test_upsert_updates_known_rows_and_appends_new_ones() -> None:
    rows = [SheetRow(5, [{"a": 1}]), SheetRow(9, [{"b": 2}]), SheetRow(10, [{"c": 3}])]
    requests = layout.upsert_requests(42, ["№", 3, 5], rows)
    assert requests == [
        {
            "updateCells": {
                "start": {"sheetId": 42, "rowIndex": 2, "columnIndex": 0},
                "rows": [{"values": [{"a": 1}]}],
                "fields": layout.ROW_FIELDS,
            }
        },
        {
            "appendCells": {
                "sheetId": 42,
                "rows": [{"values": [{"b": 2}]}, {"values": [{"c": 3}]}],
                "fields": layout.ROW_FIELDS,
            }
        },
    ]


def test_bookings_setup(config: AppConfig) -> None:
    requests = layout.bookings_setup_requests(42, config.google_sheets)
    kinds = [next(iter(r)) for r in requests]
    assert kinds.count("updateDimensionProperties") == len(Col)
    assert "setBasicFilter" in kinds
    frozen = next(r for r in requests if "updateSheetProperties" in r)
    assert frozen["updateSheetProperties"]["properties"]["gridProperties"] == {"frozenRowCount": 1}

    header = requests[0]["updateCells"]["rows"][0]["values"]
    assert [value(c) for c in header] == list(texts.SHEET_COLUMNS)
    assert header[0]["userEnteredFormat"]["textFormat"]["bold"] is True
    assert header[0]["userEnteredFormat"]["backgroundColor"] == layout.rgb("#6E5A9E")


def test_status_colors(config: AppConfig) -> None:
    rules = layout.status_rules(42, config.google_sheets)
    formulas = {
        r["addConditionalFormatRule"]["rule"]["booleanRule"]["condition"]["values"][0][
            "userEnteredValue"
        ]: r["addConditionalFormatRule"]["rule"]["booleanRule"]["format"]["backgroundColor"]
        for r in rules
    }
    assert formulas['=$J2="Новая"'] == layout.rgb("#FFF2CC")
    assert formulas['=$J2="Подтверждена"'] == layout.rgb("#D9EAD3")
    assert formulas['=$J2="Отклонена"'] == formulas['=$J2="Отменена"']
    assert formulas['=$J2="Неявка"'] == layout.rgb("#F4CCCC")
    rule_range = rules[0]["addConditionalFormatRule"]["rule"]["ranges"][0]
    assert rule_range == {
        "sheetId": 42,
        "startRowIndex": 1,
        "startColumnIndex": 0,
        "endColumnIndex": len(Col),
    }


def test_rgb() -> None:
    assert layout.rgb("#FF0080") == {"red": 1.0, "green": 0.0, "blue": 128 / 255}


def formula(grid: list[list[dict[str, Any]]], row: int, column: int) -> str:
    """Formula at a 0-based grid position."""
    return str(grid[row][column]["userEnteredValue"]["formulaValue"])


COUNTED_LABELS = ("Новая", "Подтверждена", "Визит состоялся")


def test_summary_periods(config: AppConfig) -> None:
    grid = layout.summary_cells(config.masters, "₽")
    rows = layout.SUMMARY_PERIOD_ROWS
    labels = [value(grid[rows[p]][layout.SummaryCol.LABEL]) for p in Period]
    assert labels == [
        "Сегодня", "Ближайшие 7 дней", "Этот месяц", "Последние 7 дней", "Последние 30 дней"
    ]

    today = formula(grid, rows[Period.TODAY], layout.SummaryCol.BOOKINGS)
    assert today == "+".join(
        f"{'=' if i == 0 else ''}COUNTIFS('Записи'!$G:$G;\">=\"&TODAY();'Записи'!$G:$G;"
        f"\"<=\"&TODAY();'Записи'!$J:$J;\"{label}\")"
        for i, label in enumerate(COUNTED_LABELS)
    )
    week = formula(grid, rows[Period.NEXT_7_DAYS], layout.SummaryCol.REVENUE)
    assert week.startswith(
        "=SUMIFS('Записи'!$I:$I;'Записи'!$G:$G;\">=\"&TODAY();'Записи'!$G:$G;\"<=\"&TODAY()+6;"
    )
    month = formula(grid, rows[Period.MONTH], layout.SummaryCol.BOOKINGS)
    assert "\">=\"&EOMONTH(TODAY();-1)+1;" in month and "\"<=\"&EOMONTH(TODAY();0);" in month
    for status in ("Отклонена", "Отменена", "Неявка"):
        assert status not in month
    last_30 = formula(grid, rows[Period.LAST_30_DAYS], layout.SummaryCol.BOOKINGS)
    assert "\">=\"&TODAY()-29;" in last_30 and "\"<=\"&TODAY();" in last_30


def test_summary_period_dates_are_text_without_dashes(config: AppConfig) -> None:
    grid = layout.summary_cells(config.masters, "₽")
    rows = layout.SUMMARY_PERIOD_ROWS
    dates = layout.SummaryCol.DATES
    assert formula(grid, rows[Period.TODAY], dates) == '=TEXT(TODAY();"dd.mm")'
    assert formula(grid, rows[Period.NEXT_7_DAYS], dates) == (
        '="с "&TEXT(TODAY();"dd.mm")&" по "&TEXT(TODAY()+6;"dd.mm")'
    )


def test_template_formula_quotes_literals() -> None:
    assert layout.template_formula('a "b" {x}', x="X()") == '="a ""b"" "&X()'


def test_summary_master_table(config: AppConfig) -> None:
    grid = layout.summary_cells(config.masters, "₽")
    first = layout.SUMMARY_MASTERS_FIRST_ROW
    assert value(grid[first][layout.MasterCol.NAME]) == "Анна"
    count = formula(grid, first, layout.MasterCol.BOOKINGS)
    assert f"'Записи'!$F:$F;$A{first + 1};" in count  # A1 row of this master
    assert "TODAY()+6" in count
    assert len(grid) >= first + len(config.masters)


def test_summary_daily_table(config: AppConfig) -> None:
    grid = layout.summary_cells(config.masters, "₽")
    first = layout.SUMMARY_DAILY_FIRST_ROW
    day, count = layout.DailyCol.DAY, layout.DailyCol.BOOKINGS
    assert formula(grid, first, day) == (
        '=CHOOSE(WEEKDAY(TODAY();2);"Пн";"Вт";"Ср";"Чт";"Пт";"Сб";"Вс")&" "&TEXT(TODAY();"dd.mm")'
    )
    assert "TODAY()+13" in formula(grid, first + 13, day)
    assert formula(grid, first + 1, count).startswith("=COUNTIFS('Записи'!$G:$G;TODAY()+1;")
    # Masters and the daily table share rows without overwriting each other.
    master_row = layout.SUMMARY_MASTERS_FIRST_ROW
    assert value(grid[master_row][layout.MasterCol.NAME]) == "Анна"
    assert "TODAY()" in formula(grid, master_row, day)


def test_daily_chart_request(config: AppConfig) -> None:
    request = layout.daily_chart_request(7, len(config.masters), config.google_sheets)
    chart = request["addChart"]["chart"]
    assert chart["spec"]["title"] == texts.SHEET_SUMMARY_CHART_TITLE
    series = chart["spec"]["basicChart"]["series"][0]["series"]["sourceRange"]["sources"][0]
    assert series["startColumnIndex"] == layout.DailyCol.BOOKINGS
    assert series["endRowIndex"] - series["startRowIndex"] == 14
    anchor = chart["position"]["overlayPosition"]["anchorCell"]
    assert anchor["rowIndex"] > layout.SUMMARY_MASTERS_FIRST_ROW + len(config.masters)


def test_own_chart_ids() -> None:
    charts = [
        {"chartId": 5, "spec": {"title": texts.SHEET_SUMMARY_CHART_TITLE}},
        {"chartId": 6, "spec": {"title": "Owner's chart"}},
    ]
    assert layout.own_chart_ids(charts) == [5]


def test_summary_formulas_use_semicolons_only(config: AppConfig) -> None:
    grid = layout.summary_cells(config.masters, "₽")
    formulas = [
        str(cell["userEnteredValue"]["formulaValue"])
        for row in grid
        for cell in row
        if "formulaValue" in cell.get("userEnteredValue", {})
    ]
    assert formulas and all("," not in f for f in formulas)


def test_summary_requests_clear_then_write(config: AppConfig) -> None:
    requests = layout.summary_requests(7, config)
    grid_size = requests[0]["updateSheetProperties"]["properties"]["gridProperties"]
    assert grid_size["columnCount"] == layout.SUMMARY_COLUMNS
    assert requests[1] == {
        "updateCells": {"range": {"sheetId": 7}, "fields": layout.STYLED_FIELDS}
    }
    rows = requests[2]["updateCells"]["rows"]
    header = rows[layout.SUMMARY_MASTERS_HEADER_ROW]["values"]
    assert [value(c) for c in header[: len(layout.SUMMARY_MASTER_HEADER)]] == list(
        layout.SUMMARY_MASTER_HEADER
    )
    assert "addChart" in requests[-1]
    periods_header = rows[layout.SUMMARY_PERIODS_HEADER_ROW]["values"]
    assert periods_header[0]["userEnteredFormat"]["textFormat"]["bold"] is True


def test_bot_rule_indexes_skip_owner_rules() -> None:
    def rule(kind: str, formula: str) -> dict[str, Any]:
        return {"booleanRule": {"condition": {"type": kind, "values": [{"userEnteredValue": formula}]}}}

    rules = [
        rule("CUSTOM_FORMULA", '=$J2="Новая"'),
        rule("CUSTOM_FORMULA", '=$K2>3'),
        rule("TEXT_EQ", '=$J2="Новая"'),
        {"gradientRule": {}},
        rule("CUSTOM_FORMULA", '=$J2="Визит состоялся"'),
    ]
    assert layout.bot_rule_indexes(rules) == [0, 4]


def test_columns_are_wide_enough_for_headers() -> None:
    filter_button = 25
    pixels_per_letter = 9  # bold Arial 10, generous
    for col, title in zip(Col, texts.SHEET_COLUMNS, strict=True):
        assert layout.COLUMN_WIDTHS[col] >= len(title) * pixels_per_letter + filter_button, title


def test_spreadsheet_settings(config: AppConfig) -> None:
    request = layout.spreadsheet_settings_request("Europe/Moscow", "ru_RU")
    assert request["updateSpreadsheetProperties"]["properties"] == {
        "timeZone": "Europe/Moscow",
        "locale": "ru_RU",
    }
