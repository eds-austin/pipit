"""``SpeciesInText`` on Scythebill's own test taxonomy, with the cases of its
``FindSpeciesInTextTest`` that use the exact-name searches (Scythebill's file, copied as
tests/fixtures/checklist_text/find_species_taxonomy.xml). The oracle cases, on real text and
the real taxonomy, are in tests/storage/test_checklist_ops.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipit.browse.checklist_sources import Found, SpeciesInText
from pipit_taxonomy.taxa.model import Taxonomy
from pipit_taxonomy.taxa.xml_reader import read_taxonomy

TAXONOMY = Path(__file__).parents[1] / "fixtures" / "checklist_text" / "find_species_taxonomy.xml"


@pytest.fixture(scope="module")
def taxonomy() -> Taxonomy:
    return read_taxonomy(TAXONOMY)


def _names(taxonomy: Taxonomy, found: list[Found]) -> list[str]:
    names = []
    for one in found:
        parts = [taxonomy.get(taxon_id) for taxon_id in one.ids]
        names.append({"sp": "/", "hybrid": " x "}.get(one.kind, "").join(
            part.common_name or "" for part in parts if part is not None))  # fmt: skip
    return names


@pytest.mark.parametrize(
    ("text", "names", "remaining"),
    [
        ("White Hawk", ["White Hawk"], ""),
        ("White_Hawk", ["White Hawk"], ""),
        ("White Hawks", ["White Hawk"], ""),  # plurals
        ("Black-throated", [], "Black-throated"),  # not "Black-throat"
        ("Canada Geese", ["Canada Goose"], ""),
        ("Madagascar Harrier Hawk", ["Madagascar Harrier-Hawk"], ""),
        ("Some White Hawk Thing", ["White Hawk"], "Some Thing"),
        ("Some Spizaetus melanoleucus Thing", ["Black-and-white Hawk-Eagle"], "Some Thing"),
        ("Some Black-and-white Hawk-Eagle Thing", ["Black-and-white Hawk-Eagle"], "Some Thing"),
        ("Some Madagascar Harrier Thing", ["Madagascar Harrier"], "Some Thing"),
        ("Some Madagascar Harrier-Hawk Thing", ["Madagascar Harrier-Hawk"], "Some Thing"),
        ("(Small) (Madagascar) Harrier Hawk (Large)", ["Madagascar Harrier-Hawk"],
         "(Small) (Large)"),
        ("Red Kite A", ["Red Kite"], " A"),
        ("Common Mapwing", [], "Common Mapwing"),  # two species share it
    ],
)  # fmt: skip
def test_exact_names(taxonomy: Taxonomy, text: str, names: list[str], remaining: str) -> None:
    finder = SpeciesInText(taxonomy)
    found, left = finder.search(text, finder.primary_search())
    assert _names(taxonomy, found) == names
    assert left == remaining


@pytest.mark.parametrize(
    ("text", "kind"),
    [("Black/Red Kite", "sp"), ("Milvus milvus/migrans", "sp"),
     ("Black x Red Kite", "hybrid"), ("Milvus milvus x migrans", "hybrid")],
)  # fmt: skip
def test_sp_and_hybrids(taxonomy: Taxonomy, text: str, kind: str) -> None:
    finder = SpeciesInText(taxonomy)
    [found], left = finder.search(text, finder.primary_search())
    assert found.kind == kind and left == ""
    assert sorted(_names(taxonomy, [Found((taxon_id,)) for taxon_id in found.ids])) == [
        "Black Kite", "Red Kite"]  # fmt: skip


def test_alternate_names(taxonomy: Taxonomy) -> None:
    finder = SpeciesInText(taxonomy)
    found, _ = finder.search("Royal Kite", finder.secondary_search())
    assert _names(taxonomy, found) == ["Red Kite"]
    # Trimmed to one word ("Fork"), an alternate isn't looked for
    assert finder.search("Fork", finder.secondary_search())[0] == []


def test_alternate_scientific_names(taxonomy: Taxonomy) -> None:
    finder = SpeciesInText(taxonomy)
    assert finder.search("Puffinus gravis", finder.primary_search())[0] == []
    found, left = finder.search("Puffinus gravis", finder.secondary_search())
    assert _names(taxonomy, found) == ["Great Shearwater"]
    assert left == ""
