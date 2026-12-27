"""The Special screen's family report in the real window (offscreen): the Reports screen's
query counted by family, order or genus with Scythebill's numbers (the same as
tools/oracle/PrintOracle.java's family mode), sorted, and a group's species listed."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_for_frame, wait_until
from test_enter_screen import Running, _start, _stop, ctrl, key, type_text, wait_focus
from test_import_dialog import _item

from pipit.domain.locations import predefined_locations
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
FIXTURES = Path(__file__).parents[1] / "fixtures"
FAMILY = FIXTURES / "oracle" / "family"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "trip_report.pipit"
    import_bsxm(FIXTURES / "bsxm" / "trip_report.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _expected(name: str) -> dict[str, Any]:
    return dict(json.loads((FAMILY / f"{name}.json").read_text()))


def test_family_report(running: Running) -> None:
    from PySide6.QtCore import Qt

    window = running.window
    special = running.special
    reports = running.reports
    reports.setRowValue(0, "id", "_ct_cosric")  # Costa Rica, as the oracle's case
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    special.run_now()
    expected = _expected("costa_rica_avilist")
    families = expected["FAMILY"]
    seen_families = sum(1 for _id, seen, _total in families if seen > 0)
    assert special.family.checklistName == "Costa Rica"
    assert special.family.speciesSummary == f"Species: {expected['seen']} of {expected['total']}"
    assert special.family.groupsSummary == f"Families: {seen_families} of {len(families)}"
    rows = special.family.groups_model.rows()
    assert [[r["groupId"], r["seen"], r["total"]] for r in rows] == families

    # Ctrl+G: by genus next
    ctrl(window, "Key_G")
    wait_until(lambda: special.family.groupBy == "GENUS")
    assert special.family.groups_model.rowCount() == len(expected["GENUS"])
    special.family.setGroupBy("ORDER")
    assert special.family.groups_model.rowCount() == len(expected["ORDER"])

    # Most seen first; ties by total, then taxonomic order
    special.family.setSort("SPECIES_SEEN")
    orders = expected["ORDER"]
    by_seen = sorted(range(len(orders)), key=lambda i: (-orders[i][1], -orders[i][2], i))
    groups = [r["groupId"] for r in special.family.groups_model.rows()]
    assert groups == [orders[i][0] for i in by_seen]

    # Ctrl+R into the groups: the first one's species, seen ones marked
    ctrl(window, "Key_R")
    wait_until(lambda: special.family.selectedIndex == 0)
    species = special.family.species_model.rows()
    first = orders[by_seen[0]]
    assert len(species) == first[2]
    assert sum(1 for row in species if row["seen"]) == first[1]
    key(window, "Key_Down", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: special.family.selectedIndex == 1)

    # A query change on Reports counts again: the whole world
    reports.resetQuery()
    special.run_now()
    world = _expected("everything_avilist")
    assert special.family.checklistName == ""
    assert special.family.speciesSummary == f"Species: {world['seen']:,} of {world['total']:,}"


def test_family_jump_to_species(running: Running) -> None:
    """Ctrl+F jumps to a species the report counts: its family is chosen, then the species in
    it. Group by keeps it chosen, under its genus. Left and Right move between the lists."""
    from PySide6.QtCore import Qt

    window = running.window
    special = running.special
    family = special.family
    running.reports.setRowValue(0, "id", "_ct_cosric")  # Costa Rica
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    special.run_now()

    # Only species on the checklist are offered: no penguins in Costa Rica
    ctrl(window, "Key_F")
    wait_focus(running, "familyFind")
    type_text(window, "Emperor Peng")
    wait_until(lambda: _item(running, "familyFind").property("text") == "Emperor Peng")
    assert family.found_model.rowCount() == 0
    key(window, "Key_Escape", Qt.KeyboardModifier.NoModifier)  # closes the list
    key(window, "Key_Escape", Qt.KeyboardModifier.NoModifier)  # clears the field
    assert _item(running, "familyFind").property("text") == ""

    type_text(window, "Resplendent Que")
    wait_until(lambda: family.found_model.rowCount() > 0)
    assert family.found_model.rows()[0] == {"name": "Resplendent Quetzal",
                                            "scientific": "Pharomachrus mocinno"}  # fmt: skip
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        from PySide6.QtTest import QTest

        QTest.qWait(200)
        window.grabWindow().save(str(Path(shots) / "family-find-open.png"))
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: family.speciesIndex >= 0)
    quetzal = family.selectedSpeciesId
    row = family.species_model.rows()[family.speciesIndex]
    assert row["name"] == "Resplendent Quetzal"
    assert family.selectedName == "Trogons"
    assert _item(running, "familyFind").property("text") == ""
    wait_focus(running, "familySpeciesList")
    if shots:
        window.grabWindow().save(str(Path(shots) / "family-find.png"))

    # Down and Up in the species; Left back to the groups, Right into the species again
    key(window, "Key_Down", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: family.selectedSpeciesId != quetzal)
    key(window, "Key_Up", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: family.selectedSpeciesId == quetzal)
    key(window, "Key_Left", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "familyGroupsList")
    key(window, "Key_Right", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "familySpeciesList")
    assert family.selectedSpeciesId == quetzal

    # Group by genus: still chosen, now under Pharomachrus
    ctrl(window, "Key_G")
    wait_until(lambda: family.groupBy == "GENUS")
    assert family.selectedSpeciesId == quetzal
    assert family.selectedName == "Pharomachrus"
    shown = family.groups_model.rows()[family.selectedIndex]
    assert shown["name"] == "Pharomachrus"


def _wrong_bars(running: Running, list_name: str) -> list[str]:
    """The visible rows of a list whose progress bar doesn't show the row's own fraction."""
    view = _item(running, list_name)
    top, bottom = view.property("contentY"), view.property("contentY") + view.height()

    def bar_in(item: Any) -> Any:
        for child in item.childItems():
            if child.property("tone") is not None and child.property("value") is not None:
                return child
            found = bar_in(child)
            if found is not None:
                return found
        return None

    wrong = []
    for row in view.property("contentItem").childItems():
        fraction = row.property("fraction")
        if fraction is None or not row.isVisible() or not top < row.y() + row.height() <= bottom:
            continue
        bar = bar_in(row)
        if bar is None or not bar.isVisible():  # a heading row: no bar
            continue
        expected = max(0.0, min(1.0, fraction)) * bar.width()
        fill = bar.childItems()[0].width()
        if abs(fill - expected) > 0.5:
            wrong.append(f"row {row.property('index')}: fill {fill:.1f}, expected {expected:.1f}")
    return wrong


def test_family_bars_show_their_own_row(running: Running) -> None:
    """A row the list reuses for another group shows that group's fill at once, not a slide
    from the fill of the group it showed before (#69). A jump scrolls far enough to reuse rows;
    a model reset makes new rows, which don't slide, so it isn't checked."""
    from PySide6.QtCore import Qt

    window = running.window
    family = running.special.family
    running.reports.setRowValue(0, "id", "_ct_cosric")  # Costa Rica
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    running.special.run_now()
    wait_until(lambda: not _wrong_bars(running, "familyGroupsList"))

    ctrl(window, "Key_F")
    wait_focus(running, "familyFind")
    type_text(window, "Resplendent Que")
    wait_until(lambda: family.found_model.rowCount() > 0)
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: family.speciesIndex >= 0)
    assert _wrong_bars(running, "familyGroupsList") == []


@pytest.fixture
def status_running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "checklist_status.pipit"
    import_bsxm(FIXTURES / "bsxm" / "checklist_status.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_checklist_status(status_running: Running) -> None:
    """The reworked report: the tree of locations, their species and sightings, editing and
    deleting a sighting there (the report follows, keeping the location), and the keys."""
    from PySide6.QtCore import Qt

    running = status_running
    window = running.window
    special = running.special
    status = special.status
    expected = {
        (line["taxonomy"], line["choice"]): line["places"]
        for line in map(json.loads, (FIXTURES / "oracle" / "checklist_status" / "expected.jsonl")
                        .read_text().splitlines())
    }  # fmt: skip
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_2", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "status")
    special.run_now()
    places = expected[("avilist", "NOT_FOUND")]
    tree = status.tree_model.rows()
    problem_rows = [i for i, row in enumerate(tree) if row["problem"]]
    assert {tree[i]["xmlId"]: tree[i]["species"] for i in problem_rows} == {
        p["id"]: len(p["taxa"]) for p in places
    }
    assert any(not row["problem"] for row in tree)  # the locations above, greyed
    species = sum(len(p["taxa"]) for p in places)
    assert status.summary == f"{species} species at {len(places)} locations"
    assert status.explanationIsWarning and "mistake" in status.explanation
    # the first location is chosen, with its species
    assert status.treeIndex == problem_rows[0]
    first = next(p for p in places if p["id"] == tree[problem_rows[0]]["xmlId"])
    assert len(status.species_model.rows()) == len(first["taxa"])
    _shot(running, "status")

    # Rarities: yours or built-in, as Scythebill marks them
    status.setChoice("RARITY")
    special.run_now()
    tree = status.tree_model.rows()
    assert {row["xmlId"]: row["custom"] for row in tree if row["problem"]} == {
        p["id"]: p["custom"] for p in expected[("avilist", "RARITY")]}  # fmt: skip
    assert not status.explanationIsWarning and status.howTo != ""


def _open_status(running: Running) -> None:
    """The Special screen's checklist status report, counted."""
    from PySide6.QtCore import Qt

    ctrl(running.window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(running.window, "Key_2", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: running.special.report == "status")
    running.special.run_now()


def _shot(running: Running, name: str) -> None:
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        running.window.grabWindow().save(str(Path(shots) / f"{name}.png"))


def _into_sightings(running: Running) -> str:
    """By keyboard: Ctrl+R into the tree, Down past greyed rows to the second location, Right
    to its species, Right to their sightings. Returns the location."""
    from PySide6.QtCore import Qt

    status = running.special.status
    tree = status.tree_model.rows()
    problem_rows = [i for i, row in enumerate(tree) if row["problem"]]
    ctrl(running.window, "Key_R")
    wait_focus(running, "statusTree")
    key(running.window, "Key_Down", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: status.treeIndex == problem_rows[1])
    key(running.window, "Key_Right", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "statusSpecies")
    key(running.window, "Key_Right", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "statusSightings")
    assert status.sightingIndex == 0
    return str(tree[problem_rows[1]]["xmlId"])


def test_checklist_status_editing(status_running: Running) -> None:
    """Into a location's sightings by keyboard, editing one (it stays) and fixing one (it
    leaves, the location stays), deleting one, undoing, and showing the location."""
    from PySide6.QtCore import Qt

    running = status_running
    window = running.window
    special = running.special
    status = special.status
    _open_status(running)
    location = _into_sightings(running)
    _shot(running, "status-sightings")
    problem_rows = [i for i, row in enumerate(status.tree_model.rows()) if row["problem"]]
    before = len(status.species_model.rows())

    # Enter edits the sighting: a new count, saved (Enter), stays in the report
    sighting = status.sighting["sightingId"]
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    type_text(window, "7")
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    special.run_now()
    wait_until(lambda: status.sighting.get("count") == "7")
    assert status.sighting["sightingId"] == sighting
    assert status.treeIndex == problem_rows[1]

    # Uncertain ID fixes it: it stays listed, marked Resolved, at the same location
    values = dict(status.sighting)
    values["status"] = "idUncertain"
    assert status.saveSighting(sighting, values)
    special.run_now()
    resolved = {row["sightingId"]: row["resolved"] for row in status.sightings_model.rows()}
    assert resolved[sighting] and status.sighting["sightingId"] == sighting
    assert status.tree_model.rows()[status.treeIndex]["xmlId"] == location
    ctrl(window, "Key_Z")
    special.run_now()
    wait_until(lambda: len(status.species_model.rows()) == before
               and status.tree_model.rows()[status.treeIndex]["xmlId"] == location)  # fmt: skip
    assert not any(row["resolved"] for row in status.sightings_model.rows())

    # Ctrl+Del deletes it (Enter confirms); Ctrl+Z brings it back
    shown = len(status.sightings_model.rows())
    ctrl(window, "Key_Delete")
    wait_focus(running, "statusConfirmDelete")
    _shot(running, "status-delete")
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    special.run_now()
    wait_until(lambda: len(status.sightings_model.rows()) == shown - 1
               or len(status.species_model.rows()) == before - 1)  # fmt: skip
    ctrl(window, "Key_Z")
    special.run_now()
    wait_until(lambda: len(status.species_model.rows()) == before
               and len(status.sightings_model.rows()) == shown)  # fmt: skip

    # Enter in the tree shows the location on Locations
    ctrl(window, "Key_R")
    wait_focus(running, "statusTree")
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: running.shell.currentKey == "locations")
    assert running.locations.details["xmlId"] == location


def test_checklist_status_resolved_location(status_running: Running) -> None:
    """Fixing every problem at the location being viewed: it stays, marked Resolved, with its
    species and sightings, through leaving the screen and coming back, until another location
    is chosen."""
    running = status_running
    special = running.special
    status = special.status
    _open_status(running)
    # the location with the fewest problem sightings
    tree = status.tree_model.rows()
    problem_rows = [i for i, row in enumerate(tree) if row["problem"]]
    sizes = {}
    for i in problem_rows:
        assert status.chooseRow(i)
        sizes[i] = sum(row["sightings"] for row in status.species_model.rows())
    row = min(sizes, key=sizes.__getitem__)
    status.chooseRow(row)
    location = tree[row]["xmlId"]
    species = [r["name"] for r in status.species_model.rows()]

    # Uncertain ID for each sighting there
    for index in range(len(species)):
        status.selectSpecies(index)
        for sighting in [r["sightingId"] for r in status.sightings_model.rows()]:
            status.selectSighting(sighting)
            values = dict(status.sighting)
            values["status"] = "idUncertain"
            assert status.saveSighting(sighting, values)
            special.run_now()
    tree = status.tree_model.rows()
    assert tree[status.treeIndex]["xmlId"] == location and tree[status.treeIndex]["resolved"]
    assert status.locationResolved and status.hasTree
    assert [r["name"] for r in status.species_model.rows()] == species
    assert all(r["resolved"] and r["sightings"] == 0 for r in status.species_model.rows())
    assert all(r["resolved"] for r in status.sightings_model.rows())
    assert not status.hasAlternatives and status.changeScope == ""
    _shot(running, "status-resolved")

    # away to Home and back: still there
    ctrl(running.window, "Key_1")
    wait_until(lambda: running.shell.currentKey != "special")
    _open_status(running)
    assert status.locationResolved
    assert status.tree_model.rows()[status.treeIndex]["xmlId"] == location

    # another location: the resolved one leaves the tree
    other = next(i for i, r in enumerate(tree) if r["problem"])
    assert status.chooseRow(other)
    assert not status.locationResolved
    assert not any(r["resolved"] for r in status.tree_model.rows())
    assert location not in {r["xmlId"] for r in status.tree_model.rows() if r["problem"]}


@pytest.fixture
def queries_running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "queries.pipit"
    import_bsxm(FIXTURES / "bsxm" / "queries.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_splits_and_lumps(queries_running: Running) -> None:
    from PySide6.QtCore import Qt

    running = queries_running
    window = running.window
    special = running.special
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_3", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "splits")
    special.run_now()
    # AviList (the list's display taxonomy): its two versions, the first chosen
    assert [v[0] for v in special.splits.versions] == ["vs-clements-2026", "avilist-2025"]
    recorded = FIXTURES / "oracle" / "splits" / "everything_avilist.jsonl"
    expected = [json.loads(line) for line in recorded.read_text().splitlines()]
    first = expected[0]
    assert special.splits.totals.startswith(f"Gained: {first['knownSplitCount']} ")
    rows = special.splits.rows_model.rows()
    sections = ("splits", "possibleSplits", "lumps", "possibleLumps", "possibleLumpOrSplit")
    assert sum(1 for row in rows if not row["heading"]) == sum(len(first[k]) for k in sections)
    special.splits.setVersion("avilist-2025")
    special.run_now()
    second = expected[1]
    assert special.splits.totals.startswith(f"Gained: {second['knownSplitCount']} ")
    assert special.splits.error == ""


def test_year_comparison(queries_running: Running) -> None:
    import gzip

    from PySide6.QtCore import Qt

    running = queries_running
    window = running.window
    special = running.special
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_4", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "years")
    special.run_now()
    recorded = FIXTURES / "oracle" / "years" / "everything_avilist.json.gz"
    expected = json.loads(gzip.decompress(recorded.read_bytes()))
    span = list(range(expected["firstYear"], expected["lastYear"] + 1))
    assert special.years.span == span
    assert special.years.speciesPerYear == expected["counts"]["WHOLE_YEAR"]
    assert special.years.rowCount == len(expected["species"])
    # Most sightings first (ties in taxonomic order)
    most = max(s["totalSightings"] for s in expected["species"])
    assert special.years.rows_model.rows()[0]["total"] == most

    # A year: new and missing species in it
    year = span[-1]
    special.years.selectYear(year)
    special.years.setFilter("NEW")
    assert special.years.rowCount == sum(
        1 for s in expected["species"] if s["firstYearEver"] == year
    )
    special.years.setFilter("MISSING")
    missing = [s for s in expected["species"]
               if not any(row[0] == year for row in s["WHOLE_YEAR"])
               and not s["taxon"].startswith(("SP:", "HYBRID:"))]  # fmt: skip
    assert special.years.rowCount == len(missing)
    assert special.years.cellText(0, len(span) - 1).endswith(f"not seen in {year}")

    # A range of years: counted again
    assert special.years.setRange("2000", "2010")
    special.run_now()
    assert special.years.span == list(range(2000, 2011))
    assert not special.years.setRange("2010", "2000")


def test_year_comparison_spreadsheet(queries_running: Running, tmp_path: Path) -> None:
    """Ctrl+E: whether to split each year (remembered), then where to save (the file chooser
    is skipped here: its result goes to ``saveSpreadsheet``); the .xlsx is Scythebill's."""
    import importlib.util

    from PySide6.QtCore import Qt, QUrl

    from pipit.output.export_jobs import ExportKind

    running = queries_running
    window = running.window
    special = running.special
    reports = running.reports
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_4", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "years")
    special.run_now()
    assert special.years.hasResult
    ctrl(window, "Key_E")
    wait_focus(running, "yearsSplitSpreadsheet")
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        window.grabWindow().save(str(Path(shots) / "years-spreadsheet-dialog.png"))
    key(window, "Key_Escape")
    assert special.years.spreadsheetFileName() == "year-comparison.xlsx"
    assert not special.years.splitSpreadsheet

    special.years.saveSpreadsheet(True, QUrl.fromLocalFile(str(tmp_path / "years")))
    wait_until(lambda: reports.exports.last(ExportKind.YEARS) is not None, timeout=60)
    path = reports.exports.last(ExportKind.YEARS)
    assert path == tmp_path / "years.xlsx"
    assert special.years.splitSpreadsheet
    assert running.app.settings.years_split_spreadsheet
    assert not special.years.savingSpreadsheet

    summarize = Path(__file__).parents[2] / "tools" / "oracle" / "summarize_xlsx.py"
    spec = importlib.util.spec_from_file_location("summarize_xlsx", summarize)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    got = module.summary("everything_avilist.split", path.read_bytes(), styles=True)
    recorded = FIXTURES / "oracle" / "years" / "sheets.jsonl"
    want = next(json.loads(line) for line in recorded.read_text().splitlines()
                if json.loads(line)["name"] == "everything_avilist.split")  # fmt: skip
    assert (got["rows"], got["sha256"]) == (want["rows"], want["sha256"])


def _settle(item: Any) -> None:
    """Wait for an item's first layout to settle (its width and place in the window)."""
    from PySide6.QtCore import QPointF

    def geometry() -> tuple[float, float]:
        return item.property("width"), item.mapToScene(QPointF(0, 0)).x()

    wait_until(lambda: item.property("width") > 0)
    for _ in range(100):
        previous = geometry()
        wait_for_frame(item.window())
        if geometry() == previous:
            return
    raise AssertionError("the layout never settled")


def test_year_lists(queries_running: Running) -> None:
    """The strip: year lists by default (each year's species by day of the year), or species
    per year, remembered; the line under the pointer is described, and clicking it chooses
    its year."""
    import gzip
    from datetime import date

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    running = queries_running
    window = running.window
    special = running.special
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_4", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "years")
    special.years.today = lambda: date(2024, 6, 30)
    special.run_now()
    expected = json.loads(gzip.decompress(
        (FIXTURES / "oracle" / "years" / "everything_avilist.json.gz").read_bytes()))  # fmt: skip
    assert special.years.stripMode == "YEAR_LISTS"
    lines = special.years.yearLines
    assert [line["year"] for line in lines] == special.years.span
    assert [line["count"] for line in lines] == [len(d) for d in expected["firstSeenDays"]]
    # The current year (2024 here) stops at today, but not before its last first sighting
    last = max(date(2024, 6, 30).timetuple().tm_yday, expected["firstSeenDays"][-1][-1])
    assert lines[-1]["points"][-1][0] == pytest.approx((last - 1) / 365)
    assert lines[-2]["points"][-1][0] == 1.0
    top, step = special.years.yearListsScale
    assert top >= max(line["count"] for line in lines) and top % step == 0
    chosen = lines[-2]
    assert special.years.lineText(chosen["year"], 1.0).startswith(
        f"{chosen['year']}: {chosen['count']} species ({chosen['count']} by 31 Dec)"
    )

    # Clicking the line with the most species, near the year's end, chooses its year
    chart = _item(running, "yearListsChart")
    _settle(chart)
    counts = [line["count"] for line in lines[:-1]]
    best = lines[counts.index(max(counts))]
    assert counts.count(max(counts)) == 1
    plot_top, plot_bottom = chart.property("plotTop"), chart.property("plotBottom")
    y = plot_bottom - round((plot_bottom - plot_top) * best["count"] / top)
    where = chart.mapToScene(QPointF(chart.property("plotRight") - 2, y)).toPoint()
    QTest.mouseMove(window, where)
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, where)
    wait_until(lambda: special.years.selectedYear == best["year"])
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        window.grabWindow().save(str(Path(shots) / "year-lists.png"))

    special.years.setStripMode("SPECIES_PER_YEAR")
    assert special.years.stripMode == "SPECIES_PER_YEAR"
    assert running.app.settings.years_strip_mode == "SPECIES_PER_YEAR"
    assert not chart.property("visible")
    assert not _item(running, "yearsLineText").property("visible")
    if shots:
        window.grabWindow().save(str(Path(shots) / "species-per-year.png"))
    special.years.setStripMode("nonsense")
    assert special.years.stripMode == "SPECIES_PER_YEAR"


def test_year_comparison_detail(queries_running: Running) -> None:
    """The species detail pane: the first row's species until another is chosen (by click,
    or Up and Down); all years with the record dates, then each year, newest first."""
    from PySide6.QtCore import Qt

    running = queries_running
    window = running.window
    special = running.special
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_4", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "years")
    special.run_now()
    years = special.years
    rows = years.rows_model.rows()
    assert years.selectedRow == 0
    detail = years.detail
    assert detail["name"] == rows[0]["name"]
    assert [row["year"] for row in detail["years"]] == list(reversed(years.span))
    assert detail["ticks"] and detail["summary"].endswith(f"{rows[0]['total']:,} sightings")
    assert _item(running, "yearsDetailName").property("text") == rows[0]["name"]

    _item(running, "yearsReport").forceActiveFocus()
    key(window, "Key_Down")
    wait_until(lambda: years.selectedRow == 1)
    assert years.detail["name"] == rows[1]["name"]
    key(window, "Key_Up")
    key(window, "Key_Up")
    wait_until(lambda: years.selectedRow == 0)
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        window.grabWindow().save(str(Path(shots) / "years-detail.png"))

    # A filter keeps the species if it's still listed, else shows the first
    chosen = years.span[-1]
    years.selectYear(chosen)
    years.setFilter("NEW")
    assert years.rowCount == 0 or years.detail["name"] == years.rows_model.rows()[0]["name"]
    years.setFilter("ALL")
    years.selectYear(0)


def test_year_comparison_places(queries_running: Running) -> None:
    """The suggested places (``PatchSuggestions``): shown while the report covers somewhere
    broad or one of them; choosing one points the Reports query at it; they can be
    dismissed for good."""
    from PySide6.QtCore import Qt

    running = queries_running
    window = running.window
    special = running.special
    reports = running.reports
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_4", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "years")
    special.run_now()
    expected = json.loads((FIXTURES / "oracle" / "patches" / "queries.json").read_text())
    places = special.years.placeSuggestions
    assert [place["id"] for place in places] == expected["suggestions"]
    assert not any(place["current"] for place in places)
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        from PySide6.QtTest import QTest

        QTest.qWait(300)  # the canvases paint on the next frames
        window.grabWindow().save(str(Path(shots) / "years-places.png"))

    # Choosing one: the query's place row is "in" it, and the suggestions stay, that one
    # current
    chosen = places[0]["id"]
    special.years.comparePlace(chosen)
    assert json.loads(reports.query_json())["fields"][0]["value"] == {"type": "IN", "id": chosen}
    special.run_now()
    assert [p["current"] for p in special.years.placeSuggestions] == [
        p["id"] == chosen for p in places]  # fmt: skip

    # A place that isn't broad and isn't suggested: none
    reports.setRowValue(0, "id", "wa")
    special.run_now()
    assert special.years.placeSuggestions == []

    reports.resetQuery()
    special.run_now()
    assert special.years.placeSuggestions
    special.years.hidePlaceSuggestions()
    assert special.years.placeSuggestions == []
    assert running.app.settings.years_hide_place_suggestions
    special.run_now()
    assert special.years.placeSuggestions == []


def _check_lifers_only(timeline: Any, rows: list[dict[str, Any]]) -> None:
    """Lifers only (Scythebill 32d5a51d3): the list keeps every period; one with no lifers
    says so in place of its species."""
    timeline.setLifersOnly(True)
    assert timeline.rows_model.rows() == rows
    timeline.setMode("DAYS")
    days = timeline._shown
    quiet = next(i for i, p in enumerate(days) if p is not None and p.lifers == 0)
    timeline.select(quiet)
    assert timeline.noLifersText == f"No lifers on {timeline.selectedLabel}"
    assert timeline._browser.species_model.rows() == []
    timeline.setMode("YEARS")
    years = timeline._shown
    lively = next(i for i, p in enumerate(years) if p is not None and p.lifers > 0)
    timeline.select(lively)
    assert timeline.noLifersText == ""
    assert timeline._browser.species_model.rows()
    quiet_years = [i for i, p in enumerate(years) if p is not None and p.lifers == 0]
    if quiet_years:
        timeline.select(quiet_years[0])
        assert timeline.noLifersText == f"No lifers in {timeline.selectedLabel}"
    timeline.setLifersOnly(False)
    assert timeline.noLifersText == ""


def test_timeline(queries_running: Running) -> None:
    import gzip

    from PySide6.QtCore import Qt

    running = queries_running
    window = running.window
    special = running.special
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_5", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "timeline")
    special.run_now()
    recorded = FIXTURES / "oracle" / "timeline" / "everything_avilist.json.gz"
    expected = json.loads(gzip.decompress(recorded.read_bytes()))
    assert special.timeline.summary.startswith(f"Life list: {expected['lifeListTotal']:,} species")
    drawn = special.timeline.chart({"width": 800, "height": 180, "gridline": 40})
    assert drawn["line"][-1][1] == expected["lifeListTotal"]
    assert drawn["end"][1] == expected["lifeListTotal"]
    assert len(drawn["milestones"]) == len(expected["milestones"])
    assert len(drawn["bars"]) == len(expected["years"])  # every year, as a bar
    # Years, most species first
    rows = special.timeline.rows_model.rows()
    assert len(rows) == len(expected["years"])
    assert rows[0]["count"] == max(len(year[1]) for year in expected["years"])
    # Days, newest first; Ctrl+R into them and a day's species, lifers first
    special.timeline.setMode("DAYS")
    special.timeline.setSort("NEWEST_FIRST")
    assert len(special.timeline.rows_model.rows()) == len(expected["days"])
    ctrl(window, "Key_R")
    wait_until(lambda: special.timeline.selected == 0)
    newest = expected["days"][-1]
    species = special.timeline._browser.species_model.rows()
    assert len(species) == len(newest[1])
    assert sum(1 for row in species if row["lifer"]) == newest[3]
    # Years newest first: decades between them
    special.timeline.setMode("YEARS")
    rows = special.timeline.rows_model.rows()
    assert rows[0]["heading"] and rows[0]["label"].endswith("new")
    _check_lifers_only(special.timeline, rows)


def test_timeline_bars_show_their_own_row(queries_running: Running) -> None:
    """A reused row shows its own period's fill at once (#69): a jump to the far end of the
    days reuses rows."""
    from PySide6.QtCore import Qt

    running = queries_running
    window = running.window
    timeline = running.special.timeline
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_5", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: running.special.report == "timeline")
    running.special.run_now()
    wait_until(lambda: not _wrong_bars(running, "timelinePeriods"))

    timeline.setMode("DAYS")
    wait_until(lambda: not _wrong_bars(running, "timelinePeriods"))
    timeline.select(timeline.rows_model.rowCount() - 1)
    assert _wrong_bars(running, "timelinePeriods") == []


def test_timeline_zoom_and_pointing(queries_running: Running) -> None:
    """The chart (``TimelineChart``): zoomed, the list keeps to the zoomed span; pointing
    says the day, the life list, the year and the latest lifers; clicking a milestone
    chooses its day."""
    from datetime import date

    from PySide6.QtCore import Qt

    running = queries_running
    window = running.window
    special = running.special
    timeline = special.timeline
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_5", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "timeline")
    special.run_now()
    found = timeline._timeline
    years = len(found.years)
    assert not timeline.zoomed
    assert timeline.viewText == "Drag across the chart to zoom in"

    # Zoomed to a stretch of the middle: fewer years listed, and the header says the span
    timeline.zoomTo(0.4, 0.6)
    assert timeline.zoomed
    assert timeline.viewText.startswith("Showing ")
    listed = [row for row in timeline.rows_model.rows() if not row["heading"]]
    assert 0 < len(listed) < years
    view = timeline._view
    for period in timeline._shown:
        assert period is not None and view.overlaps(period)
    drawn = timeline.chart({"width": 800, "height": 180, "gridline": 40})
    assert drawn["days"] == view.days
    # Pointing: the day, the life list then, the year, the latest lifers
    text = timeline.pointText(0.5, 0.01, 0)
    lines = text.split("\n")
    middle = date.fromordinal(view.start + view.days // 2)
    assert lines[1] == f"Life list: {found.life_list_on(middle):,}"
    assert any(line.startswith(f"{middle.year}: ") and line.endswith(" new") for line in lines)
    assert "Latest lifers:" in lines
    timeline.resetZoom()
    assert not timeline.zoomed
    assert len([r for r in timeline.rows_model.rows() if not r["heading"]]) == years

    # Clicking a milestone: its day, in the days list
    milestone = found.milestones()[0]
    timeline.clickAt(0.0, 0.01, milestone.number)
    assert timeline.mode == "DAYS"
    chosen = timeline._shown[timeline.selected]
    assert chosen is not None and chosen.first_day == milestone.lifer.day
    assert f"Species #{milestone.number:,}: " in timeline.pointText(0.0, 0.01, milestone.number)


def test_timeline_drag_to_zoom(queries_running: Running) -> None:
    """By mouse: a drag across the chart zooms; Esc zooms out."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    running = queries_running
    window = running.window
    special = running.special
    timeline = special.timeline
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_5", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "timeline")
    special.run_now()
    chart = _item(running, "lifeChart")
    wait_until(lambda: chart.width() > 0)
    y = chart.height() / 2
    left = chart.property("plotLeft")
    width = chart.property("plotWidth")
    start = chart.mapToScene(QPointF(left + width * 0.2, y)).toPoint()
    end = chart.mapToScene(QPointF(left + width * 0.5, y)).toPoint()
    QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    for step in range(1, 11):
        QTest.mouseMove(window, start + (end - start) * step / 10)
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    wait_until(lambda: timeline.zoomed)
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        timeline.setMode("YEARS")
        QTest.mouseMove(window, chart.mapToScene(QPointF(left + width * 0.6, y)).toPoint())
        QTest.qWait(300)
        window.grabWindow().save(str(Path(shots) / "timeline-zoomed.png"))
    key(window, "Key_Escape")
    wait_until(lambda: not timeline.zoomed)
    if shots:
        QTest.qWait(300)
        window.grabWindow().save(str(Path(shots) / "timeline.png"))


def test_timeline_species_browser(queries_running: Running) -> None:
    """The chosen year's species with their sightings there, its visits (which open in Enter
    sightings) and its trips, as Scythebill's species browser lists them."""
    from PySide6.QtCore import Qt

    running = queries_running
    window = running.window
    special = running.special
    timeline = special.timeline
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_5", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "timeline")
    special.run_now()
    timeline.select(0)  # the year with the most species
    period = timeline._shown[0]
    assert period is not None
    species = timeline._browser.species_model.rows()
    assert len(species) == period.count
    assert sum(1 for row in species if row["lifer"]) == period.lifers
    assert sum(row["sightings"] for row in species) == len(timeline._period_sightings())
    assert species[0]["lifer"] or period.lifers == 0  # lifers first

    timeline._browser.selectSpecies(0)
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        from PySide6.QtTest import QTest

        QTest.qWait(300)
        window.grabWindow().save(str(Path(shots) / "timeline-species.png"))
        _item(running, "periodTab_visits").setProperty("checked", True)
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         _item(running, "periodTab_visits").mapToScene(
                             _item(running, "periodTab_visits").boundingRect().center()
                         ).toPoint())  # fmt: skip
        QTest.qWait(300)
        window.grabWindow().save(str(Path(shots) / "timeline-visits.png"))
    sightings = timeline._browser.sightings_model.rows()
    assert len(sightings) == species[0]["sightings"]
    assert all(str(period.when.year) in row["date"] for row in sightings)

    visits = timeline._browser.visits_model.rows()
    assert visits
    assert all(str(period.when.year) in row["date"] for row in visits)
    keys = {(row["placeId"], row["dateRaw"], row["start"]) for row in visits}
    assert len(keys) == len(visits)
    for trip in timeline._browser.trips.rows_model.rows():
        assert trip["xmlId"] in timeline.shown_context.query_list.trips

    # Lifers only: only the sightings that made each lifer
    timeline.setLifersOnly(True)
    timeline.select(next(i for i, p in enumerate(timeline._shown) if p is not None and p.lifers))
    period = timeline._shown[timeline.selected]
    rows = timeline._browser.species_model.rows()
    assert rows and all(row["lifer"] for row in rows)
    assert all(row["sightings"] == 1 for row in rows) or len(rows) == period.lifers
    timeline.setLifersOnly(False)

    # A visit opens in Enter sightings
    timeline.select(0)
    first = timeline._browser.visitKey(0)
    assert first["placeId"] == timeline._browser.visits_model.rows()[0]["placeId"]
    assert running.entry.openVisit(first["placeId"], first["dateRaw"], first["start"])


