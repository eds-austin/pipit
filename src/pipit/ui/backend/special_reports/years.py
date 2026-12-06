"""The year comparison (Scythebill's ``YearComparisonPanel``): each species' sightings year by
year. QML: ``special.years``."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from pipit.browse.dates import display_date
from pipit.domain.partial_date import PartialDate, PartialField
from pipit.output.export_jobs import ExportKind, YearSpreadsheetJob
from pipit.output.print_html import query_root
from pipit.output.years_xlsx import root_place_name, year_row_name
from pipit.query.session import QueryRun, Refused
from pipit.special.patch_suggestions import count_visits, suggest
from pipit.special.season import SeasonRow, bin_end_day, bin_start_day, species_season
from pipit.special.year_comparison import SORTS as YEAR_SORTS
from pipit.special.year_comparison import (
    Half,
    SpeciesResult,
    YearComparison,
    YearResult,
    compare_years,
    sorted_species,
)
from pipit.special.year_lists import YearLists
from pipit.taxa.sighting_taxon import SightingTaxonType
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport


def bucket(result: YearResult | None) -> int:
    """``YearComparisonGrid.bucket``: 0 for none, then 1 (one sighting), 2 (2 to 4), 3 (5 to 19),
    4 (20 or more)."""
    if result is None or result.frequency <= 0:
        return 0
    for index, maximum in enumerate((1, 4, 19)):
        if result.frequency <= maximum:
            return index + 1
    return 4


def _month_day_text(when: PartialDate) -> str:
    """ "28 Apr" (Pipit's day-month order), or "Apr" with no day."""
    return display_date(None, when.get(PartialField.MONTH), when.get(PartialField.DAY))


def _drawn(row: SeasonRow, tallest: float) -> dict[str, list[Any]]:
    """A season row's dots (x) and bars ([x, height]); bar heights are the square root of
    sightings per week against ``tallest``, as Scythebill draws them."""
    dots: list[float] = []
    bars: list[list[float]] = []
    for month in range(12):
        if row.shows_bars(month):
            for quarter in range(4):
                per_week = row.sightings_per_week(month, quarter)
                if per_week > 0:
                    center = (bin_start_day(month, quarter) - 1 + bin_end_day(month, quarter)) / 2
                    bars.append([center / 365, (per_week / tallest) ** 0.5])
        else:
            dots.extend((day - 0.5) / 365 for day in row.days_seen(month))
    return {"dots": dots, "bars": bars}


class YearsReportBackend(SpecialReport):
    updated = Signal()
    selectionChanged = Signal()
    savingChanged = Signal()  # a spreadsheet save started or finished, or its option changed

    key = "years"
    label = "year comparison"

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._years: YearComparison | None = None
        self._from: int | None = None
        self._to: int | None = None
        self._sort = "MOST_SIGHTINGS"
        self._filter = "ALL"
        self._selected: int | None = None
        self._rows: list[SpeciesResult] = []
        self._chosen: SpeciesResult | None = None  # the species in the detail pane
        self.rows_model = DictListModel(["name", "scientific", "buckets", "total"])
        self._reports.exportsChanged.connect(self.savingChanged)
        self._lists: YearLists | None = None
        # The suggested places to compare, found once per list (``findPlaces``)
        self._suggested: list[str] = []
        self._suggested_for: object | None = None
        self._places: list[dict[str, Any]] = []
        #: Today, for where the current year's line stops (tests set it).
        self.today: Callable[[], date] = date.today

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._years = None

    def compute(self, run: QueryRun) -> YearComparison:
        return compare_years(run.context, run.query, from_year=self._from, to_year=self._to)

    def show(self, found: YearComparison | None) -> None:
        self._years = found
        self._lists = (None if found is None
                       else YearLists.of(found.first_year, found.first_seen_days()))  # fmt: skip
        self._update_places()
        if found is not None and self._selected not in found.years:
            self._selected = None
            self._filter = "ALL"
        self._show_rows()
        self.updated.emit()

    def _show_rows(self) -> None:
        """The grid's rows: filtered by the chosen year, then sorted."""
        years = self._years
        rows: list[SpeciesResult] = []
        if years is not None:
            chosen = self._selected
            for species in sorted_species(years, self._sort):
                if self._filter == "NEW" and species.first_year_ever != chosen:
                    continue
                if self._filter == "MISSING" and (
                        chosen is None or species.year(Half.WHOLE_YEAR, chosen) is not None
                        or species.resolved.type in (SightingTaxonType.SP,
                                                     SightingTaxonType.HYBRID)):  # fmt: skip
                    continue
                rows.append(species)
        self._rows = rows
        # Never leave the detail pane empty when there's a species to show
        if self._chosen not in rows:
            self._chosen = rows[0] if rows else None
        span = [] if years is None else list(years.years)
        self.rows_model.replace_all([
            {"name": year_row_name(species.resolved), "scientific": "",
             "buckets": [bucket(species.year(Half.WHOLE_YEAR, year)) for year in span],
             "total": species.total_sightings}
            for species in rows
        ])  # fmt: skip
        self.selectionChanged.emit()

    # ------------------------------------------------------------ for QML

    @Property("QVariantList", notify=updated)
    def span(self) -> list[int]:
        return [] if self._years is None else list(self._years.years)

    @Property("QVariantList", notify=updated)
    def speciesPerYear(self) -> list[int]:
        years = self._years
        if years is None:
            return []
        return [years.species_count(Half.WHOLE_YEAR, year) for year in years.years]

    @Property(str, notify=updated)
    def summary(self) -> str:
        years = self._years
        if years is None:
            return ""
        if not years.species:
            return "No sightings with a year."
        count = years.species_count_all_years(Half.WHOLE_YEAR)
        span = (str(years.first_year) if years.first_year == years.last_year
                else f"{years.first_year}\u2013{years.last_year}")  # fmt: skip
        return f"{count:,} species · {span}"

    @Property("QVariantList", constant=True)
    def sorts(self) -> list[list[str]]:
        return [list(sort) for sort in YEAR_SORTS]

    @Property(str, notify=selectionChanged)
    def sort(self) -> str:
        return self._sort

    @Slot(str)
    def setSort(self, sort: str) -> None:
        if sort != self._sort:
            self._sort = sort
            self._show_rows()

    @Property(str, notify=selectionChanged)
    def filter(self) -> str:
        return self._filter

    @Slot(str)
    def setFilter(self, choice: str) -> None:
        if choice != self._filter and (choice == "ALL" or self._selected is not None):
            self._filter = choice
            self._show_rows()

    @Property(int, notify=selectionChanged)
    def selectedYear(self) -> int:
        return 0 if self._selected is None else self._selected

    @Slot(int)
    def selectYear(self, year: int) -> None:
        """Choose a year (0: none) for the "new" and "missing" filters."""
        chosen = year if self._years is not None and year in self._years.years else None
        if chosen == self._selected:
            return
        self._selected = chosen
        if chosen is None:
            self._filter = "ALL"
        self._show_rows()

    @Property(int, notify=selectionChanged)
    def rowCount(self) -> int:
        return len(self._rows)

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    # ------------------------------------------------------------ places to compare

    def _update_places(self) -> None:
        """``updatePlaces``: the suggestions, shown when the report covers somewhere broad
        (the world, a region or a country) or one of them; the place it covers can't be
        chosen."""
        context = self.shown_context
        session = self._app.list_session
        self._places = []
        if context is None or session is None or self._app.settings.years_hide_place_suggestions:
            return
        query_list = context.query_list
        if self._suggested_for is not query_list:  # a new list, or the list changed
            self._suggested = suggest(count_visits(query_list.sightings, query_list.places),
                                      query_list.places)  # fmt: skip
            self._suggested_for = query_list
        query = session.parse(self._reports.query_json())
        root = None if isinstance(query, Refused) else query_root(query, query_list)
        place = None if root is None else query_list.places.get(root)
        broad = (place is None  # the world, or a region spanning countries
                 or place.parent is None
                 or (place.built_in and place.type in ("country", "region")))  # fmt: skip
        if not (broad or root in self._suggested):
            return
        names = self.place_names()
        self._places = [{"id": xml_id, "name": names.name(query_list.places[xml_id]),
                         "current": xml_id == root}
                        for xml_id in self._suggested]  # fmt: skip

    @Property("QVariantList", notify=updated)
    def placeSuggestions(self) -> list[dict[str, Any]]:
        """Places to try, narrowest first: id, name, and whether the report covers it."""
        return self._places

    @Slot(str)
    def comparePlace(self, place_id: str) -> None:
        """``compareAt``: the Reports query's place becomes this one."""
        self._reports.compareAt(place_id)

    @Slot()
    def hidePlaceSuggestions(self) -> None:
        """ "Don't suggest places again"."""
        self._app.update_settings(years_hide_place_suggestions=True)
        self._places = []
        self.updated.emit()

    # ------------------------------------------------------------ the species detail

    @Property(int, notify=selectionChanged)
    def selectedRow(self) -> int:
        """The row of the species in the detail pane (-1: none)."""
        chosen = self._chosen
        return -1 if chosen is None else next(
            (i for i, row in enumerate(self._rows) if row is chosen), -1)  # fmt: skip

    @Slot(int)
    def selectRow(self, row: int) -> None:
        if 0 <= row < len(self._rows) and self._rows[row] is not self._chosen:
            self._chosen = self._rows[row]
            self.selectionChanged.emit()

    @Property("QVariantMap", notify=selectionChanged)
    def detail(self) -> dict[str, Any]:
        """``YearComparisonSpeciesDetail``, ready to draw: x positions are fractions of the
        (non-leap) year; bars are [center, height as a fraction of the row's]."""
        years = self._years
        chosen = self._chosen
        if years is None or chosen is None:
            return {}
        season = species_season(chosen, years, year_row_name(chosen.resolved))
        tallest = max([0.0] + [row.largest_bar for _year, row, _tip in season.years])
        return {
            "name": season.name,
            "summary": season.summary,
            "allYears": _drawn(season.all_years, season.all_years.largest_bar),
            "years": [{"year": year, "seen": tooltip != "", "tooltip": tooltip,
                       **_drawn(row, tallest)}
                      for year, row, tooltip in season.years],
            "ticks": [{"x": (tick.day - 0.5) / 365, "label": tick.label, "tooltip": tick.tooltip}
                      for tick in sorted(season.ticks, key=lambda t: t.day)],
        }  # fmt: skip

    # ------------------------------------------------------------ the strip

    @Property(str, notify=savingChanged)
    def stripMode(self) -> str:
        """What the strip shows: "YEAR_LISTS" (Scythebill's default) or "SPECIES_PER_YEAR"."""
        mode = self._app.settings.years_strip_mode
        return mode if mode in ("YEAR_LISTS", "SPECIES_PER_YEAR") else "YEAR_LISTS"

    @Slot(str)
    def setStripMode(self, mode: str) -> None:
        if mode in ("YEAR_LISTS", "SPECIES_PER_YEAR") and mode != self.stripMode:
            self._app.update_settings(years_strip_mode=mode)
            self.savingChanged.emit()

    @Property("QVariantList", notify=updated)
    def yearLines(self) -> list[dict[str, Any]]:
        """Each year's line: its year, species count and corners ([fraction of the year,
        count]; the current year's stops at today)."""
        lists = self._lists
        if lists is None:
            return []
        today = self.today()
        return [{"year": line.year, "count": line.count,
                 "points": [list(point) for point in line.points(today)]}
                for line in lists.lines]  # fmt: skip

    @Property("QVariantList", notify=updated)
    def yearListsScale(self) -> list[int]:
        """The chart's top count and its gridlines' step."""
        return [1, 1] if self._lists is None else list(self._lists.scale)

    @Slot(float, result="QVariantList")
    def lineCounts(self, fraction: float) -> list[int]:
        """Each year's count at a fraction of the chart's width (-1: past its line's end),
        for finding the line under the pointer."""
        return [] if self._lists is None else self._lists.counts_at(fraction, self.today())

    @Slot(int, float, result=str)
    def lineText(self, year: int, fraction: float) -> str:
        """ "2024: 312 species (120 by 15 Mar)", for the line under the pointer."""
        return "" if self._lists is None else self._lists.tooltip(year, fraction, self.today())

    # ------------------------------------------------------------ Save as spreadsheet

    @Property(bool, notify=updated)
    def hasResult(self) -> bool:
        return self._years is not None and bool(self._years.species)

    @Property(bool, notify=savingChanged)
    def savingSpreadsheet(self) -> bool:
        return self._reports.exports.busy(ExportKind.YEARS)

    @Property(bool, notify=savingChanged)
    def splitSpreadsheet(self) -> bool:
        """Whether the last spreadsheet split each year in two (``splitSpreadsheet``)."""
        return self._app.settings.years_split_spreadsheet

    @Slot(result=str)
    def spreadsheetFileName(self) -> str:
        """``saveSpreadsheet``'s suggestion: "year-comparison-<abbreviation>.xlsx"."""
        name = str(self._reports.spreadsheetFileName())  # "report-<abbreviation>.xlsx"
        if name == "report.xlsx":
            return "year-comparison.xlsx"
        return "year-comparison-" + name.removeprefix("report-")

    @Slot(bool, QUrl)
    def saveSpreadsheet(self, split_year: bool, url: QUrl) -> None:
        """``saveSpreadsheet``: the comparison shown, as an .xlsx, opened once written."""
        years = self._years
        session = self._app.list_session
        context = self.shown_context
        if years is None or session is None or context is None:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".xlsx":
            path = path.with_name(path.name + ".xlsx")
        self._app.update_settings(years_split_spreadsheet=split_year)
        self.savingChanged.emit()
        query = session.parse(self._reports.query_json())
        root = (None if isinstance(query, Refused)
                else root_place_name(query, context.query_list, self.place_names()))  # fmt: skip
        job = YearSpreadsheetJob(years, split_year, root, path)
        self._reports.exports.start(ExportKind.YEARS, job, self._reports.open_written)

    @Slot(int, int, result=str)
    def cellText(self, row: int, column: int) -> str:
        """``yearTooltip`` for a cell: "2024: 12 sightings, 28 Apr to 30 Sep"."""
        years = self._years
        if years is None or not 0 <= row < len(self._rows):
            return ""
        span = list(years.years)
        if not 0 <= column < len(span):
            return ""
        species = self._rows[row]
        year = span[column]
        name = year_row_name(species.resolved)
        result = species.year(Half.WHOLE_YEAR, year)
        if result is None:
            return f"{name}: not seen in {year}"
        sightings = "1 sighting" if result.frequency == 1 else f"{result.frequency:,} sightings"
        if result.earliest is None or result.latest is None:
            return f"{name}: {year}: {sightings}"
        earliest = _month_day_text(result.earliest)
        latest = _month_day_text(result.latest)
        dates = earliest if earliest == latest else f"{earliest}\u2013{latest}"
        return f"{name}: {year}: {sightings}, {dates}"

    @Property(str, notify=updated)
    def fromYear(self) -> str:
        return "" if self._from is None else str(self._from)

    @Property(str, notify=updated)
    def toYear(self) -> str:
        return "" if self._to is None else str(self._to)

    @Slot(str, str, result=bool)
    def setRange(self, from_text: str, to_text: str) -> bool:
        """The years to compare (blank: no limit); refused when "from" is after "to"."""
        try:
            from_year = int(from_text) if from_text.strip() else None
            to_year = int(to_text) if to_text.strip() else None
        except ValueError:
            return False
        if from_year is not None and to_year is not None and from_year > to_year:
            return False
        if (from_year, to_year) != (self._from, self._to):
            self._from = from_year
            self._to = to_year
            self.invalidate()
        return True
