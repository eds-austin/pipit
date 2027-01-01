"""Drive the real main window by keyboard: shortcuts, palette, sidebar, back."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_for_frame, wait_until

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


def test_tooltips_are_drawn_in_the_dark_colours(running: Running) -> None:
    """In the real window, not only in the application's palette (#149)."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from test_locations_screen import shown_items

    from pipit.ui.backend.theme import TOKENS

    window = running.window
    home = next(
        i for i in shown_items(window.contentItem())
        if i.property("shortcut") == "Ctrl+1" and i.property("iconName")
    )  # fmt: skip
    at = home.mapToScene(home.boundingRect().center()).toPoint()
    QTest.mouseMove(window, at - QPoint(4, 4))
    QTest.mouseMove(window, at)

    def tip() -> Any:
        """The tooltip's text item, in the window's overlay."""
        return next(
            (i for i in shown_items(window.contentItem())
             if i.property("text") == "Ctrl+1"
             and i.metaObject().className().startswith("QQuickText")
             and i.parentItem().metaObject().className().startswith("QQuickPopupItem")),
            None,
        )  # fmt: skip

    wait_until(lambda: tip() is not None)
    text = tip()
    box = text.parentItem()
    wait_until(lambda: box.opacity() == 1)
    wait_for_frame(window)
    image = window.grabWindow()
    if shots := os.environ.get("PIPIT_SHOTS"):
        image.save(f"{shots}/tooltip.png")
    corner = box.mapToScene(box.boundingRect().topLeft()).toPoint()
    ratio = image.devicePixelRatio()

    def drawn(dx: int, dy: int) -> str:
        point = (corner + QPoint(dx, dy)) * ratio
        return str(image.pixelColor(point).name()).upper()

    middle = round(box.height() / 2)
    assert drawn(3, middle) == TOKENS["surface3"]
    assert drawn(0, middle) == TOKENS["borderStrong"]
    assert text.property("color").name().upper() == TOKENS["text"]


