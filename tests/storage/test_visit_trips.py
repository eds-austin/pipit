"""Trips from recorded visits give exactly Scythebill's file (tools/oracle/TripOps.java
"convert:", "group:" and "auto:" on tests/fixtures/bsxm/trips.bsxm, without end times and
with the last automatic trip, as Pipit makes them), and one undo takes each back."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, dump

from pipit.domain.locations import predefined_locations
from pipit.storage import integrity
from pipit.storage import visit_trips as ops
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.visit_trips import Visit, VisitTripError

Operation = Callable[[sqlite3.Connection, dict[str, str]], object]


def _visit(spec: str) -> Visit:
    place, date, time = spec.split("/")
    return Visit(place, date, None if time == "-" else time)


def _convert(spec: str) -> Operation:
    return lambda c, bundle: ops.convert_visit(c, _visit(spec), bundle)


def _group(*specs: str) -> Operation:
    return lambda c, bundle: ops.group_visits(c, [_visit(s) for s in specs], bundle)


def _auto(*excluded: str, times: int = 1) -> Operation:
    return lambda c, bundle: [ops.create_automatic_trips(c, excluded, bundle)
                              for _ in range(times)]  # fmt: skip


# The same as tools/oracle/run.sh (trip_ops).
CASES: dict[str, Operation] = {
    "convert_details": _convert("lakmer/2026-01-01/08:00"),
    "convert_bare": _convert("lighth/2026-02-02/-"),
    "convert_in_trip": _convert("coast/2026-07-04/-"),
    "group": _group("muiwoo/2026-05-05/-", "lakmer/2026-01-01/08:00", "yaqbay/2026-04-04/07:00"),
    "group_far": _group("_scyco_GB-ENG-KEN/2026-06-06/-", "lakmer/2026-01-01/08:00"),
    "auto": _auto(),
    "auto_excluding": _auto("bayare"),
    "auto_twice": _auto(times=2),
}


def _open(pack: Any, tmp_path: Path) -> ListDatabase:
    result = import_bsxm(FIXTURES / "trips.bsxm", tmp_path / "t.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    return ListDatabase.open(result.list_path)


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(CASES))
def test_trips_from_visits_match_scythebill(case: str, pack: Any, tmp_path: Path) -> None:
    bundle = pack.location_display_names()
    with _open(pack, tmp_path) as database:
        before = dump(database.connection)
        with database.action(case) as connection:
            CASES[case](connection, bundle)
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
        database.undo()
        assert dump(database.connection) == before
    expected = FIXTURES / f"trips.{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_visits_and_what_automatic_trips_finds(pack: Any, tmp_path: Path) -> None:
    with _open(pack, tmp_path) as database:
        c = database.connection
        visits = ops.all_visits(c)
        # Every dated place with a sighting, whether or not it has details, in date order
        assert visits[:3] == [Visit("bayare", "2026-01-01", "08:00"),
                              Visit("lakmer", "2026-01-01", "08:00"),
                              Visit("lighth", "2026-02-02")]  # fmt: skip
        assert len(visits) == 10
        found = ops.automatic_trips(c)
        assert [(t.start.date, t.end.date, t.location_xml_id) for t in found][-1] == (
            "2026-06-06",
            "2026-06-06",
            "_scyco_GB-ENG-KEN",
        )  # the last one, kept
        assert len(found) == 5
        assert len(ops.automatic_trips(c, ["bayare"])) == 3  # Bay Area and Lighthouse left out
        assert ops.loses_details(c, Visit("lakmer", "2026-01-01", "08:00")) is False


@pytest.mark.scythebill
def test_refused_changes_change_nothing(pack: Any, tmp_path: Path) -> None:
    bundle = pack.location_display_names()
    with _open(pack, tmp_path) as database:
        before = dump(database.connection)
        refusals: list[tuple[Operation, str]] = [
            (_convert("lakmer/2026-01-02/08:00"), "no longer has any sightings"),
            (_group("lakmer/2026-01-01/08:00"), "two or more"),
            (lambda c, b: ops.group_visits(c, [], b), "Choose a visit"),
        ]
        for refused, message in refusals:
            with pytest.raises(VisitTripError, match=message), database.action("no") as c:
                refused(c, bundle)
        assert dump(database.connection) == before
