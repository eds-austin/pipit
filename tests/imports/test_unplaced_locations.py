"""Saying where an import's unplaced locations are (``UnplacedLocations``, one page each) and
importing with the answers, on ``freeform_unplaced.scythebill.csv``: Back garden, Lake shore
(Aus.), Central Park (England suggested), Parking lot (the United States suggested) and
Motel. That these five are what's asked is checked against Scythebill (the
``csv_freeform_unplaced`` case); ImportOracle doesn't answer, so these are Pipit's own."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import format_partial_date
from pipit.domain.place_labels import location_label
from pipit.domain.report import Location
from pipit.imports.formats import open_source
from pipit.imports.session import ImportRun
from pipit.imports.unplaced import UnplacedLocations
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_report

pytestmark = pytest.mark.scythebill
FIXTURES = Path(__file__).parents[1] / "fixtures"
GARDEN, LAKE, PARK, LOT, MOTEL = range(5)


@pytest.fixture
def run(pack: Any, tmp_path: Path) -> Iterator[ImportRun]:
    """The import into the trip report list, as far as the unplaced locations."""
    result = import_bsxm(FIXTURES / "bsxm" / "trip_report.no_observers.bsxm",
                         tmp_path / "list.pipit", pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        connection = database.connection
        clements, avilist = pack.load_base_and_avilist()
        checklists = Checklists(pack, connection, load_query_list(connection))
        source = open_source(FIXTURES / "imports" / "freeform_unplaced.scythebill.csv")
        found = ImportRun(load_report(connection), source, taxonomy=clements, clements=clements,
                          avilist=avilist, pack=pack, checklists=checklists)  # fmt: skip
        found.check()
        assert found.read_places_and_taxa() == {}
        yield found


@pytest.fixture
def pages(run: ImportRun) -> UnplacedLocations:
    return UnplacedLocations(run.places, run.unplaced)


def named(pages: UnplacedLocations, label: str) -> Location:
    """The place with this label, as searching for its name finds it."""
    found = pages.find(label.partition(" · ")[0])
    return next(place for place in found if location_label(place).text == label)


def go_to(pages: UnplacedLocations, index: int) -> None:
    """Straight to a page, the ones before it answered with new locations in Peru."""
    while pages.index < index:
        new(pages, "Peru")


def new(pages: UnplacedLocations, inside: str, name: str | None = None) -> bool:
    pages.existing = False
    pages.parent = named(pages, inside)
    if name is not None:
        pages.name = name
    return pages.next()


def existing(pages: UnplacedLocations, label: str) -> bool:
    pages.existing = True
    pages.chosen = named(pages, label)
    return pages.next()


def finish(run: ImportRun, pages: UnplacedLocations) -> dict[str, list[str]]:
    """The import with the pages' answers: the species added at each location's label."""
    run.place_unplaced(pages.answers)
    run.read_sightings()
    outcome = run.finish("importAll")
    assert run.counts.failed == 0
    at: dict[str, list[str]] = {}
    for sighting in outcome.added:
        assert sighting.location_id is not None
        label = location_label(run.places.by_id[sighting.location_id]).text
        at.setdefault(label, []).append(sighting.taxon.ids[0])
    return at


# ---------------------------------------------------------------- the pages


def test_a_page_starts_from_the_name_and_the_suggested_parent(pages: UnplacedLocations) -> None:
    assert len(pages) == 5
    assert (pages.existing, pages.name, pages.parent) == (False, "Back garden", None)
    assert not pages.ready
    go_to(pages, PARK)
    assert (pages.current.original_text, pages.name) == ("Central Park, England", "Central Park")
    assert pages.parent is not None
    assert pages.parent.name == "England"


def test_a_page_waits_for_a_name_and_a_parent(pages: UnplacedLocations) -> None:
    assert pages.next()
    assert (pages.index, pages.answers) == (GARDEN, {})
    pages.parent = named(pages, "Peru")
    pages.name = "  "
    assert not pages.ready
    pages.name = "Garden"
    assert pages.ready


def test_a_name_with_one_exact_match_starts_on_it(run: ImportRun) -> None:
    peru = next(place for place in run.places.walk() if place.name == "Peru")
    mine = run.places.new_location("Back garden", None, peru)
    run.places.ensure_added(mine)
    pages = UnplacedLocations(run.places, run.unplaced)
    assert (pages.existing, pages.chosen) == (True, mine)


def test_a_name_with_two_exact_matches_is_left_to_choose(run: ImportRun) -> None:
    for country in ("Peru", "Chile"):
        inside = next(place for place in run.places.walk() if place.name == country)
        run.places.ensure_added(run.places.new_location("Back garden", None, inside))
    pages = UnplacedLocations(run.places, run.unplaced)
    assert (pages.existing, pages.chosen) == (True, None)
    assert len(pages.find("Back garden")) == 2


def test_countries_come_before_the_states_and_counties_in_them(pages: UnplacedLocations) -> None:
    found = [location_label(place).text for place in pages.find("per")]
    assert found.index("Peru") < found.index("Perak · Malaysia")
    assert found.index("Perak · Malaysia") < found.index("Perkins · Nebraska, United States")


def test_a_new_location_is_offered_on_the_pages_after_it(pages: UnplacedLocations) -> None:
    new(pages, "Peru", "Lodge")
    new(pages, "Lodge · Peru", "Lodge pond")
    pages.back()
    assert (pages.existing, pages.name) == (False, "Lodge pond")
    assert pages.parent is not None
    assert location_label(pages.parent).text == "Lodge · Peru"


def test_the_last_answer_for_the_same_name_comes_first(run: ImportRun) -> None:
    again = replace(run.unplaced[0], key="again")
    pages = UnplacedLocations(run.places, [run.unplaced[0], again])
    new(pages, "Peru", "Casa")  # renamed, but still what "Back garden" was
    [first, *_] = pages.find("Back garden")
    assert first.name == "Casa"
    assert pages.existing


def test_going_back_and_changing_an_answer_forgets_the_first(
    run: ImportRun, pages: UnplacedLocations
) -> None:
    new(pages, "Peru", "Lodge")
    pages.back()
    new(pages, "Chile", "Casa")
    assert pages.find("Lodge · Peru") == []
    assert pages.find("Casa")[0].name == "Casa"
    go_to(pages, MOTEL)
    assert new(pages, "Peru") is False  # the last
    assert not any(label.startswith("Lodge") for label in finish(run, pages))
    assert "Lodge" not in [place.name for place in run.places.walk()]


# ---------------------------------------------------------------- the import


def test_importing_with_each_kind_of_answer(run: ImportRun, pages: UnplacedLocations) -> None:
    """A place of the list's own, a new one in one, a new one in a built-in state that isn't
    in the list yet (it comes with it), the same new one again, and a new one inside it."""
    states = {place.name: place for place in run.places.walk() if place.type == "state"}
    assert not run.places.is_in_use(states["Queensland"])
    own = next(place for place in run.places.walk()
               if not run.places.is_built_in(place) and not place.restored)  # fmt: skip
    label = location_label(own).text
    existing(pages, label)
    new(pages, label, "Pond")
    new(pages, "Queensland · Australia", "Park")
    existing(pages, "Park · Queensland, Australia")
    assert new(pages, "Park · Queensland, Australia", "Motel") is False
    before = {place.id for place in run.report.iter_locations()} - {states["Queensland"].id}
    at = finish(run, pages)
    where = label.replace(" · ", ", ")
    assert len(at[label]) == 1
    assert len(at[f"Pond · {where}"]) == 1
    assert len(at["Park · Queensland, Australia"]) == 7
    assert len(at["Motel · Park, Queensland, Australia"]) == 3
    added = {place.name for place in run.report.iter_locations() if place.id not in before}
    assert {"Pond", "Park", "Motel", "Queensland"} <= added
    assert states["Queensland"].id in {place.id for place in run.report.iter_locations()}


def test_a_new_location_that_is_already_there_is_that_one(
    run: ImportRun, pages: UnplacedLocations
) -> None:
    own = next(place for place in run.places.walk()
               if not run.places.is_built_in(place) and not place.restored)  # fmt: skip
    pages.parent, pages.name = own.parent, own.name
    pages.next()
    assert pages.answers[run.unplaced[GARDEN].key] is own
    new(pages, "Peru", "Lodge")
    new(pages, "Peru", "Lodge")
    answers = list(pages.answers.values())
    assert answers[1] is answers[2]


def test_the_rows_at_a_location(run: ImportRun) -> None:
    rows = run.rows_at(run.unplaced[MOTEL].key)
    assert [row.species for row in rows] == ["Scarlet Macaw", "Resplendent Quetzal",
                                             "Orange-chinned Parakeet"]  # fmt: skip
    assert {format_partial_date(row.date) for row in rows if row.date} == {"2020-09-01"}
