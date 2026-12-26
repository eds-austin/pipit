"""The Trips screen driven by the keyboard (offscreen): choose a trip, edit it, move it to
another place, delete it, and undo each."""

from __future__ import annotations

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
    focused,
    key,
    type_text,
    wait_focus,
)

from pipit.domain.locations import predefined_locations
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
TRIPS = Path(__file__).parents[1] / "fixtures" / "bsxm" / "trips.bsxm"
NEW_LIST = Path(__file__).parents[1] / "fixtures" / "bsxm" / "new_list.scythebill.bsxm"
COAST = "SELECT name, notes, location_xml_id FROM trips WHERE xml_id = 'coast'"


def screen(running: Running) -> Any:
    """The Trips screen, found up from the focused item (screens sit behind loaders)."""
    item = running.window.activeFocusItem()
    while item is not None and item.objectName() != "tripsScreen":
        item = item.parentItem()
    return item


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "trips.pipit"
    import_bsxm(TRIPS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_trips_by_keyboard(running: Running) -> None:
    from PySide6.QtCore import Qt

    window = running.window
    trips = running.trips
    ctrl(window, "Key_5")
    wait_focus(running, "tripList")
    assert trips.trip["name"] == "Coast week"  # the newest
    assert trips.speciesCount == 5 and trips.sightingCount == 6

    # Down chooses the next trip; Up comes back.
    key(window, "Key_Down")
    wait_until(lambda: trips.trip["name"] == "Kent day")
    key(window, "Key_Up")
    wait_until(lambda: trips.trip["name"] == "Coast week")

    # F2 edits: a new name, Enter saves (and returns to the list).
    key(window, "Key_F2")
    wait_focus(running, "tripName")
    key(window, "Key_A", Qt.KeyboardModifier.ControlModifier)
    type_text(window, "Oregon coast")
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, COAST)[0][0] == "Oregon coast")
    wait_focus(running, "tripList")
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, COAST)[0][0] == "Coast week")

    # Ctrl+P: a new place, then Ctrl+S saves; its sightings at the Coast move along.
    ctrl(window, "Key_P")
    wait_focus(running, "tripPlaceFilter")
    type_text(window, "yaquina")
    key(window, "Key_Return")
    wait_focus(running, "tripName")
    ctrl(window, "Key_S")
    wait_until(lambda: database_rows(running, COAST)[0][2] == "yaqbay")
    assert database_rows(
        running,
        "SELECT count(*) FROM sightings WHERE trip_xml_id = 'coast' AND location_xml_id = 'yaqbay'",
    ) == [(3,)]
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, COAST)[0][2] == "coast")

    # Ctrl+Delete, Enter: the trip goes, its sightings stay; Ctrl+Z brings it back.
    sightings = database_rows(running, "SELECT count(*) FROM sightings")
    key(window, "Key_Delete", Qt.KeyboardModifier.ControlModifier)
    wait_focus(running, "confirmDeleteTrip")
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, COAST) == [])
    assert database_rows(running, "SELECT count(*) FROM sightings") == sightings
    assert trips.trip["name"] == "Kent day"
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, COAST) != [])


def test_edit_a_trips_list(running: Running) -> None:
    """Ctrl+E on a trip opens its list in Enter sightings (its undated birds at its location;
    its dated and elsewhere sightings stay out), marked as a recorded trip; a changed count,
    Ctrl+Enter saves, and one Ctrl+Z takes it back."""
    window = running.window
    entry = running.entry
    ctrl(window, "Key_5")
    wait_focus(running, "tripList")
    assert running.trips.trip["name"] == "Coast week"
    ctrl(window, "Key_E")
    wait_until(lambda: running.shell.property("currentKey") == "enter")
    session = entry.session
    assert entry.property("isTrip")
    assert session.trip.editing == "coast"
    assert (entry.property("dateText"), entry.property("endDateText")) == (
        "2026-07-01", "2026-07-08",
    )  # fmt: skip
    assert entry.property("tripName") == "Coast week"
    assert entry.property("tripNotes") == "Fog every morning"
    assert len(session.slot("A").replaces) == 2 and len(session.rows) == 2
    assert any("Not loaded: 3" in problem for problem in entry.property("problems"))
    # Back to a day is refused while the recorded trip is open.
    entry.setTrip(False)
    assert entry.property("isTrip")

    mallard = session.find_row(session.display_taxonomy_id, "spAnaspla")
    assert mallard is not None and entry.setCount(mallard, "A", "6")
    ctrl(window, "Key_Return")
    wait_until(lambda: entry.session is not None and not entry.session.rows)
    counts = database_rows(
        running,
        "SELECT count FROM sightings WHERE trip_xml_id = 'coast' AND taxon_id = 'spAnaspla' "
        "AND location_xml_id = 'coast' AND date IS NULL",
    )
    assert counts == [("6",)]
    assert (
        database_rows(running, "SELECT count(*) FROM sightings WHERE trip_xml_id = 'coast'")[0][0]
        == 5
    )
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(
        running,
        "SELECT count FROM sightings WHERE trip_xml_id = 'coast' AND taxon_id = 'spAnaspla' "
        "AND location_xml_id = 'coast' AND date IS NULL",
    ) == [(None,)])  # fmt: skip


