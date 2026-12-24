"""``pipit-list restore`` over a list that's healthy, not yet migrated, damaged or locked, and
from a damaged backup (#119): it restores or says why not, never with a traceback."""

from __future__ import annotations

import sqlite3
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest
from test_storage import BASE, before_regions

from pipit.storage import backup
from pipit.storage.cli import main
from pipit.storage.database import ListDatabase
from pipit.storage.home_reports import hidden_on_home, show_on_home


@pytest.fixture
def path(tmp_path: Path) -> Path:
    """A list with "Year list" taken off Home, which its backup (``saved``) doesn't have."""
    path = tmp_path / "list.pipit"
    with ListDatabase.create(path) as database, database.bulk("setup") as connection:
        connection.execute("INSERT INTO meta VALUES ('taxonomy_id', ?)", (BASE,))
    return path


@pytest.fixture
def saved(path: Path, tmp_path: Path) -> Path:
    with ListDatabase.open(path) as opened:
        made = backup.snapshot(opened.connection, path, tmp_path / "made", "test")
        with opened.action("Hide") as connection:
            show_on_home(connection, "Year list", shown=False)
    return made


def restore(path: Path, saved: Path) -> int:
    return main(["--backups", str(path.parent / "backups"), "restore", str(path), str(saved)])


def hidden(path: Path) -> set[str]:
    with ListDatabase.open(path) as opened:
        return set(hidden_on_home(opened.connection))


def snapshots(path: Path) -> list[Path]:
    return sorted((path.parent / "backups").rglob("*.zip"))


def test_a_list_not_yet_migrated_is_snapshotted_and_restored_over(
    path: Path, saved: Path, tmp_path: Path
) -> None:
    connection = sqlite3.connect(path, isolation_level=None)
    before_regions(connection)
    connection.close()

    assert restore(path, saved) == 0
    assert hidden(path) == set()

    [kept] = snapshots(path)
    backup.restore(kept, tmp_path / "kept.pipit")
    assert hidden(tmp_path / "kept.pipit") == {"Year list"}