@pytest.fixture
def ticks_running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "ticks.pipit"
    import_bsxm(FIXTURES / "bsxm" / "ticks.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_total_ticks(ticks_running: Running) -> None:
    import gzip

    from PySide6.QtCore import Qt

    running = ticks_running
    window = running.window
    special = running.special
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_6", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "ticks")
    special.run_now()
    recorded = FIXTURES / "oracle" / "ticks" / "places_avilist.json.gz"
    expected = json.loads(gzip.decompress(recorded.read_bytes()))
    # Countries: Scythebill's total, and its places in its order
    countries = expected["COUNTRY"]
    assert special.ticks.total == f"{countries['total']:,}"
    rows = special.ticks.rows_model.rows()
    assert [row["count"] for row in rows] == [count for _key, count in countries["places"]]
    assert rows[0]["name"] == "Costa Rica"
    assert special.ticks.summary == f"{len(countries['species'])} species in {len(rows)} countries"
    # Ctrl+M shows the list (the map comes first); Ctrl+R into it: the first place's species
    ctrl(window, "Key_M")
    ctrl(window, "Key_R")
    wait_until(lambda: special.ticks.selected == 0)
    assert special.ticks.selectedName == "Costa Rica"
    assert len(special.ticks._browser.species_model.rows()) == countries["places"][0][1]
    key(window, "Key_Down", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: special.ticks.selected == 1)
    # Ctrl+G: countries with offshore regions separate (Scythebill's), then states, with the
    # places Scythebill creates while counting named
    ctrl(window, "Key_G")
    wait_until(lambda: special.ticks.kind == "COUNTRY_OFFSHORE_SEPARATE")
    special.run_now()
    separate = expected["COUNTRY_OFFSHORE_SEPARATE"]
    assert special.ticks.total == f"{separate['total']:,}"
    assert len(special.ticks.rows_model.rows()) == len(separate["places"])
    assert "Svalbard" in special.ticks.explanation
    ctrl(window, "Key_G")
    wait_until(lambda: special.ticks.kind == "STATE")
    special.run_now()
    states = expected["STATE"]
    assert special.ticks.total == f"{states['total']:,}"
    names = [row["name"] for row in special.ticks.rows_model.rows()]
    assert len(names) == len(states["places"])
    assert "Washington, United States" in names
    assert any(name.startswith("Tasmania") for name in names)
    special.ticks.setKind("COUNTY")
    special.run_now()
    assert special.ticks.total == f"{expected['COUNTY']['total']:,}"


def test_total_ticks_bars_show_their_own_row(ticks_running: Running) -> None:
    """A reused row shows its own place's fill at once (#69). In a full-height window the jump
    to the last of the fixture's 19 countries stays inside the rows the list keeps beyond its
    edges, so a shorter window makes it reuse rows."""
    from PySide6.QtCore import Qt

    running = ticks_running
    window = running.window
    ticks = running.special.ticks
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_6", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: running.special.report == "ticks")
    running.special.run_now()
    ctrl(window, "Key_M")  # the list (the map comes first)
    view = _item(running, "ticksPlaces")
    wait_until(view.isVisible)
    wait_for_frame(window)  # visible before it's laid out (#179)
    full = view.height()
    window.resize(window.width(), 520)
    wait_until(lambda: view.height() < full / 2)
    wait_until(lambda: not _wrong_bars(running, "ticksPlaces"))

    ticks.select(ticks.rows_model.rowCount() - 1)
    assert _wrong_bars(running, "ticksPlaces") == []


def test_total_ticks_spreadsheet(ticks_running: Running, tmp_path: Path) -> None:
    """Save as spreadsheet (the file chooser is skipped here: its result goes to
    ``saveSpreadsheet``): Scythebill's file name, and its .xlsx."""
    import importlib.util

    from PySide6.QtCore import Qt, QUrl

    from pipit.output.export_jobs import ExportKind

    running = ticks_running
    window = running.window
    special = running.special
    reports = running.reports
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_6", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "ticks")
    special.run_now()
    assert special.ticks.hasTicks
    assert _item(running, "ticksSaveSpreadsheet").property("enabled")
    assert special.ticks.spreadsheetFileName() == "country-ticks.xlsx"

    special.ticks.saveSpreadsheet(QUrl.fromLocalFile(str(tmp_path / "ticks")))
    wait_until(lambda: reports.exports.last(ExportKind.TICKS) is not None, timeout=60)
    path = reports.exports.last(ExportKind.TICKS)
    assert path == tmp_path / "ticks.xlsx"
    assert not special.ticks.savingSpreadsheet

    summarize = Path(__file__).parents[2] / "tools" / "oracle" / "summarize_xlsx.py"
    spec = importlib.util.spec_from_file_location("summarize_xlsx", summarize)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    got = module.summary("places_avilist.COUNTRY", path.read_bytes(), styles=True)
    recorded = FIXTURES / "oracle" / "ticks" / "sheets.jsonl"
    want = next(json.loads(line) for line in recorded.read_text().splitlines()
                if json.loads(line)["name"] == "places_avilist.COUNTRY")  # fmt: skip
    assert (got["rows"], got["sha256"]) == (want["rows"], want["sha256"])


def test_total_ticks_remembered(ticks_running: Running) -> None:
    """Ctrl+S remembers the query and kind as a saved report, as Scythebill persists it
    ("STATE/" + the query); loading it from Reports' saved list comes back to total ticks,
    counting by states."""
    from PySide6.QtCore import Qt

    from pipit.query import stored
    from pipit.storage.stored_query_ops import stored_queries

    running = ticks_running
    window = running.window
    special = running.special
    reports = running.reports
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_6", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "ticks")
    special.ticks.setKind("STATE")
    special.run_now()
    assert special.ticks.rememberName() == "World State/Province Total Ticks"
    ctrl(window, "Key_S")
    wait_focus(running, "ticksRememberName")
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        window.grabWindow().save(str(Path(shots) / "ticks-remember.png"))
    type_text(window, "My states")
    key(window, "Key_Return")
    wait_until(lambda: any(q.name == "My states" for q in
                           stored_queries(running.app.database.connection)))  # fmt: skip
    saved = stored_queries(running.app.database.connection)
    remembered = next(q for q in saved if q.name == "My states")
    assert remembered.type == stored.TOTAL_TICKS
    assert remembered.persisted == "STATE/" + stored.canonicalize_query_json(reports.query_json())
    assert remembered.ticks_type == "STATE"

    # Back to countries; then Reports' saved list opens it in total ticks, by states
    special.ticks.setKind("COUNTRY")
    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    names = [row["name"] for row in reports.saved_model.rows()]
    row = reports.saved_model.rows()[names.index("My states")]
    assert row["kind"] == "Total ticks (State/Province)" and row["loadable"]
    ctrl(window, "Key_L")
    wait_focus(running, "savedReports")
    _item(running, "savedReports").setProperty("currentIndex", names.index("My states"))
    key(window, "Key_Return")
    wait_until(lambda: running.shell.currentKey == "special")
    assert special.report == "ticks"
    assert special.ticks.kind == "STATE"
    assert reports.currentSaved == "My states"


def test_saved_reports_picker(ticks_running: Running) -> None:
    """The Special screen's saved reports: Ctrl+L into them, Enter loads one's query; a total
    ticks one also sets total ticks' kind while total ticks is shown."""
    from PySide6.QtCore import Qt

    running = ticks_running
    window = running.window
    special = running.special
    reports = running.reports
    world = reports.query_json()
    reports.set_query_json('{"fields":[{"type":"DATE","value":{"type":"DURING","from":"2024"}'
                           ',"bool":"ALL"}]}')  # fmt: skip
    assert reports.saveAs("This year")
    reports.set_query_json(world)
    assert reports.saveTicks("States", "STATE")
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_6", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "ticks")
    names = [row["name"] for row in reports.saved_model.rows()]
    ctrl(window, "Key_L")
    wait_focus(running, "specialSavedReports")
    picker = _item(running, "specialSavedReports")
    assert picker.property("currentIndex") == names.index("This year")
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        window.grabWindow().save(str(Path(shots) / "special-saved-reports.png"))
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: reports.currentSaved == "This year")
    assert "2024" in reports.query_json() and special.ticks.kind == "COUNTRY"
    key(window, "Key_Down", Qt.KeyboardModifier.NoModifier)
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: reports.currentSaved == "States")
    assert special.ticks.kind == "STATE"
    assert reports.query_json() == world


