"""Saving, hiding, showing again and merging inferred trips give exactly Scythebill's file
(tools/oracle/TripOps.java on tests/fixtures/bsxm/inference.bsxm), and one undo takes each back."""

from __future__ import annotations

import gzip
import shutil
import sqlite3
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, dump

from pipit.domain.locations import predefined_locations
from pipit.inference.places import pack_outlines
from pipit.inference.settings import read_settings, set_hidden
from pipit.inference.sighting_days import SightingDays
from pipit.inference.trips import InferredTrip, infer_trips
from pipit.output.names import location_display_name
from pipit.storage import integrity, trip_ops
from pipit.storage.database import ListDatabase
from pipit.storage.list_preferences import preferences_text
from pipit.storage.lists import export_bsxm, import_bsxm

pytestmark = pytest.mark.scythebill
EXPECTED = FIXTURES.parent / "oracle" / "inferred_trips"
Trips = Callable[[str], int | InferredTrip]
Operation = Callable[[sqlite3.Connection, Trips], object]


def _edit(first_day: str, **changes: Any) -> Operation:
    def apply(c: sqlite3.Connection, trips: Trips) -> None:
        trip = trips(first_day)
        assert isinstance(trip, InferredTrip)
        shown = {"name": trip.name, "start": str(trip.start), "end": str(trip.end),
                 "location_xml_id": trip.location_id, "notes": ""}  # fmt: skip
        trip_ops.update_inferred_trip(c, trip, **{**shown, **changes})

    return apply


def _hide(*starts: str) -> Operation:
    def apply(c: sqlite3.Connection, trips: Trips) -> None:
        for start in starts:
            trip = trips(start)
            assert isinstance(trip, InferredTrip)
            set_hidden(c, trip.days, hidden=True)

    return apply


def _show(*days: str) -> Operation:
    return lambda c, _: set_hidden(c, [date.fromisoformat(day) for day in days], hidden=False)


def _merge(*trips: str) -> Operation:
    return lambda c, find: trip_ops.merge_trips(c, [find(trip) for trip in trips])


# The same as tools/oracle/run.sh. Inferred trips are named by their first day.
CASES: dict[str, list[Operation]] = {
    "edit_notes": [_edit("2019-10-30", notes="Hot")],
    "edit_name": [_edit("2019-10-30", name="Borneo")],
    "edit_all": [_edit("2018-07-06", name="Ruby", start="2018-07-05", end="2018-07-14",
                       location_xml_id="ruby", notes="Dry")],
    "edit_new_year": [_edit("2019-12-09", notes="Cold")],
    "edit_one_day": [_edit("2013-07-28", notes="Two stops")],
    "edit_twice": [_edit("2017-02-24", notes="A"), _edit("2017-09-24", notes="B")],
    "hide": [_hide("2019-10-30")],
    "hide_two": [_hide("2019-10-30"), _hide("2009-08-14")],
    "show_one": [_hide("2009-08-14", "2010-07-18"),
                 _show("2009-08-14", "2009-08-20", "2009-08-22")],
    "show_all": [_hide("2015-06-16"), _show("2015-06-16", "2015-06-17")],
    "merge_two": [_merge("2018-07-06", "2018-05-21")],
    "merge_same": [_merge("2017-02-24", "2017-09-24")],
    "merge_saved": [_merge("2018-02-27", "attached")],
    "merge_saved_first": [_merge("borneo", "2009-08-14", "spring")],
    "merge_no_place": [_merge("2013-07-28", "2013-08-23")],
}  # fmt: skip


@pytest.fixture(scope="module")
def imported(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("inferred") / "t.pipit"
    return import_bsxm(FIXTURES / "inference.bsxm", path, pack.base_taxonomy_id,
                       pack.base_taxon_ids(), predefined_locations(pack)).list_path  # fmt: skip


@pytest.mark.parametrize("case", CASES)
def test_changes_match_scythebill(case: str, pack: Any, imported: Path, tmp_path: Path) -> None:
    outlines = pack_outlines(pack)
    bundle = pack.location_display_names()

    def trips_of(connection: sqlite3.Connection) -> Trips:
        saved = dict(connection.execute("SELECT xml_id, id FROM trips"))
        inferred = {
            str(trip.start): trip
            for trip in infer_trips(
                SightingDays.from_database(connection, outlines),
                read_settings(preferences_text(connection), miles=False),
                lambda place: location_display_name(place, bundle),
            ).trips
        }
        return lambda name: saved.get(name) or inferred[name]

    path = tmp_path / "t.pipit"
    shutil.copy(imported, path)
    with ListDatabase.open(path) as database:
        before = dump(database.connection)
        for operation in CASES[case]:
            trips = trips_of(database.connection)
            with database.action(case) as connection:
                operation(connection, trips)
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
        for _ in CASES[case]:
            database.undo()
        assert dump(database.connection) == before
    expected = gzip.decompress((EXPECTED / f"{case}.bsxm.gz").read_bytes())
    assert (tmp_path / "out.bsxm").read_bytes() == expected
