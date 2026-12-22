"""With no data pack Pipit stops at the Pack screen (#87): the controller says why and where
it looked, Choose a pack file… installs one, and Look again finds one put there since. Once a
pack is found the app carries on as if it had started with it, opening the list asked for."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from pipit.config.settings import AppSettings, SettingsStore

pytestmark = pytest.mark.ui


@pytest.fixture
def no_packs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every folder a pack is looked for in is empty; the user's packs folder."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_DIRS", f"{tmp_path / 'local'}:{tmp_path / 'usr'}")
    return tmp_path / "home" / "pipit" / "packs"


def _controller(tmp_path: Path, settings: AppSettings | None = None,
                pack_path: Path | None = None) -> Any:  # fmt: skip
    from pipit.ui.backend.app_controller import AppController

    store = SettingsStore(settings or AppSettings(), save=lambda _: None)
    return AppController(store, pack_path=pack_path, backups_root=tmp_path / "backups",
                         load_in_background=False)  # fmt: skip


def test_with_no_pack_the_controller_says_why_and_where_it_looked(
    qapp: object, no_packs: Path, tmp_path: Path
) -> None:
    app = _controller(tmp_path)
    assert app.property("hasPack") is False
    assert app.property("packMissing") is True  # none found, as opposed to one unusable
    assert "no data pack found" in app.property("packProblem")
    assert app.property("packFolders") == [
        str(no_packs),
        str(tmp_path / "local" / "pipit" / "packs"),
        str(tmp_path / "usr" / "pipit" / "packs"),
        str(tmp_path / "datapacks"),
    ]


def _list(pack: Any, tmp_path: Path) -> Path:
    from pipit.domain.locations import predefined_locations
    from pipit.storage.lists import import_bsxm

    path = tmp_path / "Birds.pipit"
    source = Path(__file__).parents[1] / "fixtures" / "bsxm" / "visits.bsxm"
    import_bsxm(source, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    return path


def test_look_again_finds_a_pack_put_there_since_and_opens_the_list_asked_for(
    qapp: object, no_packs: Path, tmp_path: Path, pack: Any, built_pack: Path
) -> None:
    listed = _list(pack, tmp_path)
    app = _controller(tmp_path)
    changes: list[None] = []
    app.packChanged.connect(lambda: changes.append(None))
    assert app.open_path(listed) is False  # as `pipit --list` does at startup

    app.lookForPack()  # still nothing there
    assert (app.property("hasPack"), app.property("hasList"), changes) == (False, False, [])

    no_packs.mkdir(parents=True)
    shutil.copyfile(built_pack, no_packs / built_pack.name)
    app.lookForPack()
    assert app.property("hasPack") is True
    assert app.property("packProblem") == ""
    assert len(changes) == 1
    assert app.property("listName") == "Birds"
    assert app.taxa  # loaded, as at a start with the pack
    app.close_list()


def test_choose_a_pack_file_installs_it_and_carries_on(
    qapp: object, no_packs: Path, tmp_path: Path, built_pack: Path
) -> None:
    from PySide6.QtCore import QUrl

    missing = tmp_path / "gone.sqlite"
    app = _controller(tmp_path, pack_path=missing)  # `pipit --pack gone.sqlite`
    assert "gone.sqlite" in app.property("packProblem")
    assert app.property("packMissing") is False  # the screen shows why

    junk = tmp_path / "pipit-pack-2099.1.sqlite"
    junk.write_text("not a pack")
    app.choosePackFile(QUrl.fromLocalFile(str(junk)))
    assert app.property("hasPack") is False
    assert "not a Pipit data pack" in app.property("packProblem")
    assert app.property("packMissing") is False
    assert not no_packs.exists() or not any(no_packs.iterdir())

    app.choosePackFile(QUrl.fromLocalFile(str(built_pack)))
    assert app.property("hasPack") is True
    assert app.pack.path == no_packs / built_pack.name  # the installed copy, not --pack's


def test_the_window_stops_at_the_pack_screen_until_a_pack_is_found(
    qapp: object, no_packs: Path, tmp_path: Path, built_pack: Path
) -> None:
    from PySide6.QtCore import QObject, Qt
    from PySide6.QtTest import QTest
    from qt_wait import wait_until

    from pipit.ui.assembly import AppOptions, build, load

    ui = load(build(AppOptions.sandboxed(backups_root=tmp_path / "backups")),
              version="test", maximized=False)  # fmt: skip
    window = ui.window
    window.requestActivate()
    wait_until(window.isActive)

    def shown(name: str) -> bool:
        item = window.findChild(QObject, name)
        return item is not None and bool(item.property("visible"))

    assert shown("packScreen")
    assert not shown("screenStack")  # no screen is built without a pack
    assert not shown("packProblem")  # none found: the folders say so, no reason to show
    assert window.findChild(QObject, "lookAgain") is not None
    assert window.findChild(QObject, "choosePack").property("activeFocus")

    # Nothing else is available: Ctrl+3 doesn't switch screens, Ctrl+K opens no palette.
    QTest.keyClick(window, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()  # type: ignore[attr-defined]
    assert ui.shell.property("currentKey") == "home"
    assert not shown("paletteList")

    # The screen answers each button itself (the status bar isn't there without a pack).
    def status() -> str:
        return str(window.findChild(QObject, "packStatus").property("text"))

    QTest.keyClick(window, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)  # to Look again
    wait_until(lambda: window.findChild(QObject, "lookAgain").property("activeFocus"))
    QTest.keyClick(window, Qt.Key.Key_Return)
    wait_until(lambda: "Still no pack" in status())
    QTest.keyClick(window, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)  # to Copy
    wait_until(lambda: window.findChild(QObject, "copyCommands").property("activeFocus"))
    QTest.keyClick(window, Qt.Key.Key_Return)
    wait_until(lambda: "copied" in status())
    clipboard = qapp.clipboard().text()  # type: ignore[attr-defined]
    assert clipboard.splitlines()[0] == "sudo dnf install python3-shapely git"
    assert f"--out {no_packs}" in clipboard  # where Pipit looks first

    no_packs.mkdir(parents=True)
    shutil.copyfile(built_pack, no_packs / built_pack.name)
    QTest.keyClick(window, Qt.Key.Key_Tab)  # back to Look again
    wait_until(lambda: window.findChild(QObject, "lookAgain").property("activeFocus"))
    QTest.keyClick(window, Qt.Key.Key_Return)
    wait_until(lambda: shown("screenStack"))
    assert not shown("packScreen")
    # Look again, which had focus, is gone; the keyboard carries on into the shell.
    QTest.keyClick(window, Qt.Key.Key_Tab)
    wait_until(lambda: window.activeFocusItem() not in (None, window.contentItem()))
    QTest.keyClick(window, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    wait_until(lambda: ui.shell.property("currentKey") == "species")
    ui.close()
    assert not ui.errors, "\n".join(ui.errors)


def test_a_newer_unusable_pack_elsewhere_is_named_with_its_folder(
    qapp: object, no_packs: Path, tmp_path: Path, built_pack: Path
) -> None:
    """``find_pack`` picks the newest version wherever it is, usable or not, so a newer
    pack of another format hides the one chosen; the reason says where it is."""
    import sqlite3

    from PySide6.QtCore import QUrl

    from pipit_taxonomy.datapack.schema import APPLICATION_ID

    system = tmp_path / "usr" / "pipit" / "packs"
    system.mkdir(parents=True)
    newer = system / "pipit-pack-2099.1.sqlite"
    with sqlite3.connect(newer) as connection:
        connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        connection.execute("CREATE TABLE pack_meta(key TEXT PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO pack_meta VALUES ('format', '1')")
    connection.close()

    app = _controller(tmp_path)
    assert app.property("packMissing") is False
    assert str(newer) in app.property("packProblem")
    messages: list[str] = []
    app.message.connect(messages.append)
    app.choosePackFile(QUrl.fromLocalFile(str(built_pack)))
    assert app.property("hasPack") is False
    assert (no_packs / built_pack.name).is_file()  # installed, but hidden by the newer one
    assert str(newer) in app.property("packProblem")
    assert messages == ["Still no pack Pipit can use"]
