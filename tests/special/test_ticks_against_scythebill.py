"""Total ticks exactly as Scythebill's (tools/oracle/PrintOracle.java's ticks mode:
TotalTicksProcessor per country, with offshore regions in it or separate, state and county)
on tests/fixtures/bsxm/queries.bsxm, trip_report.bsxm and ticks.bsxm: the same totals, each
species' places in the same species order, and the places in the order TotalTicksPanel lists
them (most species first, ties in its HashMap's order)."""

from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.output.names import PlaceNames
from pipit.output.ticks_xlsx import place_namer, ticks_spreadsheet
from pipit.query.engine import EngineContext, parse_query
from pipit.query.model import load_query_list
from pipit.special.ticks_map import MapTiers, RegionStatus, ticks_map
from pipit.special.total_ticks import TYPES, total_ticks
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_extended_taxonomies
from pipit_taxonomy.taxa.model import TaxonType

FIXTURES = Path(__file__).parents[1] / "fixtures"
TICKS = FIXTURES / "oracle" / "ticks"
LISTS = ("queries", "trip_report", "ticks", "queries_mammals")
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
                             pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
        database = ListDatabase.open(result.list_path)
        databases.append(database)
        query_list = load_query_list(database.connection)
        for name, taxonomy in (("clements", clements), ("avilist", avilist)):
            found[(list_name, name)] = EngineContext(query_list, taxonomy, TaxonType.SPECIES)
        for extended in load_extended_taxonomies(database.connection):  # mammals, say
            found[(list_name, extended.id)] = EngineContext(
                query_list, extended, TaxonType.SPECIES, extended=extended.id
            )
    yield found
    for database in databases:
        database.close()


def summary(context: EngineContext, query: Any, world_codes: frozenset[str]) -> dict[str, Any]:
    found = {}
    for kind, _label in TYPES:
        ticks = total_ticks(context, query, kind, world_codes)
        found[kind] = {
            "total": ticks.total,
            "species": [[species, sorted(bucket.key for bucket in places)]
                        for species, places in ticks.species.items()],
            "places": [[place.key, len(species)] for place, species in ticks.by_place()],
        }  # fmt: skip
    return found


@pytest.mark.scythebill
@pytest.mark.parametrize(("list_name", "case"), CASES, ids=[case["name"] for _, case in CASES])
def test_ticks_match_scythebill(contexts: Any, tiers: Any, list_name: str,
                                case: dict[str, Any]) -> None:  # fmt: skip
    expected = json.loads(gzip.decompress((TICKS / f"{case['name']}.json.gz").read_bytes()))
    assert set(expected) == {kind for kind, _label in TYPES}
    check_ticks(contexts[(list_name, case["display"])], case, expected,
                frozenset(tiers[0].countries))  # fmt: skip


def check_ticks(context: EngineContext, case: dict[str, Any], expected: dict[str, Any],
                world_codes: frozenset[str]) -> None:  # fmt: skip
    """Also for the private checks (tests/special/test_private_special.py). ``world_codes``:
    the codes the map draws as countries."""
    found = summary(context, parse_query(case["query"], context.query_list), world_codes)
    for kind in expected:
        assert found[kind]["total"] == expected[kind]["total"], kind
        assert found[kind]["species"] == expected[kind]["species"], kind
        assert found[kind]["places"] == expected[kind]["places"], kind


@pytest.fixture(scope="module")
def tiers(pack: Any) -> tuple[MapTiers, list[list[str]]]:
    states: dict[str, list[str]] = {}
    for region in pack.map_regions("state"):
        states.setdefault(region.parent, []).append(region.code)
    found = MapTiers([r.code for r in pack.map_regions("country")], states,
                     [r.code for r in pack.map_regions("uk")],
                     [r.code for r in pack.map_regions("county")])  # fmt: skip
    return found, pack.location_rows("all-states.csv")


