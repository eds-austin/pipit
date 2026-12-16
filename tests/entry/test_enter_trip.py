"""Entering and editing a trip gives exactly Scythebill's file.

Each new-trip case enters a trip into tests/fixtures/bsxm/trips.bsxm, as
tools/oracle/EditVisit.java does in trip mode through Scythebill's SingleLocationEdit, saves,
and compares the exported file with Scythebill's byte for byte. Each edit case opens the trip
the first case made (trips.enter_new.scythebill.bsxm), as Scythebill's screen opens it, and
compares the same way. Also: the trip rules ("Before saving"), the suggested name, switching
between a day and a trip, drafts, adding to a recorded trip, a trip's dated sightings left
alone, and undo.
"""

from __future__ import annotations

from datetime import time
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import PartialDate, parse_partial_date
from pipit.domain.values import parse_time
from pipit.entry.commit import commit_session, make_resolver, recorded_trip
from pipit.entry.existing import open_trip, trip_details
from pipit.entry.session import (
    EntrySession,
    LocationChoice,
    LocationKind,
    ProblemKind,
    suggested_trip_name,
)
from pipit.entry.taxa import EntryTaxa
from pipit.storage import integrity
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm

BSXM = Path(__file__).parents[1] / "fixtures" / "bsxm"

# name -> (display, location, start, end, ops); the same as tools/oracle/run.sh (enter_trip).
CASES: dict[str, tuple[str, str, str, str, list[str]]] = {
    "new": ("clements", "lakmer", "2026-09-01", "2026-09-05",
            ["name:Lake Merritt week", "notes:Two walks a day", "add:spAnaspla:3",
             "add:spArdeaalb:x", "add:spEgretthu:~12", "heard:spArdeaalb"]),
    "no_name": ("avilist", "bayare", "2025-05", "2025-06", ["add:spAnasrub:2"]),
    "id_taken": ("clements", "coast", "2026-08-01", "2026-08-02",
                 ["name:Coast", "add:spButeo1jam:1"]),
    "timed": ("clements", "poirey", "2026-10-01", "2026-10-03",
              ["name:Point Reyes weekend", "time:06:15", "add:spAnaspla:2"]),
}  # fmt: skip

# name -> (new-trip case, display, ops): the trip that case made (trips.enter_CASE), opened
# and edited; as tools/oracle/run.sh (edit_trip, edit_timed_trip).
EDIT_CASES: dict[str, tuple[str, str, list[str]]] = {
    "unchanged": ("new", "clements", []),
    "unchanged_avilist": ("new", "avilist", []),
    "edit": ("new", "clements", ["count:spAnaspla:5", "remove:spEgretthu", "add:spAnasrub:2",
                                 "name:Merritt week", "notes:"]),
    "remove_all": ("new", "clements",
                   ["remove:spAnaspla", "remove:spArdeaalb", "remove:spEgretthu"]),
    "add_time": ("new", "clements", ["time:07:30"]),
    "change_time": ("timed", "clements", ["time:17:05"]),
    "clear_time": ("timed", "clements", ["time:-"]),
}  # fmt: skip


def _choice(xml_id: str) -> LocationChoice:
    return LocationChoice(LocationKind.EXISTING, xml_id, xml_id, xml_id=xml_id)


def _trip(display: str, location: str, start: str, end: str) -> EntrySession:
    session = EntrySession(display, parse_partial_date(start))
    session.set_trip(True)
    assert session.trip is not None
    session.trip.end_date = parse_partial_date(end)
    session.trip.name_edited = True  # the oracle gives the name (or none) as typed
    session.slot("A").location = _choice(location)
    return session


def _apply(session: EntrySession, ops: list[str]) -> None:
    assert session.trip is not None
    for op in ops:
        kind, _, rest = op.partition(":")
        if kind == "name":
            session.trip.name = rest
            continue
        if kind == "notes":
            session.trip.notes = rest
            continue
        if kind == "time":
            session.trip.start_time = None if rest == "-" else parse_time(rest)
            continue
        taxon, _, count = rest.partition(":")
        row_index = session.find_row(session.display_taxonomy_id, taxon)
        if kind == "add":
            row, created = session.add_species(session.display_taxonomy_id, taxon)
            assert created and session.set_count(row, "A", count)
        elif kind == "count":
            assert row_index is not None and session.set_count(row_index, "A", count)
        elif kind == "remove":
            assert row_index is not None
            session.untick(row_index, "A")
            session.rows = [entry for entry in session.rows if entry.seen]
        elif kind == "heard":
            assert row_index is not None
            session.rows[row_index].seen["A"].heard_only = True


# ------------------------------------------------------------------ pure session rules


