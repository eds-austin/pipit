"""Reading a list from outside Pipit (``pipit.list_reader``, #84): what it gives, that it works
beside Pipit without getting in its way, and that other apps can count on it not changing."""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import sqlite3
from pathlib import Path
from uuid import UUID

import pytest
from test_storage import BASE, FIXTURES, AnyTaxon, before_list_ids

from pipit import list_reader
from pipit.config import paths
from pipit.config.settings import AppSettings, save_settings
from pipit.domain.partial_date import format_partial_date
from pipit.domain.report import Location, Photo
from pipit.domain.values import format_time
from pipit.list_reader import (
    KnownList,
    ListContents,
    ListNeedsUpgradeError,
    ListNotFoundError,
    ListReader,
    ListReadError,
    ListUnreadableError,
    NewerListError,
    NotAListError,
    PhotoLink,
    known_lists,
)
from pipit.storage import backup, migrate
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_report

PINNED = Path(__file__).parents[1] / "fixtures" / "list_reader" / "edge_cases.json"


@pytest.fixture
def path(tmp_path: Path) -> Path:
    """A made-up list with everything in it: sp., hybrids, partial dates, photos, a mammal."""
    return import_bsxm(
        FIXTURES / "edge_cases.bsxm", tmp_path / "edge.pipit", BASE, AnyTaxon()
    ).list_path


def rename_trip(database: ListDatabase, name: str) -> None:
    with database.action("Rename") as c:
        c.execute("UPDATE trips SET name = ? WHERE xml_id = 'trip1'", (name,))


def trip_name(contents: ListContents) -> str | None:
    return next(trip.name for trip in contents.trips if trip.id == "trip1")


# ------------------------------------------------------------------ what it gives


def test_the_interface_is_pinned() -> None:
    """Other apps are built on these. A field or call removed, renamed or changed in meaning
    needs a higher INTERFACE_VERSION, and Eric told that Wingbeat is affected."""
    fields = {
        cls.__name__: {field.name: field.type for field in dataclasses.fields(cls)}
        for cls in vars(list_reader).values()
        if isinstance(cls, type) and dataclasses.is_dataclass(cls)
    }
    photos = "tuple[PhotoLink, ...]"
    assert (list_reader.INTERFACE_VERSION, fields) == (1, {
        "PhotoLink": {"uri": "str", "name": "str | None", "favorite": "bool"},
        "ReadTaxon": {"kind": "str", "taxon_ids": "tuple[str, ...]", "subspecies": "str | None"},
        "ReadSighting": {
            "id": "str", "taxon": "ReadTaxon", "taxonomy_id": "str | None",
            "location_id": "str | None", "date": "str | None", "time": "str | None",
            "trip_id": "str | None", "photos": photos,
        },
        "ReadVisit": {
            "location_id": "str", "date": "str", "start_time": "str | None", "photos": photos,
        },
        "ReadTrip": {
            "id": "str", "name": "str | None", "start_date": "str", "end_date": "str",
            "photos": photos,
        },
        "ReadLocation": {
            "id": "str", "name": "str", "latitude": "float | None", "longitude": "float | None",
            "ancestor_ids": "tuple[str, ...]",
        },
        "ListInfo": {"id": "str", "name": "str", "taxonomy_id": "str"},
        "ListContents": {
            "info": "ListInfo", "sightings": "tuple[ReadSighting, ...]",
            "visits": "tuple[ReadVisit, ...]", "trips": "tuple[ReadTrip, ...]",
            "locations": "tuple[ReadLocation, ...]",
        },
        "KnownList": {"path": "Path", "name": "str", "last_used": "bool"},
    })  # fmt: skip


def test_what_a_list_reads_as_is_pinned(path: Path) -> None:
    """A migration that changes what other apps are given fails here."""
    with ListReader(path) as reader:
        found = json.loads(json.dumps(dataclasses.asdict(reader.read())))
    # The random ids, new in each import.
    assert UUID(found["info"].pop("id")).version == 4
    ids = [sighting.pop("id") for sighting in found["sightings"]]
    assert len({UUID(sighting_id) for sighting_id in ids}) == len(ids)
    assert found == json.loads(PINNED.read_text(encoding="utf-8"))


