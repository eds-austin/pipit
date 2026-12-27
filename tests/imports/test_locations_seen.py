"""Importing a spreadsheet's columns of ticks for a location (``SpreadsheetImporterTest``'s
cases for existing places, and Pipit's own). A whole made-up life list is compared with
Scythebill's in ``test_my_data_against_scythebill.py`` (the ``sheet_locations_seen*`` cases)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import format_partial_date
from pipit.domain.place_labels import location_label
from pipit.domain.report import Location, Sighting, User
from pipit.imports.column_page import ColumnPage
from pipit.imports.columns import Field, Target
from pipit.imports.places import Places
from pipit.imports.session import ImportRun
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_report

pytestmark = pytest.mark.scythebill
BSXM = Path(__file__).parents[1] / "fixtures" / "bsxm"
SEEN = Target(Field.LOCATION_SEEN)


class Importing:
    """A spreadsheet's import into a new list, from the column page on."""

    def __init__(self, pack: Any, folder: Path) -> None:
        self.pack, self.folder = pack, folder
        result = import_bsxm(BSXM / "new_list.scythebill.bsxm", folder / "list.pipit",
                             pack.base_taxonomy_id, pack.base_taxon_ids(),
                             predefined_locations(pack))  # fmt: skip
        self.database = ListDatabase.open(result.list_path)
        self.report = load_report(self.database.connection)
        self.places = Places.of(self.report, pack)

    def page(self, text: str) -> ColumnPage:
        (self.folder / "life.csv").write_text(text, encoding="utf-8")
        return ColumnPage(self.folder / "life.csv", self.places)

    def seen(self, page: ColumnPage, **columns: str) -> None:
        """Imports columns as locations seen, by letter: ``B="US-CA"``, a location's code."""
        for letter, code in columns.items():
            index = ord(letter) - ord("A")
            page.choose(index, SEEN)
            page.choose_location(index, self.places.by_code[code])

    def run(self, page: ColumnPage) -> ImportRun:
        connection = self.database.connection
        clements, avilist = self.pack.load_base_and_avilist()
        run = ImportRun(self.report, page.source(), taxonomy=clements, clements=clements,
                        avilist=avilist, pack=self.pack, places=self.places,
                        checklists=Checklists(self.pack, connection,
                                              load_query_list(connection)))  # fmt: skip
        run.check()
        run.read_places_and_taxa()
        run.read_sightings()
        return run

    def found(self, run: ImportRun) -> list[str]:
        """The sightings, in order: "taxon location date"."""
        return [self._text(sighting) for sighting in run.imports]

    def _text(self, sighting: Sighting) -> str:
        where = self.places.by_id[sighting.location_id].name if sighting.location_id else "-"
        date = "-" if sighting.date is None else format_partial_date(sighting.date)
        return f"{sighting.taxon.ids[0]} {where} {date}"


@pytest.fixture
def importing(pack: Any, tmp_path: Path) -> Iterator[Importing]:
    found = Importing(pack, tmp_path)
    yield found
    found.database.close()


def test_ticks_for_locations_add_sightings_unless_one_is_inside(importing: Importing) -> None:
    page = importing.page("""\
Bird,Date,Place first seen,California,USA,Spain,Malaysia
Greater Rhea,2026-09-15,"Lodge Trail, Sabah, Borneo",1,1,,1
Gray Heron,2026-09-16,"Lodge Trail, Sabah, Borneo",0,Y,X,
,,,1,2,1,1
""")
    page.choose(2, Target(Field.LOCATION))
    importing.seen(page, D="US-CA", E="US", F="ES", G="MY")
    assert importing.found(importing.run(page)) == [
        # First seen in Malaysia, so its tick adds nothing; California is inside the USA
        "spRheaame Lodge Trail 2026-09-15",
        "spRheaame California -",
        # 0 isn't a tick; Y and X are
        "spArdeacin Lodge Trail 2026-09-16",
        "spArdeacin United States -",
        "spArdeacin Spain -",
    ]


def test_two_rows_of_a_species_add_it_once(importing: Importing) -> None:
    page = importing.page("Bird,Spain,France\nMallard,1,\nMallard,1,1\nGray Heron,1,\n")
    importing.seen(page, B="ES", C="FR")
    assert importing.found(importing.run(page)) == [
        "spAnaspla - -", "spAnaspla Spain -", "spAnaspla - -", "spAnaspla France -",
        "spArdeacin - -", "spArdeacin Spain -"]  # fmt: skip