@pytest.mark.scythebill
@pytest.mark.parametrize(("list_name", "case"), CASES, ids=[case["name"] for _, case in CASES])
def test_ticks_map_matches_scythebill(contexts: Any, tiers: Any, list_name: str,
                                      case: dict[str, Any]) -> None:  # fmt: skip
    """TotalTicksMapComputation: species per code, the zero codes, the country groups."""
    expected = json.loads(gzip.decompress((TICKS / f"{case['name']}.json.gz").read_bytes()))
    check_ticks_map(contexts[(list_name, case["display"])], tiers, case, expected)


def check_ticks_map(context: EngineContext, tiers: Any, case: dict[str, Any],
                    expected: dict[str, Any]) -> None:  # fmt: skip
    """Also for the private checks (tests/special/test_private_special.py)."""
    query = parse_query(case["query"], context.query_list)
    map_tiers, all_states = tiers
    codes = {place.code for place in context.query_list.places.values() if place.code}
    for kind, recorded in expected.items():
        ticks = total_ticks(context, query, kind, frozenset(map_tiers.countries))
        found = ticks_map(ticks, kind, map_tiers, all_states, codes)
        wanted = recorded["map"]
        assert {code: len(s) for code, s in found.species_by_code.items()} == wanted["counts"]
        assert sorted(found.seeded) == wanted["seeded"], kind
        assert found.groups == wanted["groups"], kind
        assert found.total_species == wanted["species"], kind
        for code, count in wanted["counts"].items():
            assert found.status(code) is RegionStatus.HAS_COUNT
            assert found.count(code) == count


def _sheets() -> dict[str, dict[str, Any]]:
    lines = (TICKS / "sheets.jsonl").read_text().splitlines()
    return {(found := json.loads(line))["name"]: found for line in lines if line.strip()}


SUMMARIZER = Path(__file__).parents[2] / "tools" / "oracle" / "summarize_xlsx.py"
#: Pipit estimates the width POI measures with Java's fonts (see pipit.output.years_xlsx).
WIDTH_TOLERANCE = 0.10


def _summarizer() -> Any:
    spec = importlib.util.spec_from_file_location("summarize_xlsx", SUMMARIZER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_spreadsheets(context: EngineContext, case: dict[str, Any], tiers: Any,
                       expected: dict[str, dict[str, Any]]) -> None:  # fmt: skip
    """``TotalTicksPanel.saveSpreadsheet`` for each kind with ticks, against Scythebill's
    snapshots (tools/oracle/summarize_ticks_xlsx.py)."""
    summarizer = _summarizer()
    map_tiers, all_states = tiers
    built_in = {fields[0]: fields[1] for fields in all_states[1:] if fields}
    namer = place_namer(PlaceNames(context.query_list.places), built_in)
    query = parse_query(case["query"], context.query_list)
    for kind, _label in TYPES:
        name = f"{case['name']}.{kind}"
        ticks = total_ticks(context, query, kind, frozenset(map_tiers.countries))
        if not ticks.species:
            assert name not in expected
            continue
        data = ticks_spreadsheet(ticks, context.taxonomy, namer)
        got = summarizer.summary(name, data, styles=True)
        want = expected[name]
        assert (got["rows"], got["sha256"]) == (want["rows"], want["sha256"]), kind
        for got_widths, want_widths in zip(got["fitted"], want["fitted"], strict=True):
            assert got_widths.keys() == want_widths.keys()
            off = {letter: (got_widths[letter], width) for letter, width in want_widths.items()
                   if abs(got_widths[letter] - width) > WIDTH_TOLERANCE * width}  # fmt: skip
            assert off == {}, kind


@pytest.mark.scythebill
@pytest.mark.parametrize(("list_name", "case"), CASES, ids=[case["name"] for _, case in CASES])
def test_spreadsheets_match_scythebill(contexts: Any, tiers: Any, list_name: str,
                                       case: dict[str, Any]) -> None:  # fmt: skip
    check_spreadsheets(contexts[(list_name, case["display"])], case, tiers, _sheets())
