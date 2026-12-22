"""Choose a pack file…: a pack chosen anywhere is copied into the user's packs folder, under
the name ``find_pack`` looks for, so every app that reads the pack finds it there."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from pipit_taxonomy.datapack.locate import find_pack, install_pack
from pipit_taxonomy.datapack.pack import PackError
from pipit_taxonomy.datapack.schema import APPLICATION_ID, PACK_FORMAT


def _pack_file(path: Path, pack_id: str = "2026.1", pack_format: int = PACK_FORMAT,
               application_id: int = APPLICATION_ID) -> Path:  # fmt: skip
    """A file with only what opening a pack checks: its application id and its metadata."""
    with sqlite3.connect(path) as connection:
        connection.execute(f"PRAGMA application_id = {application_id}")
        connection.execute("CREATE TABLE pack_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.executemany(
            "INSERT INTO pack_meta VALUES (?, ?)",
            [("format", str(pack_format)), ("pack_id", pack_id)],
        )
    connection.close()
    return path


def _damaged(path: Path) -> Path:
    """A pack's header with its metadata gone, as a copy cut short might leave."""
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TABLE pack_meta")
    connection.close()
    return path


@pytest.fixture
def user_packs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The user's packs folder, with no other folder holding a pack."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "usr"))
    return tmp_path / "home" / "pipit" / "packs"


def test_a_chosen_pack_is_copied_under_the_name_that_is_looked_for(
    user_packs: Path, tmp_path: Path
) -> None:
    chosen = _pack_file(tmp_path / "Downloads-pack.sqlite")
    installed = install_pack(chosen)
    assert installed == user_packs / "pipit-pack-2026.1.sqlite"
    assert installed.read_bytes() == chosen.read_bytes()
    assert chosen.is_file()  # copied, not moved
    assert find_pack(None) == installed


@pytest.mark.parametrize(
    ("make", "reason"),
    [
        (lambda path: path.write_text("not a database"), "not a Pipit data pack"),
        (lambda path: _pack_file(path, application_id=0), "not a Pipit data pack"),
        (lambda path: _pack_file(path, pack_format=PACK_FORMAT + 1), "pack format"),
        (lambda path: _damaged(_pack_file(path)), "damaged"),
    ],
    ids=["not-sqlite", "another-database", "another-format", "damaged"],
)
def test_a_file_that_is_not_a_usable_pack_is_refused_and_not_copied(
    user_packs: Path, tmp_path: Path, make: object, reason: str
) -> None:
    chosen = tmp_path / "pipit-pack-2099.1.sqlite"
    make(chosen)  # type: ignore[operator]
    with pytest.raises(PackError, match=reason):
        install_pack(chosen)
    assert not user_packs.exists() or not any(user_packs.iterdir())


def test_a_pack_with_the_id_of_one_already_installed_replaces_it(
    user_packs: Path, tmp_path: Path
) -> None:
    user_packs.mkdir(parents=True)
    _pack_file(user_packs / "pipit-pack-2026.1.sqlite", pack_format=PACK_FORMAT - 1)
    chosen = _pack_file(tmp_path / "rebuilt.sqlite")
    installed = install_pack(chosen)
    assert installed.read_bytes() == chosen.read_bytes()
    assert sorted(path.name for path in user_packs.iterdir()) == ["pipit-pack-2026.1.sqlite"]


@pytest.mark.parametrize("pack_id", ["", "../escape", "2026.1/x", "latest"])
def test_a_pack_whose_id_is_not_a_version_is_refused(
    user_packs: Path, tmp_path: Path, pack_id: str
) -> None:
    chosen = _pack_file(tmp_path / "odd.sqlite", pack_id=pack_id)
    with pytest.raises(PackError, match="version"):
        install_pack(chosen)
    assert not user_packs.exists() or not any(user_packs.iterdir())
    assert not (tmp_path / "home" / "pipit" / "escape.sqlite").exists()
