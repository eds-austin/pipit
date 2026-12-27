"""Importing eBird My Data from the window: the file into the trip report list (without its
observers), answering every question from the keyboard and the dialog's buttons — only the
new dates, a species for the name Pipit doesn't know, leave out duplicates — then the review,
Import, and Ctrl+Z to take it all back. What the import makes is checked against Scythebill
in tests/imports."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import (
    Running,
    _start,
    _stop,
    alt,
    ctrl,
    database_rows,
    key,
    type_text,
    wait_focus,
)

from pipit.domain.locations import predefined_locations
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "trips.pipit"
    import_bsxm(FIXTURES / "bsxm" / "trip_report.no_observers.bsxm", path,
                pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _dialog(running: Running) -> Any:
    from PySide6.QtCore import QObject

    return running.window.findChild(QObject, "importDialog")


def test_import_my_data(running: Running, tmp_path: Path) -> None:
    from PySide6.QtCore import QUrl

    imports = running.imports
    app = running.app
    before = app.sightingCount
    wait_until(lambda: app.taxaReady, timeout=60)
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "my_data.csv")))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "dates", timeout=60)
    assert imports.details["new"] == 9
    key(running.window, "Key_Return")  # "Only new dates" has the focus
    wait_until(lambda: imports.stage == "names", timeout=60)
    assert imports.currentName["common"] == "Pinkish Warbler"
    type_text(running.window, "pink-headed warb")
    wait_until(lambda: imports.matches.rowCount() > 0)
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "review", timeout=60)
    details = imports.details
    assert details["added"] == 26
    assert details["failed"] == 0
    assert details["spuhsDropped"] == 2
    assert details["newPlaces"] == 11  # 8 of the file's own, and 3 built-in counties first used
    assert "Madrona Marsh Preserve, Los Angeles, California, United States" in details["places"]
    assert details["updatedPlaces"] == 1  # Muir Woods gets coordinates and a hotspot
    key(running.window, "Key_Return")  # Import
    wait_until(lambda: imports.stage == "done", timeout=60)
    assert not _dialog(running).property("visible")
    wait_until(lambda: app.sightingCount == before + 26)
    assert app.undoLabel == "Import my_data.csv"
    assert list((tmp_path / "backups").rglob("pre-import-*.zip"))
    ctrl(running.window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)


def test_cancel_and_refusal(running: Running, tmp_path: Path) -> None:
    from PySide6.QtCore import QUrl

    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "my_data.csv")))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "dates", timeout=60)
    # The keys that lead to another screen are off, so Esc still reaches the dialog (#113).
    screen = running.shell.currentKey
    for name in ("Key_3", "Key_N", "Key_K"):
        ctrl(running.window, name)
        assert running.shell.currentKey == screen
    key(running.window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")
    assert app.sightingCount == before
    bad = tmp_path / "bad.csv"
    bad.write_text("Submission ID,Common Name,Checklist Comments\nS1,Mallard,\n", encoding="utf-8")
    imports.start(QUrl.fromLocalFile(str(bad)))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "failed", timeout=60)
    assert "Date" in imports.error
    key(running.window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")


def test_import_record_format(running: Running) -> None:
    """The trip list's own Save for eBird file, imported back: every date is in the list
    already (Import anyway), and nearly every sighting (Leave them out). There is no "only
    new dates?" for this format: Scythebill imports every date anyway."""
    from PySide6.QtCore import QUrl

    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "trip_report.ebird.csv")))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "allDates", timeout=60)
    key(running.window, "Key_Return")  # Import anyway
    wait_until(lambda: imports.stage == "duplicates", timeout=60)
    # The window counts in AviList: as Scythebill does (record_export_back_avilist)
    assert imports.details["duplicates"] == 77
    key(running.window, "Key_Return")  # Leave them out
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert imports.details["added"] == 6
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + 6)


