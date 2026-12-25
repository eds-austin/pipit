"""Home areas, inferred trips and local days exactly as Scythebill's (tools/oracle/
InferenceOracle.java) on tests/fixtures/bsxm/inference.bsxm, for each case of settings."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from pathlib import Path
from sqlite3 import Connection
from typing import Any

import pytest

from pipit.browse.trips import trips_at, trips_in
from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import PartialDate, parse_partial_date
from pipit.domain.values import float32
from pipit.inference.places import pack_outlines
from pipit.inference.settings import read_settings
from pipit.inference.sighting_days import SightingDays
from pipit.inference.trips import infer_trips
from pipit.output.names import location_display_name
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm

pytestmark = pytest.mark.scythebill
FIXTURES = Path(__file__).parents[1] / "fixtures"
INFERENCE = FIXTURES / "oracle" / "inference"
CASES = json.loads((INFERENCE / "cases.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def expected() -> dict[str, Any]:
    recorded = (INFERENCE / "results.json.gz").read_bytes()
    found: dict[str, Any] = json.loads(gzip.decompress(recorded))
    return found


@pytest.fixture(scope="module")
def connection(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Connection]:
    path = tmp_path_factory.mktemp("inference") / "t.pipit"
    result = import_bsxm(FIXTURES / "bsxm" / "inference.bsxm", path, pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        yield database.connection


@pytest.fixture(scope="module")
def days(connection: Connection, pack: Any) -> SightingDays:
    return SightingDays.from_database(connection, pack_outlines(pack))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_same_as_scythebill(case: dict[str, Any], expected: dict[str, Any], days: SightingDays,
                            pack: Any) -> None:  # fmt: skip
    theirs = expected[case["name"]]
    settings = read_settings(case["preferences"], miles=case["miles"])
    assert settings.local_distance_km == float32(theirs["kilometers"])
    bundle = pack.location_display_names()
    found = infer_trips(days, settings, lambda place: location_display_name(place, bundle))
    assert [[area.location_id, str(area.start), None if area.end is None else str(area.end),
             area.user_edited] for area in found.home_areas] == theirs["homeAreas"]  # fmt: skip
    assert [[trip.id, trip.name, trip.location_id, [str(day) for day in trip.days]]
            for trip in found.trips] == theirs["trips"]  # fmt: skip
    assert [str(day) for day in found.local_days] == theirs["localDays"]
    assert [str(day) for day in found.lone_visit_days] == theirs["loneVisitDays"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_same_trips_shown_as_scythebill(
    case: dict[str, Any], expected: dict[str, Any], days: SightingDays, connection: Connection,
    pack: Any,
) -> None:  # fmt: skip
    """Its Locations screen's trips for every place, and its timeline's for every year and day
    with sightings (with and without a place): saved and inferred, newest first."""
    theirs = expected[case["name"]]
    settings = read_settings(case["preferences"], miles=case["miles"])
    bundle = pack.location_display_names()
    inferred = infer_trips(days, settings, lambda place: location_display_name(place, bundle)).trips
    at = {place: [trip.xml_id for trip in trips_at(connection, place, inferred)]
          for place in days.places}  # fmt: skip
    assert {place: ids for place, ids in at.items() if ids} == theirs["tripsAt"]

    shown = {(when, place): ids for when, place, ids in theirs["tripsIn"]}
    dates = {str(day): PartialDate.of(day.year, day.month, day.day) for day in days.by_day}
    dates |= {str(day.year): parse_partial_date(str(day.year)) for day in days.by_day}
    listed = {when for when, _place in shown}
    for text, when in dates.items():
        assert bool(trips_in(connection, when, None, inferred)) == (text in listed)
    for (text, place), ids in shown.items():
        found = trips_in(connection, dates[text], place, inferred)
        assert [trip.xml_id for trip in found] == ids, (text, place)
