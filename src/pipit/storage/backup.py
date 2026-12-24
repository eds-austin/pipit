"""Backups of a list: a zip with a consistent copy of the database and the same list as a
Scythebill ``.bsxm``, so every backup can also be opened in Scythebill.

- ``daily_backup``: at most one per day, rotated to keep 7 daily, 5 weekly and 12 monthly.
- ``snapshot``: before an import, a taxonomy upgrade, a merge or a schema migration; named
  ``pre-<operation>-<time>`` and never rotated away.
- ``restore``: replace a list with the database inside a backup (the current list is
  snapshotted first). The list's id comes from the backup or, if that's from before lists had
  ids, stays the one of the list it replaces.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import tempfile
import zipfile
import zlib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from pipit.bsxm.writer import write_bsxm
from pipit.storage import migrate
from pipit.storage.database import ListDatabase, connect
from pipit.storage.repository import load_report

KEEP_DAILY = 7
KEEP_WEEKLY = 5
KEEP_MONTHLY = 12

#: What SQLite answers for a damaged list, a file that isn't a database, and one with no meta.
_DAMAGED = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_ERROR})


class DamagedListError(Exception):
    """The list a backup would replace is too damaged to snapshot first: nothing was changed."""


class DamagedBackupError(Exception):
    """A backup that can't be read: the list it would replace stays as it was."""


@dataclass(frozen=True, slots=True)
class Backup:
    path: Path

    @property
    def day(self) -> date | None:
        """The day of a dated (rotating) backup; None for snapshots."""
        try:
            return date.fromisoformat(self.path.stem)
        except ValueError:
            return None


def backup_folder(backups_root: Path, list_path: Path) -> Path:
    return backups_root / list_path.stem


def _write_zip(connection: sqlite3.Connection, list_path: Path, target: Path) -> Path:
    """Write the zip next to its final name, then rename: never a half-written backup."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        copy_path = Path(scratch) / list_path.name
        copy = sqlite3.connect(copy_path)
        try:
            connection.backup(copy)
        finally:
            copy.close()
        exported = write_bsxm(load_report(connection))
        partial = target.with_name(target.name + ".partial")
        with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(copy_path, list_path.name)
            archive.writestr(list_path.stem + ".bsxm", exported)
        with zipfile.ZipFile(partial) as check:
            if check.testzip() is not None:
                raise OSError(f"backup {target.name} failed its check")
        partial.replace(target)
    return target


def snapshot(
    connection: sqlite3.Connection, list_path: Path, backups_root: Path, operation: str
) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    name = f"pre-{operation}-{stamp}.zip"
    return _write_zip(connection, list_path, backup_folder(backups_root, list_path) / name)


def snapshot_before_restore(list_path: Path, backups_root: Path) -> Path:
    """Snapshot the list a backup is about to replace, migrating it first if needed, as only a
    migrated list can be read. A damaged one is left as it is."""
    damaged = DamagedListError(
        f"{list_path} is damaged, so it can't be backed up first. Nothing was changed. "
        "To restore, move the file away first, then run this again."
    )
    if list_path.stat().st_size == 0:  # to SQLite, an empty database
        raise damaged
    try:
        # Read-only until it's known to be a sound list, so any other file stays as it was.
        with contextlib.closing(connect(list_path, read_only=True)) as connection:
            if not _is_sound(connection):
                raise damaged
            if not _is_list(connection):
                raise migrate.SchemaError(f"{list_path.name} is not a Pipit list")
            if migrate.pending(connection):
                _try_migrating(connection)
        with ListDatabase.open(list_path) as current:
            return snapshot(current.connection, list_path, backups_root, "restore")
    except sqlite3.DatabaseError as error:
        if not _is_damage(error):
            raise
        raise damaged from error
    except (ValueError, LookupError) as error:  # sound as a database, but not as a list
        raise damaged from error


def _try_migrating(connection: sqlite3.Connection) -> None:
    """Migrate a copy in memory and read it as a snapshot does, raising what goes wrong: the
    list itself is only migrated once that's known to work."""
    with contextlib.closing(sqlite3.connect(":memory:", isolation_level=None)) as copy:
        connection.backup(copy)
        migrate.migrate(copy)
        write_bsxm(load_report(copy))


def daily_backup(
    connection: sqlite3.Connection,
    list_path: Path,
    backups_root: Path,
    today: date | None = None,
) -> Path | None:
    """Make today's backup if there is none yet, then rotate. Returns the new backup."""
    today = today or datetime.now(UTC).date()
    folder = backup_folder(backups_root, list_path)
    target = folder / f"{today.isoformat()}.zip"
    created = None
    if not target.exists():
        created = _write_zip(connection, list_path, target)
    rotate(folder)
    return created


def dated_backups(folder: Path) -> list[Backup]:
    backups = [Backup(path) for path in folder.glob("*.zip")] if folder.is_dir() else []
    return sorted((b for b in backups if b.day is not None), key=lambda b: b.path.stem)


