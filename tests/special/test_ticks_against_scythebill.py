"""Total ticks exactly as Scythebill's (tools/oracle/PrintOracle.java's ticks mode:
TotalTicksProcessor per country, state and county) on tests/fixtures/bsxm/queries.bsxm,
trip_report.bsxm and ticks.bsxm: the same totals, each species' places in the same species
order, and the places in the order TotalTicksPanel lists them (most species first, ties in
its HashMap's order)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from pipit.query.engine import EngineContext, parse_query
from pipit.query.model import load_query_list
from pipit.special.total_ticks import total_ticks
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.taxa.model import TaxonType

FIXTURES = Path(__file__).parents[1] / "fixtures"
TICKS = FIXTURES / "oracle" / "ticks"
LISTS = ("queries", "trip_report", "ticks")
CASES = [(list_name, json.loads(line))
         for list_name in LISTS
         for line in (TICKS / f"cases.{list_name}.jsonl").read_text().splitlines()
         if line.strip()]  # fmt: skip


@pytest.fixture(scope="module")
def contexts(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("ticks")
    clements, avilist = pack.load_base_and_avilist()
    found = {}
    databases = []
    for list_name in LISTS:
        result = import_bsxm(FIXTURES / "bsxm" / f"{list_name}.bsxm",
                             folder / f"{list_name}.pipit", pack.base_taxonomy_id,
                             pack.base_taxon_ids(), pack.predefined_locations())  # fmt: skip
        database = ListDatabase.open(result.list_path)
        databases.append(database)
        query_list = load_query_list(database.connection)
        for name, taxonomy in (("clements", clements), ("avilist", avilist)):
            found[(list_name, name)] = EngineContext(query_list, taxonomy, TaxonType.SPECIES)
    yield found
    for database in databases:
        database.close()


def summary(context: EngineContext, query: Any) -> dict[str, Any]:
    found = {}
    for kind in ("COUNTRY", "STATE", "COUNTY"):
        ticks = total_ticks(context, query, kind)
        found[kind] = {
            "total": ticks.total,
            "species": [[species, sorted(bucket.key for bucket in places)]
                        for species, places in ticks.species.items()],
            "places": [[place.key, len(species)] for place, species in ticks.by_place()],
        }  # fmt: skip
    return found


@pytest.mark.scythebill
@pytest.mark.parametrize(("list_name", "case"), CASES, ids=[case["name"] for _, case in CASES])
def test_ticks_match_scythebill(contexts: Any, list_name: str, case: dict[str, Any]) -> None:
    expected = json.loads(gzip.decompress((TICKS / f"{case['name']}.json.gz").read_bytes()))
    context = contexts[(list_name, case["display"])]
    found = summary(context, parse_query(case["query"], context.query_list))
    for kind in expected:
        assert found[kind]["total"] == expected[kind]["total"], kind
        assert found[kind]["species"] == expected[kind]["species"], kind
        assert found[kind]["places"] == expected[kind]["places"], kind
