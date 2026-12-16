"""The special reports on Eric's list (never copied), against Scythebill's own output for it:
``PIPIT_PRIVATE_BSXM``, and ``PIPIT_PRIVATE_SPECIAL``, the special/ folder that
tools/oracle/private_checks.sh writes (PrintOracle's family, years, timeline, ticks, lifers,
splits and status modes on cases made from the list itself; status also its problems,
alternatives and species information). Each report is compared exactly
as its fixture test compares it; only the names of differing cases are reported."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from test_checklist_status_against_scythebill import Describing, comparable, summarize_problems
from test_family_against_scythebill import check_family
from test_family_against_scythebill import summary as family_summary
from test_lifers_map_against_scythebill import check_lifers
from test_splits_against_scythebill import check_splits
from test_ticks_against_scythebill import check_ticks, check_ticks_map
from test_timeline_against_scythebill import check_timeline
from test_years_against_scythebill import check_years

from pipit.domain.locations import predefined_locations
from pipit.query.checklists import Checklists
from pipit.query.engine import EngineContext, parse_query
from pipit.query.model import load_query_list
from pipit.special.checklist_status import checklist_status
from pipit.special.family import family_report
from pipit.special.lifers_map import MapCodes, multi_region_halves
from pipit.special.ticks_map import MapTiers
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_extended_taxonomies
from pipit_taxonomy.taxa.model import TaxonType

pytestmark = [pytest.mark.private, pytest.mark.scythebill]


def _folder() -> Path:
    bsxm = os.environ.get("PIPIT_PRIVATE_BSXM")
    folder = os.environ.get("PIPIT_PRIVATE_SPECIAL")
    if not bsxm or not folder:
        pytest.skip("set PIPIT_PRIVATE_BSXM and PIPIT_PRIVATE_SPECIAL to run")
    return Path(folder)


def _cases(report: str) -> list[dict[str, Any]]:
    text = (_folder() / report / "cases.jsonl").read_text()
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _expected(report: str, name: str) -> Any:
    return json.loads((_folder() / report / f"{name}.json").read_text())


class _List:
    def __init__(self, pack: Any, folder: Path) -> None:
        result = import_bsxm(Path(os.environ["PIPIT_PRIVATE_BSXM"]), folder / "list.pipit",
                             pack.base_taxonomy_id, pack.base_taxon_ids(),
                             predefined_locations(pack))  # fmt: skip
        self.database = ListDatabase.open(result.list_path)
        connection = self.database.connection
        self.query_list = load_query_list(connection)
        self.checklists = Checklists(pack, connection, self.query_list)
        clements, avilist = pack.load_base_and_avilist()
        self.taxonomies: dict[str, Any] = {"clements": clements, "avilist": avilist}
        self.extended: dict[str, Any] = {t.id: t for t in load_extended_taxonomies(connection)}
        self.taxonomies.update(self.extended)
        self.describing = Describing(pack, self.query_list, clements, avilist)

    def context(self, display: str, depth: TaxonType = TaxonType.SPECIES) -> EngineContext:
        return EngineContext(self.query_list, self.taxonomies[display], depth,
                             extended=display if display in self.extended else None)  # fmt: skip


@pytest.fixture(scope="module")
def listed(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[_List]:
    _folder()
    found = _List(pack, tmp_path_factory.mktemp("private_special"))
    yield found
    found.database.close()


@pytest.fixture(scope="module")
def tiers(pack: Any) -> MapTiers:
    states: dict[str, list[str]] = {}
    for region in pack.map_regions("state"):
        states.setdefault(region.parent, []).append(region.code)
    return MapTiers([r.code for r in pack.map_regions("country")], states,
                    [r.code for r in pack.map_regions("uk")],
                    [r.code for r in pack.map_regions("county")])  # fmt: skip


def _differing(report: str, check: Callable[[dict[str, Any]], None]) -> list[str]:
    differing = []
    for case in _cases(report):
        try:
            check(case)
        except AssertionError:
            differing.append(case["name"])
    return differing


def test_family_reports(listed: _List) -> None:
    def check(case: dict[str, Any]) -> None:
        query = parse_query(case["query"], listed.query_list)
        report = family_report(listed.context(case["display"]), listed.checklists, query)
        check_family(family_summary(report, case["name"]), _expected("family", case["name"]))

    assert _differing("family", check) == []


def test_year_comparisons(listed: _List) -> None:
    assert _differing("years", lambda case: check_years(
        listed.context(case["display"]), case, _expected("years", case["name"]))) == []  # fmt: skip


def test_timelines(listed: _List) -> None:
    def check(case: dict[str, Any]) -> None:
        expected = _expected("timeline", case["name"])
        check_timeline(listed.context(case["display"]), case, expected)

    assert _differing("timeline", check) == []


def test_total_ticks_and_maps(pack: Any, listed: _List, tiers: MapTiers) -> None:
    all_states = pack.location_rows("all-states.csv")

    def check(case: dict[str, Any]) -> None:
        context = listed.context(case["display"])
        expected = _expected("ticks", case["name"])
        check_ticks(context, case, expected, frozenset(tiers.countries))
        check_ticks_map(context, (tiers, all_states), case, expected)

    assert _differing("ticks", check) == []


def test_lifers_maps(pack: Any, listed: _List, tiers: MapTiers) -> None:
    halves = multi_region_halves(listed.checklists, predefined_locations(pack))
    codes = MapCodes(tiers, halves)
    lists = (listed.query_list, listed.checklists, codes, listed.taxonomies)
    assert _differing("lifers", lambda case: check_lifers(
        lists, tiers, case, _expected("lifers", case["name"]))) == []  # fmt: skip


def test_splits_and_lumps(pack: Any, listed: _List) -> None:
    def check(case: dict[str, Any]) -> None:
        text = (_folder() / "splits" / f"{case['name']}.jsonl").read_text()
        expected = [json.loads(line) for line in text.splitlines() if line.strip()]
        check_splits(pack, listed.context(case["display"]), case, expected)

    assert _differing("splits", check) == []


def test_checklist_status(listed: _List) -> None:
    text = (_folder() / "status.jsonl").read_text()
    differing = []
    for expected in (json.loads(line) for line in text.splitlines() if line.strip()):
        display = expected["taxonomy"]
        own = display if display in listed.extended else None
        places = checklist_status(listed.query_list, listed.checklists,
                                  listed.taxonomies[display], expected["choice"],
                                  extended=own)  # fmt: skip
        found = [{"id": place.xml_id, "custom": place.custom,
                  "taxa": [taxon.id for taxon in place.species]} for place in places]  # fmt: skip
        if found != expected["places"] or summarize_problems(
                listed.query_list, listed.checklists, listed.taxonomies[display],
                expected["choice"], listed.describing, own) != comparable(
                    expected["problems"]):  # fmt: skip
            differing.append(f"{display}-{expected['choice']}")
    assert differing == []
