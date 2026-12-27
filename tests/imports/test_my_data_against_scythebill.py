"""eBird My Data imports exactly as Scythebill's (tools/oracle/ImportOracle.java: the
importer and ImportController's steps with the choices made in advance), on the made-up
exports in tests/fixtures/imports: the list each case imports into must come out
byte-identical, with the same counts along the way. Each import is also stored in a Pipit
list, which must then export the same, and undo must restore the list exactly."""

from __future__ import annotations

import gzip
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from pipit.bsxm.writer import write_bsxm
from pipit.domain.locations import predefined_locations
from pipit.domain.report import Location
from pipit.ebird.api import EBirdApi, EBirdApiError
from pipit.imports.column_guesser import guess_columns
from pipit.imports.column_page import NEW_LOCATION_SEEN, ColumnPage, SpreadsheetFile
from pipit.imports.columns import Field, Target
from pipit.imports.commit import store
from pipit.imports.driver import ImportCancelled, ImportDriver
from pipit.imports.ebird_checklist import header_names
from pipit.imports.formats import open_source
from pipit.imports.freeform import Unresolved
from pipit.imports.location_headers import LocationHeaders
from pipit.imports.places import Places
from pipit.imports.session import (
    ImportOutcome,
    ImportRefusedError,
    ImportRun,
    NewDates,
)
from pipit.imports.source import ImportSource
from pipit.imports.taxa import TbdTaxon
from pipit.list_reader import ListReader
from pipit.photo_links import (
    AddLink,
    RemoveLink,
    SightingTarget,
    TripTarget,
    VisitTarget,
    save_photo_links,
)
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_report
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

FIXTURES = Path(__file__).parents[1] / "fixtures"
IMPORTS = FIXTURES / "imports"
ORACLE = FIXTURES / "oracle" / "imports"
RECORDED_BASE = "https://api.ebird.test/v2"


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().split("\n") if line.strip()]


@dataclass
class Imported:
    summary: dict[str, Any]
    database: ListDatabase
    run: ImportRun | None = None
    outcome: ImportOutcome | None = None


def recorded_api(folder: Path) -> EBirdApi:
    """eBird's API answering from recorded responses (as ImportOracle's local server does):
    a missing file is a failure, an empty one an empty answer."""

    def transport(url: str, headers: dict[str, str]) -> bytes:
        assert headers == {"X-eBirdApiToken": "test-key"}
        recorded = folder / f"{url.removeprefix(RECORDED_BASE + '/')}.json"
        if not recorded.exists():
            raise EBirdApiError(f"eBird answered 404 for {url}")
        return recorded.read_bytes()

    return EBirdApi("test-key", transport, RECORDED_BASE)


def run_case(pack: Any, case: dict[str, Any], base: Path, tmp_path: Path) -> Imported:
    """``_run_case``; a refusal at any step is ``{"error": true}``, as ImportOracle writes."""
    try:
        return _run_case(pack, case, base, tmp_path)
    except ImportRefusedError:
        return Imported({"error": True}, ListDatabase.open(tmp_path / f"{case['name']}.pipit"))


