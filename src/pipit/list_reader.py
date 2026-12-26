"""Reading a list from outside Pipit: the interface other apps (Wingbeat) use.

``known_lists()`` finds the lists Pipit knows of, and ``ListReader`` reads one, whether or not
Pipit has it open. Nothing here writes to a list, migrates one or waits for Pipit, and callers
see only the plain values below: never SQL, table names or a connection. docs/LIST_READER.md is
the guide, with how long each id lasts. ``pipit.photo_links`` changes a list's photo links.

``INTERFACE_VERSION`` goes up when a change would break a reader. The tests pin every field, and
what a list with everything in it reads as.
"""

from __future__ import annotations

import os
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType

from pipit.config import paths
from pipit.config.settings import load_settings
from pipit.storage import migrate
from pipit.storage.database import connect
from pipit_taxonomy.taxa.taxon_rows import decode, taxon_columns

#: Raised when a change would break a reader: a field or call removed, renamed, or meaning
#: something else. A new field or call leaves it alone. It covers ``pipit.photo_links`` too.
INTERFACE_VERSION = 1

_LIST_SUFFIX = ".pipit"

# ------------------------------------------------------------------ errors


class ListReadError(Exception):
    """A list can't be read. Its message is fit to show; the subclasses say why."""


class ListNotFoundError(ListReadError):
    """There's no file at the path."""


class NotAListError(ListReadError):
    """The file isn't a Pipit list."""


class ListNeedsUpgradeError(ListReadError):
    """The list is from an older Pipit. Opening it in Pipit upgrades it."""


class NewerListError(ListReadError):
    """The list is from a newer Pipit than the one installed."""


class ListUnreadableError(ListReadError):
    """The list is damaged, locked, or in a folder that can't be read. Trying again may help."""


# ------------------------------------------------------------------ values


@dataclass(frozen=True, slots=True)
class PhotoLink:
    """A photo link on a sighting, visit or trip."""

    uri: str
    name: str | None
    favorite: bool


@dataclass(frozen=True, slots=True)
class ReadTaxon:
    """What a sighting is of. ``kind`` is "single" (one taxon of any rank), "sp", "hybrid", or
    "ssp": one taxon and the name of a subspecies that only another taxonomy has. A sp. or
    hybrid has two or more ``taxon_ids``, sorted; the others have one."""

    kind: str
    taxon_ids: tuple[str, ...]
    subspecies: str | None  # "ssp" only


@dataclass(frozen=True, slots=True)
class ReadSighting:
    id: str  # permanent
    taxon: ReadTaxon
    #: None for a bird, in the list's own taxonomy (``ListInfo.taxonomy_id``). Otherwise the id
    #: of one of the list's added taxonomies (mammals, say), which ``taxon`` is in.
    taxonomy_id: str | None
    location_id: str | None
    date: str | None  # as Pipit writes it: "2026-05-12", or partial: "2026-05", "M05-12"
    time: str | None  # "HH:mm"
    trip_id: str | None
    photos: tuple[PhotoLink, ...]


@dataclass(frozen=True, slots=True)
class ReadVisit:
    """A visit has no id: its location, date and start time together are its key."""

    location_id: str  # may be of no location in the list, as in Scythebill
    date: str
    start_time: str | None  # "HH:mm"
    photos: tuple[PhotoLink, ...]


@dataclass(frozen=True, slots=True)
class ReadTrip:
    id: str
    name: str | None
    start_date: str
    end_date: str
    photos: tuple[PhotoLink, ...]


@dataclass(frozen=True, slots=True)
class ReadLocation:
    id: str
    name: str
    latitude: float | None  # None exactly when ``longitude`` is
    longitude: float | None
    ancestor_ids: tuple[str, ...]  # nearest first: its parent, then its parent's parent


@dataclass(frozen=True, slots=True)
class ListInfo:
    id: str  # permanent
    name: str
    taxonomy_id: str  # the eBird/Clements release its birds are in, such as "clements2026"


@dataclass(frozen=True, slots=True)
class ListContents:
    """A list at one moment. The sightings, visits and trips are in the list's order."""

    info: ListInfo
    sightings: tuple[ReadSighting, ...]
    visits: tuple[ReadVisit, ...]
    trips: tuple[ReadTrip, ...]
    locations: tuple[ReadLocation, ...]


# ------------------------------------------------------------------ finding lists


