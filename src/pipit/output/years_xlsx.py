"""The year comparison as a spreadsheet (.xlsx), as Scythebill's Save as spreadsheet on the
year comparison writes it. Ported from Scythebill's
``ui/.../panels/reports/YearComparisonSpreadsheet.java`` (the option, splitting each year in
two, is ``YearComparisonPanel.saveSpreadsheet``'s check box).

One sheet: a row per species the comparison found, in taxonomic order. For each year (or half
year) its first and last dates seen and its number of sightings; with more than one year, the
same over all years comes first, each date with its year. Narrow yellow columns separate the
years. The first row has the report's place (if it has one) and each column group's species
count; the year names are on the second, the column titles (turned on their side) on the third.

The content matches Scythebill's cell for cell: values, bold, fills, borders, alignment,
rotation, merged cells, fixed column widths and frozen panes (checked with
tools/oracle/PrintOracle.java's years mode). Scythebill sizes the name and overall date
columns to fit with Java's font measurements; Pipit estimates those widths from Calibri's
character widths, so they are close but not identical.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.colors import Color
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from pipit.domain.partial_date import PartialDate
from pipit.output.names import PlaceNames, resolved_common_name
from pipit.output.print_html import query_root
from pipit.output.xlsx_report import bare_bold
from pipit.query.engine import StoredQuery
from pipit.query.model import QueryList
from pipit.query.synthetic import REGION_NAMES
from pipit.special.year_comparison import Half, YearComparison
from pipit.taxa.sighting_taxon import Resolved

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # fmt: skip

#: POI's units for a column width: 1/256 of a character.
_WIDTH_UNIT = 256
#: The yellow separator columns: ``setColumnWidth(..., 128)``.
_SEPARATOR_WIDTH = 128 / _WIDTH_UNIT

# The cell styles, by name: (bold, horizontal alignment, rotation, yellow separator).
_PLAIN = "plain"
_HEADER = "header"
_CENTER_HEADER = "center"
_ROTATED_HEADER = "rotated"
_SEPARATOR = "separator"

#: What a species row is called: ``Resolved.getCommonName``.
CommonName = Callable[[Resolved], str]


def root_place_name(query: StoredQuery, query_list: QueryList, places: PlaceNames) -> str | None:
    """``locationNames.name(queryPanel.getRootLocation())``: the report's one place, when its
    place row is "in" or "is" that place."""
    root = query_root(query, query_list)
    if root is None:
        return None
    place = query_list.places.get(root)
    return places.name(place) if place is not None else REGION_NAMES.get(root)


def year_row_name(resolved: Resolved) -> str:
    """A species row's name: its common name, or its own name when it has none."""
    try:
        return resolved_common_name(resolved)
    except ValueError:
        return resolved.taxon.name


def date_without_year(when: PartialDate) -> str:
    """``PartialDateDisplay.toUserStringWithoutYear`` in US English: "26 Aug", or "Aug"."""
    parts = []
    if when.day is not None:
        parts.append(str(when.day))
    if when.month is not None:
        parts.append(_MONTHS[when.month - 1])
    return " ".join(parts)


def _with_year(when: PartialDate) -> str:
    """An overall column's date: "26 Aug (2006)"."""
    return f"{date_without_year(when)} ({when.year})"


class _Grid:
    """The cells as POI's ``CellUtil.createCell`` leaves them: 0-based rows and columns; a
    cell written again takes the new value, and the new style when one is given."""

    def __init__(self) -> None:
        self.cells: dict[tuple[int, int], tuple[str | float, str]] = {}
        self.merged: list[tuple[int, int, int, int]] = []
        #: How many column groups have a species count (the overall ones, then the years).
        self.groups = 0

    def set(self, row: int, column: int, value: str | float, style: str | None = None) -> None:
        old = self.cells.get((row, column))
        self.cells[(row, column)] = (value, style or (old[1] if old else _PLAIN))

    def merge(self, row: int, first_column: int, last_column: int) -> None:
        self.merged.append((row, row, first_column, last_column))


def year_spreadsheet(comparison: YearComparison, *, split_year: bool,
                     root_name: str | None, common_name: CommonName) -> bytes:  # fmt: skip
    """``YearComparisonSpreadsheet.write``: the workbook's bytes. ``root_name`` is the report's
    place, when it has one; ``common_name`` names each species row."""
    grid = _layout(comparison, split_year, root_name, common_name)
    return _workbook(grid, comparison, split_year)