def test_it_agrees_with_pipits_own_reading(path: Path) -> None:
    def links(photos: list[Photo]) -> tuple[PhotoLink, ...]:
        return tuple(PhotoLink(p.uri, p.name, p.favorite) for p in photos)

    def ancestors(location: Location) -> tuple[str, ...]:
        above = location.parent
        return () if above is None else (above.id, *ancestors(above))

    with ListDatabase.open(path) as database:
        report = load_report(database.connection)
        uuids = [u for (u,) in database.connection.execute(
            "SELECT uuid FROM sightings ORDER BY ord")]  # fmt: skip
        list_id = database.meta("list_id")
    with ListReader(path) as reader:
        found = reader.read()
        assert reader.info() == found.info
    assert (found.info.id, found.info.name, found.info.taxonomy_id) == (list_id, "edge", BASE)
    assert [
        (s.id, s.taxon.kind, s.taxon.taxon_ids, s.taxon.subspecies, s.taxonomy_id, s.location_id,
         s.date, s.time, s.trip_id, s.photos)
        for s in found.sightings
    ] == [
        (uuid, s.taxon.type.value, s.taxon.ids, s.taxon.subspecies, s.taxonomy_id, s.location_id,
         s.date and format_partial_date(s.date), s.time and format_time(s.time), s.trip_id,
         links(s.photos))
        for uuid, s in zip(uuids, report.sightings, strict=True)
    ]  # fmt: skip
    assert [(v.location_id, v.date, v.start_time, v.photos) for v in found.visits] == [
        (v.key.location_id, format_partial_date(v.key.date),
         v.key.start_time and format_time(v.key.start_time), links(v.photos))
        for v in report.visits
    ]  # fmt: skip
    assert [(t.id, t.name, t.start_date, t.end_date, t.photos) for t in found.trips] == [
        (t.id, t.name, format_partial_date(t.start_date), format_partial_date(t.end_date),
         links(t.photos))
        for t in report.trips
    ]  # fmt: skip
    assert {
        place.id: (place.name, place.latitude, place.longitude, place.ancestor_ids)
        for place in found.locations
    } == {
        place.id: (place.name, place.lat_long and float(place.lat_long.latitude),
                   place.lat_long and float(place.lat_long.longitude), ancestors(place))
        for place in report.iter_locations()
    }  # fmt: skip


# ------------------------------------------------------------------ beside Pipit


def test_reading_and_writing_dont_wait_for_each_other(path: Path) -> None:
    with ListDatabase.open(path) as pipit, ListReader(path) as reader:
        pipit.connection.execute("PRAGMA busy_timeout = 0")  # waiting at all would be an error
        reader_connection = reader._connection
        assert reader_connection is not None
        reader_connection.execute("PRAGMA busy_timeout = 0")
        before = reader.read()
        with pipit.action("Rename") as c:
            c.execute("UPDATE trips SET name = 'Half done' WHERE xml_id = 'trip1'")
            assert reader.read() == before  # not what isn't saved yet
        with reader._snapshot() as snapshot:  # a read in progress
            assert snapshot.execute("SELECT count(*) FROM trips").fetchone() == (3,)
            rename_trip(pipit, "Saved meanwhile")
            name = snapshot.execute("SELECT name FROM trips WHERE xml_id = 'trip1'").fetchone()
            assert name == ("Half done",)  # still one moment
        assert not reader_connection.in_transaction
        assert trip_name(reader.read()) == "Saved meanwhile"


def test_it_never_writes_to_the_list(path: Path) -> None:
    before = path.read_bytes()
    with ListReader(path) as reader:
        reader.read()
        assert reader._connection is not None
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader._connection.execute("DELETE FROM trips")
    assert path.read_bytes() == before


def test_closing_pipit_leaves_everything_in_the_lists_own_file(path: Path, tmp_path: Path) -> None:
    """While a reader is open, SQLite wouldn't empty the ``-wal`` file by itself."""
    copy = tmp_path / "copy.pipit"
    with ListReader(path):
        with ListDatabase.open(path) as pipit:
            rename_trip(pipit, "Last change")
        shutil.copy(path, copy)
    with ListReader(copy) as reader:
        assert trip_name(reader.read()) == "Last change"


# ------------------------------------------------------------------ noticing changes


def test_a_change_saved_by_pipit_is_noticed(path: Path) -> None:
    with ListDatabase.open(path) as pipit, ListReader(path) as reader:
        assert reader.has_changed()  # nothing has been read yet
        reader.read()
        assert not reader.has_changed()
        rename_trip(pipit, "Renamed")
        assert reader.has_changed()
        assert reader.has_changed()  # until it's read
        reader.info()
        assert reader.has_changed()
        assert trip_name(reader.read()) == "Renamed"
        assert not reader.has_changed()
        pipit.undo()
        assert reader.has_changed()


