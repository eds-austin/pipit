"""The Reports screen in the real window (offscreen): conditions change the results at once,
with Scythebill's totals (the same numbers as tools/oracle/QueryOracle.java), the query is
kept as Scythebill's JSON, and choosing a species shows its sightings."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import Running, _start, _stop, alt, ctrl, key, type_text, wait_focus

from pipit.domain.locations import predefined_locations
from pipit.output.export_jobs import ExportKind
from pipit.query import stored
from pipit.storage.lists import import_bsxm
from pipit.storage.stored_query_ops import stored_queries

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "queries.pipit"
    import_bsxm(FIXTURES / "bsxm" / "queries.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _expected(config: str, number: int) -> dict[str, Any]:
    lines = (FIXTURES / "oracle" / f"queries.{config}.jsonl").read_text().splitlines()
    return dict(json.loads(lines[number - 1]))


def test_reports_screen(running: Running) -> None:
    from PySide6.QtCore import Qt

    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.run_now()
    # The empty query: everything (AviList, species), Scythebill's numbers and words.
    everything = _expected("avilist.species", 1)
    wait_until(lambda: reports.totals.startswith("Total species:"))
    assert reports.totals == (f"Total species: {everything['species']:,d} "
                              f"({everything['spuh']} \"sp.\")")  # fmt: skip
    assert reports.sightingCount == everything["sightings"]
    assert reports.results_model.rowCount() == len(everything["taxa"])

    # Location is in Washington: the stored JSON is Scythebill's.
    reports.setRowValue(0, "id", "wa")
    reports.run_now()
    assert reports.query_json() == (
        '{"fields":[{"type":"LOCATION","value":{"type":"IN","id":"wa"},"bool":"ALL"}]}'
    )
    assert reports.totals.startswith(
        f"Total species: {_expected('avilist.species', 2)['species']:,d}"
    )

    # Ctrl+Shift+A adds the next condition (Date), "during 2010": query 7's numbers with WA.
    key(window, "Key_A", Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    wait_until(lambda: reports.rows_model.rowCount() == 2)
    assert reports.rows_model.rows()[1]["type"] == "DATE"
    reports.setRowValue(1, "from", "2010")
    reports.run_now()
    in_wa = reports.totals

    # Never in Oregon (reference query 25), at group depth.
    reports.resetQuery()
    reports.setRowValue(0, "id", "wa")
    reports.addRow()
    reports.setRowType(1, "LOCATION")
    reports.setRowValue(1, "id", "oregon")
    reports.setRowOperation(1, "NEVER")
    reports.run_now()
    assert reports.totals.startswith(
        f"Total species: {_expected('avilist.species', 25)['species']:,d}"
    )
    reports.setDepth("group")
    reports.run_now()
    assert reports.totals.startswith(
        f"Total species: {_expected('avilist.group', 25)['species']:,d}"
    )
    assert in_wa  # the dated query ran too

    # Ctrl+R into the results: the first species is chosen, with its sightings.
    ctrl(window, "Key_R")
    wait_focus(running, "reportResults")
    wait_until(lambda: reports.selectedIndex >= 0)
    assert reports.sightings_model.rowCount() > 0
    first = reports.selectedIndex
    key(window, "Key_Down")
    wait_until(lambda: reports.selectedIndex > first)
    assert not reports.results_model.rows()[reports.selectedIndex]["heading"]

    # A place Scythebill doesn't know: the query is refused, not miscounted.
    reports.set_query_json('{"fields":[{"type":"LOCATION","value":{"type":"IN","id":"nowhere"}}]}')
    reports.run_now()
    assert reports.error and reports.results_model.rowCount() == 0


@pytest.fixture
def with_saved(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "saved.pipit"
    import_bsxm(FIXTURES / "bsxm" / "stored_queries.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _names(running: Running) -> list[str]:
    return [row["name"] for row in running.reports.saved_model.rows()]


def test_saved_reports(with_saved: Running) -> None:
    running = with_saved
    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    wait_until(lambda: reports.saved_model.rowCount() == 8)
    database = running.app.database
    original = stored_queries(database.connection)

    # Every report query loads into the builder unchanged: the builder writes back exactly
    # the JSON Scythebill stored (legacy forms canonical, Gson's escapes, numbers).
    # A total ticks report loads its query too, and gives its kind (for total ticks).
    for index, query in enumerate(original):
        kind = reports.loadSaved(index)
        assert kind == (query.ticks_type or "")
        if query.name == "Broken":
            assert reports.currentSaved != query.name
            continue
        assert reports.currentSaved == query.name
        assert not reports.savedEdited, query.name
        assert stored.canonicalize_query_json(reports.query_json()) == query.query_json

    # Change the loaded query: it is marked edited; Ctrl+S saves it under a new name.
    reports.loadSaved(0)
    reports.setRowOperation(0, "NEVER")
    assert reports.savedEdited
    ctrl(window, "Key_S")
    wait_focus(running, "saveReportName")
    type_text(window, "Never at the lake")
    key(window, "Key_Return")
    wait_until(lambda: len(_names(running)) == 9)
    assert _names(running)[-1] == "Never at the lake"
    assert reports.currentSaved == "Never at the lake" and not reports.savedEdited
    saved = stored_queries(database.connection)[-1]
    assert saved.persisted == reports.query_json()

    # Saving under a taken name replaces that report in its place.
    assert reports.saveAs("Lake Merritt")
    assert _names(running)[0] == "Lake Merritt"
    assert stored_queries(database.connection)[0].persisted == reports.query_json()

    # Ctrl+L into the list; Alt+Down moves; rename and delete; each is one undo.
    ctrl(window, "Key_L")
    wait_focus(running, "savedReports")
    alt(window, "Key_Down")
    wait_until(lambda: _names(running)[:2] == ["Legacy any", "Lake Merritt"])
    assert reports.renameSaved(1, "The lake")
    assert not reports.renameSaved(1, "Legacy any")  # taken
    reports.deleteSaved(0)
    wait_until(lambda: _names(running)[0] == "The lake")
    for _step in range(5):  # delete, rename, move, replace, save
        running.app.undo()
    wait_until(lambda: stored_queries(database.connection) == original)
    assert _names(running) == [query.name for query in original]


def test_print(running: Running) -> None:
    """Ctrl+P: the options (remembered), then the page, written to a file named after the
    report and handed to the browser (stubbed here)."""
    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.run_now()
    wait_until(lambda: reports.sightingCount > 0)
    ctrl(window, "Key_P")
    wait_focus(running, "printCompact")
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        window.grabWindow().save(str(Path(shots) / "print-dialog.png"))
    key(window, "Key_Space")  # compact
    key(window, "Key_Return")  # Enter prints
    wait_until(lambda: reports.exports.last(ExportKind.PRINT) is not None, timeout=60)
    path = reports.exports.last(ExportKind.PRINT)
    assert path is not None
    # The query has one (empty) place condition, so Scythebill names the report "World".
    assert path.name == "World.html"
    page = path.read_text(encoding="utf-8")
    assert '<body class="compact" onload="onload_script();">' in page
    assert "<h1>World</h1>" in page
    assert running.app.settings.print_compact
    assert reports.printOptions["compact"] is True
    assert not reports.printing


def test_save_as_spreadsheet(running: Running, tmp_path: Path) -> None:
    """Ctrl+E: the options (remembered), then where to save (the file chooser is skipped
    here: its result goes to ``saveSpreadsheet``); the .xlsx is written, then opened."""
    from openpyxl import load_workbook
    from PySide6.QtCore import QUrl

    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.run_now()
    wait_until(lambda: reports.sightingCount > 0)
    ctrl(window, "Key_E")
    wait_focus(running, "xlsxScientific")
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        window.grabWindow().save(str(Path(shots) / "spreadsheet-dialog.png"))
    assert reports.hasObservers
    # An empty place condition has no abbreviation; Washington's is its name.
    assert reports.spreadsheetFileName() == "report.xlsx"
    reports.setRowValue(0, "id", "wa")
    reports.run_now()
    assert reports.spreadsheetFileName() == "report-Washington.xlsx"
    options = dict(reports.spreadsheetOptions)
    options.update(showNotes=True, userOutput="USER_ABBREVIATIONS")
    reports.saveSpreadsheet(options, QUrl.fromLocalFile(str(tmp_path / "washington")))
    wait_until(lambda: reports.exports.last(ExportKind.SPREADSHEET) is not None, timeout=60)
    path = reports.exports.last(ExportKind.SPREADSHEET)
    assert path == tmp_path / "washington.xlsx"
    sheet = load_workbook(path).active
    assert sheet is not None
    header = [cell.value for cell in sheet[1]]
    assert header[:5] == ["Common name", "Scientific name", "Location", "Date", "Sighting"]
    assert header[-2:] == ["Male", "Observers"]
    assert running.app.settings.xlsx_show_notes
    assert reports.spreadsheetOptions["userOutput"] == "USER_ABBREVIATIONS"
    assert not reports.savingSpreadsheet


@pytest.fixture
def costa_rica(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "trip.pipit"
    import_bsxm(FIXTURES / "bsxm" / "trip_report.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_trip_report(costa_rica: Running, tmp_path: Path) -> None:
    """Ctrl+T: the options (remembered), then the report: copied to the clipboard (HTML and
    plain text), opened in the browser (stubbed here), and offered as a Word document."""
    import zipfile

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication

    running = costa_rica
    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.setRowValue(0, "id", "_ct_cosric")
    reports.run_now()
    wait_until(lambda: reports.sightingCount > 0)
    ctrl(window, "Key_T")
    wait_focus(running, "tripItinerary")
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:
        window.grabWindow().save(str(Path(shots) / "trip-report-dialog.png"))
    key(window, "Key_Return")  # Enter makes the report
    wait_until(lambda: reports.hasTripReport and not reports.makingTripReport, timeout=60)
    assert reports.tripReportTitle == "Costa Rica"
    assert reports.tripReportSummary[0] == ["41", "Species"]
    clipboard = QGuiApplication.clipboard().mimeData()
    assert "<h1" in clipboard.html()
    assert clipboard.text().startswith("Costa Rica\n")
    wait_focus(running, "tripSaveWord")  # the result dialog, ready to save as Word
    if shots:
        window.grabWindow().save(str(Path(shots) / "trip-report-result.png"))
    assert reports.tripReportFileName() == "Costa Rica.docx"
    reports.saveTripReportAsWord(QUrl.fromLocalFile(str(tmp_path / "costa")))
    wait_until(lambda: reports.exports.last(ExportKind.WORD) is not None, timeout=60)
    assert reports.exports.last(ExportKind.WORD) == tmp_path / "costa.docx"
    document = zipfile.ZipFile(tmp_path / "costa.docx").read("word/document.xml")
    assert b"Costa Rica" in document
    assert running.app.settings.trip_itinerary
    # Qt's offscreen platform crashes at exit while its clipboard holds data (Wayland and X11
    # don't), so the test leaves it empty.
    QGuiApplication.clipboard().clear()


def test_trip_report_from_trips(costa_rica: Running) -> None:
    """Ctrl+T on the Trips screen: a report of the chosen trip's sightings, named after it.
    The newest trip has no place and a sighting with no place, which Scythebill fails on."""
    from PySide6.QtGui import QGuiApplication

    running = costa_rica
    window = running.window
    reports = running.reports
    ctrl(window, "Key_5")
    wait_focus(running, "tripList")
    assert running.trips.trip["name"] == "Costa Rica 2025 Part 2"  # the newest
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:
        window.grabWindow().save(str(Path(shots) / "trips-trip-report.png"))
    ctrl(window, "Key_T")
    wait_focus(running, "tripItinerary")
    key(window, "Key_Return")
    wait_until(lambda: reports.hasTripReport and not reports.makingTripReport, timeout=60)
    assert reports.tripReportTitle == "Costa Rica 2025 Part 2"
    assert ["4", "Days"] in reports.tripReportSummary
    wait_focus(running, "tripSaveWord")
    assert QGuiApplication.clipboard().text().startswith("Costa Rica 2025 Part 2\n")
    QGuiApplication.clipboard().clear()  # see test_trip_report


def test_save_for_ebird(running: Running, tmp_path: Path) -> None:
    """Save for eBird: the file chooser's result goes to ``saveForEBird``; the Record
    Format CSV is written (its content is checked against Scythebill in tests/ebird)."""
    from PySide6.QtCore import QUrl

    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.setRowValue(0, "id", "wa")
    reports.run_now()
    wait_until(lambda: reports.sightingCount > 0)
    assert reports.ebirdFileName() == "eBird-export-Washington.csv"
    reports.saveForEBird(QUrl.fromLocalFile(str(tmp_path / "wa")))
    wait_until(lambda: reports.exports.last(ExportKind.EBIRD) is not None
               and not reports.savingEBird, timeout=60)  # fmt: skip
    text = (tmp_path / "wa.csv").read_text(encoding="utf-8")
    assert text.count("\n") > 100
    assert text.startswith('"Ornate Tinamou","Nothoprocta","ornata","X",,"Site 11"')


def test_save_as_scythebill_csv(running: Running, tmp_path: Path) -> None:
    """Save as Scythebill CSV: written where chosen (its content is checked against
    Scythebill in tests/csvio). A list of birds alone has no "all taxonomies" to offer."""
    from PySide6.QtCore import QUrl

    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.setRowValue(0, "id", "wa")
    reports.run_now()
    wait_until(lambda: reports.sightingCount > 0)
    assert reports.scythebillCsvFileName() == "export-queries-Washington.csv"
    # the birds only: no "all taxonomies" to offer
    assert not reports.hasOtherTaxonomies and not reports.spansSeveralTaxonomies
    reports.saveScythebillCsv(QUrl.fromLocalFile(str(tmp_path / "wa")))
    wait_until(lambda: reports.exports.last(ExportKind.CSV) == tmp_path / "wa.csv"
               and not reports.savingCsv, timeout=60)  # fmt: skip
    text = (tmp_path / "wa.csv").read_text(encoding="utf-8")
    assert text.startswith('"Taxonomy","Common","Scientific","Subspecies","Index"')


def test_ebird_and_scythebill_csv_save_independently(running: Running, tmp_path: Path) -> None:
    """Each export has its own busy flag: saving for eBird doesn't hold up Save as
    Scythebill CSV (they once shared one)."""
    from PySide6.QtCore import QUrl

    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.setRowValue(0, "id", "wa")
    reports.run_now()
    wait_until(lambda: reports.sightingCount > 0)
    reports.saveForEBird(QUrl.fromLocalFile(str(tmp_path / "ebird")))
    assert reports.savingEBird and not reports.savingCsv
    reports.saveScythebillCsv(QUrl.fromLocalFile(str(tmp_path / "scythebill")))
    assert reports.savingCsv
    wait_until(lambda: not reports.savingEBird and not reports.savingCsv, timeout=60)
    assert reports.exports.last(ExportKind.EBIRD) == tmp_path / "ebird.csv"
    assert reports.exports.last(ExportKind.CSV) == tmp_path / "scythebill.csv"


@pytest.fixture
def mammals(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "mammals.pipit"
    import_bsxm(FIXTURES / "bsxm" / "queries_mammals.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_trip_report_all_taxonomies(mammals: Running) -> None:
    """A list with a taxonomy of its own offers "Other taxonomies too" under the species
    list (Tab to it, Space): the birds' report of April 2024 on then counts and lists the
    mammals as well."""
    from PySide6.QtGui import QGuiApplication

    running = mammals
    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.set_query_json('{"fields":[{"type":"DATE","value":{"type":"DURING",'
                           '"from":"2024-04"},"bool":"ALL"}]}')  # fmt: skip
    reports.run_now()
    wait_until(lambda: reports.sightingCount > 0)
    assert reports.hasOtherTaxonomies
    ctrl(window, "Key_T")
    wait_focus(running, "tripItinerary")
    for _ in range(3):
        key(window, "Key_Tab")
    wait_focus(running, "tripAllTaxonomies")
    key(window, "Key_Space")
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:
        window.grabWindow().save(str(Path(shots) / "trip-report-dialog-all-taxonomies.png"))
    key(window, "Key_Return")
    wait_until(lambda: reports.hasTripReport and not reports.makingTripReport, timeout=120)
    labels = [label for _number, label in reports.tripReportSummary]
    assert "Test Mammals Q" in labels
    assert running.app.settings.trip_show_all_taxonomies
    QGuiApplication.clipboard().clear()


def test_spreadsheet_all_taxonomies(mammals: Running, tmp_path: Path) -> None:
    """With "All taxonomies", Save as spreadsheet adds a sheet for the list's mammals."""
    from openpyxl import load_workbook
    from PySide6.QtCore import QUrl

    running = mammals
    window = running.window
    reports = running.reports
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    reports.run_now()
    wait_until(lambda: reports.sightingCount > 0)
    ctrl(window, "Key_E")
    wait_focus(running, "xlsxScientific")
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:
        window.grabWindow().save(str(Path(shots) / "spreadsheet-dialog-all-taxonomies.png"))
    options = dict(reports.spreadsheetOptions)
    options.update(showAllTaxonomies=True)
    reports.saveSpreadsheet(options, QUrl.fromLocalFile(str(tmp_path / "all")))
    wait_until(lambda: reports.exports.last(ExportKind.SPREADSHEET) is not None, timeout=120)
    path = reports.exports.last(ExportKind.SPREADSHEET)
    assert path is not None
    assert load_workbook(path).sheetnames[1:] == ["Test Mammals Q"]
    assert running.app.settings.xlsx_show_all_taxonomies