def test_suggested_name_follows_scythebill() -> None:
    july = parse_partial_date("2026-07-01"), parse_partial_date("2026-07-08")
    assert suggested_trip_name("Costa Rica", *july) == "Costa Rica, 7/2026"
    assert suggested_trip_name(None, *july) == "7/2026"
    assert suggested_trip_name("Costa Rica", july[0], None) == "Costa Rica"
    years = parse_partial_date("2024-12-30"), parse_partial_date("2025-01-02")
    assert suggested_trip_name("Peru", *years) == "Peru, 2024-2025"


def test_a_trip_has_one_location_and_keeps_its_birds() -> None:
    session = EntrySession("clements", PartialDate.of(2026, 7, 1))
    session.add_slot()
    row, _ = session.add_species("clements", "spA")
    session.set_count(row, "A", "2")
    only_b, _ = session.add_species("clements", "spB")
    session.set_count(only_b, "B", "1")
    session.set_trip(True)
    assert session.letters() == "A"
    assert [r.taxon_id for r in session.rows] == ["spA"]
    session.set_trip(False)
    assert session.trip is None and session.letters() == "A"


def test_trip_problems() -> None:
    session = EntrySession("clements", PartialDate.of(2026, 7, 8))
    session.set_trip(True)
    assert session.trip is not None

    def errors() -> list[str]:
        return [p.message for p in session.problems() if p.kind is ProblemKind.ERROR]

    assert "Enter the trip's end date." in errors()
    assert "The trip has no location chosen." in errors()
    session.trip.end_date = PartialDate.of(2026, 7, 1)
    assert "The trip's end date must not come before its start." in errors()
    # Scythebill's comparePartialDates puts "2026-07" before the 8th, so a partial end
    # must be a later month.
    session.trip.end_date = PartialDate.of(2026, 7)
    assert "The trip's end date must not come before its start." in errors()
    session.trip.end_date = PartialDate.of(2026, 8)
    session.slot("A").location = _choice("coast")
    session.add_species("clements", "spA")
    session.set_count(0, "A", "")
    assert errors() == []
    # The name is suggested until typed; typing it (even empty) keeps it as typed.
    assert session.trip_name() == "coast, 7/2026-8/2026"
    session.trip.name_edited = True
    assert session.trip_name() == ""
    # A start time needs a full start date, as in Scythebill (the time field shows only then).
    session.trip.start_time = time(6, 30)
    assert errors() == []
    session.date = PartialDate.of(2026, 7)
    assert errors() == ["A trip's start time needs a full start date."]


def test_draft_keeps_the_trip() -> None:
    session = _trip("clements", "coast", "2026-07", "2026-08")
    _apply(session, ["name:Summer", "notes:Hot", "time:05:45", "add:spA:3"])
    assert EntrySession.from_json(session.to_json()) == session
    day = EntrySession("clements", PartialDate.of(2026, 1, 1))
    assert EntrySession.from_json(day.to_json()).trip is None


# ------------------------------------------------------------------ against Scythebill


@pytest.fixture(scope="module")
def taxa(pack: Any) -> dict[str, EntryTaxa]:
    base, avilist = pack.load_base_and_avilist()
    return {"clements": EntryTaxa(base, base), "avilist": EntryTaxa(base, avilist)}


def _open(pack: Any, tmp_path: Path) -> ListDatabase:
    """Imported as Scythebill loads it (its built-in Kent replaces the fixture's own)."""
    result = import_bsxm(BSXM / "trips.bsxm", tmp_path / "t.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    return ListDatabase.open(result.list_path)


def _resolver(taxa: EntryTaxa) -> Any:
    return make_resolver(taxa, lambda _taxonomy_id: None)


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(CASES))
def test_new_trip_matches_scythebill(
    case: str, pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path
) -> None:
    display, location, start, end, ops = CASES[case]
    session = _trip(taxa[display].display.id, location, start, end)
    _apply(session, ops)
    assert session.can_save(), session.problems()
    with _open(pack, tmp_path) as database:
        result = commit_session(database, session, _resolver(taxa[display]))
        assert result.trip_created is not None and result.visits == 0
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
    expected = BSXM / f"trips.enter_{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_a_matching_trip_is_added_to(pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path) -> None:
    """The coast trip (2026-07-01 to 2026-07-08 at the Coast) is entered again: it keeps its
    name, notes and start time, a bird already on it at the Coast with no date is updated in
    place, a new one is added, and one undo takes it all back."""
    clements = taxa["clements"]
    with _open(pack, tmp_path) as database:
        connection = database.connection
        found = recorded_trip(
            connection, "coast", parse_partial_date("2026-07-01"), parse_partial_date("2026-07-08")
        )
        assert found is not None and found.xml_id == "coast" and found.name == "Coast week"
        before = connection.execute(
            "SELECT id, ord FROM sightings WHERE trip_xml_id = 'coast' AND taxon_id = 'spAnaspla'"
        ).fetchall()
        trips_before = connection.execute("SELECT count(*) FROM trips").fetchone()[0]
        session = _trip(clements.display.id, "coast", "2026-07-01", "2026-07-08")
        _apply(session, ["name:Ignored", "time:09:00", "add:spAnaspla:5", "add:spEgretthu:1"])
        result = commit_session(database, session, _resolver(clements))
        assert result.trip_created is None
        assert (result.updated, result.sightings) == (1, 1)
        assert connection.execute(
            "SELECT id, ord, count FROM sightings WHERE trip_xml_id = 'coast' "
            "AND taxon_id = 'spAnaspla'"
        ).fetchall() == [(*before[0], "5")]
        assert connection.execute(
            "SELECT location_xml_id, date, time FROM sightings WHERE trip_xml_id = 'coast' "
            "AND taxon_id = 'spEgretthu' AND location_xml_id = 'coast'"
        ).fetchall() == [("coast", None, None)]
        assert connection.execute(
            "SELECT name, start_time FROM trips WHERE xml_id = 'coast'"
        ).fetchone() == ("Coast week", "06:00")
        assert connection.execute("SELECT count(*) FROM trips").fetchone()[0] == trips_before
        assert database.undo() is not None
        assert connection.execute(
            "SELECT count FROM sightings WHERE id = ?", (before[0][0],)
        ).fetchone() == (None,)


