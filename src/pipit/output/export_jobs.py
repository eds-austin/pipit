"""The Reports screen's exports as plain jobs: Print, Save as spreadsheet, Save for eBird,
Save as Scythebill CSV, trip reports and a trip report saved as Word.

Each job is a frozen record of everything it needs, made on the GUI thread; ``run()`` does
the work from the list as last committed (its own read-only ``ListSession``), so it can run
on a worker thread, and says what to tell the user. Nothing here imports Qt:
``pipit.ui.backend.export_runner`` runs the jobs, one at a time per kind.
"""

from __future__ import annotations

import sqlite3
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from pipit.config.settings import AppSettings
from pipit.csvio.scythebill_csv import export as export_scythebill_csv
from pipit.csvio.scythebill_csv import export_all_taxonomies, load_csv_data
from pipit.domain.locations import predefined_locations
from pipit.ebird.record_format import export, is_acceptable, load_ebird_data
from pipit.output.print_html import PrintOptions, print_report, run_report_query, safe_file_name
from pipit.output.report_docx import LETTER_PAPER_COUNTRIES
from pipit.output.ticks_xlsx import ticks_spreadsheet
from pipit.output.trip_report import (
    TripReport,
    TripReportOptions,
    load_report_data,
    trip_report,
    trips_trip_report,
)
from pipit.output.xlsx_report import SpreadsheetOptions, report_spreadsheet
from pipit.output.years_xlsx import year_row_name, year_spreadsheet
from pipit.query.checklists import Checklists
from pipit.query.fields_place_time import UnsupportedQueryError
from pipit.query.fields_simple import QueryJsonError
from pipit.query.model import QTrip
from pipit.query.other_taxonomies import OtherTaxonomy, all_incompatible_sightings
from pipit.query.session import ListSession
from pipit.special.total_ticks import Bucket, Ticks
from pipit.special.year_comparison import YearComparison
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType


class ExportKind(StrEnum):
    """One kind of export; at most one of each runs at a time."""

    PRINT = "print"
    SPREADSHEET = "spreadsheet"
    EBIRD = "ebird"
    CSV = "scythebill-csv"
    TRIP_REPORT = "trip-report"
    WORD = "trip-report-word"
    YEARS = "year-comparison-spreadsheet"
    TICKS = "total-ticks-spreadsheet"


#: What the user is told when a kind fails, before the error itself.
FAILURES = {
    ExportKind.PRINT: "Could not print",
    ExportKind.SPREADSHEET: "Could not save the spreadsheet",
    ExportKind.EBIRD: "Could not save for eBird",
    ExportKind.CSV: "Could not save as Scythebill CSV",
    ExportKind.TRIP_REPORT: "Could not make the trip report",
    ExportKind.WORD: "Could not save the Word document",
    ExportKind.YEARS: "Could not save the spreadsheet",
    ExportKind.TICKS: "Could not save the spreadsheet",
}

#: What an export can fail with: the file, the list, or a query Pipit can't run.
EXPORT_FAILURES = (OSError, sqlite3.Error, ValueError, KeyError, QueryJsonError,
                   UnsupportedQueryError)  # fmt: skip


@dataclass(frozen=True)
class Outcome:
    """A job done: what to tell the user, the file written (None if none was), and
    anything else the GUI needs (the trip report made)."""

    message: str
    path: Path | None = None
    payload: Any = None


class ExportJob(Protocol):
    def run(self) -> Outcome: ...


# ------------------------------------------------------------------ options


def print_options(settings: AppSettings) -> PrintOptions:
    """Print's options, as last chosen."""
    return PrintOptions(
        include_scientific=settings.print_include_scientific,
        show_families=settings.print_show_families,
        show_status=settings.print_show_status,
        maximum_sightings=settings.print_maximum_sightings,
        sort_type=settings.print_sort_type,
        sort_sightings_type=settings.print_sort_sightings_type,
        compact=settings.print_compact,
        only_countable=settings.print_only_countable,
        omit_sp_and_hybrid=settings.print_omit_sp_and_hybrid,
    )


