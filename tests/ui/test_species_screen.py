"""The Species screen driven by the keyboard (offscreen): filter to a species, go into its
sightings, change a count and save, undo, delete a sighting, and open one's visit."""

from __future__ import annotations

import os
import sqlite3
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
VISITS = Path(__file__).parents[1] / "fixtures" / "bsxm" / "visits.bsxm"
TRIPS = VISITS.with_name("trips.bsxm")
LONG_TRIP = "Coast week with the Audubon chapter, Point Reyes to Mendocino and back"
RUDDY = "SELECT count FROM sightings WHERE taxon_id = 'spOxyurjam'"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "visits.pipit"
    import_bsxm(VISITS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_species_screen_by_keyboard(running: Running) -> None:
    from PySide6.QtCore import Qt

    window = running.window
    species = running.species
    ctrl(window, "Key_3")
    wait_focus(running, "taxonList")

    # Typing filters; the first match is chosen with its sightings.
    type_text(window, "ruddy")
    wait_focus(running, "speciesFilter")
    wait_until(lambda: species.entry.get("common") == "Ruddy Duck")
    key(window, "Key_Return")
    wait_focus(running, "taxonList")
    # In AviList (the default), Scythebill's Andean Duck is a sp. of two Ruddy Duck
    # subspecies, so it is listed here too, with what was recorded.
    assert species.sightings_model.rowCount() == 2
    assert all(row["asRecorded"] for row in species.sightings_model.rows())

    # Enter: the sightings (Down: the Ruddy Duck one); Enter again: the editor's count.
    key(window, "Key_Return")
    wait_focus(running, "sightingList")
    key(window, "Key_Down")
    wait_until(lambda: species.sighting.get("count") == "12")
    key(window, "Key_Return")
    wait_focus(running, "sightingCount")
    key(window, "Key_A", Qt.KeyboardModifier.ControlModifier)  # select the count
    type_text(window, "15")
    key(window, "Key_Return")  # saves, and goes back to the sightings
    wait_until(lambda: database_rows(running, RUDDY) == [("15",)])

    # Ctrl+Z undoes the edit.
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, RUDDY) == [("12",)])
    assert species.sighting["count"] == "12"

    # Every species, not only those seen: still filtered, still chosen.
    wait_focus(running, "sightingList")  # saving went back to the sightings
    key(window, "Key_A", Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    wait_until(lambda: not species.onlySeen)
    assert species.entry.get("common") == "Ruddy Duck"
    assert species.taxa_model.rowCount() > 1  # unseen ruddy birds too

    # Ctrl+Delete, Enter: the sighting is gone; Ctrl+Z brings it back.
    key(window, "Key_Delete", Qt.KeyboardModifier.ControlModifier)
    wait_focus(running, "confirmDeleteSighting")
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, RUDDY) == [])
    assert species.entry.get("sightings") == 1
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, RUDDY) == [("12",)])

    # Ctrl+E opens its visit in Enter sightings.
    wait_until(lambda: species.sighting.get("canOpenVisit") is True)
    assert species.sighting["place"].startswith("Lake Merritt")
    ctrl(window, "Key_E")
    wait_until(lambda: running.shell.currentKey == "enter")
    wait_until(lambda: len(running.entry.session.rows) == 6)


def test_typing_a_banding_code_chooses_its_species(running: Running) -> None:
    """#63: "rtha" is in no name, but it's Red-tailed Hawk's banding code."""
    window = running.window
    species = running.species
    ctrl(window, "Key_3")
    wait_focus(running, "taxonList")
    type_text(window, "rtha")
    wait_until(lambda: species.entry.get("common") == "Red-tailed Hawk")
    assert species.taxa_model.rows()[0]["common"] == "Banding code RTHA"


