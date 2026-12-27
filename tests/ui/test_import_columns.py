"""Importing a spreadsheet from the window, by keyboard alone: which sheet, what each column
is, then the import's usual questions. What an import makes is checked against Scythebill in
tests/imports."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import (
    Running,
    _start,
    _stop,
    ctrl,
    database_rows,
    key,
    type_text,
    wait_focus,
)

from pipit.domain.locations import predefined_locations
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "list.pipit"
    import_bsxm(FIXTURES / "bsxm" / "new_list.scythebill.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _open(running: Running, path: Path) -> None:
    from PySide6.QtCore import QObject, QUrl

    wait_until(lambda: running.app.taxaReady, timeout=60)
    running.imports.start(QUrl.fromLocalFile(str(path)))
    running.window.findChild(QObject, "importDialog").show()
    wait_until(lambda: running.imports.stage == "columns", timeout=60)


def _chosen(running: Running) -> dict[str, str]:
    page, answers = running.imports.columnPage, running.imports.columnAnswers
    return {column["letter"]: page["choices"][choice]["label"]
            for column, choice in zip(page["columns"], answers["chosen"], strict=True)}  # fmt: skip


def test_a_workbook_by_keyboard(running: Running) -> None:
    window, imports, app = running.window, running.imports, running.app
    _open(running, FIXTURES / "imports" / "sheet.xlsx")
    before = app.sightingCount
    assert imports.columnPage["sheets"] == ["Sightings", "Life list"]
    assert _chosen(running)["M"] == "Don't import"
    wait_focus(running, "importSheet")
    key(window, "Key_Tab")
    wait_focus(running, "importColumnA")

    # Up and Down go from column to column, changing nothing
    guessed = _chosen(running)
    for _ in range(13):
        key(window, "Key_Down")
    wait_focus(running, "importColumnM")  # after the matched columns, scrolled to
    assert _chosen(running) == guessed

    # A letter opens the list at the first field starting with it; Enter picks, and stays
    type_text(window, "c")
    key(window, "Key_Return")
    wait_until(lambda: _chosen(running)["M"] == "Common name")
    assert imports.columnAnswers["problem"] == "duplicates"
    assert imports.stage == "columns"
    key(window, "Key_Return")  # not while two columns are the same thing
    assert imports.stage == "columns"
    type_text(window, "v")
    key(window, "Key_Return")
    wait_until(lambda: _chosen(running)["M"] == "Visit or trip notes")
    assert imports.columnAnswers["problem"] == ""
    key(window, "Key_Delete")
    wait_until(lambda: _chosen(running)["M"] == "Don't import")

    key(window, "Key_Return")  # Next
    wait_until(lambda: imports.stage == "names", timeout=60)
    assert imports.formatName == "Spreadsheet"
    assert imports.currentName["common"] == "Pinkish Warbler"
    ctrl(window, "Key_L")
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert (imports.details["added"], imports.details["failed"]) == (5, 1)
    key(window, "Key_Return")  # Import
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + 5)
    assert app.undoLabel == "Import sheet.xlsx"
    ctrl(window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)
    assert database_rows(running, "SELECT count(*) FROM sightings") == [(before,)]


def _ticks(running: Running, tmp_path: Path) -> None:
    (tmp_path / "life.csv").write_text(
        "Bird,Essex,Holiday,Yard\nMallard,1,x,1\nGray Heron,1,0,\n", encoding="utf-8")  # fmt: skip
    _open(running, tmp_path / "life.csv")
    wait_focus(running, "importColumnA")
    key(running.window, "Key_Down")
    wait_focus(running, "importColumnB")


def test_columns_of_ticks_by_keyboard(running: Running, tmp_path: Path) -> None:
    """Two locations picked, one column left without one; undone in one step."""
    window, imports, app = running.window, running.imports, running.app
    _ticks(running, tmp_path)
    before = app.sightingCount
    _choose_location_seen(running, "B")
    assert imports.columnAnswers["seen"] == [False, True, False, False]
    type_text(window, "Essex")
    wait_until(lambda: imports.placeMatches.rowCount() > 1)
    _shot(running, "import-location-seen-search")
    labels = [match["label"] for match in imports.placeMatches.rows()]
    for _ in range(labels.index("Essex · England, United Kingdom")):
        key(window, "Key_Down")
    key(window, "Key_Return")  # picks, and doesn't go on
    wait_until(lambda: imports.columnAnswers["seenAt"][1] == "Essex · England, United Kingdom")
    assert imports.stage == "columns"
    key(window, "Key_Down")
    wait_focus(running, "importColumnC")
    _choose_location_seen(running, "C")
    _pick_spain(running, 2)

    # A column without its location isn't imported
    key(window, "Key_Down")
    wait_focus(running, "importColumnD")
    _choose_location_seen(running, "D")
    _shot(running, "import-locations-seen")
    key(window, "Key_Return")  # nothing typed: Next
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert (imports.details["added"], imports.details["failed"]) == (5, 0)
    key(window, "Key_Return")  # Import
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + 5)
    ticked = "SELECT count(*) FROM sightings WHERE location_xml_id IS NOT NULL AND date IS NULL"
    assert database_rows(running, ticked) == [(3,)]
    ctrl(window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)
    assert database_rows(running, "SELECT count(*) FROM sightings") == [(before,)]


def test_guessed_locations_by_keyboard(running: Running, tmp_path: Path) -> None:
    """Filled in under a heading of their own; one changed, one left out."""
    window, imports, app = running.window, running.imports, running.app
    (tmp_path / "life.csv").write_text(
        "Family,Bird,British,Essex,Hawai'i,Spain,S Africa,Yard,Remarks\n"
        "Ducks,Mallard,1,1,1,x,,1,common\nHerons,Gray Heron,1,1,,x,1,1,\n"
        "Swans,Mute Swan,1,,,0,,,\n", encoding="utf-8")  # fmt: skip
    _open(running, tmp_path / "life.csv")
    before = app.sightingCount
    wait_focus(running, "importColumnB")
    _shot(running, "import-locations-guessed")
    assert [column["letter"] for column in imports.columnPage["columns"]] == list("BIHCDEFGA")
    sections = [column["section"] for column in imports.columnPage["columns"]]
    assert sections == ["matched"] * 2 + ["notRecognized"] + ["locationsSeen"] * 5 + ["notNeeded"]
    assert imports.columnAnswers["seenAt"] == [
        "", "", "", "United Kingdom", "Essex · England, United Kingdom",
        "Hawaii · United States", "Spain", "South Africa", ""]  # fmt: skip

    # What's guessed is in the field, as if it had been picked
    for letter in "IHC":
        key(window, "Key_Down")
        wait_focus(running, f"importColumn{letter}")
    key(window, "Key_Down")
    wait_focus(running, "importSeenAtC")
    assert window.activeFocusItem().property("text") == "United Kingdom"
    _shot(running, "import-locations-guessed-below")
    type_text(window, "France")  # over it
    wait_until(lambda: imports.placeMatches.rowCount() > 0)
    key(window, "Key_Return")
    wait_until(lambda: imports.columnAnswers["seenAt"][3] == "France")
    key(window, "Key_Down")
    wait_focus(running, "importColumnD")
    key(window, "Key_Delete")
    wait_until(lambda: _chosen(running)["D"] == "Don't import")
    _shot(running, "import-locations-guessed-changed")

    key(window, "Key_Return")  # Next
    wait_until(lambda: imports.stage == "review", timeout=60)
    # Three birds, and France 3, Hawaii 1, Spain 2, South Africa 1
    assert (imports.details["added"], imports.details["failed"]) == (10, 0)
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")
    assert app.sightingCount == before


def test_changing_a_columns_location(running: Running, tmp_path: Path) -> None:
    window, imports = running.window, running.imports
    _ticks(running, tmp_path)
    _choose_location_seen(running, "B")
    _pick_spain(running, 1)

    # Up and Down go by way of the location
    key(window, "Key_Up")
    wait_focus(running, "importColumnB")
    key(window, "Key_Down")
    wait_focus(running, "importSeenAtB")
    key(window, "Key_Down")
    wait_focus(running, "importColumnC")

    # The same location twice is a problem
    _choose_location_seen(running, "C")
    _pick_spain(running, 2)
    assert imports.columnAnswers["problem"] == "duplicates"
    assert imports.columnAnswers["duplicate"] == [False, True, True, False]
    _shot(running, "import-locations-seen-twice")
    type_text(window, "Fran")  # over Spain, which it isn't any more
    wait_until(lambda: imports.placeMatches.rowCount() > 0)
    assert imports.columnAnswers["seenAt"] == ["", "Spain", "", ""]
    assert imports.columnAnswers["problem"] == ""
    key(window, "Key_Escape")  # closes the suggestions, not the import
    assert imports.stage == "columns"

    # Enter in a search left unfinished picks its own match, not the last search's
    key(window, "Key_Up")
    key(window, "Key_Up")
    wait_focus(running, "importSeenAtB")
    type_text(window, "Portug")
    wait_until(lambda: imports.placeMatches.rowCount() > 0)
    key(window, "Key_Escape")
    key(window, "Key_Down")
    key(window, "Key_Down")
    wait_focus(running, "importSeenAtC")
    key(window, "Key_Return")
    wait_until(lambda: imports.columnAnswers["seenAt"][2] != "")
    assert imports.columnAnswers["seenAt"] == ["", "", "France", ""]
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")


def _yard_list(running: Running, tmp_path: Path) -> None:
    text = "Bird,My Yard,Work\nMallard,1,\nGray Heron,x,\nMute Swan,,\n"
    (tmp_path / "yard.csv").write_text(text, encoding="utf-8")
    _open(running, tmp_path / "yard.csv")
    wait_focus(running, "importColumnA")
    key(running.window, "Key_Down")
    wait_focus(running, "importColumnB")


def _choose_new_location(running: Running, letter: str) -> None:
    """By keyboard, in the column's list of fields, from the first one starting with "n"."""
    window = running.window
    labels = [choice["label"] for choice in running.imports.columnPage["choices"]]
    first = next(i for i, label in enumerate(labels) if label.startswith("N"))
    type_text(window, "n")
    for _ in range(labels.index("New location seen") - first):
        key(window, "Key_Down")
    key(window, "Key_Return")
    wait_until(lambda: _chosen(running)[letter] == "New location seen")
    wait_focus(running, f"importNewName{letter}")


