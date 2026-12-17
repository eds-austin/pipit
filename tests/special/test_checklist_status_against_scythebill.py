"""The checklist status report exactly as Scythebill's (tools/oracle/PrintOracle.java's
status mode: ChecklistStatusReportPanel.showReport for each choice, in both taxonomies) on
tests/fixtures/bsxm/checklist_status.bsxm (tools/oracle/make_checklist_status_fixture.py):
the same places in the same order, custom or built-in, with the same species in the same
order; and the reworked report's own classes (Scythebill c4a8d8b62, called directly):
``ChecklistStatusProblems`` (each location's matching sightings and species count, and what
its matcher accepts), ``ChecklistAlternatives`` for every problem species, and the species
information it shows for each problem species and alternative (``SpeciesInfoDescriber``
against the location's checklist; without the range map's link, which the report leaves
out as its range map is always beside the text)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.output.names import PlaceNames, display_names
from pipit.output.species_info import LocalChecklist, SpeciesDescriber
from pipit.query.checklists import Checklist, Checklists
from pipit.query.engine import Resolver
from pipit.query.model import QueryList, load_query_list
from pipit.special.checklist_status import (
    alternatives,
    checklist_status,
    matcher,
    problems,
    suggests_misidentification,
)
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit_taxonomy.taxa.model import Taxon, Taxonomy

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPECTED = [json.loads(line) for line in
            (FIXTURES / "oracle" / "checklist_status" / "expected.jsonl").read_text().splitlines()
            if line.strip()]  # fmt: skip


@pytest.fixture(scope="module")
def listed(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("status")
    result = import_bsxm(FIXTURES / "bsxm" / "checklist_status.bsxm", folder / "list.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    database = ListDatabase.open(result.list_path)
    query_list = load_query_list(database.connection)
    checklists = Checklists(pack, database.connection, query_list)
    clements, avilist = pack.load_base_and_avilist()
    taxonomies = {"clements": clements, "avilist": avilist}
    describing = Describing(pack, query_list, clements, avilist)

    def run(taxonomy: str, choice: str) -> list[dict[str, Any]]:
        places = checklist_status(query_list, checklists, taxonomies[taxonomy], choice)
        return [{"id": place.xml_id, "custom": place.custom,
                 "taxa": [taxon.id for taxon in place.species]} for place in places]  # fmt: skip

    def run_problems(taxonomy: str, choice: str) -> list[dict[str, Any]]:
        return summarize_problems(query_list, checklists, taxonomies[taxonomy], choice,
                                  describing)  # fmt: skip

    run.problems = run_problems  # type: ignore[attr-defined]
    yield run
    database.close()


_MAP_LINK = re.compile(r" \(http://scythebill\.map/[^)]*\)")


def without_range_map(text: str) -> str:
    """Without the range map's link: the report's range map is always beside the text, so
    its "Range:" isn't a link (and isn't written without range text)."""
    return _MAP_LINK.sub("", text).replace("Range: \n\n", "")


class Describing:
    """What the species information needs: the describer, and the list's location names."""

    def __init__(self, pack: Any, query_list: QueryList, clements: Taxonomy, avilist: Any) -> None:
        self.describer = SpeciesDescriber(clements, avilist)
        self.names = PlaceNames(
            query_list.places, display_names(query_list.places, pack.location_display_names())
        )

    def info(self, species: Taxon, checklist: Checklist, location: str,
             query_list: QueryList) -> str:  # fmt: skip
        local = LocalChecklist(checklist, self.names.name(query_list.places[location]))
        return self.describer.describe(species, include_family=False, local=local).plain_text


def comparable(problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """PrintOracle's problems, the species information without the range map's link."""
    return [{**line, "info": {key: without_range_map(text) for key, text in line["info"].items()}}
            for line in problems]  # fmt: skip


def summarize_problems(query_list: QueryList, checklists: Checklists, taxonomy: Taxonomy,
                       choice: str, describing: Describing,
                       extended: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """What PrintOracle's status mode records of the new classes, from Pipit's port."""
    position = {id(sighting): i for i, sighting in enumerate(query_list.sightings)}
    resolve = Resolver(taxonomy, extended)
    found = problems(query_list, checklists, taxonomy, choice, resolve)
    lines = []
    for location in found.locations:
        checklist = checklists.checklist(taxonomy, location)
        assert checklist is not None
        accepts = matcher(query_list, taxonomy, location, checklist, choice, resolver=resolve)
        line: dict[str, Any] = {
            "id": location, "species": found.species_count(location),
            "sightings": [position[id(s)] for s in found.sightings[location]],
            "matched": [i for i, s in enumerate(query_list.sightings) if accepts(s)],
        }  # fmt: skip
        described = {species.id: species for species in found.species[location]}
        if suggests_misidentification(choice):
            listed = {species.id: alternatives(species, checklist)
                      for species in found.species[location]}  # fmt: skip
            line["alternatives"] = {key: [[a.species.id, a.status] for a in found_here]
                                    for key, found_here in listed.items()}  # fmt: skip
            for found_here in listed.values():
                described.update((a.species.id, a.species) for a in found_here)
        line["info"] = {key: describing.info(species, checklist, location, query_list)
                        for key, species in described.items()}  # fmt: skip
        lines.append(line)
    return lines


@pytest.mark.scythebill
@pytest.mark.parametrize("expected", EXPECTED,
                         ids=[f"{e['taxonomy']}-{e['choice']}" for e in EXPECTED])  # fmt: skip
def test_checklist_status_matches_scythebill(listed: Any, expected: dict[str, Any]) -> None:
    assert listed(expected["taxonomy"], expected["choice"]) == expected["places"]


@pytest.mark.scythebill
@pytest.mark.parametrize("expected", EXPECTED,
                         ids=[f"{e['taxonomy']}-{e['choice']}" for e in EXPECTED])  # fmt: skip
def test_problems_and_alternatives_match_scythebill(listed: Any,
                                                    expected: dict[str, Any]) -> None:  # fmt: skip
    assert listed.problems(expected["taxonomy"], expected["choice"]) == comparable(
        expected["problems"]
    )


MAMMALS = [json.loads(line) for line in
           (FIXTURES / "oracle" / "checklist_status" / "expected.mammals.jsonl").read_text()
           .splitlines() if line.strip()]  # fmt: skip


@pytest.mark.scythebill
def test_checklist_status_in_a_list_taxonomy(pack: Any, tmp_path: Path) -> None:
    """In the made-up mammals of queries_mammals.bsxm: only their sightings, against their
    own checklists (its places are in custom states, and the United States' checklist is
    merged from its states', so nothing is listed, as in Scythebill)."""
    from pipit.storage.repository import load_extended_taxonomies

    result = import_bsxm(FIXTURES / "bsxm" / "queries_mammals.bsxm", tmp_path / "m.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        query_list = load_query_list(database.connection)
        checklists = Checklists(pack, database.connection, query_list)
        (mammals,) = load_extended_taxonomies(database.connection)
        describing = Describing(pack, query_list, *pack.load_base_and_avilist())
        for expected in MAMMALS:
            places = checklist_status(query_list, checklists, mammals, expected["choice"],
                                      extended=mammals.id)  # fmt: skip
            found = [
                {"id": place.xml_id, "custom": place.custom,
                 "taxa": [taxon.id for taxon in place.species]}
                for place in places
            ]  # fmt: skip
            assert found == expected["places"], expected["choice"]
            found_problems = summarize_problems(
                query_list, checklists, mammals, expected["choice"], describing, mammals.id
            )
            assert found_problems == comparable(expected["problems"]), expected["choice"]
