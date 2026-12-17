"""Lifer badges on the Enter screen: which recorded sightings make a species "already seen",
as ``SingleLocationSpeciesListPanel`` scans the list before showing its badges.

- Only countable sightings (``QueryPreferences.getRecordedPredicate``, with Scythebill's
  default preferences): an uncertain ID, an escape that isn't established, a restrained bird
  and so on don't count; introduced birds and heard-only ones do.
- Nothing after the entry's date, nor on that date after its start time (a sighting with no
  time counts all day); a trip with an end date uses that date.
- Nothing at the entry's own places on its date ("because we're likely editing it").
- A row is a lifer only if its own sighting is countable (``isSpeciesLifer`` /
  ``isCountable``).

On tests/fixtures/bsxm/observers_entry.bsxm (see tools/oracle/make_observers_entry_fixture.py),
with statuses, dates and trips changed per test.
"""

from __future__ import annotations

from datetime import time
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import parse_partial_date
from pipit.entry.context import ListContext, SeenCutoff, seen_cutoff
from pipit.entry.session import EntrySession, LocationChoice, LocationKind
from pipit.entry.taxa import EntryTaxa
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm

pytestmark = pytest.mark.scythebill

BSXM = Path(__file__).parents[1] / "fixtures" / "bsxm"
# Ruddy Duck (spOxyurfer): one sighting, Lake Merritt, 2026-08-08 08:00, no observers.
RUDDY = "spOxyurfer"
# Barn Swallow (spHirun2rus): Dunes 2026-07-07 and Bay Area 2026-08-07, both with no time.
SWALLOW = "spHirun2rus"
# American Black Duck (spAnasrub): Lake Merritt 2026-01-01 08:00 and 2026-08-08 17:00.
BLACK_DUCK = "spAnasrub"


@pytest.fixture(scope="module")
def clements(pack: Any) -> EntryTaxa:
    base = pack.load_base_and_avilist()[0]
    return EntryTaxa(base, base)


@pytest.fixture
def database(pack: Any, tmp_path: Path) -> Any:
    result = import_bsxm(
        BSXM / "observers_entry.bsxm",
        tmp_path / "o.pipit",
        pack.base_taxonomy_id,
        pack.base_taxon_ids(),
        predefined_locations(pack),
    )
    with ListDatabase.open(result.list_path) as opened:
        yield opened


def _seen(
    database: Any, pack: Any, taxa: EntryTaxa, cutoff: SeenCutoff | None = None
) -> frozenset[str]:
    context = ListContext(database.connection, pack, predefined_locations(pack))
    return context.seen_species(taxa.display, (), cutoff)


def _cutoff(
    date: str, clock: str | None = None, places: tuple[str, ...] = (), own: str | None = None
) -> SeenCutoff:
    return SeenCutoff(
        parse_partial_date(date),
        time.fromisoformat(clock) if clock else None,
        frozenset(places),
        parse_partial_date(own) if own else None,
    )


@pytest.mark.parametrize(
    ("status", "heard_only", "seen"),
    [
        ("none", False, True),
        ("none", True, True),  # heard-only birds count by default
        ("intro", False, True),  # so do introduced ones
        ("provisionallyIntroduced", False, True),
        ("idUncertain", False, False),
        ("notEstablished", False, False),
        ("restrained", False, False),  # not counted by default
        ("dead", False, False),
        ("notByMe", False, False),
    ],
)
def test_only_countable_sightings_make_a_species_seen(
    database: Any, pack: Any, clements: EntryTaxa, status: str, heard_only: bool, seen: bool
) -> None:
    database.connection.execute(
        "UPDATE sightings SET status = ?, heard_only = ? WHERE taxon_id = ?",
        (status, int(heard_only), RUDDY),
    )
    assert (RUDDY in _seen(database, pack, clements)) is seen


def test_an_uncountable_sighting_leaves_a_countable_one_counting(
    database: Any, pack: Any, clements: EntryTaxa
) -> None:
    """Black Duck: the August sighting uncertain, the January one still counts."""
    database.connection.execute(
        "UPDATE sightings SET status = 'idUncertain' WHERE taxon_id = ? AND date = '2026-08-08'",
        (BLACK_DUCK,),
    )
    assert BLACK_DUCK in _seen(database, pack, clements)


def test_sightings_after_the_entry_dont_count(
    database: Any, pack: Any, clements: EntryTaxa
) -> None:
    assert RUDDY not in _seen(database, pack, clements, _cutoff("2026-08-07"))
    assert SWALLOW in _seen(database, pack, clements, _cutoff("2026-08-07"))  # the same day
    assert SWALLOW not in _seen(database, pack, clements, _cutoff("2026-07-06"))
    assert SWALLOW in _seen(
        database, pack, clements, _cutoff("2026-08")
    )  # a partial date: the month
    assert RUDDY in _seen(database, pack, clements, _cutoff("2026-08-09"))


