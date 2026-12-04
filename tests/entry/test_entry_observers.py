"""Who on the Enter screen gives exactly Scythebill's file.

Each case enters (or opens and edits) a visit or trip of
tests/fixtures/bsxm/observers_entry.bsxm (three observers, some sightings theirs, Ben last
chosen) as tools/oracle/EditVisit.java does with "who:" through Scythebill's
SingleLocationEdit, saves, and compares the exported file byte for byte: new birds get Who,
loaded ones lose the observers taken out of Who and gain those added, and the observers
chosen are kept for the next entry.
"""

from __future__ import annotations

from datetime import time
from pathlib import Path
from typing import Any

import pytest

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
                         pack.predefined_locations())  # fmt: skip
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
                         pack.predefined_locations())  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        new = _session(database, clements, "poirey", "2026-10-01", "07:00")
        assert new.observers == ["ben"] and new.slot("A").observers_loaded is None
        opened = _session(database, clements, "lakmer", "2026-08-08", "08:00")
        assert opened.observers == ["ann", "ben", "cyd"]  # by name: Ann Brook, Ben, Cy
        assert opened.slot("A").observers_loaded == ["ann", "ben", "cyd"]
        assert EntrySession.from_json(opened.to_json()) == opened  # drafts keep both