@dataclass(frozen=True, slots=True)
class KnownList:
    path: Path
    name: str
    last_used: bool  # the list Pipit reopens when it starts


def known_lists() -> tuple[KnownList, ...]:
    """The lists in Pipit's lists folder, by name, and the last list used, wherever it is. Each
    file is given once, whether or not it can be read: opening it says what's wrong."""
    folder = paths.lists_dir()
    try:
        found = sorted(path for path in folder.iterdir()
                       if path.suffix == _LIST_SUFFIX and path.is_file())  # fmt: skip
    except OSError:  # no folder yet, or one that can't be read
        found = []
    by_file: dict[Path, Path] = {}
    for path in found:
        by_file.setdefault(path.resolve(), path)
    last_file = None
    last = Path(load_settings().last_list)
    # A relative path (from ``pipit --list``, in an older Pipit) means nothing here.
    if last.is_absolute() and last.is_file():
        last_file = last.resolve()
        by_file.setdefault(last_file, last)
    return tuple(KnownList(path, path.stem, file == last_file) for file, path in by_file.items())


# ------------------------------------------------------------------ reading


class ListReader:
    """Reads one list. Opening one raises a ``ListReadError`` if the list can't be read.

    Keep it open to use ``has_changed``. Use it only in the thread that opened it, and close it
    when done (or use it in a ``with``)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._connection: sqlite3.Connection | None = None
        self._file: tuple[int, int] | None = None  # the file _connection has open
        self._version_read: int | None = None  # SQLite's data_version at the last read()
        try:
            self.info()
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> ListReader:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
        self._connection = None
        self._file = None
        self._version_read = None

    def info(self) -> ListInfo:
        """The list's id, name and taxonomy, as they are now. Quick, and not a ``read``:
        ``has_changed`` still answers for the last one."""
        with self._snapshot() as connection:
            return self._info(connection)

    def read(self) -> ListContents:
        """Everything in the list, all from one moment."""
        with self._snapshot() as connection:
            # Inside the snapshot, so a change saved while reading is still noticed after.
            version = _data_version(connection)
            contents = ListContents(
                self._info(connection),
                *_read_records(connection),
                locations=_read_locations(connection),
            )
        self._version_read = version
        return contents

    def has_changed(self) -> bool:
        """Whether the list may have changed since the last ``read`` (True before the first).

        False is certain. True can also mean something ``read`` doesn't give was saved, such as
        the draft of what's being entered. A backup restored over the list, or the file going
        away, is a change too."""
        if self._connection is None or self._version_read is None:
            return True
        try:
            if file_id(self.path) != self._file:
                return True
            return _data_version(self._connection) != self._version_read
        except (OSError, sqlite3.Error):
            return True  # the next read says what's wrong

    # -------------------------------------------------------------- internals

    @contextmanager
    def _snapshot(self) -> Iterator[sqlite3.Connection]:
        """One read transaction on the file now at the path, once it's known to be a list this
        Pipit reads: checked every time, as Pipit may have been updated since the last."""
        name = self.path.name
        try:
            connection = self._connect()
            connection.execute("BEGIN")
            try:
                check_list(connection, name)
                yield connection
            finally:
                if connection.in_transaction:  # nothing was written: this only ends the read
                    connection.execute("ROLLBACK")
        except FileNotFoundError as error:
            raise ListNotFoundError(f"There's no list at {self.path}") from error
        except sqlite3.DatabaseError as error:
            if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_NOTADB:
                raise NotAListError(f"{name} is not a Pipit list") from error
            raise ListUnreadableError(f"{name} can't be read: {error}") from error
        except (OSError, ValueError, LookupError) as error:
            raise ListUnreadableError(f"{name} can't be read: {error}") from error

    def _connect(self) -> sqlite3.Connection:
        """The open connection, or a new one if there's none or a restore has put another file
        at the path (the old connection would go on reading the old file)."""
        file = file_id(self.path)
        if self._connection is not None and file == self._file:
            return self._connection
        self.close()
        while True:
            connection = connect(self.path, read_only=True)
            try:
                opened = file_id(self.path)
            except BaseException:
                connection.close()
                raise
            if opened == file:
                self._connection = connection
                self._file = file
                return connection
            connection.close()  # replaced while it was being opened
            file = opened

    def _info(self, connection: sqlite3.Connection) -> ListInfo:
        meta = dict(
            connection.execute(
                "SELECT key, value FROM meta WHERE key IN ('list_id', 'taxonomy_id')"
            )
        )
        if len(meta) != 2:
            raise ValueError("its id or taxonomy is missing")
        return ListInfo(meta["list_id"], self.path.stem, meta["taxonomy_id"])


def check_list(connection: sqlite3.Connection, name: str) -> None:
    """Raise the error for a file that isn't a list this Pipit reads as it is. For Pipit's own
    use (``pipit.photo_links``): not part of the interface."""
    application_id = connection.execute("PRAGMA application_id").fetchone()[0]
    if application_id != migrate.APPLICATION_ID:
        raise NotAListError(f"{name} is not a Pipit list")
    version = migrate.current_version(connection)
    if version > migrate.latest_version():
        raise NewerListError(f"{name} was made by a newer Pipit than the one installed")
    if version < migrate.latest_version():
        raise ListNeedsUpgradeError(
            f"{name} is from an older Pipit. Open it in Pipit to upgrade it"
        )


def file_id(path: Path) -> tuple[int, int]:
    """Which file is at the path. A connection keeps its file's number from being used again."""
    found = os.stat(path)
    return found.st_dev, found.st_ino


