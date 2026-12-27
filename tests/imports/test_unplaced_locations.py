"""Saying where an import's unplaced locations are (``UnplacedLocations``, one page each) and
importing with the answers, on ``freeform_unplaced.scythebill.csv``: Back garden, Lake shore
(Aus.), Central Park (England suggested), Parking lot (the United States suggested) and
Motel. That these five are what's asked is checked against Scythebill (the
``csv_freeform_unplaced`` case); ImportOracle doesn't answer, so these are Pipit's own."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import format_partial_date
from pipit.domain.place_labels import location_label
from pipit.domain.report import Location
from pipit.domain.values import LatLong
from pipit.imports.formats import open_source
from pipit.imports.session import ImportRun
from pipit.imports.unplaced import UnplacedLocations, distance_text
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_report

pytestmark = pytest.mark.scythebill
FIXTURES = Path(__file__).parents[1] / "fixtures"
GARDEN, LAKE, PARK, LOT, MOTEL = range(5)


@contextmanager
def import_run(pack: Any, tmp_path: Path, file: str) -> Iterator[ImportRun]:
    """The file's import into the trip report list, as far as the unplaced locations."""
    result = import_bsxm(FIXTURES / "bsxm" / "trip_report.no_observers.bsxm",
                         tmp_path / "list.pipit", pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        connection = database.connection
        clements, avilist = pack.load_base_and_avilist()
        checklists = Checklists(pack, connection, load_query_list(connection))
        found = ImportRun(load_report(connection), open_source(FIXTURES / "imports" / file),
                          taxonomy=clements, clements=clements, avilist=avilist, pack=pack,
                          checklists=checklists)  # fmt: skip
        found.check()
        assert found.read_places_and_taxa() == {}
        yield found


@pytest.fixture
def run(pack: Any, tmp_path: Path) -> Iterator[ImportRun]:
    with import_run(pack, tmp_path, "freeform_unplaced.scythebill.csv") as found:
        yield found


@pytest.fixture
def pages(run: ImportRun) -> UnplacedLocations:
    return UnplacedLocations(run.place_builder, run.unplaced)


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
    pages = UnplacedLocations(run.place_builder, run.unplaced)
    assert (pages.existing, pages.chosen) == (True, mine)


def test_a_name_with_two_exact_matches_is_left_to_choose(run: ImportRun) -> None:
    for country in ("Peru", "Chile"):
        inside = next(place for place in run.places.walk() if place.name == country)
        run.places.ensure_added(run.places.new_location("Back garden", None, inside))
    pages = UnplacedLocations(run.place_builder, run.unplaced)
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
    pages = UnplacedLocations(run.place_builder, [run.unplaced[0], again])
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


# ---------------------------------------------------------------- the rows' coordinates

PARIS = LatLong.parse("48.8635", "2.327")


def in_paris(run: ImportRun, *names: str) -> UnplacedLocations:
    """The pages of made-up unplaced locations with these names, all at ``PARIS``."""
    first = replace(run.unplaced[0], lat_long=PARIS)
    return UnplacedLocations(run.place_builder, [
        replace(first, key=f"{i} {name}", name=name, original_text=name)
        for i, name in enumerate(names)
    ])  # fmt: skip


def add_place(
    run: ImportRun, name: str, latitude: str | None, longitude: str = "2.327"
) -> Location:
    france = next(place for place in run.places.walk() if place.name == "France")
    place = run.places.new_location(name, None, france)
    if latitude is not None:
        place.lat_long = LatLong.parse(latitude, longitude)
    run.places.ensure_added(place)
    return place


def test_the_first_locations_parent_is_suggested_from_its_coordinates(run: ImportRun) -> None:
    pages = in_paris(run, "Back garden", "Pond")
    assert pages.parent is not None
    assert location_label(pages.parent).text == "Île-de-France · France"
    assert pages.ready
    pages.next()
    assert (pages.name, pages.parent) == ("Pond", None)  # only the first's, as in Scythebill
    pages.back()
    assert pages.parent is not None


def test_a_suggested_parent_stands_whatever_the_coordinates(run: ImportRun) -> None:
    park = replace(run.unplaced[PARK], lat_long=PARIS)
    pages = UnplacedLocations(run.place_builder, [park])
    assert pages.parent is not None
    assert pages.parent.name == "England"


def test_coordinates_with_nothing_there_suggest_no_parent(run: ImportRun) -> None:
    ocean = replace(run.unplaced[GARDEN], lat_long=LatLong.parse("5", "-140"))
    assert UnplacedLocations(run.place_builder, [ocean]).parent is None


def test_locations_matching_the_name_show_their_distance(run: ImportRun) -> None:
    near = add_place(run, "Back garden", "48.8735")
    unknown = add_place(run, "Back garden gate", None)
    pages = in_paris(run, "Back garden")
    assert (pages.existing, pages.chosen) == (True, near)
    assert set(pages.find("Back garden")) == {near, unknown}
    # A hundredth of a degree of latitude
    assert pages.distance_km(near) == pytest.approx(1.112, abs=0.001)
    assert pages.distance_km(unknown) is None
    without = UnplacedLocations(run.place_builder, run.unplaced)
    assert without.distance_km(near) is None


@pytest.mark.parametrize(
    ("kilometers", "text"),
    [(0.0, "0.0 km"), (0.25, "0.3 km"), (1.112, "1.1 km"), (1234.56, "1234.6 km")],
)
def test_a_distance_is_written_as_java_does(kilometers: float, text: str) -> None:
    assert distance_text(kilometers) == text


def test_without_a_name_it_starts_on_a_location_close_enough(run: ImportRun) -> None:
    farther = add_place(run, "Farther", "49.0")
    add_place(run, "Too far", "49.4")  # 60 km
    add_place(run, "No coordinates", None)
    close = add_place(run, "Close", "48.9")  # 4 km
    pages = in_paris(run, "")
    assert (pages.existing, pages.chosen) == (True, close)
    assert pages.nearest() == [close, farther]


def test_without_a_name_and_none_close_enough_it_starts_on_a_new_one(run: ImportRun) -> None:
    near = add_place(run, "Near", "48.91")  # 5.2 km
    pages = in_paris(run, "")
    assert (pages.existing, pages.chosen, pages.name) == (False, None, "")
    assert pages.nearest() == [near]
    assert pages.parent is not None


def test_the_nearest_are_ten_at_most_and_include_new_ones(run: ImportRun) -> None:
    for i in range(12):
        add_place(run, f"Site {i}", f"48.{90 + i // 2}")  # two at each
    pages = in_paris(run, "Back garden", "")
    pages.next()
    nearest = pages.nearest()
    assert len(nearest) == 10
    assert (nearest[0].name, nearest[0].id) == ("Back garden", "")  # from the first page
    assert [place.name for place in nearest[1:4]] == ["Site 0", "Site 1", "Site 2"]
    assert pages.chosen is nearest[0]


def test_without_a_name_or_coordinates_nothing_is_offered(run: ImportRun) -> None:
    add_place(run, "Close", "48.9")
    pages = UnplacedLocations(run.place_builder, [replace(run.unplaced[GARDEN], name="")])
    assert (pages.existing, pages.nearest(), pages.parent) == (False, [], None)


def test_a_new_location_takes_the_coordinates(run: ImportRun) -> None:
    key = run.unplaced[GARDEN].key
    placed = [replace(run.unplaced[GARDEN], lat_long=PARIS), *run.unplaced[1:]]
    pages = UnplacedLocations(run.place_builder, placed)
    pages.next()
    go_to(pages, MOTEL)
    new(pages, "Peru")
    finish(run, pages)
    assert pages.answers[key].lat_long == PARIS
    assert pages.answers[run.unplaced[MOTEL].key].lat_long is None
    stored = [place for place in run.report.iter_locations() if place.name == "Back garden"]
    assert [place.lat_long for place in stored] == [PARIS]


def test_a_new_location_two_pages_share_follows_the_one_left(run: ImportRun) -> None:
    """Both rows are at the Lodge, with the first's coordinates; then the first isn't."""
    first = replace(run.unplaced[GARDEN], lat_long=PARIS)
    other = LatLong.parse("49", "2.4")
    pages = UnplacedLocations(
        run.place_builder,
        [first, replace(first, key="second", lat_long=other), run.unplaced[MOTEL]],
    )
    new(pages, "Peru", "Lodge")
    new(pages, "Peru", "Lodge")
    lodge = pages.answers["second"]
    assert (pages.answers[first.key] is lodge, lodge.lat_long) == (True, PARIS)
    pages.back()
    pages.back()
    new(pages, "Chile", "Casa")
    assert (pages.answers[first.key].lat_long, lodge.lat_long) == (PARIS, other)


def test_a_location_already_there_keeps_its_own_coordinates(run: ImportRun) -> None:
    mine = add_place(run, "Back garden", "48.9")
    pages = in_paris(run, "Back garden", "Back garden")
    pages.next()
    new(pages, "France", "Back garden")
    assert list(pages.answers.values()) == [mine, mine]
    assert mine.lat_long == LatLong.parse("48.9", "2.327")


def test_the_files_coordinates_reach_the_pages(pack: Any, tmp_path: Path) -> None:
    """The first row's, when they can be read (zeros count as none)."""
    with import_run(pack, tmp_path, "freeform_coordinates_unplaced.scythebill.csv") as run:
        assert {place.name: place.lat_long for place in run.unplaced} == {
            "Back garden": None, "Half": None, "Words": None, "Zeros": None,
            "Ocean": LatLong.parse("5", "-140"), "Reef": LatLong.parse("8.64", "111.92"),
            "Orchard, Long field": PARIS,
        }  # fmt: skip
