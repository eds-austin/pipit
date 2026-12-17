"""The species info pop-up's text exactly as Scythebill's (tools/oracle/PrintOracle.java's
describe mode: ``SpeciesInfoDescriber.toHtmlAndPlainText`` as the lifers map's list asks for
it) for every 40th species of Clements, AviList and the mammals of
tests/fixtures/bsxm/queries_mammals.bsxm, alternately with and without the family line,
"Range:" linked to the species' range map when its checklists give one."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.output.species_info import SpeciesDescriber
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.special.range_map import has_range_map
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_extended_taxonomies

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPECTED = json.loads(gzip.decompress(
    (FIXTURES / "oracle" / "describe" / "queries_mammals.json.gz").read_bytes()))  # fmt: skip


@pytest.fixture(scope="module")
def taxonomies(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Any:
    clements, avilist = pack.load_base_and_avilist()
    folder = tmp_path_factory.mktemp("describe")
    result = import_bsxm(FIXTURES / "bsxm" / "queries_mammals.bsxm", folder / "m.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    database = ListDatabase.open(result.list_path)
    found = {clements.id: clements, avilist.id: avilist}
    for extended in load_extended_taxonomies(database.connection):
        found[extended.id] = extended
    checklists = Checklists(pack, database.connection, load_query_list(database.connection))
    yield SpeciesDescriber(clements, avilist), found, checklists
    database.close()


@pytest.mark.scythebill
@pytest.mark.parametrize("taxonomy_id", sorted(EXPECTED))
def test_descriptions_match_scythebill(taxonomies: Any, taxonomy_id: str) -> None:
    describer, found, checklists = taxonomies
    taxonomy = found[taxonomy_id]
    cases = EXPECTED[taxonomy_id]
    assert cases
    for species_id, include_family, want in cases:
        species = taxonomy[species_id]
        range_map = has_range_map(checklists, taxonomy, species)
        got = describer.describe(species, include_family=include_family, range_map=range_map)
        assert got.plain_text == want, species_id
