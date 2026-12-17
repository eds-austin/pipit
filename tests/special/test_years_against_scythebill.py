"""The year comparison exactly as Scythebill's (tools/oracle/PrintOracle.java's years mode:
YearComparisonProcessor with the panel's year range) on tests/fixtures/bsxm/queries.bsxm:
the same years, and for every species its sightings, earliest and latest dates per year and
half year, totals, first year ever and drawn days, and the species counted per year."""

from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import PartialDate, PartialField
from pipit.output.names import PlaceNames
from pipit.output.years_xlsx import root_place_name, year_row_name, year_spreadsheet
from pipit.query.engine import EngineContext, parse_query
from pipit.query.model import load_query_list
from pipit.special.season import species_season
from pipit.special.year_comparison import Half, YearComparison, YearResult, compare_years
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_extended_taxonomies
from pipit_taxonomy.taxa.model import TaxonType

FIXTURES = Path(__file__).parents[1] / "fixtures"
YEARS = FIXTURES / "oracle" / "years"
CASES = [json.loads(line) for line in (YEARS / "cases.jsonl").read_text().splitlines()
         if line.strip()]  # fmt: skip
MAMMAL_CASES = [json.loads(line)
                for line in (YEARS / "cases.mammals.jsonl").read_text().splitlines()
                if line.strip()]  # fmt: skip
_JAVA_HALF = {Half.WHOLE_YEAR: "WHOLE_YEAR", Half.H1: "H1", Half.H2: "H2"}


def _date(when: PartialDate | None) -> list[int | None] | None:
    if when is None:
        return None
    return [when.get(PartialField.YEAR), when.get(PartialField.MONTH), when.get(PartialField.DAY)]


def _row(result: YearResult) -> list[Any]:
    return [result.frequency, _date(result.earliest), _date(result.latest)]


def summary(found: YearComparison) -> dict[str, Any]:
    species = []
    for result in found.species:
        taxon = result.resolved.sighting_taxon
        item: dict[str, Any] = {
            "taxon": f"{taxon.type.name}:{','.join(taxon.ids)}",
            "firstYearEver": (result.first_year_ever if result.first_year_ever is not None
                              else 2**31 - 1),
            "yearsPresent": result.years_present,
            "totalSightings": result.total_sightings,
        }  # fmt: skip
        for half, name in _JAVA_HALF.items():
            item[name] = [
                [year, *_row(year_result)]
                for year, year_result in sorted(result.years.get(half, {}).items())
            ]
            item[f"{name}_total"] = _row(result.total(half))
        item["days"] = [[year, sorted(days)] for year, days in sorted(result.days.items())]
        species.append(item)
    counts: dict[str, Any] = {}
    for half, name in _JAVA_HALF.items():
        counts[name] = [found.species_count(half, year) for year in found.years]
        counts[f"{name}_all"] = found.species_count_all_years(half)
    return {"firstYear": found.first_year, "lastYear": found.last_year, "species": species,
            "counts": counts, "firstSeenDays": found.first_seen_days()}  # fmt: skip


