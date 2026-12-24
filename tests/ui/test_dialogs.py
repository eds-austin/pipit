"""An open dialog keeps the keys: the ones that lead to another screen do nothing until it
closes, so the focus stays in it and Esc closes it (#114)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import Running, _start, _stop, alt, ctrl, focused, key

from pipit.domain.locations import predefined_locations
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"
QML = Path(__file__).parents[2] / "src" / "pipit" / "ui" / "qml"


@pytest.fixture
def running(
    qapp: object, pack: Any, built_pack: Path, tmp_path: Path, request: pytest.FixtureRequest
) -> Iterator[Running]:
    path = tmp_path / "list.pipit"
    import_bsxm(FIXTURES / request.param, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def dialog_open(window: Any) -> bool:
    """Whether the window's overlay shows anything: an open dialog, menu or palette."""
    overlays = [item for item in window.contentItem().childItems()
                if item.metaObject().className().startswith("QQuickOverlay")]  # fmt: skip
    return any(child.isVisible() for overlay in overlays for child in overlay.childItems())


TRIPS, MAMMALS = "trip_report.no_observers.bsxm", "taxonomies.bsxm"


@pytest.mark.parametrize(
    ("running", "number", "screen", "start", "name", "modifiers"),
    [
        pytest.param(MAMMALS, 8, "taxonomies", "taxonomyList", "Key_Delete", (), id="taxonomy"),
        pytest.param(TRIPS, 5, "trips", "tripList", "Key_Delete", ("Control",), id="trip"),
        pytest.param(TRIPS, 5, "trips", "tripList", "Key_T", ("Control", "Shift"), id="automatic"),
        pytest.param(TRIPS, 5, "trips", "tripList", "Key_F1", (), id="shortcuts"),
    ],
    indirect=["running"],
)
def test_an_open_dialog_keeps_the_keys(
    running: Running, number: int, screen: str, start: str, name: str, modifiers: tuple[str, ...]
) -> None:
    from PySide6.QtCore import Qt

    window = running.window
    held = Qt.KeyboardModifier.NoModifier
    for modifier in modifiers:
        held |= getattr(Qt.KeyboardModifier, f"{modifier}Modifier")
    ctrl(window, "Key_3")
    wait_until(lambda: running.shell.currentKey == "species")
    ctrl(window, f"Key_{number}")
    if screen == "taxonomies":
        wait_until(lambda: focused(running) == start)
        key(window, "Key_End")
    wait_until(lambda: focused(running) == start)

    key(window, name, held)
    wait_until(lambda: dialog_open(window))
    wait_until(lambda: focused(running) != start)
    inside = window.activeFocusItem()
    for other in ("Key_3", f"Key_{number}", "Key_Comma", "Key_N", "Key_K"):
        ctrl(window, other)
        assert running.shell.currentKey == screen, other
        assert window.activeFocusItem() == inside, other
    alt(window, "Key_Left")
    assert running.shell.currentKey == screen

    key(window, "Key_Escape")
    wait_until(lambda: not dialog_open(window))
    wait_until(lambda: focused(running) == start)
    ctrl(window, "Key_3")  # closed: the keys work again
    wait_until(lambda: running.shell.currentKey == "species")


def test_a_dialog_destroyed_while_open_gives_the_keys_back(qapp: object) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlApplicationEngine

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(QML))
    engine.loadData(
        b"""
        import QtQuick
        import QtQuick.Controls.Basic as B
        import Pipit
        B.ApplicationWindow {
            visible: true; width: 800; height: 600
            property int openCount: Dialogs.openCount
            property bool wanted: true
            Loader { active: wanted; sourceComponent: Item { PDialog { visible: true } } }
        }
        """,
        QUrl.fromLocalFile(str(QML / "test.qml")),
    )
    (window,) = engine.rootObjects()
    wait_until(lambda: window.property("openCount") == 1)
    window.setProperty("wanted", False)
    wait_until(lambda: window.property("openCount") == 0)
    window.close()
