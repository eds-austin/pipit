"""Inferred trips on Locations and in the timeline, driven by the keyboard (offscreen): listed
with the saved ones, opened on Trips, and saved by a paste."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from qt_wait import wait_until
from test_enter_screen import (
    Running,
    _start,
    _stop,
    alt,
    ctrl,
    database_rows,
    focused,
    key,
    type_text,
    wait_focus,
)
from test_special_screen import _item

from pipit.domain.locations import predefined_locations
from pipit.inference.settings import set_hidden
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
INFERENCE = Path(__file__).parents[1] / "fixtures" / "bsxm" / "inference.bsxm"
SAVED = "SELECT xml_id, name FROM trips ORDER BY ord"
MALAYSIA_2019 = "~inferred-2019-10-30"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "inferred.pipit"
    import_bsxm(INFERENCE, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    started.app.update_settings(distance_unit="km")
    yield started
    wait_until(lambda: not started.trips._inferred.working_out)
    _stop(started)


def ready(running: Running) -> None:
    wait_until(lambda: running.trips._inferred.current)


def shot(running: Running, name: str) -> None:
    """A screenshot for checking the look by eye, if asked for."""
    folder = os.environ.get("PIPIT_SHOTS")
    if folder:
        from PySide6.QtTest import QTest

        QTest.qWait(400)
        running.window.grabWindow().save(str(Path(folder) / f"{name}.png"))


def ids(trips: Any) -> list[str]:
    return [row["xmlId"] for row in trips.rows_model.rows()]


def go_to_malaysia(running: Running) -> None:
    ctrl(running.window, "Key_4")
    wait_focus(running, "placeTree")
    running.locations.showPlace("_ct_malays")
    assert running.locations.details["name"] == "Malaysia"
    ready(running)


def choose_trip(running: Running, trip_id: str) -> None:
    ctrl(running.window, "Key_R")
    wait_focus(running, "placeTrips")
    key(running.window, "Key_Home")
    for _ in ids(running.locations.trips):
        if running.locations.trips.chosenId == trip_id:
            return
        key(running.window, "Key_Down")
    raise AssertionError(f"no trip {trip_id}")


def open_timeline(running: Running, year: int) -> Any:
    ctrl(running.window, "Key_7")
    alt(running.window, "Key_5")
    wait_until(lambda: running.special.report == "timeline")
    running.special.run_now()
    timeline = running.special.timeline
    timeline.select(next(i for i, p in enumerate(timeline._shown) if p.first_day.year == year))
    return timeline


def test_a_location_lists_its_trips_and_those_inside_it(running: Running) -> None:
    window = running.window
    go_to_malaysia(running)
    trips = running.locations.trips
    rows = trips.rows_model.rows()
    assert [(row["name"], row["dates"], row["inferred"]) for row in rows[:1]] == [
        ("Malaysia", "30 Oct 2019 – 15 Nov 2019", True)
    ]
    assert ("borneo", False) in [(row["xmlId"], row["inferred"]) for row in rows]
    assert any(row["inferred"] and row["place"] != "Malaysia" for row in rows)  # inside it
    choose_trip(running, MALAYSIA_2019)
    shot(running, "locations-trips")

    # An inferred one opens on Trips, where it can be changed; a saved one in Enter sightings.
    key(window, "Key_Return")
    wait_until(lambda: running.shell.currentKey == "trips")
    assert running.trips.trip["xmlId"] == MALAYSIA_2019
    wait_focus(running, "tripList")
    alt(window, "Key_Left")
    wait_focus(running, "placeTree")
    choose_trip(running, "borneo")
    key(window, "Key_Return")
    wait_until(lambda: running.shell.currentKey == "enter")


def test_left_and_right_go_between_visits_and_trips(running: Running) -> None:
    window = running.window
    go_to_malaysia(running)
    running.locations.showPlace("kinabalu")
    ctrl(window, "Key_E")
    wait_focus(running, "visitList")
    key(window, "Key_Right")
    wait_focus(running, "placeTrips")
    key(window, "Key_Left")
    wait_focus(running, "visitList")
    shot(running, "locations-visits")
    key(window, "Key_Escape")
    wait_focus(running, "placeTree")


def test_pasting_onto_an_inferred_trip_saves_it_first(running: Running) -> None:
    window = running.window
    before = database_rows(running, SAVED)
    go_to_malaysia(running)
    (other,) = database_rows(
        running, "SELECT id FROM sightings WHERE date = '2019-04-05' LIMIT 1"
    )[0]  # fmt: skip
    running.app.cut.toggle(other)
    choose_trip(running, MALAYSIA_2019)
    listed = len(ids(running.locations.trips))
    ctrl(window, "Key_V")
    assert database_rows(running, SAVED) == [*before, ("019mal", "2019 Malaysia")]
    assert database_rows(
        running, f"SELECT trip_xml_id, date, location_xml_id FROM sightings WHERE id = {other}"
    ) == [("019mal", None, "_ct_malays")]
    for _ in range(2):  # in its place, chosen, before and after a new look
        assert running.locations.trips.chosenId == "019mal"
        assert MALAYSIA_2019 not in ids(running.locations.trips)
        assert len(ids(running.locations.trips)) == listed
        ready(running)
    assert focused(running) == "placeTrips"
    ctrl(window, "Key_Z")
    ready(running)
    assert database_rows(running, SAVED) == before
    assert MALAYSIA_2019 in ids(running.locations.trips)

    # The saved trip is gone, and no other is chosen for it: a paste has nowhere to go.
    assert running.locations.trips.chosenId == ""
    running.app.cut.toggle(other)
    ctrl(window, "Key_V")
    assert database_rows(running, SAVED) == before
    key(window, "Key_Down")
    assert running.locations.trips.chosenId == MALAYSIA_2019


def click(running: Running, name: str) -> None:
    from PySide6.QtTest import QTest

    item = _item(running, name)
    middle = item.mapToScene(item.boundingRect().center()).toPoint()
    QTest.mouseClick(running.window, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, middle)  # fmt: skip


def test_clicking_a_tab_takes_the_keys_to_its_list(running: Running) -> None:
    """Or Enter and Ctrl+V would act on a list that's hidden."""
    go_to_malaysia(running)
    choose_trip(running, MALAYSIA_2019)
    click(running, "placeTab_visits")  # none here
    wait_focus(running, "visitList")
    click(running, "placeTab_trips")
    wait_focus(running, "placeTrips")
    timeline = open_timeline(running, 2019)
    ctrl(running.window, "Key_R")
    key(running.window, "Key_Right")
    wait_focus(running, "periodSpecies")
    click(running, "periodTab_trips")
    wait_focus(running, "periodTrips")

    # Sightings aren't pasted in reports: it says so.
    messages: list[str] = []
    running.app.message.connect(messages.append)
    assert timeline.browser.trips.chosenId == MALAYSIA_2019
    ctrl(running.window, "Key_V")
    assert len(messages) == 1


