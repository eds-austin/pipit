"""New trips, trip edits and deletes give exactly Scythebill's file (tools/oracle/TripOps.java on
tests/fixtures/bsxm/trips.bsxm), and one undo takes each back."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, dump

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import (
    after_or_equals,
    before_or_equals,
    common_partial_date,
    compare_partial_dates,
    parse_partial_date,
)
from pipit.storage import integrity
from pipit.storage import trip_ops as ops
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.trip_ops import TripError

Operation = Callable[[sqlite3.Connection], None]


def _row(connection: sqlite3.Connection, xml_id: str) -> int:
    return int(connection.execute("SELECT id FROM trips WHERE xml_id = ?", (xml_id,)).fetchone()[0])


def _delete(xml_id: str) -> Operation:
    return lambda c: (ops.delete_trip(c, _row(c, xml_id)), None)[1]


def _edit(xml_id: str, **changes: Any) -> Operation:
    def apply(c: sqlite3.Connection) -> None:
        current = c.execute(
            "SELECT name, start_date, end_date, location_xml_id, notes FROM trips WHERE xml_id = ?",
            (xml_id,),
        ).fetchone()
        values = {"name": current[0] or "", "start": current[1], "end": current[2],
                  "location_xml_id": current[3], "notes": current[4] or "", **changes}  # fmt: skip
        ops.update_trip(c, _row(c, xml_id), **values)

    return apply


def _create(name: str, start: str, end: str, location: str | None = None,
            notes: str = "") -> Operation:  # fmt: skip
    return lambda c: (ops.create_trip(c, name=name, start=start, end=end,
                                      location_xml_id=location, notes=notes), None)[1]  # fmt: skip


def _merge(*xml_ids: str, first: Operation | None = None) -> Operation:
    def apply(c: sqlite3.Connection) -> None:
        if first is not None:
            first(c)
        ops.merge_trips(c, [_row(c, xml_id) for xml_id in xml_ids])

    return apply


# The same as tools/oracle/run.sh.
CASES: dict[str, Operation] = {
    "delete_coast": _delete("coast"),  # undated ones get 2026-07
    "delete_spring": _delete("spring"),  # 2025-05..2025-06: 2025
    "delete_oneday": _delete("oneday"),  # the day itself
    "delete_span": _delete("span"),  # 2024-12-30..2025-01-02 shares nothing: the start year
    "edit": _edit(
        "coast", name="Oregon coast", start="2026-06-30", end="2026-07-09", notes="Fog, then sun"
    ),
    "move": _edit("coast", location_xml_id="bayare1"),  # Dunes, inside the Coast, stays
    "clear_notes": _edit("coast", notes=""),
    "create": _create("Lake Merritt week", "2026-09-01", "2026-09-05", "lakmer", "Ducks"),
    "create_bare": _create("Coast", "2025-05", "2025-06"),  # "coast" is taken: coast1
    # Merged into a new trip, the merged ones deleted (Pipit's merge; Scythebill keeps them).
    "merge_two": _merge("coast", "oneday"),
    "merge_dates": _merge("spring", "span"),
    "merge_three": _merge("oneday", "span", "coast"),
    "merge_same": _merge(
        "coast",
        "coawee",
        first=_create("Coast week", "2026-08-01", "2026-08-02", "coast", "More fog"),
    ),
}


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(CASES))
def test_trip_changes_match_scythebill(case: str, pack: Any, tmp_path: Path) -> None:
    result = import_bsxm(FIXTURES / "trips.bsxm", tmp_path / "t.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        before = dump(database.connection)
        with database.action(case) as connection:
            CASES[case](connection)
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
        database.undo()
        assert dump(database.connection) == before
    expected = FIXTURES / f"trips.{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_refused_edits_change_nothing(pack: Any, tmp_path: Path) -> None:
    result = import_bsxm(FIXTURES / "trips.bsxm", tmp_path / "t.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        before = dump(database.connection)
        refusals = [
            _edit("coast", name="  "),
            _edit("coast", start="2026-07-10"),  # after the end
            _edit("coast", end="banana"),
            _edit("coast", location_xml_id="nowhere"),
            _create("", "2026-09-01", "2026-09-05"),
            _create("Later", "2026-09-05", "2026-09-01"),
            _create("Undated", "", ""),
            _create("Nowhere", "2026-09-01", "2026-09-05", "nowhere"),
        ]
        for refused in refusals:
            with pytest.raises(TripError), database.action("refused") as connection:
                refused(connection)
        assert dump(database.connection) == before


def test_partial_date_rules() -> None:
    p = parse_partial_date
    assert str(common_partial_date(p("2026-07-01"), p("2026-07-08"))) == "2026-07"
    assert common_partial_date(p("2024-12-30"), p("2025-01-02")) is None
    assert compare_partial_dates(p("2026-07-10"), p("2026-07-08")) > 0
    assert compare_partial_dates(p("2010"), p("2010-05")) < 0  # fewer fields first
    # afterOrEquals / beforeOrEquals compare only the bound's fields; a date missing one
    # of them never matches.
    assert after_or_equals(p("2026-07"), p("2026-07-03"))
    assert before_or_equals(p("2026-07-08"), p("2026-07-08"))
    assert not after_or_equals(p("2026-07-01"), p("2026-07"))
    assert not before_or_equals(p("2026-07-08"), p("2026-07-09"))


@pytest.mark.scythebill
def test_merge_keeps_links_and_each_photo_once(pack: Any, tmp_path: Path) -> None:
    """Links are all kept, in order; a photo both trips have is kept once. An unnamed trip
    adds no name (Scythebill fails on it); fewer than two trips are refused."""
    result = import_bsxm(FIXTURES / "trips.bsxm", tmp_path / "t.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        with database.action("setup") as c:
            coast, oneday = _row(c, "coast"), _row(c, "oneday")
            c.executemany("INSERT INTO links(trip_id, ord, uri, name) VALUES (?, ?, ?, ?)",
                          [(coast, 0, "https://a.example", "A"),
                           (oneday, 0, "https://b.example", None)])  # fmt: skip
            c.executemany(
                "INSERT INTO photos(trip_id, ord, uri, name, favorite) VALUES (?, ?, ?, ?, ?)",
                [(coast, 0, "file:///p/1.jpg", None, 1), (oneday, 0, "file:///p/1.jpg", None, 0),
                 (oneday, 1, "file:///p/2.jpg", "Kent", 0)],
            )  # fmt: skip
            c.execute("UPDATE trips SET name = NULL WHERE id = ?", (oneday,))
        with database.action("merge") as c:
            merged = ops.merge_trips(c, [coast, oneday])
        c = database.connection
        assert c.execute("SELECT name FROM trips WHERE id = ?", (merged,)).fetchone() == (
            "Coast week",
        )
        assert c.execute("SELECT uri, name FROM links WHERE trip_id = ? ORDER BY ord",
                         (merged,)).fetchall() == [("https://a.example", "A"),
                                                   ("https://b.example", None)]  # fmt: skip
        assert c.execute("SELECT uri, favorite FROM photos WHERE trip_id = ? ORDER BY ord",
                         (merged,)).fetchall() == [("file:///p/1.jpg", 1),
                                                   ("file:///p/2.jpg", 0)]  # fmt: skip
        assert integrity.check(c) == []
        with pytest.raises(TripError), database.action("one") as c2:
            ops.merge_trips(c2, [merged])
