"""GoogleBookingSheet with a fake gspread spreadsheet (no network)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bot import texts
from bot.config import AppConfig
from bot.services.sheets.google import GoogleBookingSheet, explain_error
from bot.services.sheets import layout
from bot.services.sheets.layout import SheetRow


@dataclass
class FakeWorksheet:
    title: str
    id: int
    rules: list[dict[str, Any]] = field(default_factory=list)
    values: list[list[object]] = field(default_factory=list)


@dataclass
class FakeSpreadsheet:
    sheets: list[FakeWorksheet] = field(default_factory=list)
    id_column: list[object] = field(default_factory=list)
    batches: list[list[dict[str, Any]]] = field(default_factory=list)
    reads: list[str] = field(default_factory=list)

    def fetch_sheet_metadata(self, params: dict[str, str]) -> dict[str, Any]:
        assert "conditionalFormats" in params["fields"]
        return {
            "sheets": [
                {
                    # like the real API: a zero sheetId is left out
                    "properties": {"title": s.title, **({"sheetId": s.id} if s.id else {})},
                    **({"conditionalFormats": s.rules} if s.rules else {}),
                }
                for s in self.sheets
            ]
        }

    def batch_update(self, body: dict[str, Any]) -> None:
        self.batches.append(body["requests"])

    def values_get(self, range_name: str, params: dict[str, str]) -> dict[str, Any]:
        self.reads.append(range_name)
        if range_name.endswith("!A:A"):
            assert params["valueRenderOption"] == "UNFORMATTED_VALUE"
            return {"values": [self.id_column]} if self.id_column else {}
        sheet = next(s for s in self.sheets if layout.quote_sheet(s.title) == range_name)
        return {"values": sheet.values} if sheet.values else {}


def make_sheet(config: AppConfig, spreadsheet: FakeSpreadsheet) -> GoogleBookingSheet:
    sheet = GoogleBookingSheet(Path("unused.json"), "id", config)
    sheet._spreadsheet = spreadsheet  # type: ignore[assignment]
    return sheet


def kinds(requests: list[dict[str, Any]]) -> list[str]:
    return [next(iter(r)) for r in requests]


def status_rule(label: str) -> dict[str, Any]:
    return {
        "ranges": [{"sheetId": 0}],
        "booleanRule": {
            "condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": f'=$J2="{label}"'}]},
            "format": {},
        },
    }


OWNER_RULE: dict[str, Any] = {
    "ranges": [{"sheetId": 0}],
    "booleanRule": {"condition": {"type": "NUMBER_GREATER", "values": [{"userEnteredValue": "5000"}]}},
}


def test_prepare_creates_both_sheets_and_deletes_empty_default_sheet(config: AppConfig) -> None:
    spreadsheet = FakeSpreadsheet([FakeWorksheet("Лист1", 0)])
    assert make_sheet(config, spreadsheet).prepare() is True

    [requests] = spreadsheet.batches
    assert kinds(requests)[0] == "updateSpreadsheetProperties"
    added = [r["addSheet"]["properties"] for r in requests if "addSheet" in r]
    assert [(a["title"], a["index"]) for a in added] == [
        (texts.SHEET_BOOKINGS, 0),
        (texts.SHEET_SUMMARY, 1),
    ]
    ids = {a["sheetId"] for a in added}
    assert len(ids) == 2 and 0 not in ids
    assert "addConditionalFormatRule" in kinds(requests)
    assert requests[-1] == {"deleteSheet": {"sheetId": 0}}


def test_default_sheet_with_data_is_kept(config: AppConfig) -> None:
    spreadsheet = FakeSpreadsheet([FakeWorksheet("Лист1", 0, values=[["заметка"]])])
    make_sheet(config, spreadsheet).prepare()
    assert "deleteSheet" not in kinds(spreadsheet.batches[0])


def test_prepare_reapplies_format_of_existing_bookings_sheet(config: AppConfig) -> None:
    old_rules = [status_rule("Новая"), OWNER_RULE, status_rule("Старый статус")]
    spreadsheet = FakeSpreadsheet(
        [FakeWorksheet(texts.SHEET_BOOKINGS, 0, rules=old_rules), FakeWorksheet(texts.SHEET_SUMMARY, 5)]
    )
    sheet = make_sheet(config, spreadsheet)
    assert sheet.prepare() is False  # sheet id 0 is a real sheet, not "missing"

    [requests] = spreadsheet.batches
    assert "addSheet" not in kinds(requests)
    assert "setBasicFilter" not in kinds(requests)  # the owner's filter is kept
    deletes = [r["deleteConditionalFormatRule"] for r in requests if "deleteConditionalFormatRule" in r]
    assert deletes == [{"sheetId": 0, "index": 2}, {"sheetId": 0, "index": 0}]  # not the owner's rule
    assert kinds(requests).count("addConditionalFormatRule") == len(texts.SHEET_STATUSES)
    widths = [r for r in requests if "updateDimensionProperties" in r]
    assert widths[0]["updateDimensionProperties"]["range"]["sheetId"] == 0
    assert {"updateCells": {"range": {"sheetId": 5}, "fields": "userEnteredValue,userEnteredFormat"}} in requests

    spreadsheet.id_column = ["№", 1, 2]
    sheet.upsert([SheetRow(2, [{"x": 1}]), SheetRow(3, [{"y": 2}])])
    assert spreadsheet.reads[-1] == "'Записи'!A:A"
    update, append = spreadsheet.batches[-1]
    assert update["updateCells"]["start"] == {"sheetId": 0, "rowIndex": 2, "columnIndex": 0}
    assert append["appendCells"]["sheetId"] == 0


def test_upsert_into_empty_sheet(config: AppConfig) -> None:
    spreadsheet = FakeSpreadsheet([FakeWorksheet(texts.SHEET_BOOKINGS, 9)])
    sheet = make_sheet(config, spreadsheet)
    sheet.prepare()
    sheet.upsert([SheetRow(1, [{"x": 1}])])
    assert kinds(spreadsheet.batches[-1]) == ["appendCells"]


def test_error_hints_have_no_secrets() -> None:
    assert "GOOGLE_CREDENTIALS_FILE" in explain_error(FileNotFoundError("credentials.json"))
    assert "share it with the service account" in explain_error(PermissionError())
    assert explain_error(TimeoutError("read timed out")) == "TimeoutError: read timed out"
