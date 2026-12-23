"""One sheet of a .csv, .xls or .xlsx file, read into memory.

Ported from Scythebill ``ui/.../imports/SpreadsheetTable.java``: a header row and the
non-blank rows after it, all as wide as the widest; title lines above the header ("T Jones -
World List") are dropped; date cells keep their date and time beside the text they show.

Where it differs: a formula is read as the value the spreadsheet program saved with it (POI
works it out again), and a CSV's character set is UTF-8, or UTF-16 with its mark, else
Windows-1252 (Scythebill guesses among many from the letters used).
"""

from __future__ import annotations

import codecs
import io
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import openpyxl
import xlrd  # type: ignore[import-untyped]
from openpyxl.utils.datetime import CALENDAR_MAC_1904, to_excel

from pipit.imports.fields import parse_rows
from pipit.imports.sheet_text import is_date_format, moment_of, number_text
from pipit.imports.taxa import java_trim

#: How many lines from the top may be titles above the header.
HEADER_SEARCH_LINES = 10
_WORKBOOKS = (".xls", ".xlsx")


class SpreadsheetError(ValueError):
    """The file or sheet can't be read, or has nothing in it to import."""


@dataclass(frozen=True, slots=True)
class SheetCell:
    """A cell's text as shown, and its date and time if it's an Excel date cell."""

    text: str
    moment: datetime | None = None


BLANK = SheetCell("")


@dataclass(frozen=True, slots=True)
class SpreadsheetTable:
    header: list[str]
    rows: list[list[SheetCell]]


def is_workbook(path: Path) -> bool:
    return path.suffix.lower() in _WORKBOOKS


def sheet_names(path: Path) -> list[str]:
    """A workbook's sheets that have anything in them, in order; none for a .csv."""
    if not is_workbook(path):
        return []
    with _workbook(path) as book:
        return [name for name in book.names if next(book.lines(name), None) is not None]


def read_table(path: Path, sheet: str | None = None) -> SpreadsheetTable:
    """The file's table. For a workbook, the sheet of that name, or the first with anything
    in it."""
    if not is_workbook(path):
        lines = _csv_lines(path)
    else:
        with _workbook(path) as book:
            lines = []
            for name in book.names if sheet is None else [sheet]:
                lines = list(book.lines(name))
                if lines:
                    break
    if not lines:
        raise SpreadsheetError(f"{sheet or path.name} is empty.")
    width = max(len(line) for line in lines)
    index = _header_index(lines)
    header = [cell.text for cell in lines[index]]
    rows = [line + [BLANK] * (width - len(line)) for line in lines[index + 1 :]]
    if not rows:
        raise SpreadsheetError(f"{sheet or path.name} has no rows below its header.")
    return SpreadsheetTable(header + [""] * (width - len(header)), rows)


def _header_index(lines: list[list[SheetCell]]) -> int:
    """The first of the top lines that fills at least half as many cells as the fullest of
    them; the lines above it are titles, filling a cell or two."""
    filled = [sum(1 for cell in line if cell.text) for line in lines[:HEADER_SEARCH_LINES]]
    return next(i for i, count in enumerate(filled) if count * 2 >= max(filled))


# ------------------------------------------------------------------ CSV


def _csv_lines(path: Path) -> list[list[SheetCell]]:
    text = _decode(path.read_bytes())
    rows = parse_rows(text, separator_of(text))
    return [[SheetCell(value) if value else BLANK for value in row] for row in rows if any(row)]


def _decode(data: bytes) -> str:
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("windows-1252", errors="replace")


def separator_of(text: str) -> str:
    """The separator, from the first line that isn't blank: a semicolon (as Excel writes in
    much of Europe) or tab if it has more of them than commas, else a comma."""
    line = next((line for line in text.split("\n") if line.strip()), "")
    commas, semicolons, tabs = line.count(","), line.count(";"), line.count("\t")
    if semicolons > commas and semicolons >= tabs:
        return ";"
    return "\t" if tabs > commas and tabs > semicolons else ","


# ------------------------------------------------------------------ workbooks


class _Xlsx:
    def __init__(self, data: bytes) -> None:
        self._book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        self._since_1904 = self._book.epoch == CALENDAR_MAC_1904
        self.names = [sheet.title for sheet in self._book.worksheets]

    def lines(self, name: str) -> Iterator[list[SheetCell]]:
        sheet: Any = self._book[name]
        sheet.reset_dimensions()  # some programs write them wrong
        for row in sheet.iter_rows():
            line = [self._cell(cell) for cell in row]
            if any(cell.text for cell in line):
                yield line

    def _cell(self, cell: Any) -> SheetCell:
        value = cell.value
        if value is None:
            return BLANK
        if isinstance(value, bool):
            return SheetCell(str(value).upper())
        if isinstance(value, str):
            return _text_cell(value)
        if isinstance(value, datetime | date | time | timedelta):
            value = to_excel(value, self._book.epoch)  # type: ignore[no-untyped-call]
        format_id = cell.style_array.numFmtId
        # openpyxl gives the built-in short date another locale's order
        shown = "m/d/yy" if format_id == 14 else cell.number_format
        return _number_cell(float(value), format_id, shown, self._since_1904)


class _Xls:
    def __init__(self, data: bytes) -> None:
        self._book = xlrd.open_workbook(file_contents=data, formatting_info=True)
        self.names = self._book.sheet_names()

    def lines(self, name: str) -> Iterator[list[SheetCell]]:
        for row in self._book.sheet_by_name(name).get_rows():
            line = [self._cell(cell) for cell in row]
            if any(cell.text for cell in line):
                yield line

    def _cell(self, cell: Any) -> SheetCell:
        if cell.ctype == xlrd.XL_CELL_TEXT:
            return _text_cell(cell.value)
        if cell.ctype == xlrd.XL_CELL_BOOLEAN:
            return SheetCell("TRUE" if cell.value else "FALSE")
        if cell.ctype == xlrd.XL_CELL_ERROR:
            return SheetCell(xlrd.error_text_from_code.get(cell.value, "#N/A"))
        if cell.ctype not in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE):
            return BLANK
        format_id = self._book.xf_list[cell.xf_index].format_key
        shown = self._book.format_map[format_id].format_str
        return _number_cell(cell.value, format_id, shown, bool(self._book.datemode))


@contextmanager
def _workbook(path: Path) -> Iterator[_Xlsx | _Xls]:
    """The workbook, of whichever kind its first bytes say (either may be named .xls). A
    damaged one fails in any of the libraries' ways, while opening or reading."""
    data = path.read_bytes()
    try:
        yield _Xlsx(data) if data.startswith(b"PK") else _Xls(data)
    except SpreadsheetError:
        raise
    except Exception as error:
        raise SpreadsheetError(f"{path.name} could not be read as a spreadsheet.") from error


def _text_cell(text: str) -> SheetCell:
    text = java_trim(text)
    return SheetCell(text) if text else BLANK


def _number_cell(value: float, format_id: int, shown: str, since_1904: bool) -> SheetCell:
    text = java_trim(number_text(value, format_id, shown, since_1904=since_1904))
    if not text:
        return BLANK
    if value < 0 or not is_date_format(format_id, shown):
        return SheetCell(text)
    return SheetCell(text, moment_of(value, since_1904=since_1904))
