"""The home areas dialog driven by the keyboard (offscreen): the suggestions, changing one,
adding, removing, going back to the suggestions, and the local distance."""

from __future__ import annotations

import json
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
from pipit.inference.settings import PREFERENCES_CLASS, HomeArea, YearMonth, save_settings
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
INFERENCE = Path(__file__).parents[1] / "fixtures" / "bsxm" / "inference.bsxm"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "homes.pipit"
    import_bsxm(INFERENCE, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    started.app.update_settings(distance_unit="mi")
    yield started
    _stop(started)


def saved(running: Running) -> Any:
    """What the list keeps for trip inference; None for nothing."""
    found = database_rows(running, "SELECT json FROM report_prefs")
    return None if not found or not found[0][0] else json.loads(found[0][0]).get(PREFERENCES_CLASS)


def shown(running: Running) -> list[tuple[Any, ...]]:
    return [(row["place"], row["start"], row["end"], row["suggested"])
            for row in running.homes.rows_model.rows()]  # fmt: skip


def open_dialog(running: Running) -> None:
    ctrl(running.window, "Key_5")
    wait_until(lambda: running.shell.property("currentKey") == "trips")
    ctrl(running.window, "Key_H")
    wait_focus(running, "homeAreaPlace0")


def retype(window: Any, text: str) -> None:
    ctrl(window, "Key_A")
    key(window, "Key_Backspace")
    type_text(window, text)


KING = {"locationId": "kingco", "start": "2014-08"}
SUGGESTED = [("King", "2014-07", "", True), ("San Francisco", "2009-03", "2014-06", True),
             ("California", "2008-03", "2009-02", True)]  # fmt: skip


def test_change_a_suggestion(running: Running) -> None:
    window = running.window
    homes = running.homes
    open_dialog(running)
    assert shown(running) == SUGGESTED
    assert not homes.canReset

    # Enter with nothing changed closes and saves nothing.
    key(window, "Key_Tab")
    wait_focus(running, "homeAreaStart0")
    key(window, "Key_Return")
    wait_focus(running, "tripList")
    assert saved(running) is None and running.app.undoLabel == ""

    # Up on the first one's start: a month later. It's the user's now, and saved alone.
    open_dialog(running)
    key(window, "Key_Tab")
    wait_focus(running, "homeAreaStart0")
    key(window, "Key_Up")
    wait_until(lambda: shown(running)[0] == ("King", "2014-08", "", False))
    ctrl(window, "Key_S")
    wait_focus(running, "tripList")
    assert saved(running) == {"homeAreas": [KING], "hiddenDates": []}
    # The month it left is suggested again, as in Scythebill.
    open_dialog(running)
    assert shown(running)[:2] == [("King", "2014-08", "", False),
                                  ("King", "2014-07", "2014-07", True)]  # fmt: skip


def own_king(running: Running) -> None:
    """King as the user's own home area, from 2014-08."""
    running.app.edits.apply("King", lambda c: save_settings(
        c, home_areas=[HomeArea("kingco", YearMonth(2014, 8), None, True)]))  # fmt: skip


def test_add_one(running: Running) -> None:
    window = running.window
    homes = running.homes
    own_king(running)
    # Insert adds one: its place by typing, and its months.
    open_dialog(running)
    rows = len(shown(running))
    key(window, "Key_Insert")
    wait_focus(running, f"homeAreaPlace{rows}")
    type_text(window, "norfolk")
    wait_until(lambda: homes.choices_model.rowCount() > 0)
    chosen = next(
        i for i, row in enumerate(homes.choices_model.rows()) if row["label"] == "Norfolk"
    )
    for _ in range(chosen):
        key(window, "Key_Down")
    key(window, "Key_Return")
    wait_until(lambda: shown(running)[rows][0] == "Norfolk")
    key(window, "Key_Tab")
    wait_focus(running, f"homeAreaStart{rows}")
    retype(window, "2006-01")
    key(window, "Key_Tab")
    wait_focus(running, f"homeAreaEnd{rows}")
    retype(window, "2005-12")
    key(window, "Key_Return")  # ends before it starts: refused, and says so
    wait_until(lambda: homes.problem.get("field") == "end")
    assert homes.problem["row"] == rows
    wait_focus(running, f"homeAreaEnd{rows}")
    retype(window, "2007-12")
    assert homes.problem == {}
    key(window, "Key_Return")
    wait_focus(running, "tripList")
    areas = saved(running)["homeAreas"]
    assert areas[0] == KING and len(areas) == 2
    assert (areas[1]["start"], areas[1]["end"]) == ("2006-01", "2007-12")

    # One undo step each.
    ctrl(window, "Key_Z")
    wait_until(lambda: saved(running)["homeAreas"] == [KING])
    ctrl(window, "Key_Z")
    wait_until(lambda: saved(running) is None)


def test_remove_and_reset(running: Running) -> None:
    window = running.window
    homes = running.homes
    own_king(running)
    # Tab to Remove, Enter: King's row goes, and the focus stays in the rows.
    open_dialog(running)
    for name in ("homeAreaStart0", "homeAreaEnd0", "removeHomeArea0"):
        key(window, "Key_Tab")
        wait_focus(running, name)
    key(window, "Key_Return")
    wait_until(lambda: shown(running)[0] == ("King", "2014-07", "2014-07", True))
    wait_focus(running, "homeAreaPlace0")
    key(window, "Key_Escape")  # and Esc saves nothing
    wait_focus(running, "tripList")
    assert saved(running)["homeAreas"] == [KING]

    # Back to the suggestions, by the button: shown at once, stored by Save.
    open_dialog(running)
    assert homes.canReset
    for _ in range(40):
        if running.window.activeFocusItem().objectName() == "resetHomeAreas":
            break
        key(window, "Key_Tab")
    wait_focus(running, "resetHomeAreas")
    key(window, "Key_Return")
    wait_until(lambda: shown(running) == SUGGESTED)
    assert saved(running)["homeAreas"] == [KING]
    ctrl(window, "Key_S")
    wait_until(lambda: saved(running) == {"homeAreas": [], "hiddenDates": []})


def test_the_row_with_the_focus_is_in_view(running: Running) -> None:
    """With more rows than fit, one added is scrolled to, and so is one gone back to."""
    from PySide6.QtCore import QPointF

    window = running.window
    open_dialog(running)
    for index in range(3, 9):
        key(window, "Key_Insert")
        wait_focus(running, f"homeAreaPlace{index}")

    def in_view() -> bool:
        field = window.activeFocusItem()
        view = field
        while view.property("contentY") is None:
            view = view.parentItem()
        top = field.mapToItem(view, QPointF(0, 0)).y()
        return bool(top >= 0 and top + field.height() <= view.height())

    wait_until(in_view)
    for _ in range(40):
        if window.activeFocusItem().objectName() == "homeAreaPlace0":
            break
        key(window, "Key_Backtab")
    wait_focus(running, "homeAreaPlace0")
    wait_until(in_view)
    key(window, "Key_Escape")
    wait_focus(running, "tripList")


def test_the_local_distance(running: Running) -> None:
    window = running.window
    homes = running.homes
    open_dialog(running)
    assert homes.miles
    assert homes.distances == ["15", "30", "60", "100", "125", "200", "300"]
    assert homes.distances[homes.distanceIndex] == "125"
    for _ in range(40):
        if running.window.activeFocusItem().objectName() == "localDistance":
            break
        key(window, "Key_Tab")
    wait_focus(running, "localDistance")
    key(window, "Key_Up")
    wait_until(lambda: homes.distances[homes.distanceIndex] == "100")
    ctrl(window, "Key_S")
    wait_until(lambda: saved(running) is not None)
    assert saved(running) == {"homeAreas": [], "dayTripKilometers": 160.934, "hiddenDates": []}
    assert running.app.undoLabel == "Change local distance"

    # In kilometers it's shown to the nearest one, among the usual choices.
    wait_focus(running, "tripList")
    running.app.update_settings(distance_unit="km")
    open_dialog(running)
    assert homes.distances == ["25", "50", "100", "150", "161", "200", "300", "500"]
    assert homes.distances[homes.distanceIndex] == "161"
    key(window, "Key_Escape")
    wait_focus(running, "tripList")


def test_a_read_only_list_is_not_changed(running: Running) -> None:
    assert running.homes.start()
    running.homes.setDistance(0)
    running.app.database.read_only = True
    try:
        assert not running.homes.save()
    finally:
        running.app.database.read_only = False
    assert saved(running) is None
