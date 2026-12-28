"""A focused primary button shows it (eds-austin/wingbeat#102): the accent ring is set off from
the accent fill by a dark gap, and is still there after a switch to another window and back."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until

pytestmark = pytest.mark.ui

ACCENT = "#4c9aff"
GAP = "#0b0e12"
RINGED = [ACCENT] * 2 + [GAP] * 2 + [ACCENT] * 2


@pytest.fixture
def pack_screen(qapp: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """The app with no data pack: its Pack screen opens with the focus on Choose a pack file…,
    a primary button."""
    from pipit.ui.assembly import AppOptions, build, load

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "usr"))
    ui = load(build(AppOptions.sandboxed(backups_root=tmp_path / "backups")),
              version="test", maximized=False)  # fmt: skip
    ui.window.requestActivate()
    wait_until(ui.window.isActive)
    yield ui
    ui.close()
    assert not ui.errors, "\n".join(ui.errors)


def _button(window: Any, name: str) -> Any:
    from PySide6.QtCore import QObject

    return window.findChild(QObject, name)


def _left_edge(window: Any, name: str) -> list[str]:
    """The colours of the button's first six pixels, half-way down its left side."""
    from PySide6.QtCore import QPointF

    button = _button(window, name)
    corner = button.mapToScene(QPointF(0, button.height() / 2)).toPoint()
    image = window.grabWindow()
    ratio = image.devicePixelRatio()
    return [
        image.pixelColor(int((corner.x() + x) * ratio), int(corner.y() * ratio)).name()
        for x in range(6)
    ]


def test_a_focused_primary_button_has_a_ring_set_off_from_its_fill(pack_screen: Any) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = pack_screen.window
    wait_until(lambda: _left_edge(window, "choosePack") == RINGED)

    QTest.keyClick(window, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    wait_until(lambda: _button(window, "lookAgain").property("activeFocus"))
    wait_until(lambda: _left_edge(window, "choosePack") == [ACCENT] * 6)
    wait_until(lambda: _left_edge(window, "lookAgain")[:2] == [ACCENT] * 2)


def test_the_ring_is_still_there_on_coming_back_to_the_window(pack_screen: Any) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QWindow
    from PySide6.QtTest import QTest

    window = pack_screen.window
    # A secondary button reached with Tab: it had a ring before, but lost it here.
    QTest.keyClick(window, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    wait_until(lambda: _left_edge(window, "lookAgain")[:2] == [ACCENT] * 2)
    other = QWindow()
    other.show()
    other.requestActivate()
    wait_until(other.isActive)
    wait_until(lambda: not _button(window, "lookAgain").property("activeFocus"))
    window.requestActivate()
    wait_until(window.isActive)
    wait_until(lambda: _left_edge(window, "lookAgain")[:2] == [ACCENT] * 2)
    other.close()