def test_from_the_tree_a_paste_still_goes_to_the_location(running: Running) -> None:
    window = running.window
    before = database_rows(running, SAVED)
    go_to_malaysia(running)
    (other,) = database_rows(
        running, "SELECT id FROM sightings WHERE date = '2019-04-05' LIMIT 1"
    )[0]  # fmt: skip
    running.app.cut.toggle(other)
    choose_trip(running, MALAYSIA_2019)
    key(window, "Key_Escape")
    wait_focus(running, "placeTree")
    ctrl(window, "Key_V")
    assert database_rows(
        running, f"SELECT trip_xml_id, date, location_xml_id FROM sightings WHERE id = {other}"
    ) == [(None, "2019-04-05", "_ct_malays")]
    assert database_rows(running, SAVED) == before


def test_a_paste_from_the_palette_goes_to_the_chosen_trip(running: Running) -> None:
    """The palette has the keys meanwhile, but the trip is still what was chosen."""
    window = running.window
    go_to_malaysia(running)
    (other,) = database_rows(
        running, "SELECT id FROM sightings WHERE date = '2019-04-05' LIMIT 1"
    )[0]  # fmt: skip
    running.app.cut.toggle(other)
    choose_trip(running, MALAYSIA_2019)
    ctrl(window, "Key_K")
    wait_until(lambda: focused(running) != "placeTrips")
    type_text(window, "paste")
    key(window, "Key_Return")
    wait_until(lambda: database_rows(
        running, f"SELECT trip_xml_id FROM sightings WHERE id = {other}") == [("019mal",)]
    )  # fmt: skip