NEW_TRIP = "SELECT xml_id, location_xml_id, start_date, end_date, notes FROM trips WHERE name = ?"


def test_new_trip_by_keyboard(running: Running) -> None:
    """Insert empties the trip's form for a new trip; Tab through name and dates, Ctrl+P its
    location, Enter adds it (chosen, with its ID from its name) and Ctrl+Z takes it back.
    Esc leaves a new trip unmade."""
    window = running.window
    trips = running.trips
    ctrl(window, "Key_5")
    wait_focus(running, "tripList")
    count = trips.tripCount

    key(window, "Key_Insert")
    wait_focus(running, "tripName")
    assert screen(running).property("creating")
    type_text(window, "Lake Merritt week")
    key(window, "Key_Tab")
    wait_focus(running, "tripStart")
    type_text(window, "2026-09-01")
    key(window, "Key_Tab")
    wait_focus(running, "tripEnd")
    type_text(window, "2026-09-05")
    ctrl(window, "Key_P")
    wait_focus(running, "tripPlaceFilter")
    type_text(window, "lake merritt")
    key(window, "Key_Return")
    wait_focus(running, "tripName")
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, NEW_TRIP, ("Lake Merritt week",))
               == [("lamewe", "lakmer", "2026-09-01", "2026-09-05", None)])  # fmt: skip
    wait_focus(running, "tripList")
    assert trips.trip["name"] == "Lake Merritt week" and trips.tripCount == count + 1
    ctrl(window, "Key_Z")
    wait_until(lambda: trips.tripCount == count)

    # Esc: nothing is added, and the form shows the chosen trip again.
    key(window, "Key_Insert")
    wait_focus(running, "tripName")
    type_text(window, "Never made")
    key(window, "Key_Escape")
    wait_focus(running, "tripList")
    assert trips.tripCount == count
    assert database_rows(running, NEW_TRIP, ("Never made",)) == []

    # A refused trip (no dates) stays in the form, with the reason on the status line.
    key(window, "Key_Insert")
    wait_focus(running, "tripName")
    type_text(window, "Undated")
    key(window, "Key_Return")
    assert trips.tripCount == count
    assert focused(running) == "tripName" and screen(running).property("creating")
    key(window, "Key_Escape")


def test_first_trip_from_the_empty_screen(qapp: object, pack: Any, built_pack: Path,
                                          tmp_path: Path) -> None:  # fmt: skip
    """A list with no trips: the empty screen offers New trip, and Insert makes the first."""
    path = tmp_path / "empty.pipit"
    import_bsxm(NEW_LIST, path, pack.base_taxonomy_id, pack.base_taxon_ids())
    running = _start(path, built_pack, tmp_path / "backups")
    try:
        window = running.window
        ctrl(window, "Key_5")
        wait_until(lambda: running.shell.property("currentKey") == "trips")
        assert running.trips.tripCount == 0
        key(window, "Key_Insert")
        wait_focus(running, "tripName")
        type_text(window, "First")
        key(window, "Key_Tab")
        type_text(window, "2026-10")
        key(window, "Key_Tab")
        type_text(window, "2026-10")
        key(window, "Key_Return")
        wait_until(lambda: running.trips.tripCount == 1)
        assert database_rows(running, NEW_TRIP, ("First",)) == [
            ("first", None, "2026-10", "2026-10", None)
        ]
    finally:
        _stop(running)


TRIPS_BY_NAME = "SELECT name, start_date, end_date, location_xml_id FROM trips ORDER BY ord"


