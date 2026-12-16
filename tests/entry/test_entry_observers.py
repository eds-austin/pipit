"""Who on the Enter screen gives exactly Scythebill's file.

Each case enters (or opens and edits) a visit or trip of
tests/fixtures/bsxm/observers_entry.bsxm (three observers, some sightings theirs, Ben last
chosen) as tools/oracle/EditVisit.java does with "who:" through Scythebill's
SingleLocationEdit, saves, and compares the exported file byte for byte: new birds get Who,
loaded ones lose the observers taken out of Who and gain those added, and the observers
chosen are kept for the next entry. Each bird keeps its own observers: Who changed after a
bird is ticked keeps its order and puts the new ones after (one change however many edits
came between), and a bird's details can set its own.
"""

from __future__ import annotations

from datetime import time
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import parse_partial_date
from pipit.entry.commit import commit_session, make_resolver
from pipit.entry.existing import load_existing, load_into, visit_key
from pipit.entry.session import EntrySession, LocationChoice, LocationKind
from pipit.entry.taxa import EntryTaxa
from pipit.storage import integrity
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.observer_ops import chosen_observers, in_chip_order

pytestmark = pytest.mark.scythebill
BSXM = Path(__file__).parents[1] / "fixtures" / "bsxm"

# name -> (location, date, start time or "trip:END", ops); as tools/oracle/run.sh (who).
CASES: dict[str, tuple[str, str, str, list[str]]] = {
    "new": ("poirey", "2026-10-01", "07:00", ["add:spAnaspla:2"]),
    "new_changed": ("poirey", "2026-10-01", "07:00",
                    ["who:cyd,ann", "add:spAnaspla:2", "add:spEgretthu:1"]),
    "edit_unchanged": ("lakmer", "2026-08-08", "08:00", []),
    "edit_changed": ("lakmer", "2026-08-08", "08:00", ["who:ann,cyd", "add:spEgretthu:1"]),
    "trip": ("poirey", "2026-11-01", "trip:2026-11-03",
             ["name:Weekend", "who:ben,cyd", "add:spAnaspla:1"]),
    # Each bird's own observers
    "who_after_add": ("poirey", "2026-10-01", "07:00",
                      ["add:spAnaspla:2", "who:ann,ben", "shown", "add:spEgretthu:1"]),
    "who_twice": ("poirey", "2026-10-01", "07:00",
                  ["add:spAnaspla:2", "who:ann", "who:ann,ben", "shown"]),
    "bird_users": ("poirey", "2026-10-01", "07:00",
                   ["add:spAnaspla:2", "add:spEgretthu:1", "users:spEgretthu:cyd,ann",
                    "users:spAnaspla:", "who:ben,cyd", "shown"]),
    "edit_bird_users": ("lakmer", "2026-08-08", "08:00",
                        ["users:spOxyurjam:cyd,ann", "users:spOxyurfer:ben"]),
}  # fmt: skip


@pytest.fixture(scope="module")
def clements(pack: Any) -> EntryTaxa:
    base = pack.load_base_and_avilist()[0]
    return EntryTaxa(base, base)


def _session(database: ListDatabase, taxa: EntryTaxa, place: str, date: str,
             when: str) -> EntrySession:  # fmt: skip
    """As the Enter screen starts one: Who is the observers last chosen; a recorded visit
    opened for editing brings its own."""
    connection = database.connection
    session = EntrySession(taxa.display.id, parse_partial_date(date))
    session.observers = in_chip_order(connection, chosen_observers(connection))
    slot = session.slot("A")
    slot.location = LocationChoice(LocationKind.EXISTING, place, place, xml_id=place)
    if when.startswith("trip:"):
        session.set_trip(True)
        assert session.trip is not None
        session.trip.end_date = parse_partial_date(when[5:])
        session.trip.name_edited = True
        return session
    slot.start_time = time.fromisoformat(when)
    existing = load_existing(connection, taxa, place, parse_partial_date(date), slot.start_time)
    if existing.sighting_ids:
        load_into(session, "A", existing, visit_key(place, parse_partial_date(date),
                                                     slot.start_time))  # fmt: skip
    return session


