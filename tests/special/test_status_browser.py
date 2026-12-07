"""The checklist status report's browser (``pipit.special.status_browser``) on
tests/fixtures/bsxm/checklist_status.bsxm: the location tree, the species and sightings at the
chosen location, stepping over greyed rows, and keeping the choices after the list changes.
What it lists is checked against Scythebill in test_checklist_status_against_scythebill.py."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from pipit.output.names import PlaceNames
from pipit.query.checklists import Checklists
from pipit.query.model import QueryList, load_query_list
from pipit.query.results import taxonomy_index
from pipit.special.checklist_status import alternatives, suggests_misidentification
from pipit.special.status_browser import StatusBrowser
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm

FIXTURES = Path(__file__).parents[1] / "fixtures"
pytestmark = pytest.mark.scythebill

Make = Callable[..., StatusBrowser]


@pytest.fixture(scope="module")
def make(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("status_browser")
    result = import_bsxm(FIXTURES / "bsxm" / "checklist_status.bsxm", folder / "list.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         pack.predefined_locations())  # fmt: skip
    database = ListDatabase.open(result.list_path)
    query_list = load_query_list(database.connection)
    checklists = Checklists(pack, database.connection, query_list)
    clements, _avilist = pack.load_base_and_avilist()
    names = PlaceNames(query_list.places)

    def build(choice: str = "NOT_FOUND", listed: QueryList | None = None) -> StatusBrowser:
        return StatusBrowser(listed or query_list, checklists, clements, choice, names)

    build.query_list = query_list  # type: ignore[attr-defined]
    build.taxonomy = clements  # type: ignore[attr-defined]
    build.names = names  # type: ignore[attr-defined]
    yield build
    database.close()


def _without(listed: QueryList, rows: set[int]) -> QueryList:
    return dataclasses.replace(listed, sightings=[s for s in listed.sightings if s.row not in rows])


@pytest.mark.parametrize("choice", ["NOT_FOUND", "RARITY", "INTRODUCED"])
def test_the_tree_places_every_problem_location(make: Make, choice: str) -> None:
    browser = make(choice)
    places = make.query_list.places  # type: ignore[attr-defined]
    names = make.names  # type: ignore[attr-defined]
    rows = browser.tree
    assert [row.xml_id for row in rows if row.problem] == sorted(
        browser.problems.locations, key=[row.xml_id for row in rows].index
    )
    assert set(browser.problems.locations) == {row.xml_id for row in rows if row.problem}
    by_id = {row.xml_id: i for i, row in enumerate(rows)}
    for i, row in enumerate(rows):
        assert row.species == browser.problems.species_count(row.xml_id)
        assert row.problem == (row.species > 0)
        parent = places[row.xml_id].parent
        if parent is None:
            assert row.depth == 0
        else:  # a parent comes first, one level up, and everything above is shown
            assert by_id[parent] < i
            assert row.depth == rows[by_id[parent]].depth + 1
    # siblings by their names as shown
    for parent in {places[row.xml_id].parent for row in rows}:
        siblings = [row.xml_id for row in rows if places[row.xml_id].parent == parent]
        keys = [names.name_with_type(places[xml_id]).casefold() for xml_id in siblings]
        assert keys == sorted(keys)
    # ancestors only place the locations: some are greyed, and can't be chosen
    greyed = [row for row in rows if not row.problem]
    assert greyed
    assert not browser.choose(greyed[0].xml_id)
    # yours or built-in, as Scythebill marks them
    expected = next(line for line in map(json.loads, (FIXTURES / "oracle" / "checklist_status"
                                                      / "expected.jsonl").read_text().splitlines())
                    if line["taxonomy"] == "clements" and line["choice"] == choice)  # fmt: skip
    assert {row.xml_id: row.custom for row in rows if row.problem} == {
        place["id"]: place["custom"] for place in expected["places"]
    }


def test_the_first_location_is_chosen_with_its_species(make: Make) -> None:
    browser = make()
    first = next(row for row in browser.tree if row.problem)
    assert browser.location == first.xml_id
    index = taxonomy_index(make.taxonomy)  # type: ignore[attr-defined]
    keys = [row.species.id for row in browser.species]
    assert keys == sorted(keys, key=index.__getitem__)
    assert {taxon.id for taxon in browser.problems.species[first.xml_id]} == set(keys)
    listed = [s for row in browser.species for s in row.sightings]
    assert sorted(s.row for s in listed) == sorted(
        s.row for s in browser.problems.sightings[first.xml_id]
    )
    for row in browser.species:  # newest first
        assert [s.recency for s in row.sightings] == sorted(
            (s.recency for s in row.sightings), reverse=True
        )
    assert browser.species_index == 0
    browser.choose_species(99)
    assert browser.species_index == len(browser.species) - 1


def test_stepping_skips_greyed_rows(make: Make) -> None:
    browser = make()
    problem_rows = [i for i, row in enumerate(browser.tree) if row.problem]
    assert len(problem_rows) > 2
    assert browser.row == problem_rows[0]
    assert not browser.step(-1)  # nothing before the first
    assert browser.step(1)
    assert browser.row == problem_rows[1]
    assert browser.step(-1)
    assert browser.row == problem_rows[0]
    assert browser.step(1000)  # a page past the end: the last
    assert browser.row == problem_rows[-1]
    assert not browser.step(1)
    assert browser.step(-1000)
    assert browser.row == problem_rows[0]


def test_choices_are_kept_after_a_change(make: Make) -> None:
    listed = make.query_list  # type: ignore[attr-defined]
    old = make()
    old.choose(next(row.xml_id for row in old.tree
                    if row.problem and row.species > 1))  # fmt: skip
    old.choose_species(1)
    chosen = old.chosen
    assert chosen is not None
    # one sighting fewer of the species: the same location and species
    if len(chosen.sightings) > 1:
        new = make(listed=_without(listed, {chosen.sightings[0].row}))
        new.keep(old)
        assert (new.location, new.chosen.species.id if new.chosen else None) == (
            old.location,
            chosen.species.id,
        )
    # the species fixed: the same location, the species now at its place
    new = make(listed=_without(listed, {s.row for s in chosen.sightings}))
    new.keep(old)
    assert new.location == old.location
    assert new.species_index == min(1, len(new.species) - 1)
    assert chosen.species.id not in {row.species.id for row in new.species}
    # the location fixed: the next location with problems from its row
    assert old.location is not None
    fixed = {s.row for s in old.problems.sightings[old.location]}
    new = make(listed=_without(listed, fixed))
    new.keep(old)
    assert new.location != old.location
    assert new.location is not None
    after = [row.xml_id for row in new.tree[new.row :] if row.problem]
    assert after and after[0] == new.location


def test_countries_split_across_regions_are_named_with_their_parent(make: Make) -> None:
    browser = make()
    places = make.query_list.places  # type: ignore[attr-defined]
    split = [place for place in places.values() if place.code in ("RU", "ID") and place.parent]
    assert split
    for place in split:
        assert browser.checklist_name(place.xml_id).endswith(")")


@pytest.mark.parametrize("choice", ["NOT_FOUND", "RARITY", "INTRODUCED"])
def test_alternatives_only_where_they_suggest_a_mistake(make: Make, choice: str) -> None:
    browser = make(choice)
    chosen, checklist = browser.chosen, browser.checklist
    assert chosen is not None and checklist is not None
    found = browser.alternatives()
    if suggests_misidentification(choice):
        assert found == alternatives(chosen.species, checklist)
    else:
        assert found == []
    assert browser.location_name() and "(" not in browser.location_name()