def test_total_ticks_browser(ticks_running: Running) -> None:
    """The chosen location's species browser: Right goes into its species, a species'
    sightings are those counted in the location, and its visits are listed (no trips)."""
    from PySide6.QtCore import Qt

    running = ticks_running
    window = running.window
    special = running.special
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_6", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "ticks")
    special.run_now()
    ctrl(window, "Key_M")
    ctrl(window, "Key_R")
    wait_until(lambda: special.ticks.selected == 0)
    browser = special.ticks._browser
    key(window, "Key_Right", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: browser.speciesIndex == 0)
    place = special.ticks._shown[0][0]
    counted = [(s, taxon) for s, taxon, bucket in special.ticks._ticks.sightings if bucket == place]
    species = browser.species_model.rows()
    assert len(species) == len(special.ticks._shown[0][1])
    assert sum(row["sightings"] for row in species) == len(counted)
    first = browser._species[0]
    assert len(browser.sightings_model.rows()) == sum(1 for _s, t in counted if t == first)
    assert browser.visits_model.rows()
    assert browser.trips is None
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        from PySide6.QtTest import QTest

        QTest.qWait(300)
        window.grabWindow().save(str(Path(shots) / "ticks-browser.png"))
    key(window, "Key_Left", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: _item(running, "ticksPlaces").hasActiveFocus())


