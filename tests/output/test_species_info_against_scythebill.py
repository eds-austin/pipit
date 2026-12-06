"""The species info pop-up's text exactly as Scythebill's (tools/oracle/PrintOracle.java's
describe mode: ``SpeciesInfoDescriber.toHtmlAndPlainText`` as the lifers map's list asks for
it) for every 40th species of Clements, AviList and the mammals of
tests/fixtures/bsxm/queries_mammals.bsxm, alternately with and without the family line.

Scythebill links "Range:" to the species' range map when its checklists give one; Pipit has
no range map, so that link's address (and a "Range:" with no range text, kept only for the
link) is left out of Scythebill's text before comparing."""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path
from typing import Any

import pytest

from pipit.output.species_info import SpeciesDescriber
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_extended_taxonomies

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPECTED = json.loads(gzip.decompress(
    (FIXTURES / "oracle" / "describe" / "queries_mammals.json.gz").read_bytes()))  # fmt: skip
_MAP_LINK = re.compile(r" \(http://scythebill\.map/[^)]*\)")


def without_range_map(text: str) -> str:
    text = _MAP_LINK.sub("", text)
    return text.replace("Range: \n\n", "")


@pytest.fixture(scope="module")
def taxonomies(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Any:
    clements, avilist = pack.load_base_and_avilist()
    folder = tmp_path_factory.mktemp("describe")
    result = import_bsxm(FIXTURES / "bsxm" / "queries_mammals.bsxm", folder / "m.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         pack.predefined_locations())  # fmt: skip
    database = ListDatabase.open(result.list_path)
    found = {clements.id: clements, avilist.id: avilist}
    for extended in load_extended_taxonomies(database.connection):
        found[extended.id] = extended
    yield SpeciesDescriber(clements, avilist), found
    database.close()


@pytest.mark.scythebill
@pytest.mark.parametrize("taxonomy_id", sorted(EXPECTED))
def test_descriptions_match_scythebill(taxonomies: Any, taxonomy_id: str) -> None:
    describer, found = taxonomies
    taxonomy = found[taxonomy_id]
    cases = EXPECTED[taxonomy_id]
    assert cases
    for species_id, include_family, want in cases:
        got = describer.describe(taxonomy[species_id], include_family=include_family)
        assert got.plain_text == without_range_map(want), species_id
