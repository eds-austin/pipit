"""Inferred trips on the Trips screen, driven by the keyboard (offscreen): listed among the
saved ones, saved by the first change, hidden as "not a trip" and shown again, and merged."""

from __future__ import annotations

import json
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, Qt
from qt_wait import wait_until
from test_dialogs import dialog_open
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
from pipit.inference.settings import PREFERENCES_CLASS, set_hidden
from pipit.storage.lists import import_bsxm
from pipit.storage.trip_ops import delete_trip

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
INFERENCE = Path(__file__).parents[1] / "fixtures" / "bsxm" / "inference.bsxm"
CONTROL_SHIFT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
SAVED = "SELECT xml_id, name, start_date, end_date, location_xml_id, notes FROM trips ORDER BY ord"
MALAYSIA_DAYS = ["2019-10-30", "2019-10-31", "2019-11-05", "2019-11-06", "2019-11-09",
                 "2019-11-14", "2019-11-15"]  # fmt: skip


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "inferred.pipit"
    import_bsxm(INFERENCE, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    started.app.update_settings(distance_unit="km")
    ctrl(started.window, "Key_5")
    ready(started)
    wait_focus(started, "tripList")
    yield started
    ready(started)
    _stop(started)


def ready(running: Running) -> None:
    """Wait for the inferred trips as the list now has them."""
    wait_until(lambda: running.trips._inferred.current)


def qapp_events() -> None:
    """Let what's queued happen (a late ``Qt.callLater`` too)."""
    for _ in range(5):
        QCoreApplication.processEvents()


def names(running: Running) -> list[str]:
    return [row["name"] for row in running.trips.trips_model.rows()]


def choose(running: Running, trip_id: str) -> None:
    """Down the list to the trip with this ID."""
    key(running.window, "Key_Home")
    for _ in range(running.trips.trips_model.rowCount()):
        if running.trips.trip["xmlId"] == trip_id:
            return
        key(running.window, "Key_Down")
    raise AssertionError(f"no trip {trip_id}")


def hidden_dates(running: Running) -> list[str]:
    (text,) = database_rows(running, "SELECT json FROM report_prefs")[0]
    found: list[str] = json.loads(text)[PREFERENCES_CLASS]["hiddenDates"]
    return found


def test_listed_among_saved_trips_by_date(running: Running) -> None:
    rows = running.trips.trips_model.rows()
    assert [(row["name"], row["inferred"]) for row in rows[:3]] == [
        ("Netherlands and France", True), ("Malaysia", True), ("Okanogan", True),
    ]  # fmt: skip
    mindo = next(i for i, row in enumerate(rows) if row["name"] == "Mindo")
    assert not rows[mindo]["inferred"]
    assert (rows[mindo - 1]["name"], rows[mindo + 1]["name"]) == ("Kenya", "Seychelles")
    assert running.trips.trip["dates"] == "9 Dec 2019 – 5 Jan 2020"
    assert running.trips.speciesCount > 0 and running.trips.sightingCount > 0

    # The filter finds them by name.
    type_text(running.window, "malays")
    wait_until(lambda: set(names(running)) == {"Malaysia", "Sabah, Malaysia"})


def test_the_first_edit_saves_one(running: Running) -> None:
    window = running.window
    trips = running.trips
    before = database_rows(running, SAVED)
    choose(running, "~inferred-2019-10-30")
    listed = len(names(running))
    key(window, "Key_F2")
    wait_focus(running, "tripName")
    for _ in range(3):
        key(window, "Key_Tab")
    key(window, "Key_Tab")
    wait_focus(running, "tripNotes")
    type_text(window, "Hot")
    key(window, "Key_Return")
    saved = ("019mal", "2019 Malaysia", "2019-10-30", "2019-11-15", "_ct_malays", "Hot")
    wait_until(lambda: database_rows(running, SAVED) == [*before, saved])
    # The saved trip takes the inferred one's place, chosen, before and after a new look.
    for _ in range(2):
        assert trips.trip["name"] == "2019 Malaysia" and not trips.trip["inferred"]
        assert len(names(running)) == listed and "Malaysia" not in names(running)[:3]
        ready(running)
    wait_focus(running, "tripList")

    ctrl(window, "Key_Z")
    ready(running)
    assert database_rows(running, SAVED) == before
    assert names(running)[1] == "Malaysia"


def test_an_edit_being_typed_outlives_a_new_look(running: Running) -> None:
    window = running.window
    choose(running, "~inferred-2019-10-30")
    key(window, "Key_F2")
    wait_focus(running, "tripName")
    key(window, "Key_A", Qt.KeyboardModifier.ControlModifier)
    type_text(window, "Borneo")
    running.trips._inferred._list_changed()  # as if something it doesn't show had changed
    assert not running.trips._inferred.current
    key(window, "Key_Return")  # too soon: nothing's saved, and the form keeps it
    assert focused(running) == "tripName"
    ready(running)
    assert window.activeFocusItem().property("text") == "Borneo"
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, SAVED)[-1][:2] == ("019mal", "Borneo"))