def test_every_species_scrolls_smoothly(running: Running) -> None:
    """M4 acceptance: the longest list (all 11,000+ species) moves by key without stalls.
    Each step includes a full redraw; the limits are generous so a busy machine passes."""
    import time

    window = running.window
    ctrl(window, "Key_3")
    wait_focus(running, "taxonList")
    running.species.setOnlySeen(False)
    assert running.species.taxa_model.rowCount() > 10_000

    def step(name: str) -> float:
        started = time.perf_counter()
        key(window, name)
        window.grabWindow()  # forces the frame
        return (time.perf_counter() - started) * 1000

    jumps = [step("Key_End"), step("Key_Home")]
    pages = sorted(step("Key_PageDown") for _ in range(40))
    lines = sorted(step("Key_Down") for _ in range(60))
    assert max(jumps) < 250
    assert pages[len(pages) // 2] < 50 and pages[-1] < 250
    assert lines[len(lines) // 2] < 50 and lines[-1] < 250


def test_the_filter_keeps_its_spaces(running: Running) -> None:
    """A space typed in the filter stays there, so two words of a name can be found (#136)."""
    window = running.window
    ctrl(window, "Key_3")
    wait_focus(running, "taxonList")
    ctrl(window, "Key_F")
    wait_focus(running, "speciesFilter")
    type_text(window, "ruddy duck")
    assert window.activeFocusItem().property("text") == "ruddy duck"
    wait_until(lambda: running.species.entry.get("common") == "Ruddy Duck")


@pytest.fixture
def long_trip(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    """A list with trips, one with a name too long for one line of the sighting pane."""
    path = tmp_path / "trips.pipit"
    import_bsxm(TRIPS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    database = sqlite3.connect(path)
    with database:
        database.execute("UPDATE trips SET name = ? WHERE xml_id = 'coast'", (LONG_TRIP,))
    database.close()
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def assert_badge_in_pane(running: Running, text: str, shot: str) -> None:
    """The badge with this text wraps inside the sighting pane, with nothing cut off."""
    from PySide6.QtTest import QTest
    from test_locations_screen import shown_items
    from test_special_screen import _find_item

    pane = _find_item(running.window.contentItem(), "sightingCount").parentItem().parentItem()
    QTest.qWait(100)  # the layout settles
    folder = os.environ.get("PIPIT_SHOTS")
    if folder:
        running.window.grabWindow().save(str(Path(folder) / f"{shot}.png"))

    items = list(shown_items(pane))
    past = [(item.metaObject().className(), item.property("text"), right)
            for item in items
            if (right := item.mapToItem(pane, item.boundingRect().topRight()).x())
            > pane.width() + 0.5]  # fmt: skip
    assert not past
    [label] = [item for item in items
               if item.property("text") == text and item.property("lineCount")]  # fmt: skip
    assert label.property("lineCount") > 1
    assert not label.property("truncated")
    assert label.property("contentWidth") <= label.width() + 0.5
    badge = label.parentItem().parentItem()
    assert badge.height() >= label.property("contentHeight")


def test_a_long_subspecies_badge_wraps_in_the_pane(running: Running) -> None:
    """#139: the name ran past the edge of the pane, and of the window."""
    species = running.species
    ctrl(running.window, "Key_3")
    wait_focus(running, "taxonList")
    type_text(running.window, "ruddy")
    wait_until(lambda: species.entry.get("common") == "Ruddy Duck")
    name = "Oxyura jamaicensis andina/Oxyura jamaicensis ferruginea"
    wait_until(lambda: species.sighting.get("asRecorded") == name)
    assert_badge_in_pane(running, name, "subspecies-badge")


def test_a_long_trip_badge_wraps_in_the_pane(long_trip: Running) -> None:
    """#139: the Trip badge could run past the edge as well."""
    species = long_trip.species
    ctrl(long_trip.window, "Key_3")
    wait_focus(long_trip, "taxonList")
    type_text(long_trip.window, "red-tailed")
    wait_until(lambda: species.sighting.get("trip") == LONG_TRIP)
    assert_badge_in_pane(long_trip, f"Trip: {LONG_TRIP}", "trip-badge")
