"""Importing a spreadsheet from the window, by keyboard alone: which sheet, what each column
is, then the import's usual questions. What an import makes is checked against Scythebill in
tests/imports."""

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
FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "list.pipit"
    import_bsxm(FIXTURES / "bsxm" / "new_list.scythebill.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def _open(running: Running, path: Path) -> None:
    from PySide6.QtCore import QObject, QUrl

    wait_until(lambda: running.app.taxaReady, timeout=60)
    running.imports.start(QUrl.fromLocalFile(str(path)))
    running.window.findChild(QObject, "importDialog").show()
    wait_until(lambda: running.imports.stage == "columns", timeout=60)


def _chosen(running: Running) -> dict[str, str]:
    page, answers = running.imports.columnPage, running.imports.columnAnswers
    return {column["letter"]: page["choices"][choice]["label"]
            for column, choice in zip(page["columns"], answers["chosen"], strict=True)}  # fmt: skip


def test_a_workbook_by_keyboard(running: Running) -> None:
    window, imports, app = running.window, running.imports, running.app
    _open(running, FIXTURES / "imports" / "sheet.xlsx")
    before = app.sightingCount
    assert imports.columnPage["sheets"] == ["Sightings", "Life list"]
    assert _chosen(running)["M"] == "Don't import"
    wait_focus(running, "importSheet")
    key(window, "Key_Tab")
    wait_focus(running, "importColumnA")

    # Up and Down go from column to column, changing nothing
    guessed = _chosen(running)
    for _ in range(13):
        key(window, "Key_Down")
    wait_focus(running, "importColumnM")  # after the matched columns, scrolled to
    assert _chosen(running) == guessed

    # A letter opens the list at the first field starting with it; Enter picks, and stays
    type_text(window, "c")
    key(window, "Key_Return")
    wait_until(lambda: _chosen(running)["M"] == "Common name")
    assert imports.columnAnswers["problem"] == "duplicates"
    assert imports.stage == "columns"
    key(window, "Key_Return")  # not while two columns are the same thing
    assert imports.stage == "columns"
    type_text(window, "v")
    key(window, "Key_Return")
    wait_until(lambda: _chosen(running)["M"] == "Visit or trip notes")
    assert imports.columnAnswers["problem"] == ""
    key(window, "Key_Delete")
    wait_until(lambda: _chosen(running)["M"] == "Don't import")

    key(window, "Key_Return")  # Next
    wait_until(lambda: imports.stage == "names", timeout=60)
    assert imports.formatName == "Spreadsheet"
    assert imports.currentName["common"] == "Pinkish Warbler"
    ctrl(window, "Key_L")
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert (imports.details["added"], imports.details["failed"]) == (5, 1)
    key(window, "Key_Return")  # Import
    wait_until(lambda: imports.stage == "done", timeout=60)
    wait_until(lambda: app.sightingCount == before + 5)
    assert app.undoLabel == "Import sheet.xlsx"
    ctrl(window, "Key_Z")
    wait_until(lambda: app.sightingCount == before)
    assert database_rows(running, "SELECT count(*) FROM sightings") == [(before,)]


def test_another_sheet(running: Running) -> None:
    window, imports = running.window, running.imports
    _open(running, FIXTURES / "imports" / "sheet.xls")
    wait_focus(running, "importSheet")
    key(window, "Key_Space")
    key(window, "Key_Down")
    key(window, "Key_Return")
    wait_until(lambda: imports.stage == "columns" and imports.columnPage["sheet"] == 1, timeout=60)
    assert _chosen(running) == {
        "B": "Genus", "C": "Species (second word)", "D": "Location (as written)",
        "A": "Don't import"}  # fmt: skip
    wait_focus(running, "importSheet")
    key(window, "Key_Return")
    wait_until(lambda: imports.stage == "review", timeout=60)
    assert imports.details["added"] == 3
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")


def test_without_a_species_theres_no_going_on(running: Running, tmp_path: Path) -> None:
    window, imports = running.window, running.imports
    (tmp_path / "mine.csv").write_text("Seen;Which\n2024-01-03;Mallard\n", encoding="utf-8")
    _open(running, tmp_path / "mine.csv")
    wait_focus(running, "importColumnA")
    assert imports.columnAnswers["problem"] == "species"
    key(window, "Key_Return")
    assert imports.stage == "columns"
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")


def test_an_empty_or_broken_file_is_refused(running: Running, tmp_path: Path) -> None:
    from PySide6.QtCore import QObject, QUrl

    window, imports = running.window, running.imports
    wait_until(lambda: running.app.taxaReady, timeout=60)
    (tmp_path / "broken.xlsx").write_bytes(b"not a workbook")
    imports.start(QUrl.fromLocalFile(str(tmp_path / "broken.xlsx")))
    window.findChild(QObject, "importDialog").show()
    wait_until(lambda: imports.stage == "failed", timeout=60)
    assert imports.error == "broken.xlsx could not be read as a spreadsheet."
    key(window, "Key_Escape")
    wait_until(lambda: imports.stage == "idle")