def test_trips_from_visits_in_locations(running: Running) -> None:
    from test_locations_screen import filter_to, place

    window = running.window
    locations = running.locations
    before = database_rows(running, TRIPS_BY_NAME)
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    filter_to(running, "lake")
    assert place(running) == "Lake Merritt"

    # Ctrl+E into its visits, T converts the one under the cursor (Enter confirms)
    ctrl(window, "Key_E")
    wait_focus(running, "visitList")
    key(window, "Key_T")
    wait_focus(running, "confirmTrip")
    key(window, "Key_Return")
    wait_until(lambda: len(database_rows(running, TRIPS_BY_NAME)) == len(before) + 1)
    assert database_rows(running, TRIPS_BY_NAME)[-1] == (
        "Lake Merritt, 1/1/26",
        "2026-01-01",
        "2026-01-01",
        "lakmer",
    )
    assert database_rows(
        running, "SELECT count(*) FROM sightings WHERE location_xml_id = 'lakmer' AND date "
                 "IS NULL AND trip_xml_id IS NOT NULL") != [(0,)]  # fmt: skip
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, TRIPS_BY_NAME) == before)

    # Space marks visits at two places; T makes one trip over them
    wait_focus(running, "visitList")
    key(window, "Key_Space")
    wait_until(lambda: locations.markedVisits == 1)
    key(window, "Key_Escape")
    wait_focus(running, "placeTree")
    filter_to(running, "muir")
    ctrl(window, "Key_E")
    wait_focus(running, "visitList")
    key(window, "Key_Space")
    wait_until(lambda: locations.markedVisits == 2)
    key(window, "Key_T")
    wait_focus(running, "confirmTrip")
    key(window, "Key_Return")
    wait_until(lambda: len(database_rows(running, TRIPS_BY_NAME)) == len(before) + 1)
    name, start, end, _ = database_rows(running, TRIPS_BY_NAME)[-1]
    assert (start, end) == ("2026-01-01", "2026-05-05") and name.endswith(", 1/2026-5/2026")
    assert locations.markedVisits == 0
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, TRIPS_BY_NAME) == before)


def test_automatic_trips(running: Running) -> None:
    from PySide6.QtCore import Qt

    window = running.window
    trips = running.trips
    before = database_rows(running, TRIPS_BY_NAME)
    ctrl(window, "Key_5")
    wait_focus(running, "tripList")
    key(window, "Key_T", Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    wait_focus(running, "automaticExcludeFilter")
    assert trips.automaticTripCount == 5

    # Leave the Bay Area (and Point Reyes' Lighthouse, inside it) out
    type_text(window, "bay area")
    wait_until(lambda: trips.choices_model.rowCount() > 0)
    key(window, "Key_Return")
    wait_until(lambda: trips.automaticTripCount == 3)
    assert [place["name"] for place in trips.excludedPlaces] == ["Bay Area"]

    # Enter with nothing typed creates them: one undo step
    key(window, "Key_Return")
    wait_until(lambda: len(database_rows(running, TRIPS_BY_NAME)) == len(before) + 3)
    wait_focus(running, "tripList")
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, TRIPS_BY_NAME) == before)


def test_merge_trips_by_keyboard(running: Running) -> None:
    """Space marks Coast week, then Kent day; Ctrl+Shift+M shows the trip they'll make, and
    Enter merges them into it, deleting them (their sightings move); Ctrl+Z undoes it."""
    from PySide6.QtCore import Qt

    window = running.window
    trips = running.trips
    ctrl(window, "Key_5")
    wait_focus(running, "tripList")
    key(window, "Key_M", Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert focused(running) == "tripList"  # nothing marked: no dialog
    key(window, "Key_Space")
    wait_until(lambda: trips.markedTrips == 1)
    key(window, "Key_Down")
    key(window, "Key_Space")
    wait_until(lambda: trips.markedTrips == 2)
    key(window, "Key_M", Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    wait_focus(running, "confirmMergeTrips")
    preview = trips.mergePreview
    assert preview["name"] == "Coast week, Kent day"
    assert preview["names"] == ["Coast week", "Kent day"] and preview["sightings"] == 6
    assert database_rows(running, "SELECT count(*) FROM trips") == [(4,)]  # only a preview
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, "SELECT xml_id FROM trips ORDER BY ord")
               == [("spring",), ("span",), ("cowekd",)])  # fmt: skip
    wait_focus(running, "tripList")
    assert trips.trip["name"] == "Coast week, Kent day" and trips.markedTrips == 0
    assert database_rows(
        running, "SELECT count(*) FROM sightings WHERE trip_xml_id = 'cowekd'"
    ) == [(6,)]
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, "SELECT count(*) FROM trips") == [(4,)])
    assert database_rows(running, COAST)[0][0] == "Coast week"


def test_the_filter_keeps_its_spaces(running: Running) -> None:
    """A space typed in the filter stays there, so two words of a name can be found (#136)."""
    window = running.window
    ctrl(window, "Key_5")
    wait_focus(running, "tripList")
    ctrl(window, "Key_F")
    wait_focus(running, "tripFilter")
    type_text(window, "kent day")
    assert window.activeFocusItem().property("text") == "kent day"
    wait_until(lambda: running.trips.trip.get("name") == "Kent day")
