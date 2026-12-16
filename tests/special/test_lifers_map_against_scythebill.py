"""The lifers map exactly as Scythebill's (tools/oracle/PrintOracle.java's lifers mode:
LifersMapComputation as LifersMapPanel runs it) on tests/fixtures/bsxm/checklist_status.bsxm
and queries.bsxm: the same potential lifers, with the same statuses, in every region code
(``statusForRegion``), the same counts on every region the map draws, world and drilled in
(``statusForCountry``), the same total, and the same Russian and Indonesian halves. And every
species' range map (PrintOracle.java's range mode: ``forSingleTaxon``) in checklist_status.bsxm,
both taxonomies, and in queries_mammals.bsxm's own taxonomy."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.query.checklists import STATE_CHECKLIST_COUNTRIES, Checklists
from pipit.query.engine import EngineContext, parse_query
from pipit.query.model import load_query_list
from pipit.special.family import eligibility
from pipit.special.lifers_map import (
    STATE_GROUP_CHECKLISTS,
    MapCodes,
    lifers_map,
    multi_region_halves,
    species_range,
)
from pipit.special.ticks_map import MapTiers
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_extended_taxonomies
from pipit_taxonomy.taxa.model import TaxonType

FIXTURES = Path(__file__).parents[1] / "fixtures"
LIFERS = FIXTURES / "oracle" / "lifers"
LISTS = ("checklist_status", "queries", "queries_mammals")
CASES = [(list_name, json.loads(line))
         for list_name in LISTS
         for line in (LIFERS / f"cases.{list_name}.jsonl").read_text().splitlines()
         if line.strip()]  # fmt: skip
RANGES = [json.loads(line) for line in (LIFERS / "range.jsonl").read_text().splitlines()
          if line.strip()]  # fmt: skip


@pytest.fixture(scope="module")
def tiers(pack: Any) -> MapTiers:
    states: dict[str, list[str]] = {}
    for region in pack.map_regions("state"):
        states.setdefault(region.parent, []).append(region.code)
    return MapTiers([r.code for r in pack.map_regions("country")], states,
                    [r.code for r in pack.map_regions("uk")],
                    [r.code for r in pack.map_regions("county")])  # fmt: skip


@pytest.fixture(scope="module")
def lists(pack: Any, tiers: MapTiers, tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("lifers")
    clements, avilist = pack.load_base_and_avilist()
    found = {}
    databases = []
    for list_name in LISTS:
        result = import_bsxm(FIXTURES / "bsxm" / f"{list_name}.bsxm",
                             folder / f"{list_name}.pipit", pack.base_taxonomy_id,
                             pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
        database = ListDatabase.open(result.list_path)
        databases.append(database)
        query_list = load_query_list(database.connection)
        checklists = Checklists(pack, database.connection, query_list)
        halves = multi_region_halves(checklists, predefined_locations(pack))
        taxonomies = {"clements": clements, "avilist": avilist}
        taxonomies.update(
            (extended.id, extended)  # the list's own (mammals, say)
            for extended in load_extended_taxonomies(database.connection)
        )
        found[list_name] = (query_list, checklists, MapCodes(tiers, halves), taxonomies)
    yield found
    for database in databases:
        database.close()


def drawn_codes(tiers: MapTiers) -> set[str]:
    """Every country, and the states of each country the map drills into."""
    found = set(tiers.countries)
    for country in STATE_CHECKLIST_COUNTRIES:
        found.update(tiers.uk if country == "GB" else tiers.states.get(country, []))
        found.update(group for group in STATE_GROUP_CHECKLISTS
                     if group.startswith(country + "-"))  # fmt: skip
    return found


def count_and_hash(statuses: dict[str, str]) -> list[Any]:
    lines = sorted(f"{taxon}={status}" for taxon, status in statuses.items())
    return [len(lines), hashlib.sha256("\n".join(lines).encode()).hexdigest()[:12]]


@pytest.mark.scythebill
@pytest.mark.parametrize(("list_name", "case"), CASES, ids=[case["name"] for _, case in CASES])
def test_lifers_map_matches_scythebill(lists: Any, tiers: MapTiers, list_name: str,
                                       case: dict[str, Any]) -> None:  # fmt: skip
    expected = json.loads(gzip.decompress((LIFERS / f"{case['name']}.json.gz").read_bytes()))
    check_lifers(lists[list_name], tiers, case, expected)


def check_lifers(listed: Any, tiers: MapTiers, case: dict[str, Any],
                 expected: dict[str, Any]) -> None:  # fmt: skip
    """Also for the private checks (tests/special/test_private_special.py). ``listed``: the
    list's query list, checklists, map codes and taxonomies, as the ``lists`` fixture's."""
    query_list, checklists, codes, taxonomies = listed
    taxonomy = taxonomies[case["display"]]
    options = case["options"]
    families = options["families"]
    extended = case["display"] if case["display"] not in ("clements", "avilist") else None
    context = EngineContext(query_list, taxonomy,
                            TaxonType.FAMILY if families else TaxonType.SPECIES,
                            extended=extended)  # fmt: skip
    query = parse_query(case["query"], query_list)
    found = lifers_map(context, checklists, query, eligibility(query.fields, taxonomy), codes,
                       hide_rarities=options["hideRarities"],
                       endemics_only=options["endemicsOnly"] and not families)  # fmt: skip
    assert {half: sorted(states) for half, states in codes.halves.items()} == expected["halves"]
    assert found.total == expected["total"]
    assert {code: count_and_hash(taxa) for code, taxa in found.by_region.items()} == expected[
        "regions"
    ]
    unions = {}
    for code in drawn_codes(tiers):
        union = found.for_country(code)
        if union and union != found.for_region(code):
            unions[code] = count_and_hash(union)
    assert unions == expected["countries"]


def range_codes(tiers: MapTiers, codes: MapCodes) -> set[str]:
    """Every code the range map can draw: every country, the UK's four, the states of the
    state-checklist countries and Russia, the state groups and Russia's and Indonesia's
    halves."""
    found = set(tiers.countries) | set(tiers.uk) | set(codes.halves)
    for country in STATE_CHECKLIST_COUNTRIES | {"RU"}:
        found.update(tiers.states.get(country, []))
    found.update(STATE_GROUP_CHECKLISTS)
    return found


@pytest.mark.scythebill
@pytest.mark.parametrize("case", RANGES, ids=[case["name"] for case in RANGES])
def test_range_map_matches_scythebill(lists: Any, tiers: MapTiers, case: dict[str, Any]) -> None:
    expected = json.loads(gzip.decompress((LIFERS / f"{case['name']}.json.gz").read_bytes()))
    _query_list, checklists, codes, taxonomies = lists[case["list"]]
    taxonomy = taxonomies[case["display"]]
    drawn = sorted(range_codes(tiers, codes))
    found = {}
    for taxon in taxonomy.walk():
        if taxon.type is not TaxonType.SPECIES:
            continue
        result = species_range(checklists, taxonomy, taxon.id, codes)
        lines = [f"{code}={status}" for code in sorted(result.by_region)
                 for status in result.for_region(code).values()]  # fmt: skip
        for code in drawn:
            union = result.for_country(code)
            if union and union != result.for_region(code):
                lines += [f"^{code}={status}" for status in union.values()]
        if lines:
            found[taxon.id] = [
                len(lines),
                hashlib.sha256("\n".join(lines).encode()).hexdigest()[:12],
            ]
    assert found.keys() == expected.keys()
    assert found == expected
