"""Home in the real window (offscreen): figures are real queries (the life list equals the
Reports screen's empty query; saved reports in their saved order, one Scythebill can run
and Pipit can't marked as such), Enter opens a figure in Reports, and a recent visit opens
in Enter Sightings."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import Running, _start, _stop, ctrl, key, wait_focus

from pipit.domain.locations import predefined_locations
from pipit.query import stored
from pipit.storage.lists import import_bsxm
from pipit.storage.stored_query_ops import stored_queries

pytestmark = [pytest.mark.ui]
FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "home.pipit"
    import_bsxm(FIXTURES / "bsxm" / "stored_queries.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _species(totals: str) -> str:
    """The species figure of Scythebill's totals line ("Total species: 1,234 (…)")."""
    return totals.removeprefix("Total species: ").split(" ")[0]


def test_home(running: Running) -> None:
    window = running.window
    home = running.home
    reports = running.reports
    ctrl(window, "Key_1")
    wait_until(lambda: running.shell.currentKey == "home")
    saved = [q for q in stored_queries(running.app.database.connection)
             if q.type == stored.REPORTS]  # fmt: skip
    wait_until(lambda: home.cards_model.rowCount() == 2 + len(saved))
    cards = home.cards_model.rows()
    assert [card["label"] for card in cards[2:]] == [query.name for query in saved]
    assert next(c for c in cards if c["label"] == "Broken")["value"] == "—"

    # The life list is the Reports screen's whole list.
    reports.resetQuery()
    reports.run_now()
    assert _species(reports.totals) == cards[0]["value"]
    assert home.visits_model.rowCount() > 0
    assert home.backup  # opening the list made today's backup

    # Enter on the third figure (the first saved report) opens it in Reports.
    wait_focus(running, "homeCards")
    key(window, "Key_Right")
    key(window, "Key_Right")
    key(window, "Key_Return")
    wait_until(lambda: running.shell.currentKey == "reports")
    assert reports.currentSaved == saved[0].name
    reports.run_now()
    assert _species(reports.totals) == cards[2]["value"]

    # Ctrl+R on Home, then Enter: the newest visit opens in Enter Sightings.
    ctrl(window, "Key_1")
    wait_until(lambda: running.shell.currentKey == "home")
    ctrl(window, "Key_R")
    wait_focus(running, "homeVisits")
    key(window, "Key_Return")
    wait_until(lambda: running.shell.currentKey == "enter")


def _labels(running: Running) -> list[str]:
    return [card["label"] for card in running.home.cards_model.rows()[2:]]


def test_taking_a_report_off_home(running: Running) -> None:
    """In Reports, H on a saved report takes it off Home ("Not on Home" says so) and H again
    puts it back; renaming keeps it off; each is one undo. The list's file doesn't change."""
    from PySide6.QtCore import QObject

    window = running.window
    reports = running.reports
    saved = [q.name for q in stored_queries(running.app.database.connection)
             if q.type == stored.REPORTS]  # fmt: skip
    ctrl(window, "Key_1")
    wait_until(lambda: running.shell.currentKey == "home")
    wait_until(lambda: _labels(running) == saved)
    preferences = running.app.database.connection.execute(
        "SELECT json FROM report_prefs").fetchone()  # fmt: skip

    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    ctrl(window, "Key_L")
    wait_focus(running, "savedReports")
    first = reports.saved_model.rows()[0]["name"]
    assert first == saved[0]
    key(window, "Key_H")
    wait_until(lambda: not reports.saved_model.rows()[0]["onHome"])
    badge = window.findChild(QObject, "notOnHome_0")
    wait_until(lambda: badge is None or badge.property("visible"))
    assert running.app.undoLabel == f"Took “{first}” off Home"
    assert reports.renameSaved(0, "Off home")
    assert not reports.saved_model.rows()[0]["onHome"]
    # The rename changed the saved report, not Home.
    assert running.app.database.connection.execute(
        "SELECT json FROM report_prefs").fetchone() != preferences  # fmt: skip

    ctrl(window, "Key_1")
    wait_until(lambda: running.shell.currentKey == "home")
    wait_until(lambda: _labels(running) == saved[1:])

    running.app.undo()  # the rename
    running.app.undo()  # off Home
    wait_until(lambda: _labels(running) == saved)
    assert running.app.database.connection.execute(
        "SELECT json FROM report_prefs").fetchone() == preferences  # fmt: skip

    ctrl(window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    ctrl(window, "Key_L")
    wait_focus(running, "savedReports")
    key(window, "Key_H")
    wait_until(lambda: not reports.saved_model.rows()[0]["onHome"])
    key(window, "Key_H")
    wait_until(lambda: reports.saved_model.rows()[0]["onHome"])
    assert running.app.undoLabel == f"Showed “{first}” on Home"