def _put_in_spain(running: Running, row: int) -> None:
    """From the name: Enter goes on to what it's inside, and picks it."""
    letter = running.imports.columnPage["columns"][row]["letter"]
    key(running.window, "Key_Return")
    wait_focus(running, f"importNewInside{letter}")
    type_text(running.window, "Spain")
    wait_until(lambda: running.imports.placeMatches.rowCount() > 0)
    key(running.window, "Key_Return")
    wait_until(lambda: running.imports.columnAnswers["newInside"][row] == "Spain")


YARDS = "SELECT count(*) FROM locations WHERE name = 'My Yard'"


def test_a_yard_list_into_a_new_location_by_keyboard(running: Running, tmp_path: Path) -> None:
    """The location is added with its sightings, and one undo takes both back."""
    window, imports, app = running.window, running.imports, running.app
    _yard_list(running, tmp_path)
    before = app.sightingCount
    locations = database_rows(running, "SELECT count(*) FROM locations")
    _choose_new_location(running, "B")
    assert window.activeFocusItem().property("text") == "My Yard"  # from the header
    _shot(running, "import-new-location-name")
    key(window, "Key_Return")
    wait_focus(running, "importNewInsideB")
    assert imports.stage == "columns"
    type_text(window, "Spain")
    wait_until(lambda: imports.placeMatches.rowCount() > 0)
    _shot(running, "import-new-location-search")
    key(window, "Key_Return")  # picks, and doesn't go on
    wait_until(lambda: imports.columnAnswers["newInside"][1] == "Spain")
    assert imports.stage == "columns"

    key(window, "Key_Down")
    wait_focus(running, "importColumnC")
    # One that nothing is seen at isn't added
    _choose_new_location(running, "C")
    _shot(running, "import-new-locations")
    _put_in_spain(running, 2)
    key(window, "Key_Return")  # Next
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert (imports.details["added"], imports.details["failed"]) == (5, 0)
    assert [place for place in imports.details["places"] if "My Yard" in place]
    assert not [place for place in imports.details["places"] if "Work" in place]
    _shot(running, "import-new-location-review")
    key(window, "Key_Return")  # Import
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + 5)
    there = ("SELECT count(*) FROM sightings WHERE date IS NULL AND location_xml_id = "
             "(SELECT xml_id FROM locations WHERE name = 'My Yard')")  # fmt: skip
    assert database_rows(running, there) == [(2,)]
    assert database_rows(running, "SELECT count(*) FROM locations WHERE name = 'Work'") == [(0,)]
    ctrl(window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)
    assert database_rows(running, "SELECT count(*) FROM sightings") == [(before,)]
    assert database_rows(running, YARDS) == [(0,)]
    assert database_rows(running, "SELECT count(*) FROM locations") == locations