def spreadsheet_options(settings: AppSettings) -> SpreadsheetOptions:
    """Save as spreadsheet's options, as last chosen."""
    return SpreadsheetOptions(
        include_scientific=settings.xlsx_include_scientific,
        show_families=settings.xlsx_show_families,
        show_status=settings.xlsx_show_status,
        show_notes=settings.xlsx_show_notes,
        only_countable=settings.xlsx_only_countable,
        omit_sp_and_hybrid=settings.xlsx_omit_sp_and_hybrid,
        maximum_sightings=settings.xlsx_maximum_sightings,
        sort_type=settings.xlsx_sort_type,
        sort_sightings_type=settings.xlsx_sort_sightings_type,
        user_output=settings.xlsx_user_output,
        subspecies_in_separate_column=settings.xlsx_subspecies_in_separate_column,
        show_all_taxonomies=settings.xlsx_show_all_taxonomies,
    )


def uses_miles(unit: str, country: str) -> bool:
    """``VisitInfoPreferences``: miles in the US and UK unless chosen otherwise
    (``country``: the system locale's, "US")."""
    if unit in ("km", "mi"):
        return unit == "mi"
    return country in ("US", "UK", "GB")


def letter_paper(country: str) -> bool:
    """Word documents on US Letter rather than A4 in these countries."""
    return country in LETTER_PAPER_COUNTRIES


def trip_report_options(settings: AppSettings, country: str) -> TripReportOptions:
    """A trip report's options, as last chosen."""
    return TripReportOptions(
        include_scientific=settings.trip_include_scientific,
        itinerary=settings.trip_itinerary,
        species_table=settings.trip_species_table,
        species_list=settings.trip_species_list,
        show_status=settings.trip_show_status,
        lifers_in_bold=settings.trip_lifers_in_bold,
        use_miles=uses_miles(settings.distance_unit, country),
        show_all_taxonomies=settings.trip_show_all_taxonomies,
    )


def _checklists(session: ListSession) -> Checklists:
    """A job's session always has the pack, so its checklists."""
    checklists = session.checklists()
    assert checklists is not None
    return checklists


# ------------------------------------------------------------------ the jobs


@dataclass(frozen=True)
class PrintJob:
    """Print, as Scythebill does: the page, written to a temporary file named after the
    report, for the browser to open and print."""

    list_path: Path
    pack_path: Path
    display: Taxonomy
    depth: TaxonType
    query_json: str
    file_name: str
    date: str
    options: PrintOptions
    extended: str | None = None  # the list's own taxonomy (display is it), or None: birds

    def run(self) -> Outcome:
        with ListSession.open_readonly(self.list_path, self.pack_path) as session:
            context = session.context(self.display, self.depth, extended=self.extended)
            printed = print_report(context=context, checklists=_checklists(session),
                                   query_json=self.query_json, users=session.user_names(),
                                   file_name=self.file_name, date=self.date,
                                   options=self.options)  # fmt: skip
        directory = Path(tempfile.mkdtemp(prefix="report"))
        path = directory / f"{safe_file_name(printed.title, 'report')}.html"
        path.write_text(printed.html, encoding="utf-8")
        return Outcome("Opened in your browser to print", path)


@dataclass(frozen=True)
class SpreadsheetJob:
    """Save as spreadsheet: the .xlsx, written where chosen."""

    list_path: Path
    pack_path: Path
    display: Taxonomy
    depth: TaxonType
    query_json: str
    options: SpreadsheetOptions
    path: Path
    extended: str | None = None  # the list's own taxonomy (display is it), or None: birds
    #: The list's other taxonomies, for ``show_all_taxonomies``
    others: tuple[OtherTaxonomy, ...] = ()

    def run(self) -> Outcome:
        with ListSession.open_readonly(self.list_path, self.pack_path) as session:
            context = session.context(self.display, self.depth, extended=self.extended)
            report = report_spreadsheet(context=context, checklists=_checklists(session),
                                        query_json=self.query_json,
                                        users=session.user_names(),
                                        options=self.options, others=self.others)  # fmt: skip
            data = report.xlsx()
        self.path.write_bytes(data)
        return Outcome(f"Saved {self.path.name}", self.path)