def test_total_ticks_map(ticks_running: Running) -> None:
    """The map draws the countries, states or counties with Scythebill's counts; a click
    chooses the place, and Ctrl+M shows the list."""
    import gzip

    from PySide6.QtCore import QPointF, Qt

    from pipit.ui.map_view import HAS_COUNT, ZERO, ramp_color
    from pipit_taxonomy.maps.projection import to_world

    running = ticks_running
    window = running.window
    special = running.special
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_6", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "ticks")
    special.run_now()
    expected = json.loads(gzip.decompress(
        (FIXTURES / "oracle" / "ticks" / "places_avilist.json.gz").read_bytes()))  # fmt: skip
    layer = special.ticks.layer
    counts = expected["COUNTRY"]["map"]["counts"]
    by_code = {region.code: region for region in layer.regions}
    assert len(layer.regions) == len(expected["COUNTRY"]["map"]["seeded"])
    for code, count in counts.items():
        assert by_code[code].status == HAS_COUNT
        assert by_code[code].count == count
    assert by_code["EC-W"].group == "EC" and by_code["EC-W"].count == counts["EC"]
    assert by_code["JP"].status == ZERO
    assert (layer.minimumCount, layer.maximumCount) == (min(counts.values()), max(counts.values()))

    the_map = _find_item(window.contentItem(), "ticksMap")
    assert the_map is not None
    # Choosing Ecuador in the list outlines it on the map
    special.ticks.selectCode("EC")
    assert special.ticks.selectedName == "Ecuador"
    assert the_map.property("selectedCode") == "EC"
    # Clicking Costa Rica chooses it
    the_map.showRegion("CR")
    wait_until(lambda: the_map.property("zoom") > 3)
    # San José (the middle of Costa Rica's extent is sea: it reaches Cocos Island)
    x, y = to_world(-84.08, 9.93)
    scale = 2 ** the_map.property("zoom")
    center_x, center_y = the_map._center
    point = QPointF(the_map.width() / 2 + (x - center_x) * scale,
                    the_map.height() / 2 + (y - center_y) * scale)  # fmt: skip
    index = the_map.region_at(point)
    assert index >= 0
    assert layer.regions[index].code == "CR"
    the_map.regionClicked.emit(layer.regions[index].group)
    wait_until(lambda: special.ticks.selectedName == "Costa Rica")
    # Ctrl+M: the list instead
    assert the_map.isVisible()
    ctrl(window, "Key_M")
    wait_until(lambda: not the_map.isVisible())
    # The ramp: its ends at the lowest and highest counts
    stops = [the_map.property("ramp")[0], the_map.property("ramp")[-1]]
    assert ramp_color(stops, 0.0).name() == stops[0].name()
    assert ramp_color(stops, 1.0).name() == stops[-1].name()