def to_keep(days: list[date]) -> set[date]:
    """7 most recent days, the latest backup of each of the 5 most recent weeks, and of
    each of the 12 most recent months."""
    ordered = sorted(days, reverse=True)
    keep = set(ordered[:KEEP_DAILY])
    weeks: dict[tuple[int, int], date] = {}
    months: dict[tuple[int, int], date] = {}
    for day in ordered:
        week = day.isocalendar()
        weeks.setdefault((week.year, week.week), day)
        months.setdefault((day.year, day.month), day)
    keep |= set(sorted(weeks.values(), reverse=True)[:KEEP_WEEKLY])
    keep |= set(sorted(months.values(), reverse=True)[:KEEP_MONTHLY])
    return keep


def rotate(folder: Path) -> list[Path]:
    backups = dated_backups(folder)
    keep = to_keep([b.day for b in backups if b.day is not None])
    removed = []
    for backup in backups:
        if backup.day not in keep:
            backup.path.unlink()
            removed.append(backup.path)
    return removed


def _is_damage(error: sqlite3.DatabaseError) -> bool:
    """Whether the file itself is at fault, rather than it being locked, say."""
    code = getattr(error, "sqlite_errorcode", None)
    if code is None:  # raised by Python, not SQLite: text that isn't UTF-8
        return isinstance(error, sqlite3.OperationalError)
    return code & 0xFF in _DAMAGED  # the low byte is the primary code


def _is_sound(connection: sqlite3.Connection) -> bool:
    return bool(connection.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok")


def _is_list(connection: sqlite3.Connection) -> bool:
    found = connection.execute("PRAGMA application_id").fetchone()[0]
    return bool(found == migrate.APPLICATION_ID)


def _read_list_id(list_path: Path) -> str | None:
    """The id of the list at ``list_path``. None if there's no list, it's from before lists had
    ids, or it's too damaged to read, which mustn't stop a restore. Any other failure (it's
    locked, say) does stop it, as going on would lose the id."""
    if not list_path.is_file():
        return None
    try:
        with contextlib.closing(connect(list_path, read_only=True)) as connection:
            row = connection.execute("SELECT value FROM meta WHERE key = 'list_id'").fetchone()
    except sqlite3.DatabaseError as error:
        if not _is_damage(error):
            raise
        return None
    return str(row[0]) if row else None


def _prepare(restored: Path, list_id: str | None) -> None:
    """Check that a restored file is a sound list, and give it ``list_id`` if it has no id: its
    backup is from before lists had them. In row 0, as the migration puts it
    (``0009_list_id.sql``), which then leaves it be."""
    with contextlib.closing(connect(restored)) as connection:
        if not _is_sound(connection):
            raise DamagedBackupError("the list inside fails SQLite's check")
        if not _is_list(connection):
            raise DamagedBackupError("the file inside is not a Pipit list")
        if list_id is None:
            return
        if not connection.execute("SELECT 1 FROM meta WHERE key = 'list_id'").fetchone():
            connection.execute(
                "INSERT INTO meta(rowid, key, value) VALUES (0, 'list_id', ?)", (list_id,)
            )


def _read_backup(backup: Path) -> bytes:
    """The list database inside ``backup``."""
    try:
        with zipfile.ZipFile(backup) as archive:
            names = [name for name in archive.namelist() if name.endswith(".pipit")]
            if len(names) != 1:
                raise DamagedBackupError(f"{backup.name} does not contain one list")
            return archive.read(names[0])
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as error:
        # RuntimeError: marked as encrypted, or as compressed in a way Python doesn't know
        raise DamagedBackupError(f"{backup.name} is damaged: {error}") from error


def restore(backup: Path, list_path: Path) -> None:
    """Replace ``list_path`` with the database in ``backup``. The list must be closed."""
    list_id = _read_list_id(list_path)
    stored = _read_backup(backup)
    with tempfile.NamedTemporaryFile(dir=list_path.parent, delete=False) as handle:
        handle.write(stored)
        handle.flush()
        os.fsync(handle.fileno())
        temporary = Path(handle.name)
    try:
        _prepare(temporary, list_id)
    except BaseException as error:  # the list stays as it was
        for suffix in ("", "-wal", "-shm"):
            Path(str(temporary) + suffix).unlink(missing_ok=True)
        if isinstance(error, DamagedBackupError) or (
            isinstance(error, sqlite3.DatabaseError) and _is_damage(error)
        ):
            raise DamagedBackupError(f"{backup.name} is damaged: {error}") from error
        raise
    for suffix in ("-wal", "-shm"):
        Path(str(list_path) + suffix).unlink(missing_ok=True)
    temporary.replace(list_path)


def latest_backup(backups_root: Path, list_path: Path) -> Path | None:
    folder = backup_folder(backups_root, list_path)
    if not folder.is_dir():
        return None
    candidates = sorted(folder.glob("*.zip"), key=lambda path: path.stat().st_mtime)
    return candidates[-1] if candidates else None