def test_sp_from_an_import_go_to_resolve_splits(running: Running) -> None:
    """An old name, “Bean Goose”, is in part Taiga and in part Tundra Bean Goose, and both are
    on the Czech checklist: imported there, it's a sp. of the two. After the import, Resolve
    splits opens with it (``ImportController``), beside any sp. still to resolve from before;
    undoing the import takes away only its own."""
    from PySide6.QtCore import QUrl

    imports = running.imports
    upgrade = running.upgrade
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    earlier = "spAnser1alb,spAnser1ery"  # left from an upgrade, say
    app.edits.apply("Keep sp. to resolve", lambda c: c.execute(
        "INSERT INTO sps_to_resolve(taxon_ids) VALUES (?)", (earlier,)))  # fmt: skip
    pending = "SELECT taxon_ids FROM sps_to_resolve ORDER BY taxon_ids"
    before = app.sightingCount
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "ebird_record_bean_goose.csv")))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert imports.details["spToResolve"] == 1
    key(running.window, "Key_Return")  # Import
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + 1)
    wait_until(lambda: running.shell.currentKey == "taxonomies")
    wait_until(lambda: upgrade.pendingSightings == 1)
    [group] = upgrade.groups.rows()
    assert group["common"] == "Tundra/Taiga Bean Goose"
    wait_focus(running, "resolveGroups")
    assert len(database_rows(running, pending)) == 2
    assert (earlier,) in database_rows(running, pending)
    assert app.undoLabel == "Import ebird_record_bean_goose.csv"  # one undo step for both
    ctrl(running.window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)
    assert database_rows(running, pending) == [(earlier,)]


def test_import_life_list(running: Running) -> None:
    """A life list: no question about dates (it isn't a mass export), straight to the name
    Pipit doesn't know, left out with Ctrl+L, then the review."""
    from PySide6.QtCore import QUrl

    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "life_list.csv")))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "names", timeout=60)
    ctrl(running.window, "Key_L")
    wait_until(lambda: imports.stage in ("duplicates", "review"), timeout=60)
    if imports.stage == "duplicates":
        key(running.window, "Key_Return")  # Leave them out
        wait_until(lambda: imports.stage == "review", timeout=60)
    assert imports.details["failed"] == 1
    added = imports.details["added"]
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + added)


def test_import_scythebill_csv(running: Running) -> None:
    """Scythebill CSV with a name Pipit doesn't know (left out), an unnamed trip and a place
    it can't make (rows Scythebill doesn't import either): three rows not imported."""
    from PySide6.QtCore import QUrl

    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "scythebill.csv")))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "names", timeout=60)
    assert imports.formatName == "Scythebill CSV"
    ctrl(running.window, "Key_L")
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert imports.details["failed"] == 2  # a trip's undated row imports (2ccefe950)
    added = imports.details["added"]
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + added)


def test_handwritten_locations(running: Running) -> None:
    """Scythebill CSV with places only as handwritten text: placed and imported."""
    from PySide6.QtCore import QUrl

    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "freeform.scythebill.csv")))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "review", timeout=60)
    added = imports.details["added"]
    assert added > 20
    # Three spellings of it, one place
    assert "Madrona Marsh, Los Angeles, California, United States" in imports.details["places"]
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + added)