@dataclass(frozen=True)
class YearSpreadsheetJob:
    """The year comparison's Save as spreadsheet: the comparison shown, as an .xlsx."""

    comparison: YearComparison
    split_year: bool
    root_name: str | None
    path: Path

    def run(self) -> Outcome:
        data = year_spreadsheet(self.comparison, split_year=self.split_year,
                                root_name=self.root_name, common_name=year_row_name)  # fmt: skip
        self.path.write_bytes(data)
        return Outcome(f"Saved {self.path.name}", self.path)


@dataclass(frozen=True)
class TicksSpreadsheetJob:
    """Total ticks' Save as spreadsheet: the ticks shown, as an .xlsx."""

    ticks: Ticks
    taxonomy: Taxonomy
    place_name: Callable[[Bucket], str]
    path: Path

    def run(self) -> Outcome:
        self.path.write_bytes(ticks_spreadsheet(self.ticks, self.taxonomy, self.place_name))
        return Outcome(f"Saved {self.path.name}", self.path)


@dataclass(frozen=True)
class CsvJob:
    """Save as Scythebill CSV: every detail of the query's sightings. With ``all_taxonomies``,
    "Scythebill CSV (all taxonomies)": the query's matching sightings in every taxonomy, the
    birds in ``birds`` (the bird taxonomy shown, when ``display`` isn't one)."""

    list_path: Path
    pack_path: Path
    display: Taxonomy
    depth: TaxonType
    query_json: str
    path: Path
    excel_compatible: bool
    extended: str | None = None  # the list's own taxonomy (display is it), or None: birds
    all_taxonomies: bool = False
    birds: Taxonomy | None = None
    #: The list's other taxonomies, for ``all_taxonomies``
    others: tuple[OtherTaxonomy, ...] = ()

    def run(self) -> Outcome:
        with ListSession.open_readonly(self.list_path, self.pack_path) as session:
            context = session.context(self.display, self.depth, extended=self.extended)
            _query, results, _root = run_report_query(
                context,
                _checklists(session),
                self.query_json,
                session.user_names(),
                only_countable=False,
                include_incompatible=self.all_taxonomies,
            )
            names = session.place_names()
            assert session.pack is not None and names is not None
            data = load_csv_data(session.connection)
            predefined = predefined_locations(session.pack)
            if self.all_taxonomies:
                sightings = [*results.all_sightings(),
                             *all_incompatible_sightings(results, self.others)]  # fmt: skip
                own = {taxonomy_id: taxonomy for taxonomy_id, taxonomy in self.others
                       if taxonomy_id is not None}  # fmt: skip
                if self.extended is not None:
                    own[self.extended] = self.display
                birds = self.display if self.extended is None else self.birds
                assert birds is not None
                count = len(sightings)
                content = export_all_taxonomies(
                    sightings,
                    birds,
                    own,
                    query_list=session.query_list,
                    places=names,
                    data=data,
                    predefined=predefined,
                    excel_compatible=self.excel_compatible,
                )
            else:
                count = results.sightings_count()
                content = export_scythebill_csv(results, session.query_list, names, data,
                                                predefined,
                                                excel_compatible=self.excel_compatible)  # fmt: skip
        self.path.write_bytes(content)
        return Outcome(f"Saved {count:,d} sightings as Scythebill CSV in {self.path.name}",
                       self.path)  # fmt: skip


