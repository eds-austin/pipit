"""A Scythebill CSV's Taxonomy column (Scythebill 8071a92cd): which taxonomy each value names
(``ScythebillImporter.taxonomyForColumnValue``). Whole imports of such files are checked
against Scythebill in test_my_data_against_scythebill.py (the csv_taxonom* cases)."""

from __future__ import annotations

import pytest

from pipit.csvio.scythebill_csv import same_bird_taxonomy
from pipit.imports.scythebill_csv import taxonomy_for_column_value
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy

CLEMENTS = Taxonomy("clements2026", "eBird/Clements")
AVILIST = MappedTaxonomy(CLEMENTS, "avilist2025", "AviList")
MAMMALS = Taxonomy("test-mammals", "Test Mammals")


@pytest.mark.parametrize(
    ("value", "bird", "expected"),
    [("clements", "clements2026", True), ("Clements2025", "clements2026", True),
     ("clements_2024", "clements2026", True), ("CLEMENTS-2024", "clements2026", True),
     (" avilist\t", "avilist2025", True), ("avilist", "clements2026", False),
     ("clementsx", "clements2026", False), ("", "clements2026", False)],
)  # fmt: skip
def test_bird_taxonomies_of_any_version(value: str, bird: str, expected: bool) -> None:
    assert same_bird_taxonomy(value, bird) is expected


@pytest.mark.parametrize(
    ("value", "single", "shown", "expected"),
    [
        # the import's own taxonomy by its exact ID, before anything else
        ("clements2026", False, CLEMENTS, CLEMENTS),
        ("avilist2025", True, AVILIST, AVILIST),
        # one taxonomy: a bird file keeps the bird taxonomy it names...
        ("avilist", True, CLEMENTS, AVILIST),
        ("clements", True, AVILIST, CLEMENTS),
        # ...anything else goes into the one shown
        ("test-mammals", True, CLEMENTS, CLEMENTS),
        ("WorldReptiles", True, AVILIST, AVILIST),
        ("avilist", True, MAMMALS, MAMMALS),
        # several: birds to the bird taxonomy named, others to the list's own by ID
        ("AviList2024", False, CLEMENTS, AVILIST),
        ("clements", False, AVILIST, CLEMENTS),
        ("test-mammals", False, CLEMENTS, MAMMALS),
        ("WorldReptiles", False, CLEMENTS, None),
        ("Test-Mammals", False, CLEMENTS, None),
    ],
)  # fmt: skip
def test_taxonomy_for_column_value(value: str, single: bool, shown: Taxonomy,
                                   expected: Taxonomy | None) -> None:  # fmt: skip
    assert taxonomy_for_column_value(value, single_taxonomy_file=single, import_taxonomy=shown,
                                     clements=CLEMENTS, avilist=AVILIST,
                                     extended=[MAMMALS]) is expected  # fmt: skip
