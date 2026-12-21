"""Drive the real main window by keyboard: shortcuts, palette, sidebar, back."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until

from pipit.config.settings import AppSettings

pytestmark = pytest.mark.ui


@dataclass
class Running:
    shell: Any
    window: Any
    saved: list[AppSettings]


def _sandbox(tmp_path: Path, pack: Path, save: Any = None) -> Any:
    """The app's options with the test pack and no list, settings saved to ``save``. (With
    no pack the window stops at the Pack screen: see test_no_pack.py.)"""
    from dataclasses import replace

    from pipit.ui.assembly import AppOptions

    options = AppOptions.sandboxed(pack_path=pack,
                                   backups_root=tmp_path / "backups")  # fmt: skip
    return options if save is None else replace(options, save=save)


@pytest.fixture
def running(qapp: object, tmp_path: Path, built_pack: Path) -> Iterator[Running]:
    from pipit.ui.assembly import build, load

    saved: list[AppSettings] = []
    ui = load(build(_sandbox(tmp_path, built_pack, saved.append)), version="test", maximized=False)
    ui.window.requestActivate()
    wait_until(ui.window.isActive)
    yield Running(ui.shell, ui.window, saved)
    ui.close()
    assert not ui.errors, "\n".join(ui.errors)


def press(window: Any, key: Any, modifier: Any = None) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.keyClick(window, key, modifier or Qt.KeyboardModifier.NoModifier)


def type_text(window: Any, text: str) -> None:
    """Type lowercase letters (QTest.keyClicks only accepts widgets)."""
    from PySide6.QtCore import Qt

    for character in text:
        press(window, Qt.Key(ord(character.upper())))


def test_ctrl_number_switches_screens(running: Running) -> None:
    from PySide6.QtCore import Qt

    ctrl = Qt.KeyboardModifier.ControlModifier
    press(running.window, Qt.Key.Key_3, ctrl)
    wait_until(lambda: running.shell.property("currentKey") == "species")
    press(running.window, Qt.Key.Key_8, ctrl)
    wait_until(lambda: running.shell.property("currentKey") == "taxonomies")
    press(running.window, Qt.Key.Key_Comma, ctrl)
    wait_until(lambda: running.shell.property("currentKey") == "settings")
    press(running.window, Qt.Key.Key_N, ctrl)
    wait_until(lambda: running.shell.property("currentKey") == "enter")


def test_alt_left_goes_back(running: Running) -> None:
    from PySide6.QtCore import Qt

    press(running.window, Qt.Key.Key_4, Qt.KeyboardModifier.ControlModifier)
    wait_until(lambda: running.shell.property("currentKey") == "locations")
    press(running.window, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    wait_until(lambda: running.shell.property("currentKey") == "home")


def test_palette_runs_a_command_by_keyboard(running: Running) -> None:
    from PySide6.QtCore import Qt

    press(running.window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    type_text(running.window, "spre")
    press(running.window, Qt.Key.Key_Return)
    wait_until(lambda: running.shell.property("currentKey") == "special")


def test_palette_arrow_keys_choose_a_row(running: Running) -> None:
    from PySide6.QtCore import Qt

    press(running.window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    type_text(running.window, "s")  # Species, Settings, Special reports, ...
    press(running.window, Qt.Key.Key_Down)
    press(running.window, Qt.Key.Key_Return)
    wait_until(lambda: running.shell.property("currentKey") not in ("home", "species"))


def test_ctrl_b_collapses_sidebar_and_saves(running: Running) -> None:
    from PySide6.QtCore import Qt

    press(running.window, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    wait_until(lambda: running.shell.property("sidebarCollapsed") is True)
    assert running.saved[-1].sidebar_collapsed is True


def test_window_opens_maximized(qapp: object, tmp_path: Path, built_pack: Path) -> None:
    from PySide6.QtGui import QWindow

    from pipit.ui.assembly import build, load

    ui = load(build(_sandbox(tmp_path, built_pack)), version="test", maximized=True)
    wait_until(lambda: ui.window.visibility() == QWindow.Visibility.Maximized)
    ui.close()


def test_palette_report_a_bug_opens_the_prefilled_form(
    qapp: object, tmp_path: Path, built_pack: Path
) -> None:
    from dataclasses import replace

    from PySide6.QtCore import Qt

    from pipit import __version__
    from pipit.ui.assembly import build, load

    opened: list[str] = []
    options = replace(
        _sandbox(tmp_path, built_pack), open_url=lambda url: opened.append(url.toString())
    )
    ui = load(build(options), version="test", maximized=False)
    ui.window.requestActivate()
    wait_until(ui.window.isActive)
    press(ui.window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    type_text(ui.window, "bug")
    press(ui.window, Qt.Key.Key_Return)
    wait_until(lambda: len(opened) == 1)
    ui.close()
    assert not ui.errors, "\n".join(ui.errors)
    assert opened[0].startswith("https://github.com/eds-austin/pipit/issues/new?template=bug.yml&")
    assert f"version={__version__}" in opened[0]