@pytest.mark.scythebill
def test_one_undo_removes_a_new_trip(pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path) -> None:
    clements = taxa["clements"]
    with _open(pack, tmp_path) as database:
        connection = database.connection
        session = _trip(clements.display.id, "lakmer", "2026-09-01", "2026-09-05")
        _apply(session, ["name:Lake Merritt week", "add:spAnaspla:3"])
        result = commit_session(database, session, _resolver(clements))
        assert result.trip_created == "lamewe"
        assert database.undo() is not None
        assert not connection.execute("SELECT 1 FROM trips WHERE xml_id = 'lamewe'").fetchone()
        assert not connection.execute(
            "SELECT 1 FROM sightings WHERE trip_xml_id = 'lamewe'"
        ).fetchone()


# ------------------------------------------------------------------ editing a recorded trip


def _open_trip(database: ListDatabase, taxa: EntryTaxa, xml_id: str) -> tuple[EntrySession, int]:
    details = trip_details(database.connection, xml_id)
    assert details is not None and details.location_id is not None
    session, existing = open_trip(database.connection, taxa, details, _choice(details.location_id))
    return session, existing.left_alone


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(EDIT_CASES))
def test_trip_edit_matches_scythebill(
    case: str, pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path
) -> None:
    source, display, ops = EDIT_CASES[case]
    result = import_bsxm(BSXM / f"trips.enter_{source}.scythebill.bsxm", tmp_path / "e.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    trip_id, name, birds, start = {
        "new": ("lamewe", "Lake Merritt week", 3, None),
        "timed": ("porewe", "Point Reyes weekend", 1, time(6, 15)),
    }[source]
    with ListDatabase.open(result.list_path) as database:
        session, left_alone = _open_trip(database, taxa[display], trip_id)
        assert left_alone == 0 and len(session.slot("A").replaces or []) == birds
        assert session.trip is not None and session.trip.name == name
        assert session.trip.start_time == start
        _apply(session, ops)
        assert session.can_save(), session.problems()
        commit_session(database, session, _resolver(taxa[display]))
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
    expected = BSXM / f"trips.edit_{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_a_trips_dated_and_elsewhere_sightings_stay(
    pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path
) -> None:
    """The coast trip has two undated sightings at the Coast (its list) and three that are
    dated or elsewhere. Only the list opens; saving an edit leaves the others exactly as they
    were (Scythebill would move them to the Coast and drop their dates)."""
    clements = taxa["clements"]
    with _open(pack, tmp_path) as database:
        connection = database.connection
        others_sql = (
            "SELECT id, ord, location_xml_id, date FROM sightings WHERE trip_xml_id = 'coast' "
            "AND (date IS NOT NULL OR location_xml_id != 'coast') ORDER BY id"
        )
        others = connection.execute(others_sql).fetchall()
        assert len(others) == 3
        session, left_alone = _open_trip(database, clements, "coast")
        assert left_alone == 3
        assert sorted(row.taxon_id for row in session.rows) == ["spAnaspla", "spButeo1jam"]
        _apply(session, ["count:spAnaspla:4", "notes:Fog"])
        commit_session(database, session, _resolver(clements))
        assert connection.execute(others_sql).fetchall() == others
        assert connection.execute(
            "SELECT notes, start_time FROM trips WHERE xml_id = 'coast'"
        ).fetchone() == ("Fog", "06:00")  # its start time is kept
        assert database.undo() is not None
        assert connection.execute("SELECT notes FROM trips WHERE xml_id = 'coast'").fetchone() == (
            "Fog every morning",
        )


def test_draft_keeps_the_trip_being_edited() -> None:
    session = _trip("clements", "coast", "2026-07", "2026-08")
    assert session.trip is not None
    session.trip.editing = "coast"
    session.slot("A").replaces = [4, 7]
    assert EntrySession.from_json(session.to_json()) == session
