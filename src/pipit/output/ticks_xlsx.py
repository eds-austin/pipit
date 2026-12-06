"""Total ticks as a spreadsheet: Scythebill's ``TotalTicksPanel.saveSpreadsheet``.

The places run across the first row (bold), the place with most species first; between
equals, the one counted first. The species run down the first column in taxonomic order, by
``compoundName``. A 1 marks each species counted in a place. The second row sums each
place's column (and the last column, the grand total); the last column sums each species'
row. Column A is fitted to its names, and the first column and two rows are frozen.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Mapping

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from pipit.output.names import PlaceNames, _parent_with_common_name
from pipit.output.print_html import COMMON_FIRST, COMMON_ONLY, SCIENTIFIC_FIRST
from pipit.output.xlsx_report import bare_bold
from pipit.output.years_xlsx import text_width
from pipit.query.results import taxonomy_index
from pipit.special.total_ticks import Bucket, Ticks
from pipit.taxa.model import Taxon, Taxonomy, full_name

#: POI stores widths in whole 1/256ths of a character.
_WIDTH_UNIT = 256


def compound_name(taxon: Taxon, order: str = COMMON_FIRST) -> str:
    """``LocalNames.compoundName(taxon, false)``: "Common name (Genus species)", or the other
    way round, by the names preference."""
    scientific = full_name(taxon)
    parent = _parent_with_common_name(taxon)
    if parent is None or parent.common_name is None:
        return scientific
    if order == COMMON_FIRST:
        return f"{parent.common_name} ({scientific})"
    if order == SCIENTIFIC_FIRST:
        return f"{scientific} ({parent.common_name})"
    if order == COMMON_ONLY:
        return taxon.common_name or parent.common_name
    return scientific


def place_namer(names: PlaceNames, built_in: Mapping[str, str]) -> Callable[[Bucket], str]:
    """``LocationNames.name`` for a place counted; one Scythebill creates while counting
    (not in the list) by its built-in name (``built_in``: code to name)."""

    def name(place: Bucket) -> str:
        located = None if place.xml_id is None else names.places.get(place.xml_id)
        if located is None:
            return built_in.get(place.key, place.key)
        return names.name(located)

    return name


def _range(first_row: int, last_row: int, first_column: int, last_column: int) -> str:
    """``CellRangeAddress.formatAsString`` (0-based rows and columns): "B3:B40", or one cell."""
    first = f"{get_column_letter(first_column + 1)}{first_row + 1}"
    last = f"{get_column_letter(last_column + 1)}{last_row + 1}"
    return first if first == last else f"{first}:{last}"


def ticks_spreadsheet(ticks: Ticks, taxonomy: Taxonomy, place_name: Callable[[Bucket], str],
                      *, names_order: str = COMMON_FIRST) -> bytes:  # fmt: skip
    """The workbook Scythebill saves for ``ticks`` (which must have some)."""
    by_place: dict[Bucket, set[str]] = {place: set() for place in ticks.places}
    for species_id, counted in ticks.species.items():
        for place in counted:
            by_place[place].add(species_id)
    # A stable sort of the places in the order first counted
    places = sorted(by_place, key=lambda place: -len(by_place[place]))
    order = taxonomy_index(taxonomy)
    taxa = [taxon for species_id in sorted(ticks.species, key=lambda i: order.get(i, 0))
            if (taxon := taxonomy.get(species_id)) is not None]  # fmt: skip

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Sheet0"  # POI's first sheet
    bold = Font(b=True)
    for column, place in enumerate(places, 1):
        sheet.cell(row=1, column=column + 1, value=place_name(place)).font = bold
    for column in range(1, len(places) + 2):
        sheet.cell(row=2, column=column + 1,
                   value=f"=SUM({_range(2, len(taxa) + 1, column, column)})")  # fmt: skip
    names = []
    for index, taxon in enumerate(taxa):
        row = index + 3
        name = compound_name(taxon, names_order)
        names.append(name)
        sheet.cell(row=row, column=1, value=name)
        for column, place in enumerate(places, 1):
            if taxon.id in by_place[place]:
                sheet.cell(row=row, column=column + 1, value=1.0)
        sheet.cell(row=row, column=len(places) + 2,
                   value=f"=SUM({_range(row - 1, row - 1, 1, len(places))})")  # fmt: skip
    # autoSizeColumn(0)
    width = max((text_width(name) for name in names), default=0.0)
    if width > 0:
        dimension = sheet.column_dimensions["A"]
        dimension.width = int(width * _WIDTH_UNIT) / _WIDTH_UNIT
        dimension.bestFit = True
    sheet.freeze_panes = "B3"
    out = io.BytesIO()
    workbook.save(out)
    return bare_bold(out.getvalue())
