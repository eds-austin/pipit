"""Picking a subspecies: what a row can become (Scythebill's subspecies column), how each
choice is labelled, the status rule for feral and domestic forms, and moving one location's
sighting to the chosen taxon's row with its details."""

from __future__ import annotations

from typing import Any

import pytest

from pipit.domain.partial_date import PartialDate
from pipit.entry.session import EntrySession
from pipit.entry.taxa import EntryTaxa


@pytest.fixture(scope="module")
def taxa(pack: Any) -> tuple[EntryTaxa, EntryTaxa]:
    base, avilist = pack.load_base_and_avilist()
    return EntryTaxa(base, base), EntryTaxa(base, avilist)


def _labelled(taxa: EntryTaxa, taxon_id: str) -> list[tuple[str, str]]:
    return [(c, taxa.subspecies_label(c)) for c in taxa.subspecies_choices(taxon_id)]


@pytest.mark.scythebill
def test_choices_and_labels(taxa: tuple[EntryTaxa, EntryTaxa]) -> None:
    clements, avilist = taxa
    assert _labelled(clements, "spAnaspla") == [
        ("spAnaspla", "(Unspecified)"),
        ("grAnaspla(Do", "(Domestic type)"),
        ("sspAnasplapla", "A.p.platyrhynchos"),
        ("sspAnasplacon", "A.p.conboschas"),
    ]
    # A subspecies offers the same choices as its species.
    assert clements.subspecies_choices("sspAnasplacon") == clements.subspecies_choices("spAnaspla")
    assert _labelled(clements, "spArdeaalb")[1] == ("grArdeaalbalb", "alba (Western)")
    assert _labelled(avilist, "spAnaspla")[1] == ("sspAnasplaf.", "f. domestica (Domestic type)")
    # Nothing to choose: no subspecies, a sp., a hybrid, an unknown id.
    for taxon_id in (
        "spAnasrub",
        "spAnasplaxrub",
        "spAnaspla/spAnasrub",
        "spAnaspla+spAnasrub",
        "x",
    ):
        assert clements.subspecies_choices(taxon_id) == []


@pytest.mark.scythebill
def test_status_follows_domestic_forms(taxa: tuple[EntryTaxa, EntryTaxa]) -> None:
    clements, _ = taxa
    swap = clements.status_after_swap
    assert swap("spAnaspla", "grAnaspla(Do", "none") == "domestic"
    assert swap("grAnaspla(Do", "spAnaspla", "domestic") == "none"
    assert swap("grAnaspla(Do", "spAnaspla", "escaped") == "escaped"  # only intro/domestic clear
    assert swap("spAnaspla", "sspAnasplacon", "escaped") == "escaped"


def test_move_sighting_keeps_its_details() -> None:
    session = EntrySession("t", PartialDate.of(2026, 11, 24))
    session.add_slot()
    row, _ = session.add_species("t", "spA")
    session.set_count(row, "A", "3")
    session.rows[row].seen["A"].notes = "pair"
    other, _ = session.add_species("t", "spB")
    session.set_count(other, "A", "1")
    session.set_count(row, "B", "x")

    # B moves to a new subspecies row; A stays on the species.
    moved = session.move_sighting(row, "B", "t", "sspA1")
    assert moved == 2 and set(session.rows[row].seen) == {"A"}
    assert set(session.rows[moved].seen) == {"B"}
    # A moves too: the species row empties and goes, and the index follows.
    assert session.move_sighting(0, "A", "t", "sspA1") == 1
    assert [r.taxon_id for r in session.rows] == ["spB", "sspA1"]
    assert str(session.rows[1].seen["A"].count) == "3" and session.rows[1].seen["A"].notes == "pair"
    # Back to the species: a row of its own again.
    assert session.move_sighting(1, "B", "t", "spA") == 2
    # Refused: not ticked there, or the target already is (nothing changes).
    assert session.move_sighting(0, "B", "t", "sspA1") is None
    session.set_count(2, "A", "x")
    assert session.move_sighting(2, "A", "t", "sspA1") is None
    assert set(session.rows[2].seen) == {"A", "B"}