def test_total_ticks_map_tiers(ticks_running: Running) -> None:
    """The state map draws the UK as its four countries, and a country without states whole;
    the county map has no data outside the US and the UK."""
    import gzip

    from pipit.ui.map_view import NO_DATA, ZERO

    special = ticks_running.special
    ctrl(ticks_running.window, "Key_7")
    wait_until(lambda: ticks_running.shell.currentKey == "special")
    special.setReport("ticks")
    special.ticks.setKind("STATE")
    special.run_now()
    expected = json.loads(gzip.decompress(
        (FIXTURES / "oracle" / "ticks" / "places_avilist.json.gz").read_bytes()))  # fmt: skip
    by_code = {region.code: region for region in special.ticks.layer.regions}
    assert by_code["US-WA"].count == expected["STATE"]["map"]["counts"]["US-WA"]
    assert "GB-ENG" in by_code and "GB-ENG-LND" not in by_code
    assert by_code["FO"].status == ZERO
    special.ticks.setKind("COUNTY")
    special.run_now()
    by_code = {region.code: region for region in special.ticks.layer.regions}
    assert by_code["US-WA-033"].count == 3
    assert by_code["JP"].status == NO_DATA


def _ticks_in(running: Running, *places: str, kind: str = "COUNTRY") -> Any:
    """Total ticks counted in the locations (of tests/fixtures/bsxm/ticks.bsxm) ``places``."""
    fields = [{"type": "LOCATION", "value": {"type": "IN", "id": place}, "bool": "ANY"}
              for place in places]  # fmt: skip
    running.reports.set_query_json(json.dumps({"booleanOperation": "OR", "fields": fields}))
    if running.shell.currentKey != "special":
        ctrl(running.window, "Key_7")
        wait_until(lambda: running.shell.currentKey == "special")
    running.special.setReport("ticks")
    running.special.ticks.setKind(kind)
    running.special.run_now()
    return running.special.ticks


def _click_region(running: Running, longitude: float, latitude: float) -> str:
    """Click the ticks map there; the code of the region under the pointer."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest

    from pipit_taxonomy.maps.projection import WORLD, to_world

    the_map = _find_item(running.window.contentItem(), "ticksMap")
    wait_for_frame(running.window)
    x, y = to_world(longitude, latitude)
    scale = 2 ** the_map.property("zoom")
    center_x, center_y = the_map._center
    dx = (x - center_x + WORLD / 2) % WORLD - WORLD / 2
    point = QPointF(the_map.width() / 2 + dx * scale,
                    the_map.height() / 2 + (y - center_y) * scale)  # fmt: skip
    assert the_map.contains(point), "the click would miss the map"
    index = the_map.region_at(point)
    assert index >= 0
    scene = the_map.mapToScene(point)
    where = QPoint(round(scene.x()), round(scene.y()))
    QTest.mouseClick(running.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     where)  # fmt: skip
    return str(the_map.mapLayer.regions[index].code)


@pytest.mark.parametrize("kind", ["COUNTRY", "COUNTRY_OFFSHORE_SEPARATE"])
def test_total_ticks_map_part_of_a_country(ticks_running: Running, kind: str) -> None:
    """With California in the query, the country map draws it with the US's count, and the
    rest of the US with none, which can't be chosen."""
    from pipit.ui.map_view import HAS_COUNT, ZERO

    running = ticks_running
    ticks = _ticks_in(running, "_usst_califo", kind=kind)
    by_code = {region.code: region for region in ticks.layer.regions}
    count = ticks.rows_model.rows()[0]["count"]
    assert ticks.rows_model.rowCount() == 1 and count > 0
    assert (by_code["US"].status, by_code["US"].count) == (HAS_COUNT, count)
    rest = by_code["US~out"]
    assert (rest.status, rest.count, rest.group) == (ZERO, 0, "US~out")
    assert by_code["US"].extent[2] < rest.extent[2]
    assert "CA~out" not in by_code and by_code["CA"].count == 0

    assert _click_region(running, -120.0, 37.0) == "US"
    wait_until(lambda: ticks.selectedName == "United States")
    the_map = _find_item(running.window.contentItem(), "ticksMap")
    assert _click_region(running, -98.0, 39.0) == "US~out"  # Kansas
    wait_until(lambda: ticks.selectedName == "")
    # What the pointer shows for it: why there's no count
    the_map._set_hovered(next(i for i, r in enumerate(ticks.layer.regions) if r is rest))
    hover = _find_item(running.window.contentItem(), "ticksMapHoverValue")
    assert hover.property("text") == "Outside the query's locations"
    the_map._set_hovered(-1)
    # The keyboard reaches only what's in the list
    ticks.step(-1, 1)
    ticks.step(ticks.selected, 1)
    assert ticks.selectedCode == "US"


def test_total_ticks_map_western_palearctic(ticks_running: Running) -> None:
    """Russia's European states, and Kazakhstan west of 51°E, apart from the rest of each."""
    ticks = _ticks_in(ticks_running, "***wepale***")
    by_code = {region.code: region for region in ticks.layer.regions}
    for code in ("RU", "KZ", "SA", "TD"):
        assert by_code[f"{code}~out"].count == 0
        assert by_code[code].count == ticks._map.count(code)
    assert by_code["KZ"].extent[2] < by_code["KZ~out"].extent[2]
    assert "FR~out" not in by_code and "CN~out" not in by_code


def test_total_ticks_map_fits_the_query(ticks_running: Running) -> None:
    """Each kind fits the query's locations, even with nothing seen there; 0 comes back to
    them; without locations, the map goes back to the world."""
    from PySide6.QtCore import Qt

    running = ticks_running
    ticks = _ticks_in(running)
    the_map = _find_item(running.window.contentItem(), "ticksMap")
    _settle(the_map)
    wait_until(lambda: the_map.property("zoom") > 0)
    fit = _find_item(running.window.contentItem(), "ticksMapFit")

    def view() -> tuple[Any, float]:
        return the_map._center, the_map.property("zoom")

    world = view()
    assert fit.property("tip") == "The whole world (0)"
    for kind in ("COUNTRY", "COUNTRY_OFFSHORE_SEPARATE", "STATE", "COUNTY"):
        ticks = _ticks_in(running, "_ct_jamaic", kind=kind)
        assert ticks.rows_model.rowCount() == 0  # nothing seen
        jamaica = next(r for r in ticks.layer.regions if r.code.startswith("JM"))
        assert 60 < the_map._center[0] < 80 and the_map.property("zoom") > 5
        assert jamaica.count == 0
    assert fit.property("tip") == "The query's locations (0)"
    fitted = view()
    the_map.forceActiveFocus()
    key(running.window, "Key_Plus")
    key(running.window, "Key_Left")
    assert view() != fitted
    key(running.window, "Key_0", Qt.KeyboardModifier.NoModifier)
    assert view() == fitted
    # The county map fits a state; the others its country
    ticks = _ticks_in(running, "_usst_califo", kind="COUNTY")
    state = view()
    _ticks_in(running, "_usst_califo", kind="STATE")
    assert view()[1] < state[1]
    _ticks_in(running)
    assert view() == world


@pytest.mark.parametrize("kind", ["STATE", "COUNTY"])
def test_total_ticks_map_regions_out_of_scope(ticks_running: Running, kind: str) -> None:
    """With Washington in the query, other countries' regions have no data and can't be chosen;
    by county, another state is one outline. The list has what it had."""
    from pipit.ui.map_view import HAS_COUNT, NO_DATA, ZERO
    from pipit_taxonomy.maps.outlines import LEVELS

    running = ticks_running
    everywhere = _ticks_in(running, kind=kind)
    in_washington = [len(species) for place, species in everywhere._shown
                     if place.key.startswith("US-WA")]  # fmt: skip
    assert everywhere.layer.framed_at is None or not everywhere.layer.framed_at(LEVELS[0])
    assert not any("~out" in region.code for region in everywhere.layer.regions)

    ticks = _ticks_in(running, "_usst_washin", kind=kind)
    by_code = {region.code: region for region in ticks.layer.regions}
    assert [row["count"] for row in ticks.rows_model.rows()] == in_washington
    assert ticks.total == str(sum(in_washington))
    counted = {code: r.count for code, r in by_code.items() if r.status == HAS_COUNT}
    assert sum(counted.values()) == int(ticks.total) and counted
    assert all(code.startswith("US-WA") for code in counted)
    assert len(ticks.layer.framed_at(LEVELS[0])) == 1  # the US, outlined
    outside = [region for code, region in by_code.items() if code.endswith("~out")]
    assert outside and all((r.status, r.count) == (NO_DATA, 0) for r in outside)
    assert "CR" not in by_code and "US-WA~out" not in by_code

    ticks.select(0)
    if kind == "STATE":
        assert by_code["US-TX"].status == ZERO
        assert _click_region(running, -106.0, 52.0) == "CA-SK~out"
    else:
        assert by_code["US-TX~out"].bordered and "US-TX-201" not in by_code
        assert by_code["US-WA-033"].status in (ZERO, HAS_COUNT)
        # The part of Oregon in view: the map fits Washington
        assert _click_region(running, -120.5, 45.0) == "US-OR~out"
    assert ticks.selected == 0  # nothing was chosen, as with any land without data
    ticks.step(0, 1000)  # the keyboard reaches only what's in the list
    assert ticks.selectedCode.startswith("US-WA")


def test_total_ticks_map_never_a_state(ticks_running: Running) -> None:
    """ "Never" a location covers it: its row in the list isn't marked on a map it's out of."""
    fields = [{"type": "LOCATION", "value": {"type": "IN", "id": "_usst_oregon"},
               "bool": "NEVER"}]  # fmt: skip
    running = ticks_running
    ticks = _ticks_in(running, kind="STATE")
    running.reports.set_query_json(json.dumps({"booleanOperation": "AND", "fields": fields}))
    running.special.run_now()
    codes = [place.key for place, _species in ticks._shown if place.coded]
    abroad = next(code for code in codes if not code.startswith("US"))
    ticks.selectCode(abroad)
    assert ticks.selectedCode == abroad
    drawn = {code for r in ticks.layer.regions for code in (r.code, r.group)}
    assert abroad not in drawn and f"{abroad}~out" in drawn


def test_total_ticks_no_county_map(ticks_running: Running) -> None:
    """By county, with nothing in the US or UK in the query, a notice stands in for the map
    until the kind or the query changes. The list still works."""
    from PySide6.QtCore import Qt

    running = ticks_running
    _ticks_in(running, "_ct_cosric", kind="STATE")
    content = running.window.contentItem()
    the_map, notice, legend, zoom = (
        _find_item(content, name)
        for name in ("ticksMap", "ticksNoCountyMap", "ticksMapLegend", "ticksMapZoomIn")
    )

    def shown() -> str:
        assert the_map.isVisible() == legend.isVisible() == zoom.isVisible()
        assert the_map.isVisible() != notice.isVisible()
        return "notice" if notice.isVisible() else "map"

    assert shown() == "map"
    the_map.forceActiveFocus()
    _ticks_in(running, "_ct_cosric", kind="COUNTY")
    assert shown() == "notice"
    ctrl(running.window, "Key_M")  # the list
    assert not the_map.isVisible() and not notice.isVisible()
    ctrl(running.window, "Key_M")
    assert shown() == "notice"

    _ticks_in(running, "_ct_cosric", kind="COUNTRY")
    assert shown() == "map"
    ctrl(running.window, "Key_R")
    zoomed = the_map.property("zoom")
    key(running.window, "Key_Plus", Qt.KeyboardModifier.NoModifier)
    assert the_map.property("zoom") > zoomed  # the keys work on the map again
    _ticks_in(running, "_ct_cosric", kind="COUNTY")
    assert shown() == "notice"
    _ticks_in(running, "_ct_cosric", "_usst_califo", kind="COUNTY")
    assert shown() == "map"
    _ticks_in(running, "_ct_cosric", kind="COUNTY")
    _ticks_in(running, kind="COUNTY")  # no locations
    assert shown() == "map"


