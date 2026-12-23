"""``NearScientificNames``: Scythebill's own ``NearScientificNamesTest``, case for case, on its
test taxonomy."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipit.imports.near_scientific_names import NearScientificNames, stem
from pipit_taxonomy.taxa.model import Taxonomy
from pipit_taxonomy.taxa.xml_reader import read_taxonomy

TAXONOMY = Path(__file__).parents[1] / "fixtures" / "checklist_text" / "find_species_taxonomy.xml"


@pytest.fixture(scope="module")
def taxonomy() -> Taxonomy:
    return read_taxonomy(TAXONOMY)


@pytest.mark.parametrize(
    ("genus", "epithet", "edits", "found"),
    [
        ("geAccip", "nisus", 2, "spAccipnis"),
        ("geAccip", "nusus", 2, "spAccipnis"),  # misspelled
        ("geAccip", "niuss", 2, "spAccipnis"),
        ("geAccip", "visus", 2, None),  # must start with the same letter
        ("geAccip", "nusus", 0, None),  # near matching turned off
        # Another taxon's epithet: Tachyspiza nanus, and Ardenna gravis (once Puffinus gravis)
        ("geAccip", "nanus", 2, None),
        ("gePuffi", "gravis", 2, None),
        ("geGrus", "paradiseus", 0, "spGruspar"),  # another Latin ending
    ],
)
def test_epithets_in_a_genus(
    taxonomy: Taxonomy, genus: str, epithet: str, edits: int, found: str | None
) -> None:
    match = NearScientificNames(taxonomy).find_within(
        taxonomy[genus], epithet, prefer_groups=False, maximum_edits=edits
    )
    assert (None if match is None else match.id) == found


def test_a_subspecies_in_its_species(taxonomy: Taxonomy) -> None:
    match = NearScientificNames(taxonomy).find_within(
        taxonomy["spIxiaspyr"], "insignis", prefer_groups=False, maximum_edits=2
    )
    assert match is not None and match.id == "sspIxiaspyrins"


def test_stems() -> None:
    assert stem("galeatus") == stem("galeata") == "galeat"
    assert stem("graellsii") == stem("graellsi") == "graells"