def test_up_and_down_through_a_new_location(running: Running, tmp_path: Path) -> None:
    window, imports = running.window, running.imports
    _yard_list(running, tmp_path)
    _choose_new_location(running, "B")
    _put_in_spain(running, 1)
    key(window, "Key_Up")
    wait_focus(running, "importNewNameB")
    key(window, "Key_Up")
    wait_focus(running, "importColumnB")
    key(window, "Key_Down")
    wait_focus(running, "importNewNameB")
    key(window, "Key_Down")
    wait_focus(running, "importNewInsideB")
    key(window, "Key_Down")
    wait_focus(running, "importColumnC")
    key(window, "Key_Up")
    wait_focus(running, "importNewInsideB")
    key(window, "Key_Down")
    wait_focus(running, "importColumnC")

    # Without a parent it isn't imported, but the rest is
    _choose_new_location(running, "C")
    key(window, "Key_Down")
    wait_focus(running, "importNewInsideC")
    key(window, "Key_Return")  # nothing typed: Next
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert imports.details["added"] == 5
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")


def test_a_yard_list_twice_uses_the_same_location(running: Running, tmp_path: Path) -> None:
    window, imports, app = running.window, running.imports, running.app
    before = app.sightingCount
    for times in (1, 2):
        _yard_list(running, tmp_path)
        _choose_new_location(running, "B")
        _put_in_spain(running, 1)
        assert imports.columnAnswers["newIsThere"][1] == (times == 2)
        if times == 2:
            _shot(running, "import-new-location-there")
        key(window, "Key_Return")
        wait_until(lambda: imports.stage not in ("columns", "reading"), timeout=60)
        while imports.stage != "review":  # sightings already in the list: import them too
            assert imports.stage == "duplicates"
            imports.answerDuplicates("importAll")
            wait_until(lambda: imports.stage != "reading", timeout=60)
        key(window, "Key_Return")
        wait_until(lambda: imports.stage == "done", timeout=60)
        wait_until(lambda times=times: app.sightingCount == before + 5 * times)
        assert database_rows(running, YARDS) == [(1,)]