def _contexts(pack: Any, folder: Path, list_name: str) -> Any:
    result = import_bsxm(FIXTURES / "bsxm" / f"{list_name}.bsxm", folder / "list.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    database = ListDatabase.open(result.list_path)
    query_list = load_query_list(database.connection)
    clements, avilist = pack.load_base_and_avilist()
    found = {name: EngineContext(query_list, taxonomy, TaxonType.SPECIES)
             for name, taxonomy in (("clements", clements), ("avilist", avilist))}  # fmt: skip
    for extended in load_extended_taxonomies(database.connection):  # mammals, say
        found[extended.id] = EngineContext(query_list, extended, TaxonType.SPECIES,
                                           extended=extended.id)  # fmt: skip
    return found, database


@pytest.fixture(scope="module")
def contexts(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Any:
    found, database = _contexts(pack, tmp_path_factory.mktemp("years"), "queries")
    yield found
    database.close()


@pytest.fixture(scope="module")
def mammal_contexts(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Any:
    found, database = _contexts(pack, tmp_path_factory.mktemp("years_m"), "queries_mammals")
    yield found
    database.close()


@pytest.mark.scythebill
@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_years_match_scythebill(contexts: Any, case: dict[str, Any]) -> None:
    _check(contexts, case)


@pytest.mark.scythebill
@pytest.mark.parametrize("case", MAMMAL_CASES, ids=[case["name"] for case in MAMMAL_CASES])
def test_years_in_a_list_taxonomy(mammal_contexts: Any, case: dict[str, Any]) -> None:
    """In the made-up mammals of queries_mammals.bsxm."""
    _check(mammal_contexts, case)


def _check(contexts: Any, case: dict[str, Any]) -> None:
    expected = json.loads(gzip.decompress((YEARS / f"{case['name']}.json.gz").read_bytes()))
    check_years(contexts[case["display"]], case, expected)


def check_years(context: EngineContext, case: dict[str, Any], expected: dict[str, Any]) -> None:
    """Also for the private checks (tests/special/test_private_special.py)."""
    found = summary(compare_years(context, parse_query(case["query"], context.query_list),
                                  from_year=case.get("from"), to_year=case.get("to")))  # fmt: skip
    assert (found["firstYear"], found["lastYear"]) == (expected["firstYear"],
                                                       expected["lastYear"])  # fmt: skip
    assert [s["taxon"] for s in found["species"]] == [s["taxon"] for s in expected["species"]]
    differing = [(got["taxon"], key) for got, want in zip(found["species"], expected["species"],
                                                          strict=True)
                 for key in want if got.get(key) != want[key]]  # fmt: skip
    assert differing[:5] == []
    assert found["counts"] == expected["counts"]
    assert found["firstSeenDays"] == expected["firstSeenDays"]


# ------------------------------------------------------------------ Save as spreadsheet


def _summarizer() -> Any:
    path = Path(__file__).parents[2] / "tools" / "oracle" / "summarize_xlsx.py"
    spec = importlib.util.spec_from_file_location("summarize_xlsx", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SHEETS = {
    json.loads(line)["name"]: json.loads(line)
    for name in ("sheets.jsonl", "sheets.mammals.jsonl")
    for line in (YEARS / name).read_text().splitlines()
    if line.strip()
}
#: Pipit estimates the widths POI measures with Java's fonts (see pipit.output.years_xlsx).
WIDTH_TOLERANCE = 0.10


def _root_name(context: EngineContext, query: Any) -> str | None:
    return root_place_name(query, context.query_list, PlaceNames(context.query_list.places))


def check_spreadsheets(context: EngineContext, case: dict[str, Any],
                       expected: dict[str, dict[str, Any]]) -> None:  # fmt: skip
    """Pipit's spreadsheets, whole years and halves, against Scythebill's snapshots."""
    query = parse_query(case["query"], context.query_list)
    found = compare_years(context, query, from_year=case.get("from"), to_year=case.get("to"))
    for suffix, split in (("", False), (".split", True)):
        data = year_spreadsheet(found, split_year=split, root_name=_root_name(context, query),
                                common_name=year_row_name)  # fmt: skip
        got = _summarizer().summary(case["name"] + suffix, data, styles=True)
        want = expected[case["name"] + suffix]
        assert (got["rows"], got["sha256"]) == (want["rows"], want["sha256"]), suffix
        for got_widths, want_widths in zip(got["fitted"], want["fitted"], strict=True):
            assert got_widths.keys() == want_widths.keys()
            off = {letter: (got_widths[letter], width) for letter, width in want_widths.items()
                   if abs(got_widths[letter] - width) > WIDTH_TOLERANCE * width}  # fmt: skip
            assert off == {}, suffix


@pytest.mark.scythebill
@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_spreadsheets_match_scythebill(contexts: Any, case: dict[str, Any]) -> None:
    check_spreadsheets(contexts[case["display"]], case, SHEETS)


@pytest.mark.scythebill
@pytest.mark.parametrize("case", MAMMAL_CASES, ids=[case["name"] for case in MAMMAL_CASES])
def test_spreadsheets_in_a_list_taxonomy(mammal_contexts: Any, case: dict[str, Any]) -> None:
    check_spreadsheets(mammal_contexts[case["display"]], case, SHEETS)


# ------------------------------------------------------------------ the species detail


def check_details(context: EngineContext, case: dict[str, Any], expected: list[Any]) -> None:
    """The detail pane for Scythebill's sampled species: summary, rows, tooltips, ticks."""
    found = compare_years(context, parse_query(case["query"], context.query_list),
                          from_year=case.get("from"), to_year=case.get("to"))  # fmt: skip
    by_taxon = {}
    for species in found.species:
        taxon = species.resolved.sighting_taxon
        by_taxon[f"{taxon.type.name}:{','.join(taxon.ids)}"] = species
    for want in expected:
        season = species_season(by_taxon[want["taxon"]], found, "")
        assert season.summary == want["summary"], want["taxon"]
        wanted_all = {k: want["allYears"][k] for k in ("months", "largestBar")}
        assert _season_row(season.all_years) == wanted_all
        got_years = [{**_season_row(row), "year": year, "tooltip": tooltip}
                     for year, row, tooltip in season.years]  # fmt: skip
        assert got_years == want["years"], want["taxon"]
        assert [[t.day, t.label, t.tooltip] for t in season.ticks] == want["ticks"], want["taxon"]


def _season_row(row: Any) -> dict[str, Any]:
    return {"months": row.months(), "largestBar": row.largest_bar}


@pytest.mark.scythebill
@pytest.mark.parametrize("case", CASES + MAMMAL_CASES,
                         ids=[case["name"] for case in CASES + MAMMAL_CASES])  # fmt: skip
def test_species_detail_matches_scythebill(contexts: Any, mammal_contexts: Any,
                                           case: dict[str, Any]) -> None:  # fmt: skip
    expected = json.loads(gzip.decompress((YEARS / f"{case['name']}.detail.json.gz").read_bytes()))
    found = mammal_contexts if case in MAMMAL_CASES else contexts
    check_details(found[case["display"]], case, expected)
