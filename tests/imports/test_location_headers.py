"""Guessing which location a spreadsheet's column of ticks is for: Scythebill's own test cases
(``PlaceHeadersTest``), and Pipit's for the column page. Its guesses for made-up life lists are
compared with Scythebill's in ``test_my_data_against_scythebill.py`` (the ``sheet_*`` cases)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import location_code, predefined_locations
from pipit.domain.report import Location
from pipit.imports.column_guesser import Guess, GuessKind, guess_columns
from pipit.imports.column_page import ColumnPage
from pipit.imports.columns import Field, Target
from pipit.imports.location_headers import LocationHeaders
from pipit.imports.places import Places
from pipit.imports.spreadsheet import SheetCell, SpreadsheetTable
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_report

pytestmark = pytest.mark.scythebill
BSXM = Path(__file__).parents[1] / "fixtures" / "bsxm"


@pytest.fixture
def places(pack: Any, tmp_path: Path) -> Iterator[Places]:
    """A new list's."""
    result = import_bsxm(BSXM / "new_list.scythebill.bsxm", tmp_path / "list.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    database = ListDatabase.open(result.list_path)
    yield Places.of(load_report(database.connection), pack)
    database.close()


@pytest.fixture
def headers(pack: Any, places: Places) -> LocationHeaders:
    return LocationHeaders(places, pack)


def codes(locations: list[Location]) -> list[str | None]:
    return [location.ebird_code for location in locations]


# ------------------------------------------------------------------ PlaceHeadersTest


def test_headers_naming_locations(headers: LocationHeaders) -> None:
    assert codes(headers.find("Spain")) == ["ES"]
    assert codes(headers.find("S Africa")) == ["ZA"]
    assert codes(headers.find("UAE")) == ["AE"]
    assert codes(headers.find("Hawai'i")) == ["HI"]
    assert [location.name for location in headers.find("N America")] == ["North America"]
    # A list, not a location, but surely the United Kingdom's
    assert codes(headers.find("British")) == ["GB"]
    # Several counties
    assert len(headers.find("Essex")) > 1


@pytest.mark.parametrize("header", [
    "W Pal", "SOG", "Year List 2022",
    # Two parts, or a site inside a location, aren't one built-in location
    "Kruger, South Africa",
])  # fmt: skip
def test_headers_naming_no_location(headers: LocationHeaders, header: str) -> None:
    assert headers.find(header) == []


def guess(headers: LocationHeaders, header: list[str], *rows: list[str]) -> Guess:
    table = SpreadsheetTable(header, [[SheetCell(value) for value in row] for row in rows])
    return guess_columns(table, headers)


def seen(places: Places, found: Guess) -> dict[int, str | None]:
    """The columns guessed to be locations seen, with their locations' codes."""
    for column in found.mapping.locations_seen():
        assert found.kind_of(column) is GuessKind.GUESSED
    return {column: location_code(places.by_id[location_id])
            for column, location_id in found.mapping.locations_seen().items()}  # fmt: skip


def test_an_ambiguous_header_is_settled_by_the_country_ticked_most(
    places: Places, headers: LocationHeaders
) -> None:
    """Essex is a county in England and in several US states; British is ticked far more than
    Hawaii, so Essex is England's."""
    found = guess(headers, ["Bird", "Essex", "British", "Hawai'i", "W Pal"],
                  ["Blue Jay", "1", "1", "", "1"],
                  ["Gray Heron", "1", "1", "0", "1"],
                  ["Greater Rhea", "", "1", "1", ""],
                  ["Lesser Rhea", "", "1", "", ""],
                  ["", "2", "4", "1", "2"])  # fmt: skip
    assert seen(places, found) == {1: "GB-ENG-ESS", 2: "GB", 3: "US-HI"}
    assert found.kind_of(4) is GuessKind.NONE


def test_an_ambiguous_header_isnt_recognized_without_a_clear_country(
    places: Places, headers: LocationHeaders
) -> None:
    found = guess(headers, ["Bird", "Essex", "British", "Hawai'i"],
                  ["Blue Jay", "1", "1", "1"],
                  ["Gray Heron", "1", "1", "1"])  # fmt: skip
    assert seen(places, found) == {2: "GB", 3: "US-HI"}
    assert found.kind_of(1) is GuessKind.NONE


def test_columns_of_other_things_arent_locations_seen(
    places: Places, headers: LocationHeaders
) -> None:
    """ "Spain" holding numbers of birds isn't a column of ticks."""
    found = guess(headers, ["Bird", "Spain"], ["Blue Jay", "12"], ["Gray Heron", "3"])
    assert seen(places, found) == {}


# ------------------------------------------------------------------ Pipit's own


@pytest.mark.parametrize("header", ["British list", "Britain", "BRITISH"])
def test_headers_naming_the_british_list(headers: LocationHeaders, header: str) -> None:
    assert codes(headers.find(header)) == ["GB"]


def test_a_field_name_wins_over_a_location(places: Places, headers: LocationHeaders) -> None:
    """ "Male" is a yes/no field, though it's also the Maldives' capital; "Total" isn't
    needed."""
    found = guess(headers, ["Bird", "Male", "Total", "Spain"], ["Mallard", "x", "x", "x"])
    assert found.mapping.targets[1] == Target(Field.MALE)
    assert found.kind_of(2) is GuessKind.NOT_NEEDED
    assert seen(places, found) == {3: "ES"}


def test_two_headers_for_one_location_give_it_to_the_first(
    places: Places, headers: LocationHeaders
) -> None:
    found = guess(headers, ["Bird", "British", "UK"], ["Mallard", "1", "1"])
    assert seen(places, found) == {1: "GB"}
    assert found.kind_of(2) is GuessKind.NONE


def test_guessing_adds_no_locations(places: Places, headers: LocationHeaders) -> None:
    before = [location.id for location in places.walk()]
    in_use = [places.is_in_use(location) for location in places.walk()]
    names = ["Spain", "Essex", "British", "Kruger, South Africa", "Nowhere", "Yard"]
    guess(headers, ["Bird", *names], ["Mallard", *("1" for _ in names)])
    assert [location.id for location in places.walk()] == before
    assert [places.is_in_use(location) for location in places.walk()] == in_use


# ------------------------------------------------------------------ the column page


LIFE = """\
Family,Bird,Spain,Essex,Remarks,France,Yard
Ducks,Mallard,1,1,common,x,1
Herons,Gray Heron,x,1,,0,1
"""


def test_guessed_locations_have_a_section_of_their_own(
    places: Places, headers: LocationHeaders, tmp_path: Path
) -> None:
    (tmp_path / "life.csv").write_text(LIFE, encoding="utf-8")
    page = ColumnPage(tmp_path / "life.csv", places, headers)
    assert [(column.header, column.section) for column in page.columns] == [
        ("Bird", "matched"), ("Remarks", "matched"),
        ("Essex", "notRecognized"), ("Yard", "notRecognized"),
        ("Spain", "locationsSeen"), ("France", "locationsSeen"),
        ("Family", "notNeeded")]  # fmt: skip
    # One choice for every location, as when it's chosen by hand
    assert page.choices.count(Target(Field.LOCATION_SEEN)) == 1
    assert len(page.choices) == len(set(page.choices))
    assert all(not choice.location_id for choice in page.choices if choice is not None)
    assert page.choice_of(2) == Target(Field.LOCATION_SEEN)
    assert page.location_of(2) is places.by_code["ES"]
    assert page.problem == ""


def test_a_guessed_location_can_be_changed_or_left_out(
    places: Places, headers: LocationHeaders, tmp_path: Path
) -> None:
    (tmp_path / "life.csv").write_text(LIFE, encoding="utf-8")
    page = ColumnPage(tmp_path / "life.csv", places, headers)
    page.choose_location(2, places.by_code["PT"])
    page.choose(5, None)
    assert page.location_of(2) is places.by_code["PT"]
    assert page.choice_of(5) is None
    assert list(page.mapping.locations_seen()) == [2]