def test_not_a_trip_and_shown_again(running: Running) -> None:
    window = running.window
    trips = running.trips
    key(window, "Key_H", CONTROL_SHIFT)
    assert focused(running) == "tripList"  # none hidden: no dialog
    choose(running, "~inferred-2019-10-30")
    key(window, "Key_Delete", Qt.KeyboardModifier.ControlModifier)
    wait_focus(running, "confirmNotATrip")
    key(window, "Key_Return")
    wait_until(lambda: "Malaysia" not in names(running)[:3])
    wait_focus(running, "tripList")
    assert trips.trip["name"] == "Okanogan"  # the one now in its place
    assert hidden_dates(running) == MALAYSIA_DAYS
    ready(running)
    assert trips.trip["name"] == "Okanogan" and trips.hiddenTripCount == 1

    key(window, "Key_H", CONTROL_SHIFT)
    wait_focus(running, "hiddenTripList")
    assert [(row["name"], row["dates"], row["days"]) for row in trips.hidden_model.rows()] == [
        ("Malaysia", "30 Oct 2019 – 15 Nov 2019", 7)
    ]
    key(window, "Key_Return")
    ready(running)
    assert trips.trip["xmlId"] == "~inferred-2019-10-30"  # back, and chosen
    assert hidden_dates(running) == [] and trips.hiddenTripCount == 0
    wait_focus(running, "tripList")
    ctrl(window, "Key_Z")
    ready(running)
    assert hidden_dates(running) == MALAYSIA_DAYS


def test_merged_with_a_saved_trip(running: Running) -> None:
    window = running.window
    trips = running.trips
    before = database_rows(running, SAVED)
    choose(running, "~inferred-2018-02-27")
    key(window, "Key_Space")
    key(window, "Key_Down")
    assert trips.trip["name"] == "Mindo"
    key(window, "Key_Space")
    wait_until(lambda: trips.markedTrips == 2)
    key(window, "Key_M", CONTROL_SHIFT)
    wait_focus(running, "confirmMergeTrips")
    assert trips.mergePreview["names"] == ["Kenya", "Mindo"]
    assert trips.mergePreview["sightings"] > 0 and trips.mergePreview["saved"] == 1
    assert database_rows(running, SAVED) == before  # only a preview
    key(window, "Key_Return")
    merged = ("kenmin", "Kenya, Mindo", "2018-02-01", "2018-03-05", None, None)
    wait_until(lambda: database_rows(running, SAVED)
               == [*(row for row in before if row[1] != "Mindo"), merged])  # fmt: skip
    ready(running)
    assert trips.trip["name"] == "Kenya, Mindo" and trips.markedTrips == 0
    assert not any(row["name"] == "Mindo" for row in trips.trips_model.rows())
    ctrl(window, "Key_Z")
    assert database_rows(running, SAVED) == before


def test_pasting_onto_one_saves_it(running: Running) -> None:
    window = running.window
    before = database_rows(running, SAVED)
    choose(running, "~inferred-2019-10-30")
    (own,) = database_rows(running, "SELECT id FROM sightings WHERE date = '2019-10-30' "
                           "AND location_xml_id = 'kinabalu'")[0]  # fmt: skip
    running.app.cut.toggle(own)
    ctrl(window, "Key_V")  # already on it: nothing to save
    assert database_rows(running, SAVED) == before
    running.app.cut.clear()
    (other,) = database_rows(running, "SELECT id FROM sightings WHERE date = '2019-04-05' LIMIT 1")[
        0
    ]
    running.app.cut.toggle(other)
    ctrl(window, "Key_V")
    wait_until(lambda: len(database_rows(running, SAVED)) == len(before) + 1)
    assert database_rows(running, "SELECT trip_xml_id, date, location_xml_id FROM sightings "
                         f"WHERE id = {other}") == [("019mal", None, "_ct_malays")]  # fmt: skip
    assert running.trips.trip["name"] == "2019 Malaysia"
    ready(running)
    ctrl(window, "Key_Z")
    assert database_rows(running, SAVED) == before


def test_its_list_cannot_be_edited_but_its_report_can_be_made(running: Running) -> None:
    window = running.window
    choose(running, "~inferred-2019-10-30")
    ctrl(window, "Key_E")
    assert running.shell.property("currentKey") == "trips"
    ctrl(window, "Key_T")
    wait_until(lambda: focused(running) != "tripList")
    key(window, "Key_Return")
    wait_until(lambda: running.reports.hasTripReport, timeout=30)
    assert "Malaysia" in running.reports.tripReportTitle