@pytest.mark.skipif("PIPIT_SHOTS" not in os.environ, reason="saves screenshots")
def test_total_ticks_map_scope_screenshots(ticks_running: Running) -> None:
    from PySide6.QtTest import QTest

    for name, places in (("california", ["_usst_califo"]), ("washington", ["_usst_washin"]),
                         ("western-palearctic", ["***wepale***"]),
                         ("costa-rica", ["_ct_cosric"]), ("england", ["_scyco_GB-ENG"]),
                         ("world", [])):  # fmt: skip
        for kind in ("COUNTRY", "COUNTRY_OFFSHORE_SEPARATE", "STATE", "COUNTY"):
            _ticks_in(ticks_running, *places, kind=kind)
            QTest.qWait(300)
            _shot(ticks_running, f"ticks-{name}-{kind.lower()}")


def _find_item(item: Any, name: str) -> Any:
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = _find_item(child, name)
        if found is not None:
            return found
    return None


@pytest.fixture
def lifers_running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "checklist_status.pipit"
    import_bsxm(FIXTURES / "bsxm" / "checklist_status.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _lifers_counts(name: str) -> tuple[int, dict[str, int]]:
    """The oracle's total, and what the map shows for each code (``countFor``)."""
    import gzip

    recorded = FIXTURES / "oracle" / "lifers" / f"checklist_status_{name}.json.gz"
    expected = json.loads(gzip.decompress(recorded.read_bytes()))
    counts = {code: count for code, (count, _hash) in expected["regions"].items()}
    counts.update({code: count for code, (count, _hash) in expected["countries"].items()})
    return expected["total"], counts


def test_lifers_map(lifers_running: Running) -> None:
    """The world's countries with Scythebill's counts; a country's states on a double-click,
    and back (Backspace)."""
    from PySide6.QtCore import Qt

    from pipit.ui.map_view import HAS_COUNT, ZERO

    running = lifers_running
    window = running.window
    special = running.special
    lifers = special.lifers
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    key(window, "Key_7", Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: special.report == "lifers")
    special.run_now()
    total, counts = _lifers_counts("world_avilist")
    assert lifers.summary == f"{total:,} possible lifers found"
    layer = lifers.layer
    assert len(layer.regions) == len(running.app.map_geography.regions("country"))
    for region in layer.regions:
        assert region.count == counts.get(region.code, 0), region.code
        assert region.status == (HAS_COUNT if region.count else ZERO)
    assert layer.fit == ()  # the whole world

    # The United States' states, fitted without Alaska and Hawaii; Backspace goes back
    the_map = _find_item(window.contentItem(), "lifersMap")
    assert the_map is not None
    the_map.regionDoubleClicked.emit("US")
    wait_until(lambda: lifers.country == "US")
    assert lifers.countryName == "United States"
    by_code = {region.code: region for region in layer.regions}
    assert by_code["US-CA"].count == counts["US-CA"]
    assert "US-AK" in by_code and "US-AK" not in layer.fit and "US-CA" in layer.fit
    assert lifers.selectedTitle == f"United States: {counts['US']:,} possible lifers"
    the_map.forceActiveFocus()
    key(window, "Key_Backspace", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: lifers.country == "")
    # Malaysia: the peninsula's states are one region
    lifers.drill("MY")
    by_code = {region.code: region for region in layer.regions}
    assert by_code["MY-01"].group == "MY-PEN" and by_code["MY-01"].count == counts["MY-PEN"]
    assert by_code["MY-01"].name == "Peninsular Malaysia"
    lifers.back()
    assert lifers.selectedCode == "MY"


def _lifers_us(running: Running) -> tuple[Any, Any]:
    """The lifers map open on the United States' states: the report and the map."""
    ctrl(running.window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    running.special.setReport("lifers")
    running.special.run_now()
    lifers = running.special.lifers
    lifers.drill("US")
    assert lifers.country == "US"
    the_map = _find_item(running.window.contentItem(), "lifersMap")
    # Laid out: a map's full height, not the first pass's
    wait_until(lambda: the_map.isVisible() and the_map.height() > 300
               and the_map.property("zoom") > 0)  # fmt: skip
    return lifers, the_map


def _insets(the_map: Any) -> dict[str, Any]:
    from PySide6.QtCore import QRectF

    return {box["label"]: QRectF(box["x"], box["y"], box["width"], box["height"])
            for box in the_map.property("insets")}  # fmt: skip


def _click_inset(running: Running, the_map: Any, label: str, code: str) -> None:
    """Point at the middle of ``code``'s land in its inset box, then click it."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    box = _insets(the_map)[label]
    codes = [region.code for region in the_map.mapLayer.regions]
    found = [QPointF(box.x() + x, box.y() + y)
             for y in range(int(box.height())) for x in range(int(box.width()))
             if the_map.region_at(QPointF(box.x() + x, box.y() + y))
             == codes.index(code)]  # fmt: skip
    where = the_map.mapToScene(found[len(found) // 2]).toPoint()
    QTest.mouseMove(running.window, where)
    wait_until(lambda: the_map.property("hoveredCode") == code)
    QTest.mouseClick(running.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     where)  # fmt: skip


def test_lifers_us_insets(lifers_running: Running) -> None:
    """Alaska and Hawaii in boxes at the bottom left of the United States' states: chosen by
    a click there, from the list and by Ctrl+F, staying put as the map moves; no boxes on the
    world or another country."""
    from PySide6.QtCore import Qt

    running = lifers_running
    window = running.window
    lifers, the_map = _lifers_us(running)
    boxes = _insets(the_map)
    assert list(boxes) == ["AK", "HI"]
    assert boxes["AK"].right() < boxes["HI"].left()
    # Alaska across the date line: its own shape, not a strip the world wide
    assert 1.0 < boxes["AK"].width() / boxes["AK"].height() < 2.0

    _total, counts = _lifers_counts("world_avilist")
    for label, code, name in (("AK", "US-AK", "Alaska"), ("HI", "US-HI", "Hawaii")):
        lifers.select("US-CA")
        _click_inset(running, the_map, label, code)
        wait_until(lambda code=code: lifers.selectedCode == code)  # type: ignore[misc]
        assert the_map.property("selectedCode") == code
        assert lifers.selectedTitle == f"{name}: {counts[code]:,} possible lifers"
        assert the_map.property("hoveredName") == name
        assert the_map.property("hoveredCount") == counts[code]

    # Pan and zoom by keyboard: the boxes stay, and still work
    the_map.forceActiveFocus()
    for name in ("Key_Plus", "Key_Left", "Key_Down"):
        key(window, name, Qt.KeyboardModifier.NoModifier)
    assert _insets(the_map) == boxes
    _click_inset(running, the_map, "AK", "US-AK")
    wait_until(lambda: lifers.selectedCode == "US-AK")

    # From the list
    ctrl(window, "Key_M")
    rows = [row["code"] for row in lifers.places_model.rows()]
    for code in ("US-HI", "US-AK"):
        lifers.selectIndex(rows.index(code))
        assert lifers.selectedCode == code == the_map.property("selectedCode")
    ctrl(window, "Key_M")

    lifers.back()
    assert _insets(the_map) == {}
    lifers.drill("CA")
    assert lifers.country == "CA" and _insets(the_map) == {}

    # By Ctrl+F, from another country and from the United States
    for text, code in (("Alask", "US-AK"), ("Hawai", "US-HI")):
        ctrl(window, "Key_F")
        wait_focus(running, "lifersFind")
        type_text(window, text)
        wait_until(lambda: lifers.found_model.rowCount() > 0)
        key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
        wait_until(lambda code=code: lifers.selectedCode == code)  # type: ignore[misc]
        assert lifers.country == "US" and the_map.property("selectedCode") == code
        assert _insets(the_map) == boxes


@pytest.mark.parametrize("size", [(1024, 640), (1280, 800), (1920, 1080)])
def test_lifers_us_insets_clear_of_the_controls(
    lifers_running: Running, size: tuple[int, int]
) -> None:
    """The boxes, the legend and the zoom buttons never overlap, at the smallest window too."""
    from PySide6.QtCore import QRectF

    running = lifers_running
    running.window.resize(*size)
    wait_until(lambda: running.window.contentItem().size().toTuple() == size)
    lifers, the_map = _lifers_us(running)
    lifers.select("US-AK")
    wait_for_frame(running.window)
    _shot(running, f"lifers-us-{size[0]}x{size[1]}")

    def area(name: str) -> QRectF:
        item = _find_item(running.window.contentItem(), name)
        return item.mapRectToItem(the_map, QRectF(0, 0, item.width(), item.height()))

    boxes = list(_insets(the_map).values())
    assert len(boxes) == 2
    for other in (area("lifersMapLegend"), area("lifersMapZoom")):
        assert not other.isEmpty()
        assert not any(box.intersects(other) for box in boxes)
    # Whole, though the map runs past the smallest window's edge
    legend = _find_item(running.window.contentItem(), "lifersMapLegend")
    assert legend.mapRectToScene(QRectF(0, 0, legend.width(), 1)).right() <= size[0]
    assert not area("lifersMapLegend").intersects(area("lifersMapZoom"))


def _into_lifers_species(running: Running, code: str) -> Any:
    """The lifers map's list (Ctrl+M), ``code`` chosen, then Right into its species."""
    from PySide6.QtCore import Qt

    special = running.special
    ctrl(running.window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    special.setReport("lifers")
    special.run_now()
    special.lifers.select(code)
    ctrl(running.window, "Key_M")
    ctrl(running.window, "Key_R")
    wait_until(lambda: special.lifers.selectedCode == code)
    key(running.window, "Key_Right", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "lifersSpecies")
    return _item(running, "lifersSpecies")


def test_lifers_species_info(lifers_running: Running) -> None:
    """The species info pop-up: Right from the list of places into its species, I shows the
    chosen species' description (Scythebill's, as tests/output checks it), Down follows,
    "more" shows a long range in full, Ctrl+C copies it, Esc hides it."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    from pipit.output.species_info import SpeciesDescriber
    from pipit.special.range_map import has_range_map

    running = lifers_running
    window = running.window
    lifers = running.special.lifers
    species_list = _into_lifers_species(running, "CO")
    rows = lifers.species_model.rows()
    first = species_list.property("currentIndex")
    assert first >= 0 and rows[first]["taxonId"]  # a species, not a family heading
    key(window, "Key_I", Qt.KeyboardModifier.NoModifier)

    def shown_popup() -> Any:  # a pop-up sits in the window's overlay, not its content
        found = _find_item(window.contentItem(), "speciesInfoText")
        return found if found is not None and found.isVisible() else None

    wait_until(lambda: shown_popup() is not None)
    popup = shown_popup()
    birds = running.app.taxa["avilist"]
    describer = SpeciesDescriber(birds.base, birds.display)
    taxon = birds.display[rows[first]["taxonId"]]
    headings = any(row["heading"] for row in rows)
    range_map = has_range_map(lifers.checklists(), lifers._taxonomy, lifers._species_at(first))
    want = describer.describe(taxon, include_family=not headings, range_map=range_map)
    assert lifers.descriptionText(first) == want.plain_text
    assert popup.property("text") == lifers.description(first)
    assert (taxon.common_name or taxon.name) in want.plain_text
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        from PySide6.QtTest import QTest

        QTest.qWait(300)
        window.grabWindow().save(str(Path(shots) / "lifers-species-info.png"))

    # Down follows; Ctrl+C copies the description; "more" and back; Esc hides it
    key(window, "Key_Down", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: species_list.property("currentIndex") != first)
    second = species_list.property("currentIndex")
    if lifers.describable(second):
        wait_until(lambda: popup.property("text") == lifers.description(second))
    ctrl(window, "Key_C")
    assert QGuiApplication.clipboard().text() == lifers.descriptionText(second)
    assert not lifers.rangeExpanded
    lifers.toggleRange()
    assert lifers.rangeExpanded
    lifers.toggleRange()
    key(window, "Key_Escape", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: shown_popup() is None)
    key(window, "Key_Left", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "lifersPlaces")


def _lifers_range_map(running: Running) -> tuple[Any, Any, Any, Any]:
    """Into Colombia's species, M on the first: the list, the pop-up, its text and its map."""
    from PySide6.QtCore import Qt

    from pipit.special.range_map import has_range_map

    window = running.window
    lifers = running.special.lifers
    species_list = _into_lifers_species(running, "CO")
    taxon = lifers._species_at(species_list.property("currentIndex"))
    assert taxon is not None and has_range_map(lifers.checklists(), lifers._taxonomy, taxon)
    key(window, "Key_M", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: _find_item(window.contentItem(), "speciesRangePane") is not None)
    pane = _find_item(window.contentItem(), "speciesRangePane")
    text = _find_item(window.contentItem(), "speciesInfoText")
    box = text
    while box.objectName() != "speciesInfoPopup":  # the pop-up is the text's QML parent
        box = box.parent()
    wait_until(lambda: box.property("opened") and pane.isVisible())
    return species_list, box, text, pane


def test_lifers_species_range_map(lifers_running: Running) -> None:
    """The pop-up's map mode: M shows the chosen species' range map in the pop-up, each
    status named in the legend and nothing outlined; Down follows; Larger fills the room
    beside the list."""
    from PySide6.QtCore import Qt

    running = lifers_running
    window = running.window
    lifers = running.special.lifers
    species_list, box, text, pane = _lifers_range_map(running)
    first = species_list.property("currentIndex")
    taxon = lifers._species_at(first)
    assert box.property("mode") == "map" and not text.isVisible()
    found = lifers.range
    assert found.shown and found.note == "" and found.marked == ""
    assert found.name == (taxon.common_name or taxon.name)
    layer = found.layer
    statuses = {region.color for region in layer.regions if region.color}
    assert statuses and statuses == {row["status"] for row in found.legend}
    assert layer.fit and layer.marked is None
    width = box.property("width")
    _shot(running, "lifers-species-range")

    # Down follows, still in map mode, fitted again
    generation = layer.fit_generation
    key(window, "Key_Down", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: species_list.property("currentIndex") != first)
    second = lifers._species_at(species_list.property("currentIndex"))
    assert second is not None
    wait_until(lambda: found.name == (second.common_name or second.name))
    assert layer.fit_generation > generation and pane.isVisible()

    # Larger and back
    box.setProperty("expanded", True)
    wait_until(lambda: box.property("width") > width)
    _shot(running, "lifers-species-range-expanded")
    box.setProperty("expanded", False)
    assert box.property("width") == width


def test_lifers_species_range_map_and_text(lifers_running: Running) -> None:
    """From the map, I goes back to the text, whose "Range:" links to the map; M hides it,
    and the next showing starts as the text, not expanded."""
    from PySide6.QtCore import Qt

    running = lifers_running
    window = running.window
    lifers = running.special.lifers
    species_list, box, text, pane = _lifers_range_map(running)
    key(window, "Key_I", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: text.isVisible() and not pane.isVisible())
    index = species_list.property("currentIndex")
    taxon = lifers._species_at(index)
    assert f'href="http://scythebill.map/{taxon.id}"' in lifers.description(index)
    text.linkActivated.emit(f"http://scythebill.map/{taxon.id}")
    wait_until(pane.isVisible)

    box.setProperty("expanded", True)
    key(window, "Key_M", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: not box.property("opened"))
    key(window, "Key_I", Qt.KeyboardModifier.NoModifier)
    wait_until(text.isVisible)
    assert box.property("mode") == "info" and not box.property("expanded")


def test_lifers_scope_draws_part_of_a_country(lifers_running: Running) -> None:
    """Scoped to the Western Palearctic, the world map draws Russia's European part (with its
    count) and Kazakhstan west of 51°E, and the rest of each as out of scope."""
    running = lifers_running
    window = running.window
    special = running.special
    lifers = special.lifers
    running.reports.set_query_json(
        '{"fields":[{"type":"LOCATION","value":{"type":"IN","id":"***wepale***"},"bool":"ALL"}]}'
    )
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    special.setReport("lifers")
    special.run_now()
    wait_until(lambda: bool(lifers.layer.regions))
    by_code = {region.code: region for region in lifers.layer.regions}
    assert by_code["RU"].count > 0  # the European states' count
    for code in ("RU", "KZ", "SA", "TD"):
        out = by_code[f"{code}~out"]
        assert out.count == 0 and out.group == f"{code}~out"
    assert by_code["KZ"].extent[2] < by_code["KZ~out"].extent[2]
    assert "CN~out" not in by_code and "FR~out" not in by_code
    lifers.select("KZ~out")
    assert lifers.selectedCode == ""
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        from PySide6.QtTest import QTest

        QTest.qWait(300)
        window.grabWindow().save(str(Path(shots) / "lifers-western-palearctic.png"))


@pytest.mark.parametrize("place", ["_ct_unikin", "__europe", "***wepale***", "_scyco_GB-ENG",
                                   "_scyco_GB-SCT", "_scyco_GB-WLS", "_scyco_GB-NIR"])  # fmt: skip
def test_lifers_scope_draws_the_uk(lifers_running: Running, place: str) -> None:
    """The UK's checklists are its four countries', but its states on the map are counties: the
    whole UK is drawn whole, and one of the four as its counties, apart from the rest (#173)."""
    running = lifers_running
    lifers = running.special.lifers
    field = {"type": "LOCATION", "value": {"type": "IN", "id": place}, "bool": "ALL"}
    running.reports.set_query_json(json.dumps({"fields": [field]}))
    ctrl(running.window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    running.special.setReport("lifers")
    running.special.run_now()
    wait_until(lambda: bool(lifers.layer.regions))
    by_code = {region.code: region for region in lifers.layer.regions}
    _shot(running, f"lifers-uk-{place.strip('*_')}")
    assert by_code["GB"].count > 0
    lifers.select("GB")
    assert lifers.selectedCode == "GB"
    if place.startswith("_scyco_"):
        code = place.removeprefix("_scyco_")
        counties = [region.extent for region in lifers.geography.regions("state")
                    if region.code == code or region.code.startswith(f"{code}-")]  # fmt: skip
        assert by_code["GB"].extent == (min(e[0] for e in counties), min(e[1] for e in counties),
                                        max(e[2] for e in counties),
                                        max(e[3] for e in counties))  # fmt: skip
        assert by_code["GB~out"].count == 0
    else:
        assert "GB~out" not in by_code


def test_lifers_find_a_location(lifers_running: Running) -> None:
    """Ctrl+F finds a region by name: a state drills into its country and is chosen; a
    country goes back to the world. The query isn't touched."""
    from PySide6.QtCore import Qt

    running = lifers_running
    window = running.window
    special = running.special
    lifers = special.lifers
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    special.setReport("lifers")
    special.run_now()
    query = running.reports.query_json()
    ctrl(window, "Key_F")
    wait_focus(running, "lifersFind")
    type_text(window, "Califor")
    wait_until(lambda: lifers.found_model.rowCount() > 0)
    shots = os.environ.get("PIPIT_SHOTS")
    if shots:  # screenshots for checking the look by eye
        from PySide6.QtTest import QTest

        QTest.qWait(200)
        window.grabWindow().save(str(Path(shots) / "lifers-find-open.png"))
    assert lifers.found_model.rows()[0] == {"code": "US-CA", "name": "California",
                                            "path": "United States"}  # fmt: skip
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: lifers.country == "US" and lifers.selectedCode == "US-CA")
    assert _item(running, "lifersFind").property("text") == ""
    if shots:  # screenshots for checking the look by eye
        window.grabWindow().save(str(Path(shots) / "lifers-find.png"))
    ctrl(window, "Key_F")
    type_text(window, "Ecuad")
    wait_until(lambda: lifers.found_model.rowCount() > 0)
    assert lifers.found_model.rows()[0]["code"] == "EC"
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: lifers.country == "" and lifers.selectedCode == "EC")
    assert running.reports.query_json() == query


def test_lifers_list_and_families(lifers_running: Running) -> None:
    """The list of places by keyboard; families instead of species."""
    from PySide6.QtCore import Qt

    running = lifers_running
    window = running.window
    special = running.special
    lifers = special.lifers
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    special.setReport("lifers")
    special.run_now()
    _total, counts = _lifers_counts("world_avilist")
    lifers.select("MY")
    # Ctrl+M: the list, most first; Ctrl+R into it (Malaysia still chosen), Home to the top,
    # Enter opens its states
    ctrl(window, "Key_M")
    ctrl(window, "Key_R")
    wait_until(lambda: lifers.selectedCode == "MY")
    key(window, "Key_Home", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: lifers.selectedIndex == 0)
    rows = lifers.places_model.rows()
    assert [row["count"] for row in rows] == sorted((r["count"] for r in rows), reverse=True)
    first = rows[0]
    assert first["code"] == "CO" and first["drillable"]
    species = [row for row in lifers.species_model.rows() if not row["heading"]]
    assert len(species) == first["count"] == counts["CO"]
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_until(lambda: lifers.country == "CO")
    lifers.back()

    # Families: endemics only no longer applies
    lifers.setEndemicsOnly(True)
    lifers.setFamilies(True)
    special.run_now()
    total, counts = _lifers_counts("world_families_avilist")
    assert lifers.summary == f"{total:,} possible lifers found"
    layer = lifers.layer
    assert {r.code: r.count for r in layer.regions if r.count} == {
        code: count for code, count in counts.items() if code in {r.code for r in layer.regions}
    }


def test_lifers_bars_show_their_own_row(lifers_running: Running) -> None:
    """A reused row shows its own place's fill at once (#69): a jump to the far end of the
    world's countries reuses rows."""
    running = lifers_running
    window = running.window
    lifers = running.special.lifers
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    running.special.setReport("lifers")
    running.special.run_now()
    ctrl(window, "Key_M")  # the list (the map comes first)
    view = _item(running, "lifersPlaces")
    wait_until(lambda: view.isVisible() and view.property("contentHeight") > 2 * view.height())
    wait_until(lambda: not _wrong_bars(running, "lifersPlaces"))

    lifers.selectIndex(lifers.places_model.rowCount() - 1)
    assert _wrong_bars(running, "lifersPlaces") == []


def _with_alternatives(running: Running) -> None:
    """Choose the first location and species that have possible alternatives."""
    status = running.special.status
    for row, place in enumerate(status.tree_model.rows()):
        if not place["problem"] or not status.chooseRow(row):
            continue
        for index in range(len(status.species_model.rows())):
            status.selectSpecies(index)
            if status.hasAlternatives:
                return
    raise AssertionError("no species with alternatives")


def test_checklist_status_alternatives(status_running: Running) -> None:
    """The species' information at the location, comparing with an alternative and back, and
    Change: all the species' sightings there, or the chosen one from the sightings, each one
    undo step."""
    from PySide6.QtCore import Qt

    running = status_running
    window = running.window
    special = running.special
    status = special.status
    _open_status(running)
    _with_alternatives(running)
    chosen_info = status.info
    assert status.speciesName in chosen_info
    assert f"Not on the {status.locationName} checklist" in chosen_info
    assert _item(running, "statusAlternativesPane").property("visible")
    alternatives = status.alternatives_model.rows()

    # A name shows its information instead; Reset goes back
    status.previewAlternative(0)
    assert status.previewIndex == 0
    assert status.infoName == alternatives[0]["name"]
    assert status.info != chosen_info and alternatives[0]["name"] in status.info
    assert status.alternatives_model.rows()[0]["previewed"]
    note = _item(running, "statusInfoName")
    assert note.property("visible")
    assert note.property("text") == (
        f"Showing {alternatives[0]['name']} in place of {status.speciesName}"
    )
    _shot(running, "status-alternatives")
    status.resetPreview()
    assert status.previewIndex == -1 and status.info == chosen_info
    assert not note.property("visible")

    # Change from the species: all its sightings there, then undone
    count = len(status.sightings_model.rows())
    _into_species(running)
    assert not status.changeOne
    assert status.changeScope.endswith(
        f"all {count} of its sightings here." if count > 1 else "its 1 sighting here."
    )
    _change_undone(running, _item(running, "statusChange0").clicked.emit)

    # From the sightings: only the chosen one
    _into_species(running)
    key(window, "Key_Right", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "statusSightings")
    assert status.changeOne
    assert status.sighting["date"] in status.changeScope
    gone = status.sighting["sightingId"]
    _change_undone(running, lambda: status.changeTo(0))
    assert gone in {row["sightingId"] for row in status.sightings_model.rows()}


def _into_species(running: Running) -> None:
    from PySide6.QtCore import Qt

    ctrl(running.window, "Key_R")
    wait_focus(running, "statusTree")
    key(running.window, "Key_Right", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "statusSpecies")


def _change_undone(running: Running, change: Callable[[], object]) -> None:
    """``change``, which takes sightings out of the report; then Ctrl+Z, and the same
    location and species chosen again (the report moved on if the location was fixed)."""
    status = running.special.status
    row, index = status.treeIndex, status.speciesIndex
    chosen = (status.locationName, status.speciesName)
    tree = status.tree_model.rows()
    count = len(status.sightings_model.rows())
    change()
    running.special.run_now()
    wait_until(lambda: status.tree_model.rows() != tree)
    ctrl(running.window, "Key_Z")
    running.special.run_now()
    wait_until(lambda: status.tree_model.rows() == tree)
    assert status.chooseRow(row)
    status.selectSpecies(index)
    assert (status.locationName, status.speciesName) == chosen
    assert len(status.sightings_model.rows()) == count


def test_checklist_status_range_map(status_running: Running) -> None:
    """The range map beside the species' information: the chosen species' statuses, named
    in the legend, the location outlined; an alternative's range when it's previewed; the
    same species and location keep the view."""
    running = status_running
    status = running.special.status
    _open_status(running)
    _with_alternatives(running)
    assert status.range.shown and status.range.note == ""
    assert _item(running, "statusRangePane").property("visible")
    layer = status.range.layer
    statuses = {region.color for region in layer.regions if region.color}
    legend = status.range.legend
    assert statuses == {row["status"] for row in legend}
    assert all(row["label"] for row in legend)
    assert {region.label for region in layer.regions if region.color} == {
        row["label"] for row in legend
    }
    assert layer.fit and layer.min_fit_span > 0
    if status.range.marked:  # a location with a code: outlined, and named in the legend
        assert layer.marked is not None
        assert status.range.marked == status.locationName
    _shot(running, "status-range")

    # The previewed alternative's range, fitted again
    generation = layer.fit_generation
    status.previewAlternative(0)
    assert layer.fit_generation == generation + 1
    _shot(running, "status-range-alternative")
    status.resetPreview()
    assert {region.color for region in layer.regions if region.color} == statuses

    # Choosing another sighting of the same species leaves the view alone
    generation = layer.fit_generation
    status.selectSightingIndex(0)
    assert layer.fit_generation == generation


def _in_view(item: Any, view: Any) -> bool:
    """All of ``item``'s height is inside ``view``."""
    top = item.mapToItem(view, item.boundingRect().topLeft()).y()
    return bool(top >= -0.5 and top + item.height() <= view.height() + 0.5)


@pytest.mark.parametrize("height", [1000, 800, 640])
def test_checklist_status_short_window(status_running: Running, height: int) -> None:
    """#140: everything in the sightings card fits inside it or can be scrolled to, down to
    the window's minimum height, and Tab brings what it reaches into view."""
    from PySide6.QtCore import Qt

    running = status_running
    window = running.window
    _open_status(running)
    _with_alternatives(running)
    window.resize(1600, height)
    wait_until(lambda: window.contentItem().height() == height)
    wait_for_frame(window)
    view = _item(running, "statusDetails")
    card = view.parentItem().parentItem().parentItem()
    pane = _item(running, "statusRangePane")
    assert pane.property("visible")
    _shot(running, f"status-{height}")

    # The scrolling part stays in the card, and scrolled to its end shows the whole map
    assert _in_view(view, card)
    end = view.property("contentHeight") - view.height()
    assert end >= 0 and (end == 0) == (height == 1000)
    view.setProperty("contentY", end)
    assert _in_view(pane, view)
    _shot(running, f"status-{height}-end")
    view.setProperty("contentY", 0)

    # By keyboard: from the count to the map's last button, each in view as it's reached
    _into_species(running)
    key(window, "Key_Right", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "statusSightings")
    key(window, "Key_Return", Qt.KeyboardModifier.NoModifier)
    wait_focus(running, "sightingCount")
    reached = []
    for _ in range(30):
        item = window.activeFocusItem()
        assert _in_view(item, view), item.objectName()
        reached.append(item.objectName())
        if reached[-1] == "statusRangeFit":
            break
        key(window, "Key_Tab", Qt.KeyboardModifier.NoModifier)
    assert reached[-1] == "statusRangeFit"
    assert {"sightingNotes", "openVisitButton", "deleteSightingButton"} <= set(reached)
    assert _in_view(pane, view)
    # and back up
    _item(running, "sightingCount").forceActiveFocus()
    assert _in_view(_item(running, "sightingCount"), view)


def test_checklist_status_drag_map_when_scrolled(status_running: Running) -> None:
    """Dragging the range map up or down pans it, and doesn't scroll the card (#140)."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest

    running = status_running
    window = running.window
    _open_status(running)
    _with_alternatives(running)
    window.resize(1600, 640)
    wait_until(lambda: window.contentItem().height() == 640)
    wait_for_frame(window)
    view = _item(running, "statusDetails")
    view.setProperty("contentY", view.property("contentHeight") - view.height())
    scrolled = view.property("contentY")
    assert scrolled > 0
    chart = _item(running, "statusRangeMap")
    chart.zoomIn()
    chart.zoomIn()
    middle = QPointF(chart.width() / 2, chart.height() / 2)
    start = chart.mapToScene(middle).toPoint()
    before = chart._center
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mousePress(window, left, none, start)
    for step in (10, 25, 40, 55):
        QTest.mouseMove(window, start + QPoint(0, step))
        QTest.qWait(20)
    QTest.mouseRelease(window, left, none, start + QPoint(0, 55))
    assert chart._center != before
    assert not chart._dragging
    assert view.property("contentY") == scrolled


def _in_view_sideways(item: Any, view: Any) -> bool:
    """All of ``item``'s width is inside ``view``, or its left edge if it's the wider."""
    left = item.mapToItem(view, item.boundingRect().topLeft()).x()
    if item.width() > view.width():
        return bool(-0.5 <= left <= 16.5)  # with the card's padding, at most
    return bool(left >= -0.5 and left + item.width() <= view.width() + 0.5)


def _theme_scale(running: Running) -> float:
    return float(running.app.settings.ui_scale)


@pytest.fixture(params=[1.15, 1.6], ids=["default-text", "largest-text"])
def status_scaled(
    request: pytest.FixtureRequest, qapp: Any, pack: Any, built_pack: Path, tmp_path: Path
) -> Iterator[Running]:
    """The checklist status fixture, at the default and the largest text size."""
    from datetime import date

    from pipit.config.settings import AppSettings
    from pipit.ui.assembly import AppOptions, build, load
    from pipit.ui.backend.theme import apply_theme

    path = tmp_path / "checklist_status.pipit"
    import_bsxm(FIXTURES / "bsxm" / "checklist_status.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    apply_theme(qapp, request.param)
    backends = build(AppOptions.sandboxed(pack_path=built_pack, backups_root=tmp_path / "backups",
                                          settings=AppSettings(ui_scale=request.param),
                                          today=date(2026, 11, 24)))  # fmt: skip
    assert backends.app.open_path(path)
    started = load(backends, version="test", maximized=False, size=(1600, 1000))
    started.window.requestActivate()
    wait_until(started.window.isActive)
    yield started
    _stop(started)
    apply_theme(qapp, AppSettings().ui_scale)


@pytest.mark.parametrize("width", [1920, 1400, 1200, 1024])
def test_checklist_status_narrow_window(status_scaled: Running, width: int) -> None:
    """#143: the report stays in the window at any width, scrolling sideways when its panes
    don't fit, and the keys bring what they reach into view."""
    from PySide6.QtCore import Qt

    running = status_scaled
    window = running.window
    none = Qt.KeyboardModifier.NoModifier
    _open_status(running)
    _with_alternatives(running)
    window.resize(width, 1000)
    wait_until(lambda: window.contentItem().width() == width)
    wait_for_frame(window)
    report = _item(running, "statusReport")
    view = _item(running, "sidewaysView")
    right = view.mapToScene(view.boundingRect().topRight()).x()
    assert right <= width
    end = view.property("contentWidth") - view.width()
    assert end >= 0 and report.width() == view.property("contentWidth")
    assert _item(running, "sidewaysBar").isVisible() == (end > 0)
    fits_from = 1310 if _theme_scale(running) == 1.15 else 1830  # the reports' list narrowed
    assert (end == 0) == (width >= fits_from)
    name = f"status-w{width}-x{_theme_scale(running)}"
    _shot(running, name)

    # By keyboard: each list, then the sighting's details to the map's last button
    ctrl(window, "Key_R")
    wait_focus(running, "statusTree")
    assert _in_view_sideways(_item(running, "statusTree"), view)
    for list_name in ("statusSpecies", "statusSightings"):
        key(window, "Key_Right", none)
        wait_focus(running, list_name)
        assert _in_view_sideways(_item(running, list_name), view), list_name
    _shot(running, name + "-sightings")
    key(window, "Key_Return", none)
    wait_focus(running, "sightingCount")
    for _ in range(30):
        item = window.activeFocusItem()
        assert _in_view_sideways(item, view), item.objectName()
        if item.objectName() == "statusRangeFit":
            break
        key(window, "Key_Tab", none)
    assert window.activeFocusItem().objectName() == "statusRangeFit"

    # and back to the locations
    ctrl(window, "Key_R")
    wait_focus(running, "statusTree")
    assert _in_view_sideways(_item(running, "statusTree"), view)


def test_checklist_status_sideways_by_mouse(status_running: Running) -> None:
    """In a narrow window a sideways wheel scrolls the report, and a click on a list partly in
    view doesn't, so nothing moves under the pointer (#143)."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QGuiApplication, QWheelEvent
    from PySide6.QtTest import QTest

    running = status_running
    window = running.window
    _open_status(running)
    _with_alternatives(running)
    window.resize(1024, 1000)
    wait_until(lambda: window.contentItem().width() == 1024)
    wait_for_frame(window)
    view = _item(running, "sidewaysView")
    assert view.property("contentX") == 0
    at = view.mapToScene(QPointF(view.width() / 2, 60))
    none = Qt.KeyboardModifier.NoModifier
    wheel = QWheelEvent(at, window.mapToGlobal(at), QPoint(), QPoint(-240, 0),
                        Qt.MouseButton.NoButton, none,
                        Qt.ScrollPhase.NoScrollPhase, False)  # fmt: skip
    QGuiApplication.sendEvent(window, wheel)
    wait_until(lambda: view.property("contentX") > 0)
    scrolled = view.property("contentX")

    tree = _item(running, "statusTree")
    assert not _in_view_sideways(tree, view)  # partly out of view now
    row = running.special.status.treeIndex
    spot = tree.mapToScene(QPointF(tree.width() - 40, (row + 0.5) * tree.property("contentHeight")
                                   / tree.property("count"))).toPoint()  # fmt: skip
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, none, spot)
    wait_focus(running, "statusTree")
    wait_for_frame(window)  # a scroll would show by then
    assert view.property("contentX") == scrolled