def _run_case(pack: Any, case: dict[str, Any], base: Path, tmp_path: Path) -> Imported:
    """The steps ImportOracle takes, with the case's choices; the summary it writes."""
    result = import_bsxm(base / case["list"], tmp_path / f"{case['name']}.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    database = ListDatabase.open(result.list_path)
    connection = database.connection
    clements, avilist = pack.load_base_and_avilist()
    taxonomy = avilist if case.get("display") == "avilist" else clements
    spreadsheet: dict[str, Any] = {}
    source: ImportSource
    report, places = load_report(connection), None
    if case["format"] == "spreadsheet":
        places = Places.of(report, pack)
        source = _spreadsheet(case, base, places, LocationHeaders(places, pack), spreadsheet)
    else:
        source = open_source(base / case["file"], case["format"],
                             checklist_headers=header_names(pack.location_rows(
                                 "ebird-checklist-headers.csv")))  # fmt: skip
    if case.get("ebirdApi"):
        source.prepare(recorded_api(base / case["ebirdApi"]))  # type: ignore[attr-defined]
    run = ImportRun(report, source,
                    taxonomy=taxonomy, clements=clements, avilist=avilist,
                    pack=pack, places=places, checklists=Checklists(pack, connection,
                                                     load_query_list(connection)))  # fmt: skip
    questions = CaseQuestions(case)
    questions.summary |= spreadsheet
    driver = ImportDriver(run, questions)
    outcome = driver.drive()
    if outcome is None:  # at the unplaced locations: ImportOracle stops there too
        summary = questions.summary | _dates(driver)
        summary["resolvedTaxa"] = run.resolved_taxa
        return Imported(summary, database)
    counts = run.counts
    summary = questions.summary | _dates(driver)
    summary.update(resolvedTaxa=run.resolved_taxa, sightingsFound=counts.found,
                   failed=counts.failed, merged=counts.merged,
                   spuhsDropped=counts.spuhs_dropped, imported=len(run.imports),
                   duplicatesFlagged=driver.duplicates,
                   duplicatesStep=driver.duplicates_step)  # fmt: skip
    if counts.in_missing_taxonomies:
        summary.update(inMissingTaxonomies=counts.in_missing_taxonomies,
                       missingTaxonomies=run.missing_taxonomy_ids)  # fmt: skip
    summary.update(
        removed=len(outcome.removed),
        added=len(outcome.added),
        spToResolve=["/".join(taxon.ids) for taxon in outcome.sp_to_resolve],
    )
    return Imported(summary, database, run, outcome)


def _spreadsheet(case: dict[str, Any], base: Path, places: Places, headers: LocationHeaders,
                 summary: dict[str, Any]) -> SpreadsheetFile:  # fmt: skip
    """The case's sheet through the column page, with its columns changed from what's guessed;
    ``summary`` gets what ImportOracle writes of the sheet."""
    page = ColumnPage(base / case["file"], places, headers)
    if "sheet" in case:
        page.choose_sheet(case["sheet"])
    for column, name in case.get("columns", {}).items():
        field, _, which = (name or "").partition(":")
        parent, added, new_name = which.partition("+")
        if added:
            page.choose(int(column), NEW_LOCATION_SEEN)
            page.name_new_location(int(column), new_name)
            page.put_new_location_in(int(column), places.by_id[parent])
        elif field == "PLACE_SEEN":
            page.choose(int(column), Target(Field.LOCATION_SEEN))
            page.choose_location(int(column), places.by_id[which])
        else:
            page.choose(int(column), Target(Field[field], int(which or 0)) if field else None)
    source = page.source()
    guess = guess_columns(page.table, headers)
    summary["spreadsheet"] = {
        "sheets": page.sheets,
        "kinds": [guess.kind_of(i).name for i in range(len(page.table.header))],
        "placesSeen": {
            str(column): location_id
            for column, location_id in sorted(guess.mapping.locations_seen().items())
        },
        "header": source.header,
        "rows": source.rows,
    }
    return source


def _dates(driver: ImportDriver) -> dict[str, int]:
    """A mass export's dates, as ImportOracle writes them whether it asked or not."""
    if driver.dates is None:
        return {}
    return {"newDates": len(driver.dates.new), "datesInFile": driver.dates.in_file}


_OBSERVER_ANSWERS = {"merge": "mergeObservers", "import": "preferImport",
                     "existing": "preferExisting"}  # fmt: skip


class CaseQuestions:
    """The import's questions answered with the case's choices, as ImportOracle makes them
    in advance; ``summary``: what was asked, as ImportOracle writes it."""

    def __init__(self, case: dict[str, Any]) -> None:
        self.case = case
        self.summary: dict[str, Any] = {"taxaToResolve": []}

    def only_new_dates(self, dates: NewDates) -> bool:
        return bool(self.case.get("onlyNewDates", True))

    def all_dates_known(self, in_file: int) -> None:
        return None  # ImportOracle goes on

    def names(self, names: dict[str, TbdTaxon]) -> dict[str, SightingTaxon]:
        self.summary["taxaToResolve"] = list(names)
        return {key: SightingTaxon.single(taxon)
                for key, taxon in self.case.get("taxa", {}).items()}  # fmt: skip

    def places(self, unplaced: list[Unresolved]) -> dict[str, Location]:
        """ImportOracle lists them and stops."""
        self.summary["locationsToResolve"] = [_unplaced(place) for place in unplaced]
        raise ImportCancelled

    def observers(self) -> list[str]:
        self.summary["choseObservers"] = True
        return list(self.case["users"])

    def duplicates(self, duplicates: int, total: int) -> str:
        return str(self.case.get("duplicates", "importAll"))

    def separate_locations(self, share: str) -> bool:
        self.summary["locationsQuestion"] = share
        return bool(self.case["locations"] == "separate")

    def observers_differ(self) -> str:
        return _OBSERVER_ANSWERS[self.case["observers"]]


def _unplaced(place: Unresolved) -> dict[str, str]:
    """As ImportOracle writes it: the key, name, text and suggested parent's path."""
    found = {"key": place.key, "name": place.name, "text": place.original_text}
    names = []
    parent = place.preferred_parent
    while parent is not None:
        names.append(parent.name)
        parent = parent.parent
    if names:
        found["parent"] = "/".join(reversed(names))
    return found


def _expected(oracle: Path, name: str) -> bytes:
    zipped = oracle / f"{name}.bsxm.gz"
    if zipped.exists():
        return gzip.decompress(zipped.read_bytes())
    return (oracle / f"{name}.bsxm").read_bytes()


def check_case(pack: Any, case: dict[str, Any], base: Path, oracle: Path,
               tmp_path: Path) -> list[str]:  # fmt: skip
    """What differs from Scythebill (by name only, for private lists)."""
    imported = run_case(pack, case, base, tmp_path)
    expected = json.loads((oracle / f"{case['name']}.json").read_text())
    problems = [] if imported.summary == expected else ["counts"]
    if imported.run is None or imported.outcome is None:
        imported.database.close()
        return problems
    before = write_bsxm(load_report(imported.database.connection))
    result = write_bsxm(imported.run.report)
    if result != _expected(oracle, case["name"]):
        problems.append("list")
    database = imported.database
    store(database, imported.run, imported.outcome, "Import")
    if write_bsxm(load_report(database.connection)) != result:
        problems.append("stored")
    database.undo()
    if write_bsxm(load_report(database.connection)) != before:
        problems.append("undo")
    database.close()
    return problems


CASES = _jsonl(IMPORTS / "cases.jsonl")


@pytest.mark.scythebill
def test_a_sheet_imports_the_same_from_each_kind_of_file(pack: Any, tmp_path: Path) -> None:
    lists = []
    for name in ("sheet_csv", "sheet_xlsx", "sheet_xls"):
        case = next(case for case in CASES if case["name"] == name)
        imported = run_case(pack, case, IMPORTS, tmp_path)
        assert imported.run is not None
        assert len(imported.run.imports) == 5
        lists.append(write_bsxm(imported.run.report))
        imported.database.close()
    assert lists[0] == lists[1] == lists[2]


@pytest.mark.scythebill
@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_imports_match_scythebill(pack: Any, tmp_path: Path, case: dict[str, Any]) -> None:
    assert check_case(pack, case, IMPORTS, ORACLE, tmp_path) == []


@pytest.mark.scythebill
def test_the_map_shapes_load_only_to_place_by_coordinates(
    pack: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = []
    read = type(pack).iter_map_features

    def counted(self: Any, layer: str) -> Any:
        layers.append(layer)
        return read(self, layer)

    monkeypatch.setattr(type(pack), "iter_map_features", counted)
    for name, loads in (
        ("csv_trip_report_new", 0),
        ("csv_freeform_new", 0),  # its text with coordinates is all recognized
        ("csv_freeform_unplaced", 0),  # its unknown text has no coordinates
        ("csv_coordinates", 2),
        ("csv_freeform_coordinates", 2),
    ):
        layers.clear()
        case = next(case for case in CASES if case["name"] == name)
        run_case(pack, case, IMPORTS, tmp_path).database.close()
        assert (name, len(layers)) == (name, loads)


@pytest.mark.scythebill
@pytest.mark.parametrize("name", ["trips_only_new", "trips_overwrite", "csv_edge_trips"])
def test_links_another_app_changes_during_an_import_are_kept(
    pack: Any, tmp_path: Path, name: str
) -> None:
    """Wingbeat can save photo links (``pipit.photo_links``) while an import is being reviewed."""
    case = next(case for case in CASES if case["name"] == name)
    imported = run_case(pack, case, IMPORTS, tmp_path)
    assert imported.run is not None and imported.outcome is not None
    database = imported.database
    with ListReader(database.path) as reader:
        before = reader.read()
        gone = {id(s) for s in imported.outcome.removed}
        kept = [s.id for s, loaded in zip(before.sightings, imported.run.original_sightings,
                                          strict=True) if id(loaded) not in gone]  # fmt: skip
        linked = next(s for s in before.sightings if s.id in kept and s.photos)
        visit = before.visits[0]
        uri = "file:///photos/new.jpg"
        saved = save_photo_links(database.path, before.info.id, [
            AddLink(SightingTarget(kept[0]), uri),
            RemoveLink(SightingTarget(linked.id), linked.photos[0].uri),
            AddLink(VisitTarget(visit.location_id, visit.date, visit.start_time), uri),
            AddLink(TripTarget(before.trips[0].id), uri),
        ])  # fmt: skip
        assert saved.not_found == ()
        changed = reader.read()
        store(database, imported.run, imported.outcome, "Import")
        after = reader.read()
        photos = {s.id: s.photos for s in after.sightings}
        for sighting in changed.sightings:
            if sighting.id in kept:
                assert photos[sighting.id] == sighting.photos
        assert uri in {photo.uri for photo in after.visits[0].photos}
        assert uri in {photo.uri for photo in after.trips[0].photos}
        assert database.undo() == "Import"
        assert reader.read() == changed
    database.close()


@pytest.mark.private
def test_real_list_imports(pack: Any, tmp_path: Path) -> None:
    """``PIPIT_PRIVATE_IMPORT``: a folder with cases.jsonl (made like the fixtures', with
    tools/oracle/my_data_from_list.py's file of Eric's list), and ImportOracle's output for
    them in ``out/``. Only the names of differing cases are reported."""
    folder = os.environ.get("PIPIT_PRIVATE_IMPORT")
    if not folder:
        pytest.skip("set PIPIT_PRIVATE_IMPORT to run")
    base = Path(folder)
    differing = {}
    for case in _jsonl(base / "cases.jsonl"):
        problems = check_case(pack, case, base, base / "out", tmp_path)
        if problems:
            differing[case["name"]] = problems
    assert differing == {}


@pytest.mark.scythebill
def test_rows_in_missing_taxonomies_are_saved_but_not_failed(pack: Any, tmp_path: Path) -> None:
    """``rowInMissingTaxonomy``: rows in a taxonomy the list doesn't have go with the failed
    rows (to import once it's added), in the file's order, but aren't counted as failed."""
    case = next(case for case in CASES if case["name"] == "csv_taxonomies_drop")
    imported = run_case(pack, case, IMPORTS, tmp_path)
    imported.database.close()
    assert imported.run is not None
    counts = imported.run.counts
    assert imported.run.missing_taxonomy_ids == ["WorldReptiles"]
    assert (counts.in_missing_taxonomies, counts.failed) == (2, 2)
    assert [(row[0], row[1]) for row in counts.failed_rows] == [
        ("test-mammals", "Asiatic Lion"), ("WorldReptiles", "Green Iguana"),
        ("clements", "Pinkish Warbler"), ("WorldReptiles", "Nile Crocodile")]  # fmt: skip


@pytest.mark.scythebill
def test_a_picked_species_takes_the_files_subspecies(pack: Any, tmp_path: Path) -> None:
    """Even with another Latin ending, as ``ImportResolveTaxaPanel.resolveSubspecies`` does."""
    case = next(case for case in _jsonl(IMPORTS / "cases.jsonl") if case["name"] == "new_list")
    run = _run_case(pack, case, IMPORTS, tmp_path).run
    assert run is not None
    clements, _avilist = pack.load_base_and_avilist()
    [gull] = [taxon for taxon in clements.walk() if taxon.common_name == "Lesser Black-backed Gull"]
    chosen = run.chosen_taxon(gull.id, TbdTaxon("Lesser Gull", None, "graellsi"))
    assert clements[chosen.ids[0]].name == "graellsii"