@pytest.mark.parametrize("opening", ["Key_F1", "Key_K"])
@pytest.mark.parametrize("empty", [False, True], ids=["listed", "empty"])
def test_trips_arriving_behind_a_dialog_leave_the_keys_working(
    running: Running, opening: str, empty: bool
) -> None:
    """The rows are made again, and with them the one the keys would go back to."""
    window = running.window
    inferred = running.trips._inferred
    held: list[Any] = []
    run, inferred._run = inferred._run, lambda _name, work: held.append(work)
    if empty:
        for (row,) in database_rows(running, "SELECT id FROM trips"):
            assert running.app.edits.apply("Delete", partial(delete_trip, row=row))
        while held:  # stay empty until the dialog is open
            held.pop()
            inferred._running = False
        inferred._another_list()
        running.trips._reload()
        assert not running.trips.hasTrips
    else:
        inferred._list_changed()
    if opening == "Key_K":
        ctrl(window, opening)
    else:
        key(window, opening)
    wait_until(lambda: dialog_open(window))
    wait_until(lambda: focused(running) != "tripList" and window.activeFocusItem() is not None)
    inside = window.activeFocusItem()
    inferred._run = run
    held.pop()()
    ready(running)
    qapp_events()
    assert running.trips.hasTrips
    assert window.activeFocusItem() == inside  # the dialog keeps them while it's open
    key(window, "Key_Escape")
    wait_until(lambda: not dialog_open(window))
    wait_focus(running, "tripList")
    chosen = running.trips.trip["xmlId"]
    key(window, "Key_Down")
    assert running.trips.trip["xmlId"] != chosen


def hold(running: Running) -> list[Any]:
    """Hold back the next look for trips: it's in the list once the screen asks for it."""
    held: list[Any] = []
    inferred = running.trips._inferred
    run = inferred._run

    def wait(_name: str, work: Any) -> None:
        inferred._run = run
        held.append(work)

    inferred._run = wait
    return held


def test_another_distance_unit_works_them_out_again(running: Running) -> None:
    """The trip report dialog, on this screen, can change it."""
    running.app.update_settings(distance_unit="mi")
    ready(running)
    choose(running, "~inferred-2019-10-30")
    assert running.trips.hideTrip(running.trips.trip["row"])


@pytest.mark.parametrize("opening", ["Key_P", "Key_Delete"])
def test_first_trips_arriving_behind_a_trips_dialog(running: Running, opening: str) -> None:
    trips, window = running.trips, running.window
    held = hold(running)
    trips._inferred._another_list()
    trips._another_list()
    saved = trips.trip["xmlId"]
    assert not trips.trip["inferred"]
    ctrl(window, opening)
    wait_until(lambda: dialog_open(window))
    held.pop()()
    ready(running)
    qapp_events()
    assert trips.trip["xmlId"] == saved and dialog_open(window)


def test_a_dialog_closes_when_its_trip_goes(running: Running) -> None:
    """Rather than ask about the trip now in its place."""
    trips, window = running.trips, running.window
    choose(running, "~inferred-2019-10-30")
    days = trips._inferred.find("~inferred-2019-10-30").days
    held = hold(running)
    assert running.app.edits.apply("Hide", lambda c: set_hidden(c, days, hidden=True))
    ctrl(window, "Key_Delete")
    wait_focus(running, "confirmNotATrip")
    held.pop()()
    ready(running)
    wait_until(lambda: not dialog_open(window))
    assert trips.trip["xmlId"] != "~inferred-2019-10-30"
    wait_focus(running, "tripList")


def test_typing_outlives_a_trip_shown_again(running: Running) -> None:
    trips, window = running.trips, running.window
    choose(running, "~inferred-2019-10-30")
    held = hold(running)
    assert trips.hideTrip(trips.trip["row"])
    messages: list[str] = []
    running.app.message.connect(messages.append)
    key(window, "Key_H", CONTROL_SHIFT)  # too soon to list it
    assert messages == ["Still working out your trips: try again in a moment"]
    held.pop()()
    ready(running)
    held = hold(running)
    assert trips.showAgain(0)
    choose(running, "~inferred-2018-02-27")
    key(window, "Key_F2")
    wait_focus(running, "tripName")
    key(window, "Key_A", Qt.KeyboardModifier.ControlModifier)
    type_text(window, "Safari")
    held.pop()()
    ready(running)
    assert trips.trip["xmlId"] == "~inferred-2018-02-27"
    assert window.activeFocusItem().property("text") == "Safari"