def test_another_location_or_year_chooses_no_other_trip(running: Running) -> None:
    """Rather than the one that happens to be as far down."""
    go_to_malaysia(running)
    trips = running.locations.trips
    trips.choose(MALAYSIA_2019)
    running.locations.showPlace("kinabalu")
    assert ids(trips) and trips.chosenId == ""
    trips.choose("~inferred-2013-03-06")
    running.locations.showPlace("_ct_malays")
    assert trips.chosenId == "~inferred-2013-03-06"  # the same trip, listed here too
    timeline = open_timeline(running, 2019)
    timeline.browser.trips.select(2)
    timeline.select(next(i for i, p in enumerate(timeline._shown) if p.first_day.year == 2018))
    assert ids(timeline.browser.trips) and timeline.browser.trips.chosenId == ""


def test_the_timeline_lists_a_years_trips(running: Running) -> None:
    window = running.window
    timeline = open_timeline(running, 2019)
    ready(running)
    trips = timeline.browser.trips
    assert ids(trips) == [i for i in ids(trips) if i.startswith("~inferred-2019")]
    assert ids(trips) == sorted(ids(trips), reverse=True)  # newest first
    assert ids(trips)[0] == MALAYSIA_2019  # the next one ends in 2020
    assert all(row["inferred"] for row in trips.rows_model.rows())

    # By keyboard: into the species, on to the visits and the trips, and back.
    ctrl(window, "Key_R")
    key(window, "Key_Right")
    wait_focus(running, "periodSpecies")
    key(window, "Key_Right")
    wait_focus(running, "periodVisits")
    key(window, "Key_Right")
    wait_focus(running, "periodTrips")
    shot(running, "timeline-trips")
    key(window, "Key_Left")
    wait_focus(running, "periodVisits")
    key(window, "Key_Right")
    key(window, "Key_Return")
    wait_until(lambda: running.shell.currentKey == "trips")
    assert running.trips.trip["xmlId"] == MALAYSIA_2019


def test_trips_arriving_keep_whats_chosen_in_the_timeline(running: Running) -> None:
    timeline = open_timeline(running, 2019)
    ready(running)
    browser = timeline.browser
    browser.selectSpecies(0)
    browser.trips.select(1)
    chosen = browser.trips.chosenId
    running.trips._inferred._list_changed()  # as if something it doesn't show had changed
    ready(running)
    assert browser.speciesIndex == 0 and browser.trips.chosenId == chosen


def test_only_worked_out_where_they_show(running: Running) -> None:
    """Going between the screens that show them keeps them up to date; others don't ask."""
    inferred = running.trips._inferred
    ctrl(running.window, "Key_7")  # the family report
    assert not inferred.working_out and not inferred.current
    open_timeline(running, 2019)
    ready(running)
    for screen in ("Key_5", "Key_4", "Key_5", "Key_7"):
        ctrl(running.window, screen)
        days = inferred.trips[0].days
        assert running.app.edits.apply("Hide", lambda c, d=days: set_hidden(c, d, hidden=True))
        ready(running)
    alt(running.window, "Key_1")
    assert running.app.undo() is not False
    assert not inferred.current and not inferred.working_out
    key(running.window, "Key_5", Qt.KeyboardModifier.AltModifier)
    ready(running)