def _layout(comparison: YearComparison, split_year: bool, root_name: str | None,
            common_name: CommonName) -> _Grid:  # fmt: skip
    earliest_year = comparison.first_year
    year_count = len(comparison.years)
    splits = 2 if split_year else 1
    keys = (Half.H1, Half.H2) if split_year else (Half.WHOLE_YEAR,)
    # With more than one year, a few extra columns for the overall totals
    totals_width = (4 if year_count > 1 else 0) * splits
    groups = (1 if year_count == 1 else year_count + 1) * splits
    grid = _Grid()

    # First row: the place, and the separators (the species counts come last)
    if root_name is not None:
        grid.set(0, 0, root_name, _HEADER)
    for i in range(year_count * splits + (splits - 1)):
        grid.set(0, i * 4 + 4, "", _SEPARATOR)

    # Second row: the years, after the overall titles if there are any
    if year_count > 1:
        for i in range(splits):
            grid.set(1, i * 4 + 1, keys[i].value, _CENTER_HEADER)
            grid.merge(1, i * 4 + 1, i * 4 + 3)
            grid.set(1, i * 4 + 4, "", _SEPARATOR)
    for i in range(year_count * splits):
        suffix = f" {keys[i % splits].value}" if split_year else ""
        grid.set(1, i * 4 + 1 + totals_width, f"{earliest_year + i // splits}{suffix}",
                 _CENTER_HEADER)  # fmt: skip
        grid.merge(1, i * 4 + 1 + totals_width, i * 4 + 3 + totals_width)
        grid.set(1, i * 4 + totals_width, "", _SEPARATOR)

    # Third row: the column titles
    grid.set(2, 0, "Species", _ROTATED_HEADER)
    for i in range(groups):
        grid.set(2, i * 4 + 1, "First Seen", _ROTATED_HEADER)
        grid.set(2, i * 4 + 2, "Last Seen", _ROTATED_HEADER)
        grid.set(2, i * 4 + 3, "Number", _ROTATED_HEADER)
        if i < (year_count + 1) * splits - 1:
            grid.set(2, i * 4 + 4, "", _SEPARATOR)

    # The species counted in each group of columns: overall (if shown), then each year
    totals: list[int] = []
    if year_count > 1:
        totals.extend(comparison.species_count_all_years(key) for key in keys)
    totals.extend(comparison.species_count(keys[j % splits], earliest_year + j // splits)
                  for j in range(year_count * splits))  # fmt: skip

    for index, species in enumerate(comparison.species):
        row = 3 + index
        grid.set(row, 0, common_name(species.resolved))
        if year_count > 1:
            for k, key in enumerate(keys):
                total = species.total(key)
                if total.frequency > 0:
                    if total.earliest is not None:
                        grid.set(row, 4 * k + 1, _with_year(total.earliest))
                    if total.latest is not None:
                        grid.set(row, 4 * k + 2, _with_year(total.latest))
                    grid.set(row, 4 * k + 3, float(total.frequency))
                grid.set(row, 4 * k + 4, "", _SEPARATOR)
        for j in range(year_count * splits):
            result = species.year(keys[j % splits], earliest_year + j // splits)
            if result is not None:
                column = j * 4 + 1 + totals_width
                grid.set(
                    row,
                    column,
                    "" if result.earliest is None else date_without_year(result.earliest),
                )
                grid.set(
                    row,
                    column + 1,
                    "" if result.latest is None else date_without_year(result.latest),
                )
                grid.set(row, column + 2, float(result.frequency))
            # (Scythebill's column: the years' separators, not after the overall ones)
            grid.set(row, j * 4 + 4 * splits, "", _SEPARATOR)

    for i, count in enumerate(totals):
        grid.set(0, i * 4 + 1, f"Species: {count:,}")
        grid.merge(0, i * 4 + 1, i * 4 + 3)
    grid.groups = len(totals)
    return grid


def _styles() -> dict[str, dict[str, object]]:
    bold = Font(b=True)
    thin = Side(style="thin")
    return {
        _PLAIN: {},
        _HEADER: {"font": bold},
        _CENTER_HEADER: {"font": bold, "alignment": Alignment(horizontal="center")},
        _ROTATED_HEADER: {"font": bold, "alignment": Alignment(textRotation=90)},
        _SEPARATOR: {"fill": PatternFill(fill_type="solid", fgColor=Color(indexed=13)),
                     "border": Border(left=thin, right=thin)},
    }  # fmt: skip


def _workbook(grid: _Grid, comparison: YearComparison, split_year: bool) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Sheet0"  # POI's first sheet
    styles = _styles()
    for (row, column), (value, style) in sorted(grid.cells.items()):
        cell = sheet.cell(row=row + 1, column=column + 1, value=value)
        for attribute, setting in styles[style].items():
            setattr(cell, attribute, setting)
    for first_row, last_row, first_column, last_column in grid.merged:
        sheet.merge_cells(start_row=first_row + 1, end_row=last_row + 1,
                          start_column=first_column + 1, end_column=last_column + 1)  # fmt: skip

    splits = 2 if split_year else 1
    merged = {(r, c) for r0, r1, c0, c1 in grid.merged
              for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}  # fmt: skip
    _fit_column(sheet, 0, grid, merged)
    for i in range(grid.groups - 1):
        dimension = sheet.column_dimensions[get_column_letter(i * 4 + 5)]
        dimension.width = _SEPARATOR_WIDTH
    if len(comparison.years) > 1:
        for k in range(splits):
            _fit_column(sheet, 1 + 4 * k, grid, merged)
            _fit_column(sheet, 2 + 4 * k, grid, merged)
    sheet.freeze_panes = sheet.cell(row=4, column=4 * splits + 1).coordinate

    out = io.BytesIO()
    workbook.save(out)
    return bare_bold(out.getvalue())


# ------------------------------------------------------------------ fitting columns

#: Calibri's advance widths, in 1/2048 em, for the characters a name or date usually has;
#: others count as an average lowercase letter.
_CALIBRI = {
    **dict.fromkeys("0123456789", 1038), " ": 463, "(": 621, ")": 621, "-": 627, "'": 452,
    ".": 517, ",": 511, "/": 791, "&": 1405, "\u00d7": 1024,
    **dict(zip("abcdefghijklmnopqrstuvwxyz",
               (981, 1076, 866, 1076, 1019, 625, 964, 1076, 470, 490, 931, 470, 1636, 1076,
                1080, 1076, 1076, 714, 801, 686, 1076, 925, 1464, 887, 927, 809), strict=True)),
    **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
               (1185, 1114, 1092, 1260, 1000, 941, 1292, 1276, 516, 653, 1064, 861, 1751, 1322,
                1356, 1058, 1378, 1112, 941, 998, 1314, 1162, 1822, 1063, 998, 959),
               strict=True)),
}  # fmt: skip
_AVERAGE = 950
_ZERO = 1038
#: Bold Calibri is a little wider.
_BOLD = 1.04
#: Added to the text's width, as POI's fit leaves room around it.
_PADDING = 1.3
#: A title turned on its side takes a line's height: Calibri's line, in zero widths.
_ROTATED = 1.22 * 2048 / _ZERO + _PADDING


def text_width(text: str, *, bold: bool = False) -> float:
    """``SheetUtil.getCellWidth``'s estimate, in characters (the width of "0")."""
    width = sum(_CALIBRI.get(character, _AVERAGE) for character in text) / _ZERO
    return width * (_BOLD if bold else 1.0) + _PADDING


def _fit_column(sheet: Worksheet, column: int, grid: _Grid,
                merged: set[tuple[int, int]]) -> None:  # fmt: skip
    """``autoSizeColumn``: as wide as its widest cell, leaving out merged ones."""
    widths: Iterable[float] = (
        _ROTATED if style == _ROTATED_HEADER
        else text_width(value, bold=style in (_HEADER, _CENTER_HEADER))
        for (row, col), (value, style) in grid.cells.items()
        if col == column and (row, col) not in merged and isinstance(value, str) and value
    )  # fmt: skip
    width = max(widths, default=0.0)
    if width <= 0:
        return
    # POI stores whole 1/256ths of a character
    dimension = sheet.column_dimensions[get_column_letter(column + 1)]
    dimension.width = int(width * _WIDTH_UNIT) / _WIDTH_UNIT
    dimension.bestFit = True