def _list(pack: Any, tmp_path: Path) -> Path:
    from pipit.domain.locations import predefined_locations
    from pipit.storage.lists import import_bsxm

    path = tmp_path / "Birds.pipit"
    source = Path(__file__).parents[1] / "fixtures" / "bsxm" / "visits.bsxm"
    import_bsxm(source, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    return path


def test_a_list_opened_by_a_relative_path_is_remembered_by_its_full_one(
    qapp: object, tmp_path: Path, built_pack: Path, pack: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``pipit --list Birds.pipit``: the next start may be in another folder."""
    from pipit.ui.assembly import build

    saved: list[AppSettings] = []
    backends = build(_sandbox(tmp_path, built_pack, saved.append))
    path = _list(pack, tmp_path)
    monkeypatch.chdir(tmp_path)
    assert backends.app.open_path(Path(path.name))
    assert saved[-1].last_list == str(path)
    backends.app.close_list()


def test_the_sidebar_and_the_other_settings_do_not_undo_each_other(
    qapp: object, tmp_path: Path, built_pack: Path, pack: Any
) -> None:
    from pipit.ui.assembly import build

    saved: list[AppSettings] = []
    backends = build(_sandbox(tmp_path, built_pack, saved.append))
    path = _list(pack, tmp_path)
    assert backends.app.open_path(path)
    backends.shell.toggleSidebar()
    assert (saved[-1].last_list, saved[-1].sidebar_collapsed) == (str(path), True)
    backends.app.update_settings(ebird_online=True)
    assert (saved[-1].last_list, saved[-1].sidebar_collapsed) == (str(path), True)
    backends.app.close_list()


def test_a_list_opens_when_the_settings_cannot_be_saved(
    qapp: object, tmp_path: Path, built_pack: Path, pack: Any
) -> None:
    from pipit.ui.assembly import build

    def disk_full(_: AppSettings) -> None:
        raise OSError(28, "No space left on device")

    backends = build(_sandbox(tmp_path, built_pack, disk_full))
    told: list[str] = []
    messages: list[str] = []
    backends.app.listChanged.connect(lambda: told.append("listChanged"))
    backends.app.message.connect(messages.append)
    assert backends.app.open_path(_list(pack, tmp_path))
    assert backends.app.property("listName") == "Birds"
    assert told
    assert "Couldn't save your settings: No space left on device" in messages
    backends.app.close_list()


def test_window_opens_maximized(qapp: object, tmp_path: Path, built_pack: Path) -> None:
    from PySide6.QtGui import QWindow

    from pipit.ui.assembly import build, load

    ui = load(build(_sandbox(tmp_path, built_pack)), version="test", maximized=True)
    wait_until(lambda: ui.window.visibility() == QWindow.Visibility.Maximized)
    ui.close()


@pytest.mark.parametrize("opens", [True, False], ids=["mail-program", "no-mail-program"])
def test_palette_report_a_bug_starts_the_email(
    qapp: object, tmp_path: Path, built_pack: Path, opens: bool
) -> None:
    from dataclasses import replace

    from PySide6.QtCore import Qt, QUrl
    from test_status_bar import _find, _shoot

    from pipit import __version__
    from pipit.ui.assembly import build, load

    opened: list[str] = []

    def open_url(url: QUrl) -> bool:
        opened.append(url.toString())
        return opens

    options = replace(_sandbox(tmp_path, built_pack), open_url=open_url)
    ui = load(build(options), version="test", maximized=False)
    ui.window.requestActivate()
    wait_until(ui.window.isActive)
    press(ui.window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    type_text(ui.window, "bug")
    press(ui.window, Qt.Key.Key_Return)
    wait_until(lambda: len(opened) == 1)
    # With no mail program to open, the status bar says where to write instead
    status = _find(ui.window.contentItem(), "statusMessage")
    told = "No email program opened. Write to bugs@ericstager.com"
    assert (status.property("text") == told) is not opens
    wait_for_frame(ui.window)
    _shoot(ui.window, f"report-bug-{'opened' if opens else 'no-mail-program'}")
    ui.close()
    assert not ui.errors, "\n".join(ui.errors)
    assert opened[0].startswith("mailto:bugs@ericstager.com?subject=")
    assert __version__ in opened[0]


LONG_NAME = "Birds of the Point Reyes to Mendocino coast, spring and autumn, with Alex"


def _in_window(item: Any, window: Any) -> bool:
    """All of ``item``'s width is inside the window."""
    left = item.mapToScene(item.boundingRect().topLeft()).x()
    right = item.mapToScene(item.boundingRect().topRight()).x()
    return bool(left >= -0.5 and right <= window.width() + 0.5)


def _assert_strip_fits(window: Any, field: Any, chip: Any, where: tuple[int, str]) -> None:
    """The list's name and the search field are in the window, apart, with Ctrl+K whole."""
    from test_locations_screen import shown_items

    for item in (field, chip, *shown_items(field), *shown_items(chip)):
        assert _in_window(item, window), (*where, item.metaObject().className())
    chip_right = chip.mapToScene(chip.boundingRect().topRight()).x()
    assert chip_right < field.mapToScene(field.boundingRect().topLeft()).x(), where
    [hint] = [i for i in shown_items(field) if i.property("text") == "Ctrl+K"]
    assert not hint.property("truncated"), where
    cap = hint.parentItem()
    assert cap.mapToItem(field, cap.width(), 0).x() <= field.width() - 3.5, where


@pytest.mark.parametrize("scale", [1.15, 1.6], ids=["default-text", "largest-text"])
@pytest.mark.parametrize(
    ("list_name", "read_only"),
    [(None, False), ("checklist_status", False), (LONG_NAME, False),
     ("checklist_status", True), (LONG_NAME, True)],
    ids=["no-list", "short", "long", "short-read-only", "long-read-only"],
)  # fmt: skip
def test_the_title_strip_fits_a_narrow_window(
    qapp: Any, tmp_path: Path, built_pack: Path, pack: Any,
    scale: float, list_name: str | None, read_only: bool,
) -> None:  # fmt: skip
    """#145: the search box ran past the window's right edge. It narrows first, then the
    list's name is cut short, but never "read-only"."""
    from dataclasses import replace

    from test_special_screen import _find_item

    from pipit.ui.assembly import build, load
    from pipit.ui.backend.theme import apply_theme

    apply_theme(qapp, scale)
    backends = build(replace(_sandbox(tmp_path, built_pack), settings=AppSettings(ui_scale=scale)))
    if list_name:
        path = _list(pack, tmp_path).rename(tmp_path / f"{list_name}.pipit")
        assert backends.app.open_path(path)
        backends.app.database.read_only = read_only  # as a damaged list opens
        assert backends.app.property("readOnly") is read_only
    ui = load(backends, version="test", maximized=False, size=(1920, 800))
    window = ui.window
    try:
        field = _find_item(window.contentItem(), "paletteField")
        chip = _find_item(window.contentItem(), "listChip")
        full = f"{list_name} · read-only" if read_only else list_name or "No list open"
        for width in (1920, 1400, 1300, 1200, 1024):
            window.resize(width, 800)
            wait_until(lambda width=width: window.contentItem().width() == width)
            for index in range(len(ui.shell.screens)):
                ui.shell.go(ui.shell.screens[index]["key"])
                wait_for_frame(window)
                where = (width, ui.shell.screens[index]["key"])
                if shots := os.environ.get("PIPIT_SHOTS"):
                    kind = f"{(list_name or 'none')[:9]}{'-ro' if read_only else ''}"
                    window.grabWindow().save(f"{shots}/{kind}-x{scale}-w{width}-{where[1]}.png")
                _assert_strip_fits(window, field, chip, where)
                text = chip.property("text")
                assert text == full or full.startswith(text.partition("…")[0].rstrip()), where
                assert text == full or text.find("…") > 0, where
                assert not read_only or text.endswith(" · read-only"), where
                if list_name != LONG_NAME and width == 1920:
                    assert text == full, where
                if text != full:  # only once the field is at its narrowest
                    assert field.width() < 0.45 * 360 * scale, where
    finally:
        if list_name:
            backends.app.database.read_only = False
        ui.close()
        backends.app.close_list()
        apply_theme(qapp, AppSettings().ui_scale)
    assert not ui.errors, "\n".join(ui.errors)


def test_the_search_field_keeps_its_ring_over_a_window_switch(running: Running) -> None:
    from PySide6.QtCore import QObject, QPointF, Qt
    from PySide6.QtGui import QWindow

    window = running.window
    field: Any = window.findChild(QObject, "paletteField")

    def top_edge() -> list[str]:
        top = field.mapToScene(QPointF(field.width() / 2, 0)).toPoint()
        image = window.grabWindow()
        ratio = image.devicePixelRatio()
        return [
            image.pixelColor(int(top.x() * ratio), int((top.y() + y) * ratio)).name()
            for y in range(2)
        ]

    ring = ["#4c9aff"] * 2
    assert top_edge() != ring
    field.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    wait_until(lambda: top_edge() == ring)
    other = QWindow()
    other.show()
    other.requestActivate()
    wait_until(other.isActive)
    window.requestActivate()
    wait_until(window.isActive)
    other.close()
    wait_until(lambda: field.property("activeFocus"))
    wait_until(lambda: top_edge() == ring)
