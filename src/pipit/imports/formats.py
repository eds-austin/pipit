"""Which importer reads a file, as Scythebill's ``EBird.chooseImporter`` decides from its
first row: My Data has a "Checklist Comments" column, life lists start "Row #" and have
"S/P" and "LocID" (and "Countable" since 2023), Scythebill's CSV has Common or Scientific and
Date columns. (eBird's checklist download starts with "Species", in one of eBird's
languages.) The Record Format has no header, so it's known by its dates. Anything else is a
spreadsheet, whose columns the user matches (``pipit.imports.column_page``); Scythebill has a
menu item for each instead."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from pipit.imports.ebird_checklist import EBirdChecklistFile
from pipit.imports.ebird_life_list import EBirdLifeList2023File, EBirdLifeListFile
from pipit.imports.ebird_record import DATE_PARSERS, EBirdRecordFile
from pipit.imports.fields import DateParseError, parse_first_match, read_rows
from pipit.imports.my_data import MissingHeaderError, MyDataFile
from pipit.imports.scythebill_csv import ScythebillCsvFile
from pipit.imports.source import ImportSource
from pipit.imports.spreadsheet import is_workbook

#: ``detect``'s answer for a file read through the column page, not by ``open_source``.
SPREADSHEET = "spreadsheet"

FORMATS: dict[str, Callable[[Path], ImportSource]] = {
    "myData": MyDataFile,
    "ebirdRecord": EBirdRecordFile,
    "lifeList2023": EBirdLifeList2023File,
    "lifeList": EBirdLifeListFile,
    "scythebillCsv": ScythebillCsvFile,
}


def detect(path: Path, checklist_headers: dict[str, list[str]] | None = None) -> str:
    if is_workbook(path):
        return SPREADSHEET
    rows = read_rows(path)
    first = rows[0] if rows else []
    species = (checklist_headers or {}).get("Species", ["Species"])
    if first and first[0] in species:
        return "ebirdChecklist"
    if "Checklist Comments" in first:
        return "myData"
    if first and first[0].lower() == "row #" and "S/P" in first and "LocID" in first:
        return "lifeList2023" if "Countable" in first else "lifeList"
    columns = {"".join(cell.split()).lower() for cell in first}
    if ("common" in columns or "scientific" in columns) and "date" in columns:
        return "scythebillCsv"
    if path.suffix.lower() == ".zip" or _is_record_format(rows):
        return "ebirdRecord"
    return SPREADSHEET


def _is_record_format(rows: list[list[str]]) -> bool:
    """Whether some row has a date where the Record Format does, and the first has no
    header there."""

    def has_date(row: list[str]) -> bool:
        try:
            parse_first_match(DATE_PARSERS, row[8])
        except DateParseError:
            return False
        return True

    records = [row for row in rows if len(row) >= 12]
    if not records or records[0] is not rows[0]:
        return False
    first = rows[0][8]
    return (not first or any(c.isdigit() for c in first)) and any(map(has_date, records))


def open_source(path: Path, format_key: str | None = None, *,
                checklist_headers: dict[str, list[str]] | None = None) -> ImportSource:  # fmt: skip
    """The file's importer; a checklist download needs ``checklist_headers`` (the pack's
    ``ebird-checklist-headers.csv``, through ``header_names``)."""
    key = format_key or detect(path, checklist_headers)
    if key == "ebirdChecklist":
        if checklist_headers is None:
            raise MissingHeaderError("eBird checklist headers are needed for this file.")
        return EBirdChecklistFile(path, checklist_headers)
    return FORMATS[key](path)