def _apply(database: ListDatabase, session: EntrySession, ops: list[str]) -> None:
    for op in ops:
        kind, _, rest = op.partition(":")
        if kind == "who":
            session.observers = in_chip_order(database.connection, rest.split(","))
        elif kind == "name":
            assert session.trip is not None
            session.trip.name = rest
        elif kind == "shown":  # nothing to do: adding, editing and saving take Who's change
            pass
        elif kind == "users":
            taxon, _, ids = rest.partition(":")
            row = session.find_row(session.display_taxonomy_id, taxon)
            assert row is not None, taxon
            assert session.set_bird_observers(
                row, "A", in_chip_order(database.connection, ids.split(","))
            )
        elif kind == "add":
            taxon, _, count = rest.partition(":")
            row, _ = session.add_species(session.display_taxonomy_id, taxon)
            assert session.set_count(row, "A", count)
        else:
            raise AssertionError(op)


@pytest.mark.parametrize("case", sorted(CASES))
def test_who_matches_scythebill(case: str, pack: Any, clements: EntryTaxa, tmp_path: Path) -> None:
    place, date, when, ops = CASES[case]
    result = import_bsxm(BSXM / "observers_entry.bsxm", tmp_path / "o.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        session = _session(database, clements, place, date, when)
        _apply(database, session, ops)
        assert session.can_save(), session.problems()
        commit_session(database, session, make_resolver(clements, lambda _id: None))
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
    expected = BSXM / f"observers_entry.{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


def test_opened_visit_brings_its_observers(pack: Any, clements: EntryTaxa,
                                           tmp_path: Path) -> None:  # fmt: skip
    result = import_bsxm(BSXM / "observers_entry.bsxm", tmp_path / "o.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        new = _session(database, clements, "poirey", "2026-10-01", "07:00")
        assert new.observers == ["ben"] and new.slot("A").observers_loaded is None
        opened = _session(database, clements, "lakmer", "2026-08-08", "08:00")
        assert opened.observers == ["ann", "ben", "cyd"]  # by name: Ann Brook, Ben, Cy
        assert opened.slot("A").observers_loaded == ["ann", "ben", "cyd"]
        assert EntrySession.from_json(opened.to_json()) == opened  # drafts keep both


def test_bird_observers_follow_who_lazily(clements: EntryTaxa) -> None:
    """What a bird shows before Who's change is applied, and drafts keep it all."""
    session = EntrySession(clements.display.id, parse_partial_date("2026-10-01"))
    session.observers = ["ben"]
    row, _ = session.add_species(clements.display.id, "spAnaspla")
    assert session.set_count(row, "A", "2")
    sighting = session.rows[row].seen["A"]
    assert sighting.observers == ["ben"]
    session.observers = ["ann"]
    session.observers = ["ann", "ben"]
    assert sighting.observers == ["ben"]  # not yet applied ...
    assert session.bird_observers(sighting) == ["ben", "ann"]  # ... but shown as it will be
    restored = EntrySession.from_json(session.to_json())
    assert restored == session
    restored.sync_observers()
    assert restored.rows[row].seen["A"].observers == ["ben", "ann"]
    # A draft from before birds had their own: the bird follows Who.
    old = EntrySession.from_json(
        session.to_json().replace('"observers": ["ben"]', '"x": 0').replace(', "x": 0', "")
    )
    assert old.rows[row].seen["A"].observers is None
    assert old.bird_observers(old.rows[row].seen["A"]) == ["ann", "ben"]


def test_lifers_count_only_whos_sightings(pack: Any, clements: EntryTaxa,
                                          tmp_path: Path) -> None:  # fmt: skip
    """With observers in Who, only sightings one of them saw make a species seen
    (``SightingPredicates.includesAnyOfUsers``: a sighting without observers doesn't).
    Ben saw Mallard and Ruddy Duck; Ann Mallard; Cy only a sp.; no one the egret."""
    from pipit.entry.context import ListContext

    result = import_bsxm(BSXM / "observers_entry.bsxm", tmp_path / "o.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        context = ListContext(database.connection, pack, predefined_locations(pack))
        display = clements.display
        everyone = context.seen_species(display)
        assert {"spAnaspla", "spOxyurjam", "spEgretthu", "spArdeaalb"} <= everyone
        assert context.seen_species(display, ["ben"]) == {"spAnaspla", "spOxyurjam"}
        assert context.seen_species(display, ["ann"]) == {"spAnaspla"}
        assert context.seen_species(display, ["cyd"]) == frozenset()
        assert context.seen_species(display, ["ann", "cyd"]) == {"spAnaspla"}
        assert context.seen_species(display, []) == everyone