def scribble(path: Path) -> None:
    """Damage the middle of a database, leaving its first page readable."""
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    connection.close()
    data = bytearray(path.read_bytes())
    data[4096 : len(data) // 2] = b"\xa5" * (len(data) // 2 - 4096)
    path.write_bytes(data)


def not_a_database(path: Path) -> None:
    path.write_bytes(b"not a database" * 1000)


def damaged_before_migrating(path: Path) -> None:
    connection = sqlite3.connect(path, isolation_level=None)
    before_regions(connection)
    connection.close()
    scribble(path)


def unreadable_time(path: Path) -> None:
    """Sound as a database, but a trip can't be read, so it can't be snapshotted."""
    connection = sqlite3.connect(path, isolation_level=None)
    connection.execute("PRAGMA ignore_check_constraints = ON")
    connection.execute(
        "INSERT INTO trips(xml_id, location_xml_id, start_date, end_date, start_time, name, ord) "
        "VALUES ('t', 'x', '2026-01-01', '2026-01-02', 'noon-ish', 'Trip', 0)"
    )
    connection.close()


def unreadable_before_migrating(path: Path) -> None:
    unreadable_time(path)
    connection = sqlite3.connect(path, isolation_level=None)
    before_regions(connection)
    connection.close()


def undecodable_text(path: Path) -> None:
    """Python's sqlite3 raises this one itself, without an error code from SQLite."""
    connection = sqlite3.connect(path, isolation_level=None)
    connection.execute(
        "INSERT INTO trips(xml_id, location_xml_id, start_date, end_date, name, ord) "
        "VALUES ('t', 'x', '2026-01-01', '2026-01-02', CAST(x'ff' AS TEXT), 0)"
    )
    connection.close()


def emptied(path: Path) -> None:
    path.write_bytes(b"")


@pytest.mark.parametrize("damage", [
    not_a_database, scribble, damaged_before_migrating, unreadable_time,
    unreadable_before_migrating, undecodable_text, emptied,
])  # fmt: skip
def test_a_damaged_list_stops_the_restore_and_stays_as_it_was(
    path: Path,
    saved: Path,
    capsys: pytest.CaptureFixture[str],
    damage: Callable[[Path], None],
) -> None:
    damage(path)
    before = path.read_bytes()

    assert restore(path, saved) == 1

    error = capsys.readouterr().err
    assert error.startswith(f"error: {path} is damaged")
    assert "Nothing was changed" in error
    assert "move the file away first" in error
    assert path.read_bytes() == before
    assert snapshots(path) == []

    path.rename(path.with_name("damaged.pipit"))  # as the message says
    assert restore(path, saved) == 0
    assert hidden(path) == set()


def garbage(backup_path: Path) -> None:
    backup_path.write_bytes(b"not a zip")


def garbage_inside(backup_path: Path) -> None:
    with zipfile.ZipFile(backup_path, "w") as archive:
        archive.writestr("list.pipit", b"not a database" * 1000)


def no_list_inside(backup_path: Path) -> None:
    with zipfile.ZipFile(backup_path, "w") as archive:
        archive.writestr("list.bsxm", b"")


def corrupt_inside(backup_path: Path) -> None:
    data = bytearray(backup_path.read_bytes())
    data[200:1200] = b"\xa5" * 1000
    backup_path.write_bytes(data)


def scribbled_inside(backup_path: Path) -> None:
    """The first page is sound, so the list's id can still be read."""
    inside = backup_path.with_name("list.pipit")
    with zipfile.ZipFile(backup_path) as archive:
        inside.write_bytes(archive.read("list.pipit"))
    with sqlite3.connect(inside) as connection:
        query = "SELECT rootpage FROM sqlite_schema WHERE name = 'trips'"
        page = connection.execute(query).fetchone()[0]
        size = connection.execute("PRAGMA page_size").fetchone()[0]
    connection.close()
    data = bytearray(inside.read_bytes())
    data[(page - 1) * size : page * size] = b"\xa5" * size
    with zipfile.ZipFile(backup_path, "w") as archive:
        archive.writestr("list.pipit", bytes(data))


def another_program_inside(backup_path: Path) -> None:
    other = backup_path.with_name("other.db")
    with sqlite3.connect(other) as connection:
        connection.execute("CREATE TABLE meta(key, value)")
    connection.close()
    with zipfile.ZipFile(backup_path, "w") as archive:
        archive.write(other, "list.pipit")


def marked_encrypted(backup_path: Path) -> None:
    data = bytearray(backup_path.read_bytes())
    data[data.index(b"PK\x01\x02") + 8] |= 1
    data[data.index(b"PK\x03\x04") + 6] |= 1
    backup_path.write_bytes(data)


def unknown_compression(backup_path: Path) -> None:
    data = bytearray(backup_path.read_bytes())
    data[data.index(b"PK\x01\x02") + 10] = 77
    data[data.index(b"PK\x03\x04") + 8] = 77
    backup_path.write_bytes(data)


BACKUP_DAMAGE = [
    garbage, garbage_inside, no_list_inside, corrupt_inside, scribbled_inside,
    another_program_inside, marked_encrypted, unknown_compression,
]  # fmt: skip


@pytest.mark.parametrize("damage", BACKUP_DAMAGE)
def test_a_damaged_backup_isnt_restored_where_there_is_no_list(
    path: Path,
    saved: Path,
    capsys: pytest.CaptureFixture[str],
    damage: Callable[[Path], None],
) -> None:
    damage(saved)
    path.unlink()
    assert restore(path, saved) == 1
    assert saved.name in capsys.readouterr().err
    assert [file for file in path.parent.glob("*") if file.is_file()] == []


@pytest.mark.parametrize("damage", BACKUP_DAMAGE)
def test_a_damaged_backup_leaves_the_list_as_it_was(
    path: Path,
    saved: Path,
    capsys: pytest.CaptureFixture[str],
    damage: Callable[[Path], None],
) -> None:
    damage(saved)
    assert restore(path, saved) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: ")
    assert saved.name in error
    assert hidden(path) == {"Year list"}
    assert sorted(file.name for file in path.parent.glob("*") if file.is_file()) == ["list.pipit"]


def test_a_locked_list_isnt_called_damaged(
    path: Path, saved: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lock = sqlite3.connect(path, isolation_level=None)
    lock.execute("PRAGMA journal_mode = DELETE")
    lock.execute("BEGIN EXCLUSIVE")
    assert restore(path, saved) == 1
    lock.close()
    assert "error: database is locked" in capsys.readouterr().err
    assert hidden(path) == {"Year list"}


@pytest.mark.parametrize(("change", "message"), [
    ("PRAGMA user_version = 999", "newer Pipit"),
    ("PRAGMA application_id = 1", "not a Pipit list"),
])  # fmt: skip
def test_a_file_this_pipit_cant_open_isnt_replaced(
    path: Path, saved: Path, capsys: pytest.CaptureFixture[str], change: str, message: str
) -> None:
    connection = sqlite3.connect(path, isolation_level=None)
    connection.execute(change)
    connection.close()
    before = path.read_bytes()
    assert restore(path, saved) == 1
    assert message in capsys.readouterr().err
    assert path.read_bytes() == before
