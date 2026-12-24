"""Every list's permanent id (``meta``'s ``list_id``, #83): made once, kept by every change to
the list, by undo and redo and by restoring a backup, and never given to another list."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import UUID

import pytest
from test_storage import BASE, FIXTURES, AnyTaxon, before_list_ids

from pipit.storage import backup
from pipit.storage.database import ListDatabase
from pipit.storage.home_reports import hidden_on_home, show_on_home
from pipit.storage.lists import export_bsxm, import_bsxm


def id_of(path: Path) -> str:
    with ListDatabase.open(path) as opened:
        found = opened.meta("list_id")
    assert found is not None
    return found


def create(path: Path) -> None:
    with ListDatabase.create(path) as database, database.bulk("setup") as connection:
        connection.execute("INSERT INTO meta VALUES ('taxonomy_id', ?)", (BASE,))


def import_edge_cases(target: Path) -> Path:
    return import_bsxm(FIXTURES / "edge_cases.bsxm", target, BASE, AnyTaxon()).list_path


def old_backup(tmp_path: Path) -> Path:
    """A backup of a list from before lists had ids."""
    path = tmp_path / "old" / "list.pipit"
    path.parent.mkdir()
    create(path)
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        before_list_ids(connection)
        return backup.snapshot(connection, path, tmp_path / "old-backups", "test")
    finally:
        connection.close()


@pytest.fixture
def path(tmp_path: Path) -> Path:
    path = tmp_path / "list.pipit"
    create(path)
    return path


def test_every_new_list_has_its_own_id(path: Path, tmp_path: Path) -> None:
    create(tmp_path / "other.pipit")
    assert UUID(id_of(path)).version == 4
    assert id_of(path) != id_of(tmp_path / "other.pipit")


def test_a_list_from_before_ids_gets_one_and_keeps_its_undo_history(path: Path) -> None:
    with ListDatabase.open(path) as old:
        before_list_ids(old.connection)
        with old.action("Hide") as c:
            show_on_home(c, "Year list", shown=False)
        old.undo()  # so redo puts a row back into meta, where the id must not be
    migrated = id_of(path)
    assert UUID(migrated).version == 4
    with ListDatabase.open(path) as opened:
        assert opened.redo() == "Hide"
        assert hidden_on_home(opened.connection) == {"Year list"}
        assert opened.undo() == "Hide"
        assert opened.meta("list_id") == migrated
    assert id_of(path) == migrated


def test_edits_undo_and_redo_keep_the_id(path: Path) -> None:
    before = id_of(path)
    with ListDatabase.open(path) as opened:
        with opened.action("Hide") as c:
            show_on_home(c, "Year list", shown=False)
        assert opened.meta("list_id") == before
        opened.undo()
        assert opened.meta("list_id") == before
        opened.redo()
        assert opened.meta("list_id") == before


@pytest.mark.parametrize("change", [
    "UPDATE meta SET value = 'other' WHERE key = 'list_id'",
    "UPDATE meta SET key = 'other' WHERE key = 'list_id'",
    "DELETE FROM meta WHERE key = 'list_id'",
    "DELETE FROM meta",
    "INSERT OR REPLACE INTO meta VALUES ('list_id', 'other')",
    "INSERT INTO meta VALUES ('list_id', 'other') "
    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
])  # fmt: skip
def test_the_database_refuses_to_change_the_id(path: Path, change: str) -> None:
    before = id_of(path)
    refused = pytest.raises(sqlite3.IntegrityError, match="list's id never changes")
    with ListDatabase.open(path) as opened, refused:
        opened.connection.execute(change)
    assert id_of(path) == before


def test_each_import_of_a_file_is_a_new_list(tmp_path: Path) -> None:
    first = import_edge_cases(tmp_path / "first.pipit")
    second = import_edge_cases(tmp_path / "second.pipit")
    assert id_of(first) != id_of(second)
    with ListDatabase.open(first) as opened:
        export_bsxm(opened, tmp_path / "out.bsxm")
    exported = (tmp_path / "out.bsxm").read_bytes()
    assert exported == (FIXTURES / "edge_cases.expected.bsxm").read_bytes()
    assert id_of(first).encode() not in exported


def test_restoring_a_backup_in_place_keeps_the_id(path: Path, tmp_path: Path) -> None:
    before = id_of(path)
    with ListDatabase.open(path) as opened:
        saved = backup.snapshot(opened.connection, path, tmp_path / "backups", "test")
        with opened.action("Hide") as c:
            show_on_home(c, "Year list", shown=False)
    backup.restore(saved, path)
    with ListDatabase.open(path) as restored:
        assert hidden_on_home(restored.connection) == set()
    assert id_of(path) == before


def test_a_backup_with_an_id_brings_its_own(path: Path, tmp_path: Path) -> None:
    before = id_of(path)
    with ListDatabase.open(path) as opened:
        saved = backup.snapshot(opened.connection, path, tmp_path / "backups", "test")
    other = tmp_path / "other.pipit"
    create(other)
    backup.restore(saved, other)
    assert id_of(other) == before


def test_restoring_a_backup_from_before_ids_over_a_list_keeps_its_id(
    path: Path, tmp_path: Path
) -> None:
    before = id_of(path)
    saved = old_backup(tmp_path)
    for _ in range(2):  # again, before the restored list was ever opened
        backup.restore(saved, path)
    assert id_of(path) == before
    assert sorted(file.name for file in tmp_path.iterdir() if file.is_file()) == ["list.pipit"]


def test_a_backup_from_before_ids_restored_where_there_is_no_list_gets_a_new_id(
    tmp_path: Path,
) -> None:
    saved = old_backup(tmp_path)
    targets = [tmp_path / "one.pipit", tmp_path / "two.pipit"]
    for target in targets:
        backup.restore(saved, target)
    assert id_of(targets[0]) != id_of(targets[1])


def test_a_backup_from_before_ids_replaces_a_damaged_list(path: Path, tmp_path: Path) -> None:
    """Its id can't be read, so the restored list gets a new one."""
    saved = old_backup(tmp_path)
    path.write_bytes(b"not a database" * 1000)
    backup.restore(saved, path)
    assert UUID(id_of(path)).version == 4


def test_a_restore_stops_if_the_list_cant_be_read_for_now(path: Path, tmp_path: Path) -> None:
    """A locked list isn't a damaged one: going on would lose its id."""
    before = id_of(path)
    saved = old_backup(tmp_path)
    lock = sqlite3.connect(path, isolation_level=None)
    lock.execute("PRAGMA journal_mode = DELETE")
    lock.execute("BEGIN EXCLUSIVE")
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        backup.restore(saved, path)
    lock.close()
    assert id_of(path) == before
