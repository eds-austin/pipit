"""A place's own checklist edited by keyboard in the Locations screen (offscreen): status
digits, Delete, adding by typing, Ctrl+S, undo; Esc twice discards; deleting a checklist."""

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
    focused,
    key,
    type_text,
    wait_focus,
)

from pipit.domain.locations import predefined_locations
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
CHECKLISTS = Path(__file__).parents[1] / "fixtures" / "bsxm" / "checklists.bsxm"
SIGHTINGS = Path(__file__).parents[1] / "fixtures" / "bsxm" / "checklist_sightings.bsxm"
ENTRIES = (
    "SELECT count(*) FROM checklist_entries e JOIN checklists c ON c.id = e.checklist_id "
    "WHERE c.location_xml_id = ?"
)


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "checklists.pipit"
    import_bsxm(CHECKLISTS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _entries(running: Running, place: str) -> int:
    return int(running.app.database.connection.execute(ENTRIES, (place,)).fetchone()[0])


def _choose(running: Running, place_name: str, xml_id: str) -> None:
    ctrl(running.window, "Key_F")
    wait_focus(running, "placeFilter")
    from PySide6.QtCore import Qt

    key(running.window, "Key_A", Qt.KeyboardModifier.ControlModifier)
    type_text(running.window, place_name)
    key(running.window, "Key_Return")
    wait_until(lambda: running.locations.details.get("xmlId") == xml_id)


def test_edit_a_checklist_by_keyboard(running: Running) -> None:
    window = running.window
    checklist = running.checklist
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    _choose(running, "bay area", "bayare")
    assert _entries(running, "bayare") == 152

    ctrl(window, "Key_L")
    wait_focus(running, "checklistRows")
    assert checklist.count == 152 and not checklist.dirty
    key(window, "Key_Down")
    key(window, "Key_6", text="6")  # Endemic
    assert checklist.rows_model.rows()[1]["status"] == "Endemic"
    key(window, "Key_Delete")
    assert checklist.count == 151
    type_text(window, "snowy egret")  # typing goes to the add field
    wait_focus(running, "checklistAdd")
    wait_until(lambda: checklist.matches_model.rowCount() > 0)
    key(window, "Key_Return")
    wait_until(lambda: checklist.count == 152)
    assert checklist.dirty
    ctrl(window, "Key_S")
    wait_until(lambda: not checklist.isOpen)
    assert database_rows(
        running,
        "SELECT count(*) FROM checklist_entries WHERE taxon_ids = 'spEgretthu'",
    ) == [(1,)]
    wait_focus(running, "placeTree")
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(
        running, "SELECT count(*) FROM checklist_entries WHERE taxon_ids = 'spEgretthu'"
    ) == [(0,)])  # fmt: skip

    # Esc once warns about unsaved changes, twice discards them.
    ctrl(window, "Key_L")
    wait_focus(running, "checklistRows")
    key(window, "Key_Delete")
    key(window, "Key_Escape")
    assert checklist.isOpen
    key(window, "Key_Escape")
    wait_until(lambda: not checklist.isOpen)
    assert _entries(running, "bayare") == 152


def test_delete_and_start_checklists(running: Running) -> None:
    window = running.window
    checklist = running.checklist
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    _choose(running, "point reyes", "poirey")
    ctrl(window, "Key_L")
    wait_focus(running, "checklistRows")
    assert checklist.exists
    checklist.deleteChecklist()  # what the dialog's Delete runs
    wait_until(lambda: not checklist.isOpen)
    assert _entries(running, "poirey") == 0
    assert not running.locations.details["hasChecklist"]
    ctrl(window, "Key_Z")
    wait_until(lambda: _entries(running, "poirey") == 1)

    # A place with no checklist asks how to start: Down to the last way (eBird, without an
    # eBird code here, is passed over), Enter starts an empty one; saving needs a species.
    _choose(running, "lake merritt", "lakmer")
    ctrl(window, "Key_L")
    wait_until(lambda: focused(running) in ("startFromSightings", "startFromText"))
    for _ in range(3):
        key(window, "Key_Down")
    wait_focus(running, "startEmpty")
    key(window, "Key_Return")
    wait_focus(running, "checklistAdd")
    assert not checklist.exists and checklist.count == 0
    assert not checklist.save()
    type_text(window, "mallard")
    wait_until(lambda: checklist.matches_model.rowCount() > 0)
    key(window, "Key_Return")
    wait_until(lambda: checklist.count == 1)
    ctrl(window, "Key_S")
    wait_until(lambda: _entries(running, "lakmer") == 1)