def test_alt_left_goes_back_a_name(mammals: Running) -> None:
    """Not to the screen before, which is what it does without the dialog."""
    from PySide6.QtCore import QUrl

    imports = mammals.imports
    wait_until(lambda: mammals.app.taxaReady, timeout=60)
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "taxonomies.scythebill.csv")))
    _dialog(mammals).show()
    wait_until(lambda: imports.stage == "taxonomies", timeout=60)
    imports.answerTaxonomies("skip")
    wait_until(lambda: imports.stage == "names", timeout=60)
    ctrl(mammals.window, "Key_L")
    assert imports.nameIndex == 1
    alt(mammals.window, "Key_Left")
    assert imports.nameIndex == 0
    key(mammals.window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")


def test_unplaced_locations(running: Running) -> None:  # noqa: PLR0915
    """Handwritten locations Pipit can't place, from the keyboard: a new one inside a place
    searched for, the same one chosen again, Back and forward, a suggested parent taken with
    Enter, a renamed one; then stored as one undo step."""
    from PySide6.QtCore import QUrl

    window, imports, app = running.window, running.imports, running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    places = database_rows(running, "SELECT count(*) FROM locations")
    imports.start(
        QUrl.fromLocalFile(str(FIXTURES / "imports" / "freeform_unplaced.scythebill.csv"))
    )
    _dialog(running).show()
    wait_until(lambda: imports.stage == "places", timeout=60)
    assert (imports.placeIndex, imports.placeCount) == (0, 5)
    assert imports.currentPlace["text"] == "Back garden"
    assert imports.currentPlace["dates"] == [{"date": "2020-01-01", "species": "Mallard"}]
    # Without what it's inside, there's no going on
    wait_focus(running, "importPlaceField")
    key(window, "Key_Return")
    assert imports.placeIndex == 0
    type_text(window, "peru")
    key(window, "Key_Return")  # picks it
    assert (imports.placeIndex, imports.currentPlace["parent"]) == (0, "Peru")
    key(window, "Key_Return")  # Next
    assert imports.currentPlace["text"] == "Lake shore, Aus."

    alt(window, "Key_E")
    wait_focus(running, "importPlaceField")
    ctrl(window, "Key_A")
    type_text(window, "back garden")
    key(window, "Key_Return")
    assert imports.currentPlace["chosen"] == "Back garden · Peru"
    alt(window, "Key_Left")
    assert imports.placeIndex == 0
    assert (imports.currentPlace["existing"], imports.currentPlace["parent"]) == (False, "Peru")
    wait_focus(running, "importPlaceName")
    key(window, "Key_Return")
    alt(window, "Key_E")
    wait_focus(running, "importPlaceField")
    ctrl(window, "Key_A")
    type_text(window, "back garden")
    key(window, "Key_Return")
    key(window, "Key_Return")

    assert imports.currentPlace["text"] == "Central Park, England"
    assert imports.currentPlace["sightings"] == 6
    wait_focus(running, "importPlaceName")
    assert imports.currentPlace["parent"] == "England · United Kingdom"
    key(window, "Key_Return")
    assert imports.currentPlace["text"] == "Parking lot"
    wait_focus(running, "importPlaceName")
    ctrl(window, "Key_A")
    type_text(window, "big lot")
    key(window, "Key_Return")
    assert imports.currentPlace["text"] == "Motel"
    wait_focus(running, "importPlaceField")
    type_text(window, "costa rica")
    key(window, "Key_Return")
    key(window, "Key_Return")  # OK, the last

    wait_until(lambda: imports.stage == "review", timeout=60)
    assert (imports.details["added"], imports.details["failed"]) == (14, 0)
    new = {
        "Back garden, Peru",
        "Central Park, England",
        "big lot, United States",
        "Motel, Costa Rica",
    }
    assert new <= set(imports.details["places"])
    key(window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + 14)
    ctrl(window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)
    assert database_rows(running, "SELECT count(*) FROM locations") == places


def _shot(running: Running, name: str) -> None:
    """A screenshot, for checking the look by eye (``PIPIT_SHOTS``: the folder)."""
    folder = os.environ.get("PIPIT_SHOTS")
    if folder:
        running.window.grabWindow().save(str(Path(folder) / f"{name}.png"))


def _shown(running: Running, name: str) -> str:
    """The text of a label on the page, "" if it's hidden."""
    from PySide6.QtCore import QObject

    label = _dialog(running).findChild(QObject, name)
    return str(label.property("text")) if label.property("visible") else ""


def test_unplaced_locations_with_coordinates(running: Running, tmp_path: Path) -> None:
    """From the keyboard: a parent suggested from the coordinates taken with Enter, then that
    new location found from the next page, with its distance; without coordinates, neither."""
    from PySide6.QtCore import QUrl

    window, imports, app = running.window, running.imports, running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    source = tmp_path / "aus.csv"
    source.write_text(
        "Common,Genus,Species,Date,Location,Latitude,Longitude\n"
        'Mallard,Anas,platyrhynchos,2020-01-01,"Lake shore, Aus.",-33.87,151.2\n'
        'Gadwall,Mareca,strepera,2021-03-01,"Hide, Aus.",-33.88,151.2\n'
        "Mallard,Anas,platyrhynchos,2022-06-01,Back garden,,\n",
        encoding="utf-8",
    )
    imports.start(QUrl.fromLocalFile(str(source)))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "places", timeout=60)
    assert (imports.placeCount, imports.currentPlace["text"]) == (3, "Lake shore, Aus.")
    assert _shown(running, "importPlaceCoordinates") == "Coordinates in the file: -33.87, 151.2"
    alt(window, "Key_N")
    wait_focus(running, "importPlaceName")
    assert imports.currentPlace["parent"] == "New South Wales · Australia"
    _shot(running, "place-new-with-coordinates")
    ctrl(window, "Key_A")
    type_text(window, "reserve")
    key(window, "Key_Return")

    assert imports.currentPlace["text"] == "Hide, Aus."
    alt(window, "Key_E")
    wait_focus(running, "importPlaceField")
    ctrl(window, "Key_A")
    type_text(window, "reserve")
    _shot(running, "place-search-with-distances")
    key(window, "Key_Return")
    assert imports.currentPlace["chosen"].startswith("reserve")
    assert _shown(running, "importPlaceDistance") == "1.1 km from the coordinates in the file"
    _shot(running, "place-existing-with-distance")
    key(window, "Key_Return")

    assert imports.currentPlace["text"] == "Back garden"
    assert _shown(running, "importPlaceCoordinates") == ""
    wait_focus(running, "importPlaceField")
    _shot(running, "place-without-coordinates")
    type_text(window, "peru")
    key(window, "Key_Return")
    key(window, "Key_Return")
    wait_until(lambda: imports.stage == "review", timeout=60)
    key(window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    stored = database_rows(running, "SELECT latitude, longitude FROM locations "
                                    "WHERE name = 'reserve'")  # fmt: skip
    assert stored == [("-33.8700000", "151.2000000")]


def test_an_unplaced_location_without_a_name(running: Running) -> None:
    """The nearest locations are offered. No file Pipit reads leaves a location without a
    name yet, so these pages are made up."""
    from PySide6.QtCore import QObject, QUrl

    from pipit.domain.values import LatLong
    from pipit.imports.unplaced import UnplacedLocations

    window, imports, app = running.window, running.imports, running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    imports.start(
        QUrl.fromLocalFile(str(FIXTURES / "imports" / "freeform_unplaced.scythebill.csv"))
    )
    _dialog(running).show()
    wait_until(lambda: imports.stage == "places", timeout=60)
    run = imports._run
    garden, second, third, *_ = run.unplaced
    inside = next(place for place in run.places.walk() if place.name == "Île-de-France")
    imports._ask_places(UnplacedLocations(run.place_builder, [
        replace(garden, lat_long=LatLong.parse("48.8635", "2.327"), preferred_parent=inside),
        replace(second, name="", original_text="", lat_long=LatLong.parse("48.9635", "2.327")),
        replace(third, name="", original_text="", lat_long=LatLong.parse("48.8735", "2.327"),
                preferred_parent=None),
    ]))  # fmt: skip
    wait_focus(running, "importPlaceName")
    key(window, "Key_Return")
    # 11 km from the garden: a new one, unless the user says it's there already
    assert (imports.placeIndex, imports.currentPlace["existing"]) == (1, False)
    _shot(running, "place-no-name-new")
    alt(window, "Key_E")
    wait_focus(running, "importPlaceField")
    wait_until(lambda: imports.placeMatches.rowCount() == 1)
    _shot(running, "place-no-name-nearest")
    alt(window, "Key_N")  # closes the list: Enter doesn't pick a parent from it
    assert imports.placeMatches.rowCount() == 0
    key(window, "Key_Return")
    assert (imports.placeIndex, imports.currentPlace["parent"]) == (1, "")
    alt(window, "Key_E")
    wait_until(lambda: imports.placeMatches.rowCount() == 1)
    key(window, "Key_Return")  # picks it from the open list
    assert (imports.placeIndex, imports.currentPlace["distance"]) == (1, "11.1 km")
    key(window, "Key_Return")
    # 1.1 km from it: chosen already, and Enter goes on
    assert (imports.placeIndex, imports.currentPlace["existing"]) == (2, True)
    assert imports.currentPlace["chosen"].startswith("Back garden · Île-de-France")
    wait_focus(running, "importPlaceField")
    _shot(running, "place-no-name-close")
    alt(window, "Key_E")  # the others near it, with the choice kept until another is picked
    wait_until(lambda: imports.placeMatches.rowCount() == 1)
    assert imports.currentPlace["chosen"] != ""
    _shot(running, "place-no-name-close-nearest")
    key(window, "Key_Return")  # picks from the list
    assert imports.placeIndex == 2
    ctrl(window, "Key_A")
    key(window, "Key_Backspace")
    wait_until(lambda: imports.placeMatches.rowCount() == 1)
    assert imports.currentPlace["chosen"] == ""
    wait_until(lambda: bool(_dialog(running).findChild(QObject, "importPlaceField")
                            .property("open")))  # fmt: skip
    key(window, "Key_Return")  # picks it again
    assert imports.currentPlace["chosen"].startswith("Back garden")
    key(window, "Key_Return")
    wait_until(lambda: imports.stage != "places")


def test_cancelling_at_an_unplaced_location_changes_nothing(running: Running) -> None:
    from PySide6.QtCore import QUrl

    imports, app = running.imports, running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    places = database_rows(running, "SELECT count(*) FROM locations")
    before = app.sightingCount
    imports.start(
        QUrl.fromLocalFile(str(FIXTURES / "imports" / "freeform_unplaced.scythebill.csv"))
    )
    _dialog(running).show()
    wait_until(lambda: imports.stage == "places", timeout=60)
    wait_focus(running, "importPlaceField")
    type_text(running.window, "peru")
    key(running.window, "Key_Return")
    key(running.window, "Key_Return")
    assert imports.placeIndex == 1
    key(running.window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")
    assert app.sightingCount == before
    assert database_rows(running, "SELECT count(*) FROM locations") == places


def test_import_checklist_download(running: Running) -> None:
    """A checklist downloaded from eBird: refused while eBird access is off (Pipit can't tell
    where it is), imported once it's on (eBird answering from recordings)."""
    from PySide6.QtCore import QUrl

    sys.path.insert(0, str(Path(__file__).parents[1] / "imports"))
    from test_my_data_against_scythebill import recorded_api

    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    checklist = QUrl.fromLocalFile(str(FIXTURES / "imports" / "checklists" / "S1004.csv"))
    imports.start(checklist)
    _dialog(running).show()
    wait_until(lambda: imports.stage == "failed", timeout=60)
    assert "eBird access" in imports.error
    key(running.window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")

    app.update_settings(ebird_online=True)
    imports._make_api = lambda: recorded_api(FIXTURES / "imports" / "ebird_api")
    imports.start(checklist)
    _dialog(running).show()
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert imports.formatName == "eBird checklist"
    assert imports.details["added"] == 2
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + 2)


def _item(running: Running, name: str) -> Any:
    """A screen's item by object name (screens load in Loaders: walk the visual tree)."""
    stack = [running.window.contentItem()]
    while stack:
        item = stack.pop()
        if item.objectName() == name:
            return item
        stack.extend(item.childItems())
    return None


def test_settings_turns_ebird_on(running: Running) -> None:
    running.shell.go("settings")
    wait_until(lambda: _item(running, "ebirdOnline") is not None)
    switch = _item(running, "ebirdOnline")
    assert not switch.property("checked")
    switch.setProperty("checked", True)
    switch.toggled.emit()
    wait_until(lambda: running.app.settings.ebird_online)
    assert _item(running, "ebirdKey") is not None


@pytest.fixture
def mammals(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    """A list with birds and its own taxonomy, test-mammals."""
    path = tmp_path / "mammals.pipit"
    import_bsxm(FIXTURES / "bsxm" / "visits_mammals.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_import_several_taxonomies(mammals: Running, tmp_path: Path) -> None:
    """A Scythebill CSV naming each row's taxonomy: names to resolve in each, searched in
    their own taxonomy, sightings counted by taxonomy, and rows in a
    taxonomy the list doesn't have left out but saved with the rows not imported (checked
    against Scythebill in tests/imports: csv_taxonomies_drop)."""
    from PySide6.QtCore import QObject, QUrl

    running = mammals
    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    source = tmp_path / "taxonomies.scythebill.csv"  # rows not imported are saved beside it
    source.write_bytes((FIXTURES / "imports" / source.name).read_bytes())
    imports.start(QUrl.fromLocalFile(str(source)))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "taxonomies", timeout=60)
    assert imports.details["names"] == ["Reptiles of the World"]
    imports.answerTaxonomies("skip")  # Import without them
    wait_until(lambda: imports.stage == "names", timeout=60)
    # In the order Scythebill asks (csv_taxonomies_avilist.json)
    assert imports.currentName["common"] == "Snow Leopard"
    badge = running.window.findChild(QObject, "importNameTaxonomy")
    assert badge.property("visible") and badge.property("text") == "Test Mammals"
    type_text(running.window, "tiger")
    wait_until(lambda: imports.matches.rowCount() > 0)
    key(running.window, "Key_Return")
    wait_until(lambda: imports.currentName.get("common") == "Asiatic Lion")
    type_text(running.window, "jaguar")  # only the list's mammals have it
    wait_until(lambda: imports.matches.rowCount() > 0)
    key(running.window, "Key_Return")
    wait_until(lambda: imports.currentName.get("common") == "Pinkish Warbler")
    assert imports.currentName["taxonomy"] == "eBird/Clements"
    assert badge.property("text") == "eBird/Clements"
    ctrl(running.window, "Key_L")  # left out
    wait_until(lambda: imports.stage == "duplicates", timeout=60)
    imports.answerDuplicates("drop")
    wait_until(lambda: imports.stage == "review", timeout=60)
    details = imports.details
    assert (details["failed"], details["inMissingTaxonomies"]) == (1, 2)
    assert details["missingTaxonomies"] == "WorldReptiles"
    by_taxonomy = {entry["name"]: entry["count"] for entry in details["byTaxonomy"]}
    assert list(by_taxonomy) == ["AviList", "Test Mammals"]  # birds in the taxonomy shown
    assert sum(by_taxonomy.values()) == details["added"]
    assert running.window.findChild(QObject, "importMissingTaxonomies").property("visible")
    assert running.window.findChild(QObject, "importSaveFailed").property("visible")
    rows = Path(imports.saveFailedRows()).read_text(encoding="utf-8").splitlines()
    assert rows[0].startswith("Taxonomy,") and len(rows) == 4  # the header, 3 rows
    added = details["added"]
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + added)
    ctrl(running.window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)


def test_download_the_world_taxonomies_a_file_needs(mammals: Running, tmp_path: Path) -> None:
    """A Scythebill CSV naming world taxonomies the list doesn't have: Pipit offers to
    download them first (``MissingTaxonomyDownloads``). Mammals arrive and their rows import;
    reptiles can't be downloaded, so theirs are left out. The taxonomy is its own undo step,
    before the import's."""
    from PySide6.QtCore import QUrl

    from pipit_taxonomy.taxa.downloads import DownloadError

    running = mammals
    imports = running.imports
    app = running.app
    fetched: list[str] = []
    mammals_btxm = (FIXTURES / "btxm" / "test-mammals.btxm").read_text(encoding="utf-8")

    def transport(url: str, timeout: float) -> bytes:
        fetched.append(url.rsplit("/", 1)[1])
        if url.endswith("/mammal-watching.btxm"):
            return mammals_btxm.replace('id="test-mammals" name="Test Mammals"',
                                        'id="mammal-watching" name="Mammals of the World"',
                                        1).encode()  # fmt: skip
        raise DownloadError("not found")

    imports.transport = transport
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    source = tmp_path / "world.scythebill.csv"
    text = (FIXTURES / "imports" / "taxonomies.scythebill.csv").read_text(encoding="utf-8")
    source.write_text(text.replace("test-mammals,", "mammal-watching,"), encoding="utf-8")
    imports.start(QUrl.fromLocalFile(str(source)))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "taxonomies", timeout=60)
    assert imports.details["names"] == ["Mammals of the World", "Reptiles of the World"]
    key(running.window, "Key_Return")  # Download has the focus
    wait_until(lambda: imports.stage == "names", timeout=60)
    assert fetched == ["mammal-watching.btxm", "WorldReptiles.btxm"]
    while imports.stage == "names":  # the names Pipit doesn't know: left out
        ctrl(running.window, "Key_L")
    wait_until(lambda: imports.stage in ("duplicates", "review"), timeout=60)
    if imports.stage == "duplicates":
        imports.answerDuplicates("drop")
    wait_until(lambda: imports.stage == "review", timeout=60)
    details = imports.details
    assert (details["inMissingTaxonomies"], details["missingTaxonomies"]) == (2, "WorldReptiles")
    assert [entry["name"] for entry in details["byTaxonomy"]] == ["AviList", "Mammals of the World"]
    added = details["added"]
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + added)
    assert app.undoLabel == "Import world.scythebill.csv"
    ctrl(running.window, "Key_Z")
    wait_until(lambda: app.undoLabel == "Add Mammals of the World")
    ctrl(running.window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)


