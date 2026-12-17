"""A trip left without sightings is deleted, as Scythebill's ``deleteEmptiedTrips`` does
(7973e567c), on tests/fixtures/bsxm/trips.bsxm; one undo brings it back."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, dump

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import parse_partial_date
from pipit.storage import sighting_ops, trip_ops
from pipit.storage.database import ListDatabase
from pipit.storage.emptied_trips import TripSpan, part_of_trip, trips_of
from pipit.storage.lists import import_bsxm


@pytest.fixture
def trips_list(pack: Any, tmp_path: Path) -> Path:
    return import_bsxm(FIXTURES / "trips.bsxm", tmp_path / "t.pipit", pack.base_taxonomy_id,
                       pack.base_taxon_ids(), predefined_locations(pack)).list_path  # fmt: skip


def _trips(connection: sqlite3.Connection) -> list[str]:
    return [xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM trips ORDER BY ord")]


def _attached(connection: sqlite3.Connection, trip: str) -> list[int]:
    return [row for (row,) in connection.execute(
        "SELECT id FROM sightings WHERE trip_xml_id = ? ORDER BY ord", (trip,))]  # fmt: skip


@pytest.mark.scythebill
def test_deleting_a_trips_last_sighting_deletes_the_trip(trips_list: Path) -> None:
    with ListDatabase.open(trips_list) as database:
        before = dump(database.connection)
        (only,) = _attached(database.connection, "oneday")
        with database.action("Delete") as connection:
            sighting_ops.delete_sighting(connection, only)
        assert "oneday" not in _trips(database.connection)
        assert database.undo() == "Delete"
        assert dump(database.connection) == before


@pytest.mark.scythebill
def test_a_trip_with_sightings_left_stays(trips_list: Path) -> None:
    with ListDatabase.open(trips_list) as database:
        first, *rest = _attached(database.connection, "coast")
        assert rest
        with database.action("Delete") as connection:
            sighting_ops.delete_sighting(connection, first)
        assert "coast" in _trips(database.connection)


@pytest.mark.scythebill
def test_a_trip_no_removed_sighting_was_part_of_stays(trips_list: Path) -> None:
    with ListDatabase.open(trips_list) as database:
        with database.action("Create") as connection:
            trip_ops.create_trip(connection, name="Empty", start="2020-01-01", end="2020-01-02",
                                 location_xml_id=None, notes="")  # fmt: skip
        empty = _trips(database.connection)[-1]
        (only,) = _attached(database.connection, "oneday")
        with database.action("Delete") as connection:
            sighting_ops.delete_sighting(connection, only)
        assert empty in _trips(database.connection)  # never had a sighting: not "emptied"


@pytest.mark.scythebill
def test_part_of_trip_follows_is_part_of_trip(trips_list: Path) -> None:
    with ListDatabase.open(trips_list) as database:
        connection = database.connection
        location, start, end = connection.execute(
            "SELECT location_xml_id, start_date, end_date FROM trips WHERE xml_id = 'coast'"
        ).fetchone()
        coast = TripSpan("coast", location, parse_partial_date(start), parse_partial_date(end))
        found = part_of_trip(connection, coast)
        assert set(_attached(connection, "coast")) <= set(found)
        assert part_of_trip(connection, coast, among=found[:1]) == found[:1]
        assert "coast" in trips_of(connection, found[:1])
        assert trips_of(connection, []) == set()
