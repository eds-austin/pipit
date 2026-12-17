"""The entry in progress (``pipit.entry.entry.Entry``): its life from a blank day to saved,
and the rules the Enter screen used to keep in its backend: what a recorded visit or trip
opens as, when opening one is refused, what a taxonomy switch keeps, the "Before saving"
notes and what saving says.

On tests/fixtures/bsxm/visits.bsxm (tools/oracle/make_visits_fixture.py) and trips.bsxm
(tools/oracle/make_trips_fixture.py).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import parse_partial_date
from pipit.domain.report import ObservationType
from pipit.entry.context import ListContext
from pipit.entry.entry import Entry, Outcome
from pipit.entry.session import LocationChoice, LocationKind
from pipit.entry.taxa import EntryTaxa
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm

pytestmark = pytest.mark.scythebill

BSXM = Path(__file__).parents[1] / "fixtures" / "bsxm"
TODAY = date(2026, 11, 20)
MALLARD = "spAnaspla"


@pytest.fixture(scope="module")
def taxa(pack: Any) -> dict[str, EntryTaxa]:
    base, avilist = pack.load_base_and_avilist()
    return {"clements": EntryTaxa(base, base), "avilist": EntryTaxa(base, avilist)}


def _opened(pack: Any, tmp_path: Path, name: str) -> Iterator[ListDatabase]:
    result = import_bsxm(BSXM / f"{name}.bsxm", tmp_path / f"{name}.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        yield database


@pytest.fixture
def visits(pack: Any, tmp_path: Path) -> Iterator[ListDatabase]:
    yield from _opened(pack, tmp_path, "visits")


@pytest.fixture
def trips(pack: Any, tmp_path: Path) -> Iterator[ListDatabase]:
    yield from _opened(pack, tmp_path, "trips")


def _entry(database: ListDatabase, pack: Any, taxa: dict[str, EntryTaxa], *,
           display: str = "clements", **options: Any) -> Entry:  # fmt: skip
    by_id = {each.display.id: each for each in taxa.values()}
    context = ListContext(database.connection, pack, predefined_locations(pack))
    return Entry(database, context, taxa[display], taxa_for_row=by_id.get,
                 taxa_for_sighting=lambda _taxonomy_id: taxa[display], today=TODAY,
                 **options)  # fmt: skip


def _stationary(entry: Entry) -> None:
    assert entry.set_protocol("A", ObservationType.STATIONARY).ok
    assert entry.set_slot_field("A", "duration", "60").ok
    assert entry.set_slot_field("A", "party", "1").ok


def _at(entry: Entry, xml_id: str, day: str, start: str | None = None) -> None:
    assert entry.set_date(day).ok
    location = LocationChoice(LocationKind.EXISTING, xml_id, xml_id, xml_id=xml_id)
    assert entry.set_location("A", location).ok
    if start is not None:
        assert entry.set_slot_field("A", "startTime", start).ok


def _tick(entry: Entry, taxon_id: str, count: str = "1", letter: str = "A") -> None:
    assert entry.add_bird(taxon_id, {letter: count}).ok


# ------------------------------------------------------------------ a blank entry


def test_a_blank_entry_is_for_today(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    assert entry.record.date == parse_partial_date("2026-11-20")
    assert not entry.has_rows() and entry.active == "A"
    assert entry.summary() == "A 0 · 0 species"


def test_the_draft_keeps_the_entry(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    _tick(entry, MALLARD, "3")
    again = _entry(visits, pack, taxa, draft=entry.draft())
    assert again.record == entry.record
    assert not _entry(visits, pack, taxa, draft="{not json").has_rows()


def test_prepare_keeps_an_entry_in_progress(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    _tick(entry, MALLARD)
    assert entry.prepare() is False and entry.has_rows()
    entry.discard()
    assert not entry.has_rows()
    assert entry.prepare() is True  # nothing typed: a blank one, and the draft goes


# ------------------------------------------------------------------ recorded visits and trips


def test_an_opened_visit_survives_the_screen_opening_once(
    visits: ListDatabase, pack: Any, taxa: Any
) -> None:
    entry = _entry(visits, pack, taxa)
    assert entry.open_visit("lakmer", "2026-08-08", "08:00") == Outcome(True)
    loaded = entry.record.slot("A").replaces
    assert loaded and entry.has_rows()
    assert entry.slot_rows()[0].editing == len(loaded)
    assert entry.prepare() is False and entry.has_rows()  # the screen opens on it
    assert entry.prepare() is True  # opened again, left as it was: a blank day
    assert not entry.has_rows()


def test_opening_a_visit_is_refused_over_typed_work(
    visits: ListDatabase, pack: Any, taxa: Any
) -> None:
    entry = _entry(visits, pack, taxa)
    _tick(entry, MALLARD)
    before = entry.draft()
    assert entry.open_visit("lakmer", "2026-08-08", "08:00") == Outcome(
        False, "Save (Ctrl+Enter) or clear the day being entered before opening a visit"
    )
    assert entry.open_trip("coast") == Outcome(
        False, "Save (Ctrl+Enter) or clear the entry in progress before opening a trip"
    )
    assert entry.draft() == before


def test_a_recorded_visit_cant_become_a_trip(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    entry.open_visit("lakmer", "2026-08-08", "08:00")
    assert entry.set_trip(True) == Outcome(
        False, "Save or discard the recorded visit being edited first"
    )
    assert entry.record.trip is None


def test_an_opened_trip_says_what_stays(trips: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(trips, pack, taxa)
    assert entry.open_trip("coast") == Outcome(
        True,
        "Trip loaded: 2 sightings; saving replaces them. "
        "3 with their own date or location stay as they are",
    )
    assert entry.problems() == [
        "Note: Not loaded: 3 of the trip's sightings with their own date or location (or a "
        "second sighting of a bird). Saving leaves them as they are."
    ]
    assert entry.set_trip(False) == Outcome(
        False, "Save or discard the recorded trip being edited first"
    )


def test_a_day_becomes_a_trip_and_back(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    assert entry.add_slot() == Outcome(True, letter="B") and entry.active == "B"
    assert entry.set_trip(True).ok and entry.record.trip is not None
    assert entry.active == "A"
    assert entry.set_trip(True) == Outcome(False)  # already a trip
    assert entry.set_trip(False).ok and entry.record.trip is None


def test_read_only_refuses_quietly(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa, read_only=True)
    assert entry.open_visit("lakmer", "2026-08-08", "08:00") == Outcome(False)
    location = LocationChoice(LocationKind.EXISTING, "lakmer", "lakmer", xml_id="lakmer")
    refused = [entry.set_date("2026-08-09"), entry.set_location("A", location),
               entry.add_bird(MALLARD, {}), entry.add_slot(), entry.set_trip_field("name", "x"),
               entry.set_slot_field("A", "comments", "x"), entry.toggle_tick(0),
               entry.add_observer("ew")]  # fmt: skip
    assert refused == [Outcome(False)] * len(refused)
    assert not entry.has_rows() and not entry.can_save()
    assert entry.finish() == Outcome(False)


# ------------------------------------------------------------------ before saving, and saving


def test_a_recorded_location_on_the_date_gets_a_note(
    visits: ListDatabase, pack: Any, taxa: Any
) -> None:
    entry = _entry(visits, pack, taxa)
    _at(entry, "lakmer", "2026-08-08", "08:00")
    assert entry.problems()[-1] == (
        "Note: Location A: 6 sightings already recorded at lakmer on this date. Saving adds "
        "to them (a species already there is updated)."
    )
    _at(entry, "lakmer", "2026-08-10", "08:00")
    assert not any("already recorded" in problem for problem in entry.problems())


def test_saving_says_what_it_did_and_starts_afresh(
    visits: ListDatabase, pack: Any, taxa: Any
) -> None:
    entry = _entry(visits, pack, taxa)
    _at(entry, "lakmer", "2026-08-10", "07:00")
    _stationary(entry)
    _tick(entry, MALLARD, "2")
    _tick(entry, "spAnasrub", "1")
    assert entry.can_save()
    assert entry.finish() == Outcome(
        True, "Saved 2 sightings, 1 visit. Ctrl+Z undoes.", ObservationType.STATIONARY
    )
    assert entry.timed_protocol is ObservationType.STATIONARY
    assert not entry.has_rows() and entry.record.date == parse_partial_date("2026-11-20")
    # The same type again: nothing new to remember.
    _at(entry, "lakmer", "2026-08-11", "07:00")
    _stationary(entry)
    _tick(entry, MALLARD)
    assert entry.finish().remember_protocol is None


def test_saving_a_trip_names_it(trips: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(trips, pack, taxa)
    entry.set_trip(True)
    _at(entry, "lakmer", "2026-09-01")
    assert entry.record.trip is not None
    assert entry.set_trip_field("end", "2026-09-05").ok
    assert entry.set_trip_field("name", "Lake week").ok
    _tick(entry, MALLARD, "3")
    outcome = entry.finish()
    assert outcome == Outcome(True, "Saved 1 sighting on the new trip “Lake week”. Ctrl+Z undoes.")


def test_a_refused_save_keeps_the_entry(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    _tick(entry, MALLARD)  # no location
    outcome = entry.finish()
    assert not outcome.ok and outcome.message
    assert entry.has_rows()


# ------------------------------------------------------------------ taxonomy and rows


def test_another_bird_taxonomy_keeps_the_rows(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    _tick(entry, MALLARD, "4")
    avilist = taxa["avilist"]
    entry.adopt(avilist)
    [row] = entry.record.rows
    assert row.taxonomy_id == avilist.display.id
    assert row.taxon_id == avilist.row_id(taxa["clements"].stored(MALLARD).taxon)
    [shown] = [r for r in entry.list_rows() if r.ticked]
    assert shown.counts[0] == "4" and shown.name == avilist.names(row.taxon_id)[0]


def test_the_tally_names_locations_only_when_there_are_several(
    visits: ListDatabase, pack: Any, taxa: Any
) -> None:
    entry = _entry(visits, pack, taxa)
    _tick(entry, MALLARD, "3")
    assert [line.counts for line in entry.tally()] == ["3"]
    assert entry.add_slot().letter == "B" and entry.set_active("A")
    _tick(entry, MALLARD, "x", letter="B")
    assert [line.counts for line in entry.tally()] == ["A 3 · B x"]
    assert entry.summary() == "A 1 · B 1 · 1 species"
    assert [row.active for row in entry.slot_rows()] == [True, False]
    assert entry.set_active("B") and [row.active for row in entry.slot_rows()] == [False, True]
    assert not entry.set_active("D")


# ------------------------------------------------------------------ the edits


def test_trip_fields(trips: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(trips, pack, taxa)
    assert entry.set_trip_field("end", "2026-09-05") == Outcome(False)  # not a trip
    entry.set_trip(True)
    _at(entry, "lakmer", "2026-09-01")
    trip = entry.record.trip
    assert trip is not None
    assert entry.set_trip_field("end", "+").ok and str(trip.end_date) == "2026-09-02"
    assert entry.set_trip_field("end", "++").ok and str(trip.end_date) == "2026-09-04"
    assert entry.set_trip_field("end", "not a date") == Outcome(False)
    suggested = entry.record.trip_name()
    assert entry.set_trip_field("name", suggested) == Outcome(False)  # as suggested
    assert entry.set_trip_field("name", "Lake week").ok and trip.name_edited
    assert entry.set_trip_field("name", "").ok and not trip.name_edited  # back to suggested
    assert entry.set_trip_field("startTime", "0730").ok and str(trip.start_time) == "07:30:00"
    assert entry.set_trip_field("startTime", "7:30") == Outcome(True)  # the same: fine
    assert entry.set_trip_field("startTime", "25:00") == Outcome(False)
    assert entry.set_trip_field("notes", "Windy").ok
    assert entry.set_trip_field("notes", "Windy") == Outcome(False)
    assert entry.set_trip_field("end", "").ok and trip.end_date is None


def test_slot_fields_refuse_what_they_cant_read(visits: ListDatabase, pack: Any,
                                                taxa: Any) -> None:  # fmt: skip
    entry = _entry(visits, pack, taxa)
    for name, bad in (("startTime", "noon"), ("duration", "long"), ("distance", "-1"),
                      ("area", "0"), ("party", "0"), ("colour", "red")):  # fmt: skip
        assert entry.set_slot_field("A", name, bad) == Outcome(False), name
    assert entry.set_slot_field("B", "comments", "x") == Outcome(False)  # no such card
    assert entry.set_slot_field("A", "distance", "2.5").ok
    assert entry.slot_rows()[0].distance == "2.5"


def test_a_timed_protocol_waits_for_a_start_time(visits: ListDatabase, pack: Any,
                                                 taxa: Any) -> None:  # fmt: skip
    entry = _entry(visits, pack, taxa)
    waiting = entry.set_protocol("A", ObservationType.STATIONARY)
    assert waiting.ok and "needs a start time" in waiting.message
    assert entry.waits_for_start_time("A")
    assert entry.set_slot_field("A", "startTime", "0800").ok
    assert not entry.waits_for_start_time("A")
    assert entry.slot_rows()[0].protocol is ObservationType.STATIONARY


def test_birds_and_their_details(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    entry.add_slot()
    row = entry.add_bird(MALLARD, {"A": "3"}).row
    assert entry.apply_counts(row, "b2 junk").ok
    assert entry.list_rows()[0].counts[:2] == ("3", "2")
    assert entry.apply_counts(row, "junk") == Outcome(False)
    assert entry.set_count(row, "A", "many") == Outcome(False)
    assert entry.set_sighting(row, "A", flag="male").ok
    assert entry.set_sighting(row, "A", flag="purple") == Outcome(False)
    assert entry.set_sighting(row, "A", status="intro", breeding="NY", notes="Pair").ok
    assert entry.set_sighting(row, "A", status="lost") == Outcome(False)
    assert entry.set_sighting(row, "C", notes="x") == Outcome(False)  # not ticked there
    seen = entry.record.rows[row].seen["A"]
    assert (seen.male, seen.status, seen.breeding, seen.notes) == (True, "intro", "NY", "Pair")
    assert entry.untick(row, "B").ok and list(entry.record.rows[row].seen) == ["A"]
    assert entry.remove_row(row).ok and not entry.has_rows()
    assert entry.remove_row(row) == Outcome(False)


def test_a_subspecies_already_ticked_is_refused(visits: ListDatabase, pack: Any,
                                                taxa: Any) -> None:  # fmt: skip
    entry = _entry(visits, pack, taxa)
    group = next(c for c in taxa["clements"].subspecies_choices(MALLARD) if c != MALLARD)
    first = entry.add_bird(MALLARD, {}).row
    moved = entry.choose_subspecies(first, "A", group)
    assert moved.ok and entry.record.rows[moved.row].taxon_id == group
    other = entry.add_bird(MALLARD, {}).row
    refused = entry.choose_subspecies(other, "A", group)
    assert not refused.ok and refused.message.endswith("is already ticked at location A")


def test_list_entries_tick_and_open_details(visits: ListDatabase, pack: Any, taxa: Any) -> None:
    entry = _entry(visits, pack, taxa)
    _at(entry, "lakmer", "2026-09-01")
    index = next(i for i, row in enumerate(entry.list_rows()) if row.row < 0)
    taxon = entry.list_rows()[index].taxon
    ticked = entry.toggle_tick(index)
    assert ticked.ok and "A" in entry.record.rows[ticked.row].seen
    index = next(i for i, row in enumerate(entry.list_rows()) if row.taxon == taxon)
    assert entry.toggle_tick(index).ok and not entry.record.rows[ticked.row].seen
    assert entry.details_row(index).row == ticked.row
    assert "A" in entry.record.rows[ticked.row].seen  # details tick it first
    assert entry.set_entry_count(index, "A", "lots") == Outcome(False)
    assert entry.set_entry_count(index, "A", "4").ok
    assert entry.toggle_tick(10**6) == Outcome(False)