def test_cancelling_adds_no_new_location(running: Running, tmp_path: Path) -> None:
    window, imports, app = running.window, running.imports, running.app
    _yard_list(running, tmp_path)
    before = app.sightingCount
    locations = database_rows(running, "SELECT count(*) FROM locations")
    _choose_new_location(running, "B")
    _put_in_spain(running, 1)
    key(window, "Key_Return")
    wait_until(lambda: imports.stage == "review", timeout=60)
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")
    assert app.sightingCount == before
    assert database_rows(running, "SELECT count(*) FROM locations") == locations

    # And from the name field, on the column page
    _yard_list(running, tmp_path)
    _choose_new_location(running, "B")
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")
    assert database_rows(running, YARDS) == [(0,)]


def _pick_spain(running: Running, row: int) -> None:
    type_text(running.window, "Spain")
    wait_until(lambda: running.imports.placeMatches.rowCount() > 0)
    key(running.window, "Key_Return")
    wait_until(lambda: running.imports.columnAnswers["seenAt"][row] == "Spain")
    ctrl(running.window, "Key_A")  # so that typing replaces it


def _choose_location_seen(running: Running, letter: str) -> None:
    """By keyboard, in the column's list of fields, from the first one starting with "l"."""
    window = running.window
    type_text(window, "l")
    labels = [choice["label"] for choice in running.imports.columnPage["choices"]]
    first = next(i for i, label in enumerate(labels) if label.startswith("L"))
    for _ in range(labels.index("Location seen") - first):
        key(window, "Key_Down")
    key(window, "Key_Return")
    wait_until(lambda: _chosen(running)[letter] == "Location seen")
    wait_focus(running, f"importSeenAt{letter}")


def _shot(running: Running, name: str) -> None:
    folder = os.environ.get("PIPIT_SHOTS")
    if folder:
        running.window.grabWindow().save(str(Path(folder) / f"{name}.png"))


def test_another_sheet(running: Running) -> None:
    window, imports = running.window, running.imports
    _open(running, FIXTURES / "imports" / "sheet.xls")
    wait_focus(running, "importSheet")
    key(window, "Key_Space")
    key(window, "Key_Down")
    key(window, "Key_Return")
    wait_until(lambda: imports.stage == "columns" and imports.columnPage["sheet"] == 1, timeout=60)
    assert _chosen(running) == {
        "B": "Genus", "C": "Species (second word)", "D": "Location (as written)",
        "A": "Don't import"}  # fmt: skip
    wait_focus(running, "importSheet")
    key(window, "Key_Return")
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert imports.details["added"] == 3
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")


def test_without_a_species_theres_no_going_on(running: Running, tmp_path: Path) -> None:
    window, imports = running.window, running.imports
    (tmp_path / "mine.csv").write_text("Seen;Which\n2024-01-03;Mallard\n", encoding="utf-8")
    _open(running, tmp_path / "mine.csv")
    wait_focus(running, "importColumnA")
    assert imports.columnAnswers["problem"] == "species"
    key(window, "Key_Return")
    assert imports.stage == "columns"
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")


def test_an_empty_or_broken_file_is_refused(running: Running, tmp_path: Path) -> None:
    from PySide6.QtCore import QObject, QUrl

    window, imports = running.window, running.imports
    wait_until(lambda: running.app.taxaReady, timeout=60)
    (tmp_path / "broken.xlsx").write_bytes(b"not a workbook")
    imports.start(QUrl.fromLocalFile(str(tmp_path / "broken.xlsx")))
    window.findChild(QObject, "importDialog").show()
    wait_until(lambda: imports.stage == "failed", timeout=60)
    assert imports.error == "broken.xlsx could not be read as a spreadsheet."
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")
