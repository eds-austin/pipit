"""Importing a spreadsheet's columns of ticks for a location (``SpreadsheetImporterTest``'s
cases for places seen, and Pipit's own). A whole made-up life list and a yard list are compared
with Scythebill's in ``test_my_data_against_scythebill.py`` (the ``sheet_locations_seen*`` and
``sheet_new_locations*`` cases), and so is one with lumped names (``sheet_lumped_names*``)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.partial_date import format_partial_date
from pipit.domain.place_labels import location_label
from pipit.domain.report import Location, Sighting, User
from pipit.imports.column_page import LOCATION_SEEN, NEW_LOCATION_SEEN, ColumnPage
from pipit.imports.columns import Field, Target
from pipit.imports.places import Places
from pipit.imports.session import ImportRun
from pipit.imports.taxa import TbdTaxon
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_report

pytestmark = pytest.mark.scythebill
BSXM = Path(__file__).parents[1] / "fixtures" / "bsxm"
SEEN = LOCATION_SEEN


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

    def new(self, page: ColumnPage, letter: str, name: str, parent: str) -> None:
        """Imports a column as a new location seen, inside the one with the code ``parent``."""
        index = ord(letter) - ord("A")
        page.choose(index, NEW_LOCATION_SEEN)
        page.name_new_location(index, name)
        page.put_new_location_in(index, self.places.by_code[parent])

    def run(self, page: ColumnPage) -> ImportRun:
        run, _ = self.start(page)
        run.read_sightings()
        return run

    def start(self, page: ColumnPage) -> tuple[ImportRun, dict[str, TbdTaxon]]:
        """The import up to its names: those to ask about."""
        connection = self.database.connection
        clements, avilist = self.pack.load_base_and_avilist()
        run = ImportRun(self.report, page.source(), taxonomy=clements, clements=clements,
                        avilist=avilist, pack=self.pack, places=self.places,
                        checklists=Checklists(self.pack, connection,
                                              load_query_list(connection)))  # fmt: skip
        run.check()
        return run, run.read_places_and_taxa()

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


# ------------------------------------------------------------------ species by location


def test_a_ticked_location_gets_the_split_species_its_checklist_has(importing: Importing) -> None:
    """``aTickedPlaceGetsTheSplitSpeciesItsChecklistHas``, on the real checklists: Red-cowled
    Widowbird, once lumped in Red-collared, is the one in Ethiopia."""
    page = importing.page("Bird,South Africa,Ethiopia\nRed-collared Widowbird,1,1\n")
    importing.seen(page, B="ZA", C="ET")
    assert importing.found(importing.run(page)) == [
        "spEupleard - -", "spEupleard South Africa -", "spEuplelat Ethiopia -"]  # fmt: skip


def test_the_rows_own_location_doesnt_choose_the_species_elsewhere(importing: Importing) -> None:
    page = importing.page(
        "Bird,Place,South Africa,Ethiopia,Africa\n"
        'Red-collared Widowbird,"Bale, Ethiopia",1,1,1\n'
        "Red-cowled Widowbird,,,1,\n"
        "Red-collared Widowbird,,,1,\n"
    )
    page.choose(1, Target(Field.LOCATION))
    importing.seen(page, C="ZA", D="ET")
    page.choose(4, SEEN)
    page.choose_location(4, next(iter(_named(importing.places, "Africa"))))
    assert importing.found(importing.run(page)) == [
        # Ethiopia and Africa are skipped for the locations inside them, whatever the species
        "spEuplelat Bale -",
        "spEupleard South Africa -",
        "spEuplelat - -",
        "spEuplelat Ethiopia -",
        "spEupleard - -",  # the same species in Ethiopia, by its other name: not again
    ]


def test_a_species_left_to_the_user_lists_its_ticked_locations(importing: Importing) -> None:
    """``aSpeciesLeftToTheUserListsItsTickedPlaces``."""
    page = importing.page("Bird,Spain,Malaysia\nMystery Bird,1,\nMystery Bird,,1\n")
    importing.seen(page, B="ES", C="MY")
    _, names = importing.start(page)
    (mystery,) = names.values()
    by_code = importing.places.by_code
    assert list(mystery.location_ids) == [by_code["ES"].id, by_code["MY"].id]


def test_a_ticked_locations_checklist_decides_a_doubtful_name(importing: Importing) -> None:
    """ "Bald Ibis" is an old name of two species, neither of them in California."""
    text = 'Bird,Place,South Africa\nBald Ibis,"Yosemite, California",{}\n'
    asked = {}
    for tick in ("", "1"):
        page = importing.page(text.format(tick))
        page.choose(1, Target(Field.LOCATION))
        importing.seen(page, C="ZA")
        run, names = importing.start(page)
        asked[tick] = [name.common_name for name in names.values()]
    assert asked == {"": ["Bald Ibis"], "1": []}
    run.read_sightings()
    assert "spGeroncal South Africa -" in importing.found(run)


def test_a_doubtful_name_on_no_ticked_locations_checklist_is_asked_about(
    importing: Importing,
) -> None:
    page = importing.page("Bird,California,South Africa\nBald Ibis,1,\n")
    importing.seen(page, B="US-CA", C="ZA")
    _, names = importing.start(page)
    (ibis,) = names.values()
    assert list(ibis.location_ids) == [importing.places.by_code["US-CA"].id]


# ------------------------------------------------------------------ new locations


def _named(places: Places, name: str) -> list[Location]:
    return [location for location in places.walk() if location.name == name]


def test_a_ticked_new_location_is_added_with_a_sighting_per_ticked_species(
    importing: Importing,
) -> None:
    """``aTickedNewPlaceIsAddedWithASightingPerTickedSpecies``."""
    page = importing.page("Bird,My Yard\nGreater Rhea,1\nGreater Rhea,1\nLesser Rhea,\n")
    importing.new(page, "B", "My Yard", "ES")
    assert _named(importing.places, "My Yard") == []  # not until the import runs
    run = importing.run(page)
    (yard,) = _named(importing.places, "My Yard")
    assert yard.parent is importing.places.by_code["ES"]
    # Two rows of one species give one sighting there; the unticked species has none
    there = [s.taxon.ids[0] for s in run.imports if s.location_id == yard.id]
    assert there == ["spRheaame"]
    run.finish()
    assert _named(importing.places, "My Yard") == [yard]


def test_a_new_location_with_no_ticks_is_removed(importing: Importing) -> None:
    page = importing.page("Bird,Yard,Work\nMallard,1,0\nNo Such Bird,,1\n")
    importing.new(page, "B", "Yard", "ES")
    importing.new(page, "C", "Work", "ES")
    run = importing.run(page)
    assert len(_named(importing.places, "Work")) == 1
    run.finish()
    assert len(_named(importing.places, "Yard")) == 1
    assert _named(importing.places, "Work") == []


def test_a_location_of_the_name_in_the_same_parent_is_used(importing: Importing) -> None:
    spain = importing.places.by_code["ES"]
    yard = importing.places.new_location("Yard", None, spain)
    importing.places.ensure_added(yard)
    page = importing.page("Bird,Yard,Other\nMallard,1,1\n")
    importing.new(page, "B", " Yard ", "ES")
    importing.new(page, "C", "Yard", "FR")  # a different yard
    assert (page.already_there(1), page.already_there(2)) == (yard, None)
    run = importing.run(page)
    run.finish()
    french = importing.places.by_code["FR"].child_named("Yard")
    assert french is not None
    assert _named(importing.places, "Yard") in ([yard, french], [french, yard])
    assert [s.location_id for s in run.imports] == [None, yard.id, french.id]


def test_a_new_location_isnt_imported_until_its_complete(importing: Importing) -> None:
    page = importing.page("Bird, My Yard ,Yard,Spain\nMallard,1,1,1\n")
    assert NEW_LOCATION_SEEN in page.choices
    page.choose(1, NEW_LOCATION_SEEN)
    assert page.choice_of(1) == NEW_LOCATION_SEEN
    assert not page.is_location_seen(1)
    new = page.new_location_of(1)
    assert new is not None
    assert (new.name, new.parent_id) == ("My Yard", "")  # the header's name
    assert page.mapping.new_locations_seen() == {}
    spain = importing.places.by_code["ES"]
    page.put_new_location_in(1, spain)
    assert page.parent_of_new(1) is spain
    assert set(page.mapping.new_locations_seen()) == {1}
    page.name_new_location(1, "  ")
    assert page.mapping.new_locations_seen() == {}
    page.name_new_location(1, "Garden")
    page.choose(1, NEW_LOCATION_SEEN)  # chosen again: it stays
    assert page.mapping.new_locations_seen()[1].name == "Garden"

    # The same new location twice, or one that's there and picked too, is a problem
    importing.new(page, "C", "Garden", "ES")
    assert page.duplicates() == {1, 2}
    importing.new(page, "C", "Spain", "FR")
    assert page.duplicates() == set()
    essex = importing.places.by_code["GB-ENG-ESS"]
    assert essex.parent is not None
    page.name_new_location(2, "Essex")
    page.put_new_location_in(2, essex.parent)
    page.choose_location(3, essex)
    assert page.duplicates() == {2, 3}

    # Another choice forgets it
    page.choose(1, SEEN)
    assert (page.choice_of(1), page.new_location_of(1)) == (SEEN, None)
    page.choose(2, None)
    assert (page.choice_of(2), page.mapping.new_locations_seen()) == (None, {})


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