def _data_version(connection: sqlite3.Connection) -> int:
    """A number that differs, on the same connection, once another has saved a change. (The
    file's modification time doesn't: a change goes to the ``-wal`` file first.)"""
    version: int = connection.execute("PRAGMA data_version").fetchone()[0]
    return version


def _read_records(
    connection: sqlite3.Connection,
) -> tuple[tuple[ReadSighting, ...], tuple[ReadVisit, ...], tuple[ReadTrip, ...]]:
    on_sightings, on_visits, on_trips = (
        _read_photos(connection, owner) for owner in ("sighting_id", "visit_id", "trip_id")
    )
    sightings = []
    for (row, uuid, taxonomy_id, location_id, date, time, trip_id, *taxon) in connection.execute(
        "SELECT id, uuid, taxonomy_id, location_xml_id, date, time, trip_xml_id, "
        f"{taxon_columns()} FROM sightings ORDER BY ord, id"
    ):  # fmt: skip
        stored = decode(*taxon)
        sightings.append(
            ReadSighting(
                uuid,
                ReadTaxon(stored.type.value, stored.ids, stored.subspecies),
                taxonomy_id, location_id, date, time or None, trip_id,
                on_sightings.get(row, ()),
            )
        )  # fmt: skip
    visits = tuple(
        ReadVisit(location_id, date, start_time or None, on_visits.get(row, ()))
        for row, location_id, date, start_time in connection.execute(
            "SELECT id, location_xml_id, date, start_time FROM visits ORDER BY ord, id"
        )
    )
    trips = tuple(
        ReadTrip(xml_id, name, start_date, end_date, on_trips.get(row, ()))
        for row, xml_id, name, start_date, end_date in connection.execute(
            "SELECT id, xml_id, name, start_date, end_date FROM trips ORDER BY ord, id"
        )
    )
    return tuple(sightings), visits, trips


def _read_photos(connection: sqlite3.Connection, owner: str) -> dict[int, tuple[PhotoLink, ...]]:
    photos: dict[int, list[PhotoLink]] = defaultdict(list)
    for row, uri, name, favorite in connection.execute(
        f"SELECT {owner}, uri, name, favorite FROM photos WHERE {owner} IS NOT NULL "
        "ORDER BY ord, id"
    ):
        photos[row].append(PhotoLink(uri, name, bool(favorite)))
    return {row: tuple(links) for row, links in photos.items()}


def _read_locations(connection: sqlite3.Connection) -> tuple[ReadLocation, ...]:
    ancestors: dict[int, list[str]] = defaultdict(list)
    for row, ancestor_id in connection.execute(
        "SELECT c.descendant, a.xml_id FROM location_closure c JOIN locations a "
        "ON a.id = c.ancestor WHERE c.depth > 0 ORDER BY c.descendant, c.depth"
    ):
        ancestors[row].append(ancestor_id)
    return tuple(
        ReadLocation(
            xml_id, name,
            None if latitude is None else float(latitude),
            None if longitude is None else float(longitude),
            tuple(ancestors.get(row, ())),
        )
        for row, xml_id, name, latitude, longitude in connection.execute(
            "SELECT id, xml_id, name, latitude, longitude FROM locations ORDER BY id"
        )
    )  # fmt: skip