@dataclass(frozen=True)
class EBirdJob:
    """Save for eBird: Record Format CSV, split past 900K into "name-1.csv" and so on."""

    list_path: Path
    pack_path: Path
    query_json: str
    path: Path

    def run(self) -> Outcome:
        with ListSession.open_readonly(self.list_path, self.pack_path) as session:
            assert session.pack is not None
            clements, _avilist = session.pack.load_base_and_avilist()
            # Always Clements (eBird's taxonomy), with groups but not subspecies
            context = session.context(clements, TaxonType.GROUP)
            _query, results, _root = run_report_query(context, _checklists(session),
                                                      self.query_json, session.user_names(),
                                                      only_countable=False)  # fmt: skip
            data = load_ebird_data(session.connection, session.query_list)
            if not any(is_acceptable(s, data) for s in results.all_sightings()):
                return Outcome(
                    "No sightings to export: none of these are detailed enough for eBird "
                    "(a location more precise than a region, not private)."
                )
            exported = export(results, data)
        names = []
        for index, content in enumerate(exported.files):
            path = self.path if index == 0 else self.path.with_name(
                f"{self.path.stem}-{index}{self.path.suffix}")  # fmt: skip
            path.write_bytes(content)
            names.append(path.name)
        files = names[0] if len(names) == 1 else f"{len(names)} files ({', '.join(names)})"
        message = f"Saved {exported.lines:,d} records for eBird in {files}"
        if exported.impossible_dates:
            message += (
                f"; {exported.impossible_dates:,d} with an impossible date left out "
                "(Scythebill would fail on them)"
            )
        return Outcome(message, self.path)


@dataclass(frozen=True)
class MadeTripReport:
    """A trip report made: the report (for Word), its HTML and text (for the clipboard), the
    page (in a temporary folder, named after the report) and its summary."""

    report: TripReport
    html: str
    text: str
    page: Path
    summary: list[tuple[str, str]]


@dataclass(frozen=True)
class TripReportJob:
    """A trip report of the query's sightings, or (from the Trips screen) of these trips'."""

    list_path: Path
    pack_path: Path
    display: Taxonomy
    depth: TaxonType
    query_json: str
    options: TripReportOptions
    trip_ids: tuple[str, ...] = ()
    extended: str | None = None  # the list's own taxonomy (display is it), or None: birds
    #: The list's other taxonomies, for ``show_all_taxonomies``
    others: tuple[OtherTaxonomy, ...] = ()
    #: Those of ``trip_ids`` that aren't in the list, being inferred
    inferred: tuple[QTrip, ...] = ()

    def run(self) -> Outcome:
        with ListSession.open_readonly(self.list_path, self.pack_path) as session:
            query_list = session.query_list
            data = load_report_data(session.connection, query_list)
            context = session.context(self.display, self.depth, extended=self.extended)
            checklists = _checklists(session)
            if self.trip_ids:
                known = {**query_list.trips, **{trip.xml_id: trip for trip in self.inferred}}
                trips = [known[xml_id] for xml_id in self.trip_ids]
                report = trips_trip_report(context=context, checklists=checklists, data=data,
                                           trips=trips, options=self.options,
                                           others=self.others)  # fmt: skip
            else:
                report = trip_report(context=context, checklists=checklists, data=data,
                                     query_json=self.query_json, options=self.options,
                                     others=self.others)  # fmt: skip
            html, text = report.html()
            summary = report.summary()
        directory = Path(tempfile.mkdtemp(prefix="trip-report"))
        page = directory / f"{safe_file_name(report.name or 'Trip report', 'trip-report')}.html"
        page.write_text(html, encoding="utf-8")
        made = MadeTripReport(report, html, text, page, summary)
        return Outcome("Trip report copied to the clipboard and opened in your browser", page,
                       made)  # fmt: skip


@dataclass(frozen=True)
class WordJob:
    """A trip report made, saved as a Word document where chosen."""

    report: TripReport
    path: Path
    letter_paper: bool

    def run(self) -> Outcome:
        self.path.write_bytes(self.report.word(letter_paper=self.letter_paper)[0])
        return Outcome(f"Saved {self.path.name}", self.path)