def test_start_a_checklist_from_your_sightings(qapp: object, pack: Any, built_pack: Path,
                                               tmp_path: Path) -> None:  # fmt: skip
    """Ctrl+L on a place without a checklist offers your sightings there first (with how many
    species); Enter opens the editor filled with them, unsaved; Ctrl+S saves it as Scythebill
    would (tests/storage/test_checklist_ops.py), and Ctrl+Z takes it back. Esc starts none."""
    path = tmp_path / "sightings.pipit"
    import_bsxm(SIGHTINGS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    running = _start(path, built_pack, tmp_path / "backups")
    try:
        window = running.window
        checklist = running.checklist
        ctrl(window, "Key_4")
        wait_focus(running, "placeTree")
        _choose(running, "bay area", "bayare")

        ctrl(window, "Key_L")
        wait_focus(running, "startFromSightings")
        key(window, "Key_Escape")
        wait_focus(running, "placeTree")
        assert not checklist.isOpen and _entries(running, "bayare") == 0

        ctrl(window, "Key_L")
        wait_focus(running, "startFromSightings")
        key(window, "Key_Return")
        wait_focus(running, "checklistRows")
        assert checklist.count == 5 and checklist.dirty and not checklist.exists
        statuses = {row["common"]: row["status"] for row in checklist.rows_model.rows()}
        assert statuses["Mallard"] == "Introduced"
        assert statuses["Great Egret"] == "Not established"
        assert statuses["Snowy Egret"] == "Provisionally introduced"
        assert "American Black Duck" not in statuses
        assert _entries(running, "bayare") == 0  # nothing stored yet
        ctrl(window, "Key_S")
        wait_until(lambda: not checklist.isOpen)
        assert _entries(running, "bayare") == 5
        assert running.locations.details["hasChecklist"]
        wait_focus(running, "placeTree")
        ctrl(window, "Key_Z")
        wait_until(lambda: _entries(running, "bayare") == 0)
    finally:
        _stop(running)


def test_start_a_checklist_from_text(running: Running) -> None:
    """Ctrl+L, From text: type, Ctrl+Enter finds the exact names, again tries alternate
    names ("Gray Jay"); Ctrl+S opens the editor with them, unsaved; Ctrl+S saves it, and
    Ctrl+Z takes it back. (The window shows AviList.)"""
    window = running.window
    checklist = running.checklist
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    _choose(running, "yaquina", "yaqbay")
    ctrl(window, "Key_L")
    wait_focus(running, "startFromSightings")
    key(window, "Key_Down")
    wait_focus(running, "startFromText")
    key(window, "Key_Return")
    wait_focus(running, "checklistText")
    assert checklist.textLimited  # Oregon's species only
    type_text(window, "Canada Geese 14, Gray Jay; Mew Gull")
    ctrl(window, "Key_Return")
    wait_until(lambda: checklist.textFound == 1)
    assert checklist.textTryingHarder
    from test_observers import item

    assert item(running, "checklistText").property("text") == " 14, Gray Jay; Mew Gull"
    ctrl(window, "Key_Return")  # Try harder: in AviList, "Mew Gull" is only Short-billed Gull's
    wait_until(lambda: checklist.textFound == 3)
    assert item(running, "checklistText").property("text") == " 14, ; "
    ctrl(window, "Key_S")
    wait_focus(running, "checklistRows")
    assert checklist.count == 3 and checklist.dirty and _entries(running, "yaqbay") == 0
    assert sorted(row["common"] for row in checklist.rows_model.rows()) == [
        "Canada Goose", "Canada Jay", "Short-billed Gull"]  # fmt: skip
    ctrl(window, "Key_S")
    wait_until(lambda: not checklist.isOpen)
    assert _entries(running, "yaqbay") == 3
    ctrl(window, "Key_Z")
    wait_until(lambda: _entries(running, "yaqbay") == 0)


def test_start_a_checklist_from_ebird(qapp: object, pack: Any, built_pack: Path,
                                      tmp_path: Path) -> None:  # fmt: skip
    """A hotspot's checklist from eBird's species there (no network: a fake eBird), kept
    to Oregon's species with their statuses."""
    import sqlite3

    from test_enter_screen import fake_ebird

    path = tmp_path / "checklists.pipit"
    import_bsxm(CHECKLISTS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE locations SET ebird_hotspot_id = 'L123' WHERE xml_id = 'yaqbay'")
    running = _start(path, built_pack, tmp_path / "backups")
    try:
        window = running.window
        checklist = running.checklist
        asked = fake_ebird(running, b'["cangoo", "gryjay", "ostric2"]')
        ctrl(window, "Key_4")
        wait_focus(running, "placeTree")
        _choose(running, "yaquina", "yaqbay")
        ctrl(window, "Key_L")
        wait_focus(running, "startFromSightings")
        key(window, "Key_Down")
        key(window, "Key_Down")
        wait_focus(running, "startFromEBird")
        key(window, "Key_Return")
        wait_focus(running, "checklistRows")
        assert asked == ["https://api.ebird.org/v2/product/spplist/L123"]
        assert sorted(row["common"] for row in checklist.rows_model.rows()) == [
            "Canada Goose", "Canada Jay"]  # the Ostrich isn't on Oregon's checklist  # fmt: skip
        ctrl(window, "Key_S")
        wait_until(lambda: _entries(running, "yaqbay") == 2)
    finally:
        _stop(running)