def test_a_row_that_fails_adds_nothing(importing: Importing) -> None:
    page = importing.page("Bird,Spain\nNo Such Bird,1\nMallard,1\n")
    importing.seen(page, B="ES")
    run = importing.run(page)
    assert importing.found(run) == ["spAnaspla - -", "spAnaspla Spain -"]
    assert (run.counts.found, run.counts.failed) == (2, 1)


def _united_states(places: Places) -> tuple[Location, Location]:
    """In North America, and in the Pacific Ocean (for Hawaii)."""
    regions = {us.parent.name: us for us in places.codes("US") if us.parent is not None}
    return regions["North America"], regions["Pacific Ocean"]


def test_the_united_states_in_two_regions_is_one_location(importing: Importing) -> None:
    america, pacific = _united_states(importing.places)
    page = importing.page("Bird,USA,Hawaii\nMallard,1,1\n")
    page.choose(1, SEEN)
    page.choose_location(1, america)
    importing.seen(page, C="US-HI")  # inside the other one
    assert importing.places.by_code["US-HI"].parent is pacific
    assert importing.found(importing.run(page)) == ["spAnaspla - -", "spAnaspla Hawaii -"]


def test_a_state_isnt_the_country_with_its_letters(importing: Importing) -> None:
    """Scythebill drops these: California and Canada are both "CA" to it, Indiana and India
    both "IN" (docs/EBIRD.md)."""
    page = importing.page(
        "Bird,Place,California,Canada,India\n"
        "Mallard,,1,1,\n"
        'Gray Heron,"Gary, Indiana, United States",,,1\n'
    )
    page.choose(1, Target(Field.LOCATION))
    importing.seen(page, C="US-CA", D="CA", E="IN")
    assert importing.found(importing.run(page)) == [
        "spAnaspla - -", "spAnaspla California -", "spAnaspla Canada -",
        "spArdeacin Gary -", "spArdeacin India -"]  # fmt: skip


def test_a_sighting_there_has_the_rows_observers_and_its_locations_status(
    importing: Importing,
) -> None:
    importing.report.users.append(User("1", "Ann Example", "AE"))
    page = importing.page(
        "Bird,Observer names,Spain,Ohio\n"
        "Rock Pigeon,Ann Example,1,\n"
        "House Sparrow,Ann Example,1,1\n"
    )
    importing.seen(page, C="ES", D="US-OH")
    added = [sighting for sighting in importing.run(page).imports if sighting.location_id]
    assert [(importing.places.by_id[s.location_id or ""].name, s.status) for s in added] == [
        ("Spain", "none"), ("Spain", "none"), ("Ohio", "intro")]  # fmt: skip
    assert {tuple(sighting.users) for sighting in added} == {("1",)}


# ------------------------------------------------------------------ the column page


def test_a_column_isnt_imported_until_its_location_is_picked(importing: Importing) -> None:
    page = importing.page("Bird,Spain,Essex\nMallard,1,1\n")
    page.choose(1, SEEN)
    assert SEEN in page.choices
    assert page.choice_of(1) == SEEN
    assert page.location_of(1) is None
    assert (page.problem, page.mapping.locations_seen()) == ("", {})
    spain = page.find_locations("Spain")[0]
    assert location_label(spain).text == "Spain"
    page.choose_location(1, spain)
    assert page.choice_of(1) == SEEN
    assert page.location_of(1) is spain
    page.choose(1, SEEN)  # chosen again: the location stays
    assert page.location_of(1) is spain
    page.choose_location(1, None)  # being typed over
    assert (page.location_of(1), page.choice_of(1)) == (None, SEEN)
    assert page.mapping.locations_seen() == {}
    page.choose(1, None)
    assert page.choice_of(1) is None


def test_a_location_cant_be_picked_twice(importing: Importing) -> None:
    america, pacific = _united_states(importing.places)
    page = importing.page("Bird,Spain,Essex,USA\nMallard,1,1,1\n")
    importing.seen(page, B="ES", C="ES")
    assert (page.problem, page.duplicates()) == ("duplicates", {1, 2})
    importing.seen(page, C="FR")
    assert page.problem == ""
    # The same United States, though in two regions: each tick would cancel the other
    for column, location in ((1, america), (2, pacific)):
        page.choose_location(column, location)
    assert (page.problem, page.duplicates()) == ("duplicates", {1, 2})