@pytest.fixture
def observed(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    """The trip list with its observers (Eric W, Ann Bell, Cy)."""
    path = tmp_path / "observed.pipit"
    import_bsxm(FIXTURES / "bsxm" / "trip_report.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _observers(running: Running) -> list[str]:
    from pipit.storage.observer_ops import observers

    database = running.app.database
    return [observer.xml_id for observer in observers(database.connection)]


def test_choose_observers_by_keyboard(observed: Running) -> None:
    """A file without observers, into a list with them: who saw them (an observer typed,
    a new one added), then the sightings the list has with other observers, merged."""
    from PySide6.QtCore import QObject, QUrl

    running = observed
    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    imports.start(QUrl.fromLocalFile(
        str(FIXTURES / "imports" / "trip_report.no_observers.scythebill.csv")))  # fmt: skip
    _dialog(running).show()
    wait_until(lambda: imports.stage == "observers", timeout=60)
    wait_focus(running, "importWhoField")
    for chip in list(imports.chosenObservers):
        imports.removeObserver(chip["xmlId"])
    assert not _item(running, "importChooseObservers").property("enabled")
    type_text(running.window, "ann")
    wait_until(lambda: imports.observerMatches.rowCount() == 1)
    key(running.window, "Key_Return")
    wait_until(lambda: [c["xmlId"] for c in imports.chosenObservers] == ["ab"])
    name = running.window.findChild(QObject, "importNewObserverName")
    name.forceActiveFocus()
    type_text(running.window, "Ann Bell")  # taken: a name may repeat, its abbreviation can't
    assert running.window.findChild(QObject, "importNewObserverAbbreviation").property(
        "text") == "AnB"  # fmt: skip
    for _ in "Ann Bell":
        key(running.window, "Key_Backspace")
    type_text(running.window, "Pat Lee")
    key(running.window, "Key_Return")  # adds them, back to the chips
    wait_until(lambda: [c["label"] for c in imports.chosenObservers] == ["Ann Bell", "Pat Lee"])
    wait_focus(running, "importWhoField")
    key(running.window, "Key_Return")  # Continue
    wait_until(lambda: imports.stage == "observersDiffer", timeout=60)
    key(running.window, "Key_Return")  # Merge observers
    wait_until(lambda: imports.stage == "review", timeout=60)
    change = imports.details["added"] - imports.details["removed"]
    assert imports.details["removed"] > 0
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    assert _observers(running) == ["ew", "ab", "cy", "pale"]
    assert app.sightingCount == before + change
    ctrl(running.window, "Key_Z")
    wait_until(lambda: _observers(running) == ["ew", "ab", "cy"])
    assert app.sightingCount == before


def test_observers_from_the_file(running: Running) -> None:
    """A file with observers, into a list without: the list gets them (with IDs of its
    own, as Scythebill gives them); its own sightings
    (without observers) are kept and these left out (as many as Scythebill leaves out in
    AviList: tests/fixtures/oracle/imports/csv_observed_trips_avilist)."""
    from PySide6.QtCore import QUrl

    imports = running.imports
    app = running.app
    wait_until(lambda: app.taxaReady, timeout=60)
    before = app.sightingCount
    imports.start(QUrl.fromLocalFile(str(FIXTURES / "imports" / "trip_report.scythebill.csv")))
    _dialog(running).show()
    wait_until(lambda: imports.stage == "observersDiffer", timeout=60)
    _item(running, "importPreferExisting").clicked.emit()
    wait_until(lambda: imports.stage == "review", timeout=60)
    oracle = FIXTURES / "oracle" / "imports" / "csv_observed_trips_avilist.json"
    added = json.loads(oracle.read_text())["added"]
    assert imports.details["added"] == added
    key(running.window, "Key_Return")
    wait_until(lambda: imports.stage == "done", timeout=60)
    assert _observers(running) == ["erw", "anbe", "cy"]
    assert app.sightingCount == before + added
    ctrl(running.window, "Key_Z")
    wait_until(lambda: _observers(running) == [])