def test_a_change_saved_during_a_read_is_noticed_after_it(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read_locations = list_reader._read_locations
    with ListDatabase.open(path) as pipit, ListReader(path) as reader:

        def meanwhile(connection: sqlite3.Connection) -> object:
            rename_trip(pipit, "Meanwhile")
            return read_locations(connection)

        monkeypatch.setattr(list_reader, "_read_locations", meanwhile)
        assert trip_name(reader.read()) == "Spring & fun"
        monkeypatch.undo()
        assert reader.has_changed()
        assert trip_name(reader.read()) == "Meanwhile"


def test_a_restore_in_place_is_noticed(path: Path, tmp_path: Path) -> None:
    with ListDatabase.open(path) as pipit:
        saved = backup.snapshot(pipit.connection, path, tmp_path / "backups", "test")
        rename_trip(pipit, "After the backup")
    with ListReader(path) as reader:
        before = reader.read()
        assert trip_name(before) == "After the backup"
        backup.restore(saved, path)
        assert reader.has_changed()
        after = reader.read()
        assert trip_name(after) == "Spring & fun"
        assert after.info == before.info
        assert not reader.has_changed()
        with ListDatabase.open(path) as pipit:  # and changes to the restored one
            rename_trip(pipit, "Later")
            assert reader.has_changed()


def test_a_list_that_goes_away_and_comes_back(path: Path, tmp_path: Path) -> None:
    with ListReader(path) as reader:
        before = reader.read()
        path.rename(tmp_path / "elsewhere")
        assert reader.has_changed()
        with pytest.raises(ListNotFoundError):
            reader.read()
        (tmp_path / "elsewhere").rename(path)
        assert reader.read() == before


# ------------------------------------------------------------------ lists it refuses


def test_no_file(tmp_path: Path) -> None:
    with pytest.raises(ListNotFoundError, match="no list at"):
        ListReader(tmp_path / "none.pipit")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("content", [b"", b"Not a database, but long enough to be read as one" * 9])
def test_another_kind_of_file(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "other.pipit"
    path.write_bytes(content)
    with pytest.raises(NotAListError, match=r"other\.pipit is not a Pipit list"):
        ListReader(path)
    assert path.read_bytes() == content


def test_another_programs_database(tmp_path: Path) -> None:
    path = tmp_path / "other.pipit"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE trips(id)")
    connection.close()
    with pytest.raises(NotAListError):
        ListReader(path)


def test_an_older_pipits_list_is_refused_and_not_migrated(path: Path) -> None:
    with ListDatabase.open(path) as old:
        before_list_ids(old.connection)
    with pytest.raises(ListNeedsUpgradeError, match="Open it in Pipit"):
        ListReader(path)
    connection = sqlite3.connect(path)
    assert migrate.current_version(connection) == 8
    connection.close()


def test_a_newer_pipits_list(path: Path) -> None:
    with ListDatabase.open(path) as database, ListReader(path) as reader:
        # Upgraded by a newer Pipit while it's open here: noticed too.
        database.connection.execute(f"PRAGMA user_version = {migrate.latest_version() + 1}")
        with pytest.raises(NewerListError, match="newer Pipit"):
            reader.read()
    with pytest.raises(NewerListError):
        ListReader(path)


def test_a_damaged_list(path: Path) -> None:
    content = bytearray(path.read_bytes())
    content[4096:] = b"\xff" * (len(content) - 4096)
    path.write_bytes(content)
    with pytest.raises(ListUnreadableError, match="can't be read"):
        ListReader(path)


def test_a_stored_value_that_makes_no_sense(path: Path) -> None:
    with ListDatabase.open(path) as database:
        database.connection.execute("DELETE FROM sighting_taxa")
    with ListReader(path) as reader, pytest.raises(ListUnreadableError):
        reader.read()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
def test_a_list_without_permission(path: Path) -> None:
    path.chmod(0)
    with pytest.raises(ListUnreadableError):
        ListReader(path)


def test_every_refusal_is_a_list_read_error() -> None:
    for error in (ListNotFoundError, NotAListError, ListNeedsUpgradeError, NewerListError,
                  ListUnreadableError):  # fmt: skip
        assert issubclass(error, ListReadError)


# ------------------------------------------------------------------ finding lists


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    return tmp_path


def in_folder(name: str) -> Path:
    path = paths.lists_dir() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")  # finding a list doesn't open it
    return path


def test_no_pipit_folders(home: Path) -> None:
    assert known_lists() == ()
    assert list(home.iterdir()) == []


def test_lists_in_the_folder_by_name(home: Path) -> None:
    second, first = in_folder("World.pipit"), in_folder("Mammals.pipit")
    in_folder("World.pipit-wal")
    in_folder("notes.txt")
    (paths.lists_dir() / "Folder.pipit").mkdir()
    assert known_lists() == (
        KnownList(first, "Mammals", last_used=False),
        KnownList(second, "World", last_used=False),
    )


def test_a_last_list_elsewhere(home: Path) -> None:
    inside = in_folder("World.pipit")
    elsewhere = home / "Yard.pipit"
    elsewhere.write_bytes(b"")
    save_settings(AppSettings(last_list=str(elsewhere)))
    assert known_lists() == (
        KnownList(inside, "World", last_used=False),
        KnownList(elsewhere, "Yard", last_used=True),
    )


def test_a_last_list_in_the_folder_is_given_once(home: Path) -> None:
    inside = in_folder("World.pipit")
    save_settings(AppSettings(last_list=str(inside)))
    assert known_lists() == (KnownList(inside, "World", last_used=True),)
    link = home / "link"
    link.symlink_to(paths.lists_dir())
    save_settings(AppSettings(last_list=str(link / "World.pipit")))
    assert known_lists() == (KnownList(inside, "World", last_used=True),)


@pytest.mark.parametrize("last", ["", "/gone/World.pipit", "relative.pipit"])
def test_a_last_list_that_isnt_there(
    home: Path, monkeypatch: pytest.MonkeyPatch, last: str
) -> None:
    monkeypatch.chdir(home)
    (home / "relative.pipit").write_bytes(b"")
    inside = in_folder("World.pipit")
    save_settings(AppSettings(last_list=last))
    assert known_lists() == (KnownList(inside, "World", last_used=False),)
