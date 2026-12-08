"""Moving sightings by cut and paste (#38) through the backends QML uses, on
tests/fixtures/bsxm/visits.bsxm: Ctrl+X marks sightings (the cut lasts across screens), and
Ctrl+V on a species in the Species screen re-identifies them, one undo step."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
VISITS = Path(__file__).parents[1] / "fixtures" / "bsxm" / "visits.bsxm"


@pytest.fixture
def backends(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Any]:
    from pipit.ui.assembly import AppOptions, build

    path = tmp_path / "visits.pipit"
    import_bsxm(VISITS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                pack.predefined_locations())  # fmt: skip
    made = build(AppOptions.sandboxed(pack_path=built_pack, backups_root=tmp_path / "backups",
                                      today=date(2026, 12, 7)))  # fmt: skip
    assert made.app.open_path(path)
    made.messages = []
    made.app.message.connect(made.messages.append)
    yield made
    made.app.close_list()


def row_of(species: Any, common: str) -> int:
    for index, row in enumerate(species.taxa_model.rows()):
        if row["common"] == common:
            return index
    raise AssertionError(f"no {common} row")


def choose(species: Any, common: str) -> None:
    species.setOnlySeen(False)
    species.selectIndex(row_of(species, common), 1)
    assert species.entry["common"] == common


def taxa(backends: Any) -> list[tuple[str, str, str]]:
    return backends.app.database.connection.execute(
        "SELECT taxon_id, location_xml_id, date FROM sightings WHERE taxon_id IS NOT NULL "
        "ORDER BY id"
    ).fetchall()


def test_cut_then_paste_onto_a_species_re_identifies_the_sightings(backends: Any) -> None:
    species, cut = backends.species, backends.cut
    before = taxa(backends)
    choose(species, "American Black Duck")
    assert species.sightings_model.rowCount() == 2
    species.selectSightingIndex(0)
    species.cutSighting()
    assert cut.count == 1
    species.cutSighting()  # again: out of the cut
    assert cut.count == 0
    species.cutSighting()
    species.selectSightingIndex(1)
    species.extendCut()
    assert cut.count == 2
    assert backends.messages[-1] == "2 sightings cut · Ctrl+V on a species moves them"

    choose(species, "Great Egret")
    assert species.pasteQuestion(species.currentIndex) == ""
    assert species.pasteOnto(species.currentIndex)
    assert cut.count == 0
    assert backends.messages[-1].startswith("Moved 2 sightings to Great Egret")
    assert not any(row[0] == "spAnasrub" for row in taxa(backends))

    backends.app.undo()
    assert taxa(backends) == before


def test_pasting_several_species_onto_one_asks_first(backends: Any) -> None:
    species, cut = backends.species, backends.cut
    for common in ("Great Egret", "Snowy Egret"):
        choose(species, common)
        species.cutSighting()
    choose(species, "Mallard")
    assert species.pasteQuestion(species.currentIndex) == (
        "Change 2 sightings of 2 species to Mallard?"
    )
    assert cut.count == 2


def test_pasting_where_nothing_would_change_keeps_the_cut(backends: Any) -> None:
    species, cut = backends.species, backends.cut
    choose(species, "Mallard")
    species.cutSighting()
    before = backends.app.undoLabel
    assert not species.pasteOnto(species.currentIndex)
    assert cut.count == 1
    assert backends.app.undoLabel == before
    assert backends.messages[-1] == "Already Mallard: nothing to move"


def test_a_cut_sighting_that_goes_drops_out_of_the_cut(backends: Any) -> None:
    species, cut = backends.species, backends.cut
    choose(species, "Snowy Egret")
    gone = species.sighting["sightingId"]
    species.cutSighting()
    species.selectSightingIndex(1)
    species.cutSighting()
    assert species.deleteSighting(gone)
    assert cut.count == 1
    assert gone not in cut.ids


def test_another_list_clears_the_cut(backends: Any, tmp_path: Path, pack: Any) -> None:
    species, cut = backends.species, backends.cut
    choose(species, "Mallard")
    species.cutSighting()
    other = tmp_path / "other.pipit"
    import_bsxm(VISITS, other, pack.base_taxonomy_id, pack.base_taxon_ids(),
                pack.predefined_locations())  # fmt: skip
    assert backends.app.open_path(other)
    assert cut.count == 0


def test_a_read_only_list_refuses_before_asking(backends: Any) -> None:
    species = backends.species
    for common in ("Great Egret", "Snowy Egret"):
        choose(species, common)
        species.cutSighting()
    backends.app.database.read_only = True  # as a damaged list opens
    choose(species, "Mallard")
    assert species.pasteQuestion(species.currentIndex) == ""
    assert not species.pasteOnto(species.currentIndex)
    assert backends.messages[-1] == "This list is read-only"
    assert backends.cut.count == 2
