"""Observers in the real window (offscreen): on Settings, turn them on for a list with
sightings, add one (refused while its abbreviation is taken), edit it, and undo; on Enter
sightings, Who by keyboard, and the day saved with it."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import (
    Running,
    _start,
    _stop,
    ctrl,
    database_rows,
    key,
    type_text,
    wait_focus,
)

from pipit.domain.locations import predefined_locations
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
VISITS = Path(__file__).parents[1] / "fixtures" / "bsxm" / "visits.bsxm"
USERS = "SELECT xml_id, name, abbreviation FROM users ORDER BY ord"


def item(running: Running, name: str) -> Any:
    """The item with this object name, anywhere in the window (dialogs included)."""
    pending = [running.window.contentItem()]
    while pending:
        current = pending.pop()
        if current.objectName() == name:
            return current
        pending.extend(current.childItems())
    raise AssertionError(f"no item {name!r}")


def press(running: Running, name: str) -> None:
    """Space on the button, as the keyboard presses it."""
    from PySide6.QtCore import Qt

    item(running, name).forceActiveFocus(Qt.FocusReason.TabFocusReason)
    key(running.window, "Key_Space", text=" ")


def replace_text(running: Running, text: str) -> None:
    from PySide6.QtCore import Qt

    key(running.window, "Key_A", Qt.KeyboardModifier.ControlModifier)
    type_text(running.window, text)


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "visits.pipit"
    import_bsxm(VISITS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_observers_on_add_edit_and_undo(running: Running) -> None:
    window = running.window
    settings = running.settings
    ctrl(window, "Key_Comma")
    wait_until(lambda: running.shell.property("currentKey") == "settings")
    assert settings.observerCount == 0 and settings.sightingCount == 22

    # Turn on: the abbreviation follows the name; the first observer saw every sighting.
    press(running, "turnOnObservers")
    wait_focus(running, "observerName")
    type_text(window, "Mara Quinn")
    assert item(running, "observerAbbreviation").property("text") == "MQ"
    assert item(running, "addToAllSightings").property("checked")
    key(window, "Key_Return")
    wait_until(lambda: settings.observerCount == 1)
    assert database_rows(running, USERS) == [("maqu", "Mara Quinn", "MQ")]
    assert database_rows(running, "SELECT count(*) FROM sighting_users")[0][0] == 22

    # Add: a taken abbreviation is refused until it's changed.
    press(running, "addObserver")
    wait_focus(running, "observerName")
    type_text(window, "Ann Lee")
    key(window, "Key_Tab")
    wait_focus(running, "observerAbbreviation")
    replace_text(running, "MQ")
    assert not item(running, "observerSave").property("enabled")
    key(window, "Key_Return")
    assert settings.observerCount == 1
    replace_text(running, "AnL")
    key(window, "Key_Return")
    wait_until(lambda: settings.observerCount == 2)
    assert database_rows(running, USERS)[1] == ("anle", "Ann Lee", "AnL")

    # Edit: a typed abbreviation stays when the name changes.
    press(running, "editObserver_anle")
    wait_focus(running, "observerName")
    replace_text(running, "Ann Leigh")
    assert item(running, "observerAbbreviation").property("text") == "AnL"
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, USERS)[1] == ("anle", "Ann Leigh", "AnL"))

    # One undo a step: the edit, the new observer, then turning them on.
    running.app.undo()
    wait_until(lambda: database_rows(running, USERS)[1] == ("anle", "Ann Lee", "AnL"))
    for count in (1, 0):
        running.app.undo()
        wait_until(lambda count=count: settings.observerCount == count)
    assert database_rows(running, "SELECT count(*) FROM sighting_users")[0][0] == 0


ENTRY = Path(__file__).parents[1] / "fixtures" / "bsxm" / "observers_entry.bsxm"


def test_who_on_the_enter_screen(qapp: object, pack: Any, built_pack: Path,
                                 tmp_path: Path) -> None:  # fmt: skip
    """Who starts as the observers last chosen (Ben); Alt+W adds Ann and Cy by typing and
    takes Ben out with Backspace; the day's new birds are theirs, and the next entry starts
    with them."""
    from pipit.storage.observer_ops import chosen_observers

    path = tmp_path / "entry.pipit"
    import_bsxm(ENTRY, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    running = _start(path, built_pack, tmp_path / "backups")
    try:
        window = running.window
        entry = running.entry
        ctrl(window, "Key_2")
        wait_focus(running, "dateField")
        assert entry.property("hasObservers")
        assert [w["xmlId"] for w in entry.property("who")] == ["ben"]

        alt = __import__("test_enter_screen").alt
        alt(window, "Key_W")
        wait_focus(running, "whoField")
        type_text(window, "an")
        wait_until(lambda: entry.who_model.rowCount() == 1)  # Ann Brook, not Ben
        key(window, "Key_Return")
        wait_until(lambda: [w["xmlId"] for w in entry.property("who")] == ["ann", "ben"])
        key(window, "Key_Backspace")  # the empty field: Ben, the last, goes
        wait_until(lambda: [w["xmlId"] for w in entry.property("who")] == ["ann"])
        type_text(window, "cy")
        wait_until(lambda: entry.who_model.rowCount() == 1)
        key(window, "Key_Return")
        wait_until(lambda: [w["xmlId"] for w in entry.property("who")] == ["ann", "cyd"])
        key(window, "Key_Tab")
        wait_focus(running, "speciesField")

        alt(window, "Key_1")
        wait_focus(running, "placeField_A")
        type_text(window, "point reyes")
        wait_until(lambda: entry.places_model.rowCount() > 0)
        key(window, "Key_Return")
        wait_focus(running, "speciesField")
        type_text(window, "mallard 2")
        wait_until(lambda: entry.matches.rowCount() > 0 or len(entry.session.rows) > 0)
        key(window, "Key_Return")
        wait_until(lambda: len(entry.session.rows) == 1)
        ctrl(window, "Key_Return")
        wait_until(lambda: entry.session is not None and not entry.session.rows)

        assert database_rows(
            running,
            "SELECT u.user_xml_id FROM sighting_users u JOIN sightings s ON s.id = u.sighting_id "
            "WHERE s.location_xml_id = 'poirey' ORDER BY u.ord",
        ) == [("ann",), ("cyd",)]
        assert chosen_observers(running.app.database.connection) == ["ann", "cyd"]
        assert [w["xmlId"] for w in entry.property("who")] == ["ann", "cyd"]  # the next entry
    finally:
        _stop(running)


DELETE = Path(__file__).parents[1] / "fixtures" / "bsxm" / "observers_delete.bsxm"


def test_delete_observers_and_turn_them_off(qapp: object, pack: Any, built_pack: Path,
                                            tmp_path: Path) -> None:  # fmt: skip
    """Deleting Cy (the only observer on three sightings) asks; Enter keeps the sightings
    without an observer. Deleting Ben asks again, and "Drop" deletes the one sighting only he
    saw. Turning observers off deletes Ann and every sighting's observers. One undo a step."""
    path = tmp_path / "delete.pipit"
    import_bsxm(DELETE, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    running = _start(path, built_pack, tmp_path / "backups")
    try:
        window = running.window
        settings = running.settings
        sightings = "SELECT count(*) FROM sightings"
        on_sightings = "SELECT count(*) FROM sighting_users"
        ctrl(window, "Key_Comma")
        wait_until(lambda: running.shell.property("currentKey") == "settings")
        total = database_rows(running, sightings)[0][0]
        assert settings.observerCount == 3

        # Cy: "Keep without observer" has the focus, so Enter keeps the sightings.
        press(running, "deleteObserver_cyd")
        wait_focus(running, "keepSightingsEmpty")
        text = item(running, "deleteObserverText").property("text")
        assert text.startswith("Cy Dunn is the only observer on 3 sightings.")
        key(window, "Key_Return")
        wait_until(lambda: settings.observerCount == 2)
        assert database_rows(running, sightings)[0][0] == total
        assert database_rows(running, on_sightings)[0][0] == 5

        # Ben: dropping the sighting only he saw.
        press(running, "deleteObserver_ben")
        wait_focus(running, "keepSightingsEmpty")
        text = item(running, "deleteObserverText").property("text")
        assert text.startswith("Ben Carter is on 2 sightings, and the only observer on 1 of them.")
        assert item(running, "confirmDeleteObserver").property("text") == "Drop 1 sighting"
        press(running, "confirmDeleteObserver")
        wait_until(lambda: settings.observerCount == 1)
        assert database_rows(running, sightings)[0][0] == total - 1
        assert database_rows(running, USERS) == [("ann", "Ann Brook", "AB")]

        # Off: everything about observers gone.
        press(running, "turnOffObservers")
        wait_focus(running, "confirmTurnOffObservers")
        key(window, "Key_Return")
        wait_until(lambda: settings.observerCount == 0)
        assert database_rows(running, on_sightings)[0][0] == 0
        assert item(running, "turnOnObservers").property("visible")

        for count in (1, 2, 3):
            running.app.undo()
            wait_until(lambda count=count: settings.observerCount == count)
        assert database_rows(running, sightings)[0][0] == total
        assert database_rows(running, on_sightings)[0][0] == 8
    finally:
        _stop(running)


def test_one_birds_observers_in_its_details(qapp: object, pack: Any, built_pack: Path,
                                            tmp_path: Path) -> None:  # fmt: skip
    """Who is Ben; Mallard ticked is his. In Mallard's details, "Seen by" adds Ann by
    typing and takes Ben out with Backspace; Esc goes back. Saved, Mallard is Ann's alone."""
    from PySide6.QtCore import Qt

    path = tmp_path / "entry.pipit"
    import_bsxm(ENTRY, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    running = _start(path, built_pack, tmp_path / "backups")
    try:
        window = running.window
        entry = running.entry
        alt = __import__("test_enter_screen").alt
        ctrl(window, "Key_2")
        wait_focus(running, "dateField")
        alt(window, "Key_1")
        wait_focus(running, "placeField_A")
        type_text(window, "point reyes")
        wait_until(lambda: entry.places_model.rowCount() > 0)
        key(window, "Key_Return")
        wait_focus(running, "speciesField")
        type_text(window, "mallard 2")
        wait_until(lambda: entry.matches.rowCount() > 0 or len(entry.session.rows) > 0)
        key(window, "Key_Return")
        wait_until(lambda: len(entry.session.rows) == 1)
        assert entry.session.rows[0].seen["A"].observers == ["ben"]

        key(window, "Key_Escape")
        key(window, "Key_Down")  # into the list, on Mallard
        wait_focus(running, "entryList")
        key(window, "Key_Return")
        wait_focus(running, "detailsCount")
        details = item(running, "detailsPanel")
        assert [o["xmlId"] for o in details.property("d")["observers"]] == ["ben"]

        item(running, "birdField").forceActiveFocus(Qt.FocusReason.TabFocusReason)
        type_text(window, "an")
        wait_until(lambda: entry.bird_who_model.rowCount() == 1)  # Ann Brook
        key(window, "Key_Return")
        wait_until(lambda: entry.session.rows[0].seen["A"].observers == ["ann", "ben"])
        key(window, "Key_Backspace")  # the empty field: Ben, the last, goes
        wait_until(lambda: entry.session.rows[0].seen["A"].observers == ["ann"])
        assert [w["xmlId"] for w in entry.property("who")] == ["ben"]  # Who is unchanged
        key(window, "Key_Escape")
        wait_focus(running, "entryList")

        ctrl(window, "Key_Return")
        wait_until(lambda: entry.session is not None and not entry.session.rows)
        assert database_rows(
            running,
            "SELECT u.user_xml_id FROM sighting_users u JOIN sightings s ON s.id = u.sighting_id "
            "WHERE s.location_xml_id = 'poirey' ORDER BY u.ord",
        ) == [("ann",)]
    finally:
        _stop(running)