def test_on_the_entrys_date_later_times_dont_count(
    database: Any, pack: Any, clements: EntryTaxa
) -> None:
    assert RUDDY not in _seen(database, pack, clements, _cutoff("2026-08-08", "07:00"))
    assert RUDDY in _seen(database, pack, clements, _cutoff("2026-08-08", "08:00"))
    assert RUDDY in _seen(database, pack, clements, _cutoff("2026-08-08", "09:30"))
    assert RUDDY in _seen(database, pack, clements, _cutoff("2026-08-08"))  # no time: the whole day
    # a sighting with no time counts all day
    assert SWALLOW in _seen(database, pack, clements, _cutoff("2026-08-07", "05:00"))


def test_the_entrys_own_sightings_dont_count(database: Any, pack: Any, clements: EntryTaxa) -> None:
    """At Lake Merritt on 2026-08-08: being edited. Black Duck stays seen from January."""
    own = _cutoff("2026-08-08", places=("lakmer",), own="2026-08-08")
    seen = _seen(database, pack, clements, own)
    assert RUDDY not in seen
    assert BLACK_DUCK in seen
    elsewhere = _cutoff("2026-08-08", places=("poirey",), own="2026-08-08")
    assert RUDDY in _seen(database, pack, clements, elsewhere)
    later = _cutoff("2026-08-09", places=("lakmer",), own="2026-08-09")
    assert RUDDY in _seen(database, pack, clements, later)


def test_a_sighting_on_a_trip_is_dated_by_the_trip(
    database: Any, pack: Any, clements: EntryTaxa
) -> None:
    """``getStartDateAsPartial``: a sighting without a date takes its trip's start
    (the coast trip, 2026-07-01 to 07-08)."""
    connection = database.connection
    connection.execute(
        "DELETE FROM sightings WHERE taxon_id = ? AND location_xml_id = 'dunes'", (SWALLOW,)
    )
    connection.execute(
        "UPDATE sightings SET date = NULL, date_y = NULL, date_m = NULL, date_d = NULL, "
        "trip_xml_id = 'coast' WHERE taxon_id = ?",
        (SWALLOW,),
    )
    assert SWALLOW not in _seen(database, pack, clements, _cutoff("2026-06-30"))
    assert SWALLOW in _seen(database, pack, clements, _cutoff("2026-07-01"))


def _place(xml_id: str | None) -> LocationChoice:
    if xml_id is None:
        return LocationChoice(LocationKind.NEW, "New pond", "New pond")
    return LocationChoice(LocationKind.EXISTING, xml_id, xml_id, xml_id=xml_id)


def test_session_cutoff() -> None:
    """The latest start time of the session's places; no time if one has none; a trip with
    an end date ends there; the entry's own places are the recorded ones."""
    session = EntrySession("clements", parse_partial_date("2026-08-08"))
    session.slot("A").location = _place("lakmer")
    session.slot("A").start_time = time(7, 0)
    assert seen_cutoff(session) == _cutoff("2026-08-08", "07:00", ("lakmer",), "2026-08-08")
    session.add_slot()
    session.slot("B").location = _place(None)
    session.slot("B").start_time = time(16, 30)
    assert seen_cutoff(session) == _cutoff("2026-08-08", "16:30", ("lakmer",), "2026-08-08")
    session.slot("B").start_time = None
    assert seen_cutoff(session) == _cutoff("2026-08-08", None, ("lakmer",), "2026-08-08")
    session.set_trip(True)
    assert session.trip is not None
    session.trip.end_date = parse_partial_date("2026-08-10")
    assert seen_cutoff(session) == _cutoff("2026-08-10", None, ("lakmer",), "2026-08-08")


def test_a_row_is_a_lifer_only_if_its_own_sighting_counts(
    database: Any, pack: Any, clements: EntryTaxa
) -> None:
    """``isSpeciesLifer``: an uncertain ID of an unseen species gets no badge; with several
    places, one countable sighting is enough. (The entry is dated before the one Ruddy Duck
    recorded, so it's unseen.)"""
    from datetime import date

    from pipit.entry.entry import Entry

    context = ListContext(database.connection, pack, predefined_locations(pack))

    def badges(*statuses: str) -> tuple[str, ...]:
        entry = Entry(database, context, clements, taxa_for_row=lambda _id: None,
                      taxa_for_sighting=lambda _id: None, today=date(2026, 1, 1))  # fmt: skip
        if len(statuses) > 1:
            entry.add_slot()
        row = entry.add_bird(RUDDY, dict.fromkeys("AB"[: len(statuses)], "1")).row
        for letter, status in zip("AB", statuses, strict=False):
            assert entry.set_sighting(row, letter, status=status).ok
        [shown] = [r for r in entry.list_rows() if r.taxon == RUDDY]
        return shown.badges

    assert "LIFER" in badges("none")
    assert "LIFER" in badges("intro")
    assert "LIFER" not in badges("idUncertain")
    assert "LIFER" not in badges("notByMe")
    assert "LIFER" in badges("idUncertain", "none")
