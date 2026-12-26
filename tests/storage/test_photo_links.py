"""Changing photo links from outside Pipit (``pipit.photo_links``, #85): what a call does, that
it's all or nothing and beside Pipit, and that Pipit's undo stays right around it."""

from __future__ import annotations

import dataclasses
import importlib.util
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_storage import BASE, FIXTURES, AnyTaxon, before_list_ids, dump

from pipit import list_reader, photo_links
from pipit.list_reader import (
    ListContents,
    ListNeedsUpgradeError,
    ListNotFoundError,
    ListReader,
    NotAListError,
    PhotoLink,
)
from pipit.photo_links import (
    AddLink,
    ChangeLink,
    InvalidLinkError,
    LinkChange,
    ListBusyError,
    ListNotSavedError,
    NotFound,
    PhotoLinksError,
    RemoveLink,
    SavedLinks,
    SightingTarget,
    Target,
    TripTarget,
    VisitTarget,
    WrongListError,
    save_photo_links,
)
from pipit.storage import integrity, migrate
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm

TRIP = TripTarget("trip2")  # no links yet
VISIT = VisitTarget("weird", "2025-05-07", "06:30")  # one, named "boat"
UNTIMED = VisitTarget("pk1", "2025-05-03", None)
BOAT = PhotoLink("https://example.org/boat.png", "boat", False)
A, B, C = (f"file:///photos/{name}.jpg" for name in "abc")


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return import_bsxm(
        FIXTURES / "edge_cases.bsxm", tmp_path / "edge.pipit", BASE, AnyTaxon()
    ).list_path


def read(path: Path) -> ListContents:
    with ListReader(path) as reader:
        return reader.read()


def change(path: Path, *changes: LinkChange) -> SavedLinks:
    return save_photo_links(path, read(path).info.id, changes)


def links(path: Path, target: Target) -> tuple[PhotoLink, ...]:
    contents = read(path)
    match target:
        case SightingTarget(uuid):
            return next(s.photos for s in contents.sightings if s.id == uuid)
        case VisitTarget(location_id, date, start_time):
            key = (location_id, date, start_time)
            return next(
                v.photos for v in contents.visits if (v.location_id, v.date, v.start_time) == key
            )
        case TripTarget(xml_id):
            return next(t.photos for t in contents.trips if t.id == xml_id)


def plain(*uris: str) -> tuple[PhotoLink, ...]:
    return tuple(PhotoLink(uri, None, False) for uri in uris)


def sighting(path: Path, position: int) -> SightingTarget:
    return SightingTarget(read(path).sightings[position].id)


def without_photos(path: Path) -> dict[str, list[tuple[object, ...]]]:
    with ListDatabase.open(path) as database:
        tables = dump(database.connection)
    del tables["photos"]
    return tables


# ------------------------------------------------------------------ what it does


def test_the_interface_is_pinned() -> None:
    """As ``test_list_reader``'s: a change here that breaks a caller needs a higher
    INTERFACE_VERSION, and Eric told that Wingbeat is affected."""
    fields = {
        cls.__name__: {field.name: field.type for field in dataclasses.fields(cls)}
        for cls in vars(photo_links).values()
        if isinstance(cls, type)
        and dataclasses.is_dataclass(cls)
        and cls.__module__ == photo_links.__name__
    }
    assert (list_reader.INTERFACE_VERSION, fields) == (1, {
        "SightingTarget": {"id": "str"},
        "VisitTarget": {"location_id": "str", "date": "str", "start_time": "str | None"},
        "TripTarget": {"id": "str"},
        "AddLink": {"target": "Target", "uri": "str"},
        "ChangeLink": {"target": "Target", "uri": "str", "new_uri": "str"},
        "RemoveLink": {"target": "Target", "uri": "str"},
        "NotFound": {"change": "LinkChange", "missing": "str"},
        "SavedLinks": {"not_found": "tuple[NotFound, ...]"},
    })  # fmt: skip


@pytest.mark.parametrize("kind", ["sighting", "visit", "untimed visit", "trip"])
def test_adding_changing_and_removing(path: Path, kind: str) -> None:
    target = {"sighting": sighting(path, 0), "visit": VISIT, "untimed visit": UNTIMED,
              "trip": TRIP}[kind]  # fmt: skip
    others = without_photos(path)
    before = links(path, target)
    assert change(path, AddLink(target, A), AddLink(target, B)) == SavedLinks(())
    assert links(path, target) == before + plain(A, B)
    assert change(path, ChangeLink(target, A, C)) == SavedLinks(())
    assert links(path, target) == before + plain(C, B)  # in its place
    assert change(path, RemoveLink(target, C), RemoveLink(target, B)) == SavedLinks(())
    assert links(path, target) == before
    assert without_photos(path) == others
    with ListDatabase.open(path) as database:
        assert integrity.check(database.connection) == []


def test_links_it_wasnt_asked_about_stay_as_they_are(path: Path) -> None:
    before = read(path)
    change(path, AddLink(TripTarget("trip1"), A), AddLink(VISIT, B), AddLink(sighting(path, 5), C))
    change(path, ChangeLink(VISIT, B, C), RemoveLink(TripTarget("trip1"), A))
    change(path, RemoveLink(VISIT, C), RemoveLink(sighting(path, 5), C))
    assert read(path) == before


def test_a_changed_link_keeps_its_name_and_favourite(path: Path) -> None:
    trip = TripTarget("trip1")
    first, *rest = links(path, trip)
    assert (first.name, first.favorite) == ("Best", True)
    change(path, ChangeLink(trip, first.uri, A))
    assert links(path, trip) == (PhotoLink(A, "Best", True), *rest)


def test_a_link_that_is_there_already_isnt_added_again(path: Path) -> None:
    change(path, AddLink(TRIP, A), AddLink(TRIP, A))
    change(path, AddLink(TRIP, A), AddLink(VISIT, BOAT.uri))
    assert links(path, TRIP) == plain(A)
    assert links(path, VISIT) == (BOAT,)


def test_changes_name_links_as_they_were(path: Path) -> None:
    change(path, AddLink(TRIP, A), AddLink(TRIP, B))
    change(path, ChangeLink(TRIP, A, B), ChangeLink(TRIP, B, A))  # two files swapped names
    assert links(path, TRIP) == plain(B, A)
    change(path, ChangeLink(TRIP, B, C), ChangeLink(TRIP, A, B), AddLink(TRIP, A))
    assert links(path, TRIP) == plain(C, B, A)
    change(path, ChangeLink(TRIP, C, B))  # it has that one already
    assert links(path, TRIP) == plain(B, A)
    change(path, RemoveLink(TRIP, B), AddLink(TRIP, B))
    assert links(path, TRIP) == plain(A, B)


def test_of_two_links_with_one_uri_the_plain_one_is_meant(path: Path) -> None:
    change(path, AddLink(VISIT, A))
    with ListDatabase.open(path) as database, database.bulk("Twice") as connection:
        connection.execute("UPDATE photos SET uri = ? WHERE uri = ?", (BOAT.uri, A))
    assert links(path, VISIT) == (BOAT, *plain(BOAT.uri))
    change(path, RemoveLink(VISIT, BOAT.uri))
    assert links(path, VISIT) == (BOAT,)


def test_a_uri_is_stored_as_pipit_keeps_it(path: Path) -> None:
    """``file://localhost/`` (from macOS) as importing a ``.bsxm`` stores it."""
    change(path, AddLink(TRIP, "file://localhost/photos/a.jpg"))
    assert links(path, TRIP) == plain("file:/photos/a.jpg")
    change(path, RemoveLink(TRIP, "file://localhost/photos/a.jpg"))
    assert links(path, TRIP) == ()


# ------------------------------------------------------------------ what isn't there


def test_whats_gone_is_skipped_and_named(path: Path) -> None:
    changes = [
        AddLink(SightingTarget("no such id"), A),
        ChangeLink(TRIP, A, B),
        AddLink(TRIP, C),
        RemoveLink(VisitTarget("pk1", "2025-05-03", "09:00"), A),
        RemoveLink(TRIP, A.replace("a", "z")),
        AddLink(TripTarget("trip99"), A),
    ]
    assert change(path, *changes).not_found == (
        NotFound(changes[0], "target"),
        NotFound(changes[1], "link"),
        NotFound(changes[3], "target"),
        NotFound(changes[4], "link"),
        NotFound(changes[5], "target"),
    )
    assert links(path, TRIP) == plain(C)


def test_repeating_a_call_changes_nothing(path: Path) -> None:
    changes = [AddLink(TRIP, A), RemoveLink(VISIT, BOAT.uri)]
    change(path, *changes)
    with ListReader(path) as reader:
        reader.read()
        assert change(path, *changes).not_found == (NotFound(changes[1], "link"),)
        assert not reader.has_changed()  # not even a write


# ------------------------------------------------------------------ all or nothing


@pytest.mark.parametrize("uri", [
    "", "photo.jpg", "/photos/a.jpg", "file:///my photos/a.jpg", "file:///a\n.jpg",
    "file:///a\x01.jpg", "file:///a\ud800.jpg", "file:///a\uffff.jpg",
])  # fmt: skip
def test_a_uri_that_wouldnt_be_kept_refuses_the_call(path: Path, uri: str) -> None:
    before = read(path)
    for bad in (AddLink(TRIP, uri), ChangeLink(VISIT, BOAT.uri, uri)):
        with pytest.raises(InvalidLinkError):
            change(path, AddLink(TRIP, A), bad)
    assert read(path) == before


def test_two_changes_to_one_link_refuse_the_call(path: Path) -> None:
    before = read(path)
    with pytest.raises(InvalidLinkError, match="Two changes"):
        change(path, ChangeLink(VISIT, BOAT.uri, A), RemoveLink(VISIT, BOAT.uri))
    assert read(path) == before


def test_a_failure_part_way_leaves_the_list_as_it_was(path: Path) -> None:
    with ListDatabase.open(path) as database:
        database.connection.execute(
            f"CREATE TRIGGER full BEFORE INSERT ON photos WHEN NEW.uri = '{C}' "
            "BEGIN SELECT RAISE(ABORT, 'disk full'); END"
        )
    before = read(path)
    with pytest.raises(ListNotSavedError, match="disk full"):
        change(path, RemoveLink(VISIT, BOAT.uri), AddLink(TRIP, A), AddLink(UNTIMED, C))
    assert read(path) == before


# ------------------------------------------------------------------ lists it refuses


def test_the_wrong_list(path: Path) -> None:
    before = path.read_bytes()
    with pytest.raises(WrongListError):
        save_photo_links(path, "another id", [AddLink(TRIP, A)])
    assert path.read_bytes() == before


def test_a_list_replaced_once_checked(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Another list takes the path between the first check and the transaction."""
    list_id = read(path).info.id
    other = import_bsxm(
        FIXTURES / "edge_cases.bsxm", path.with_name("other.pipit"), BASE, AnyTaxon()
    ).list_path
    connect = photo_links.connect

    def replaced(*args: Any, **options: Any) -> sqlite3.Connection:
        other.replace(path)
        return connect(*args, **options)

    monkeypatch.setattr(photo_links, "connect", replaced)
    with pytest.raises(WrongListError):
        save_photo_links(path, list_id, [AddLink(TRIP, A)])
    assert links(path, TRIP) == ()


def test_a_list_gone_once_checked(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    list_id = read(path).info.id
    connect = photo_links.connect

    def gone(*args: Any, **options: Any) -> sqlite3.Connection:
        path.unlink()
        return connect(*args, **options)

    monkeypatch.setattr(photo_links, "connect", gone)
    with pytest.raises(ListNotSavedError):
        save_photo_links(path, list_id, [AddLink(TRIP, A)])
    assert not path.exists()  # SQLite would have made an empty one


def test_an_older_pipits_list_isnt_migrated(path: Path) -> None:
    list_id = read(path).info.id
    with ListDatabase.open(path) as old:
        before_list_ids(old.connection)
    with pytest.raises(ListNeedsUpgradeError):
        save_photo_links(path, list_id, [AddLink(TRIP, A)])
    connection = sqlite3.connect(path)
    assert migrate.current_version(connection) == 8
    connection.close()


def test_what_isnt_a_list(tmp_path: Path) -> None:
    with pytest.raises(ListNotFoundError):
        save_photo_links(tmp_path / "none.pipit", "id", [])
    assert list(tmp_path.iterdir()) == []
    other = tmp_path / "other.pipit"
    sqlite3.connect(other).execute("CREATE TABLE photos(x)").connection.close()
    before = other.read_bytes()
    with pytest.raises(NotAListError):
        save_photo_links(other, "id", [])
    assert other.read_bytes() == before


def test_every_refusal_is_a_photo_links_error() -> None:
    for error in (InvalidLinkError, WrongListError, ListBusyError, ListNotSavedError):
        assert issubclass(error, PhotoLinksError)


# ------------------------------------------------------------------ beside Pipit


def test_while_pipit_is_saving(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    connect = photo_links.connect

    def impatient(*args: Any, **options: Any) -> sqlite3.Connection:
        connection = connect(*args, **options)
        assert connection.execute("PRAGMA busy_timeout").fetchone() == (5000,)
        connection.execute("PRAGMA busy_timeout = 0")
        return connection

    monkeypatch.setattr(photo_links, "connect", impatient)
    with ListDatabase.open(path) as pipit:
        with pipit.action("Rename") as c:
            c.execute("UPDATE trips SET name = 'New' WHERE xml_id = 'trip1'")
            with pytest.raises(ListBusyError, match="busy"):
                change(path, AddLink(TRIP, A))
        change(path, AddLink(TRIP, A))  # it's open, but not saving
    assert links(path, TRIP) == plain(A)


def undo_history(database: ListDatabase) -> list[list[tuple[object, ...]]]:
    return [
        database.connection.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
        for table in ("undo_actions", "undo_log", "undo_state")
    ]


def test_undo_and_redo_are_the_same_after_a_call(path: Path) -> None:
    with ListDatabase.open(path) as pipit:
        for name in ("One", "Two"):
            with pipit.action(f"Rename {name}") as c:
                c.execute("UPDATE trips SET name = ? WHERE xml_id = 'trip1'", (name,))
        pipit.undo()
        before = undo_history(pipit)
        change(path, AddLink(TRIP, A), ChangeLink(VISIT, BOAT.uri, B))
        change(path, RemoveLink(TRIP, A))
        assert undo_history(pipit) == before
        assert (pipit.undo_label(), pipit.redo_label()) == ("Rename One", "Rename Two")
        assert pipit.redo() == "Rename Two"
        assert pipit.undo() == "Rename Two"
        assert pipit.undo() == "Rename One"
    assert links(path, VISIT) == (PhotoLink(B, "boat", False),)


# ------------------------------------------------------------------ Pipit's undo around it


def delete(database: ListDatabase, target: SightingTarget) -> None:
    with database.action("Delete") as c:
        c.execute("DELETE FROM sightings WHERE uuid = ?", (target.id,))


def test_undoing_a_deletion_after_links_were_added(path: Path) -> None:
    """The deleted link had the highest row id, which SQLite would give to the next one."""
    target = sighting(path, 0)
    change(path, AddLink(target, A))
    with ListDatabase.open(path) as pipit:
        delete(pipit, target)
        change(path, AddLink(TRIP, B))
        assert pipit.undo() == "Delete"
        assert links(path, target) == plain(A)
        assert links(path, TRIP) == plain(B)
        assert pipit.redo() == "Delete"
        assert links(path, TRIP) == plain(B)
        assert pipit.undo() == "Delete"
        assert integrity.check(pipit.connection) == []


def test_undoing_an_added_link_doesnt_take_another(path: Path) -> None:
    with ListDatabase.open(path) as pipit:
        with pipit.action("Add") as c:
            c.execute("INSERT INTO photos(trip_id, ord, uri) SELECT id, 0, ? FROM trips "
                      "WHERE xml_id = 'trip2'", (A,))  # fmt: skip
        change(path, RemoveLink(TRIP, A))
        change(path, AddLink(TRIP, B))
        pipit.undo()
    assert links(path, TRIP) == plain(B)


def test_undoing_an_added_sighting_that_was_given_a_link(path: Path) -> None:
    with ListDatabase.open(path) as pipit:
        with pipit.action("Add") as c:
            c.execute("INSERT INTO sightings(ord, kind, taxon_id, status, uuid) "
                      "SELECT 99, kind, taxon_id, status, 'new-one' FROM sightings "
                      "WHERE ord = 0")  # fmt: skip
        target = SightingTarget("new-one")
        change(path, AddLink(target, A), AddLink(target, B))
        linked = dump(pipit.connection)
        assert pipit.undo() == "Add"
        assert target.id not in {s.id for s in read(path).sightings}
        assert A not in {uri for (uri,) in pipit.connection.execute("SELECT uri FROM photos")}
        assert pipit.redo() == "Add"
        assert links(path, target) == plain(A, B)
        assert dump(pipit.connection) == linked


def before_photo_row_ids(connection: sqlite3.Connection) -> None:
    """Take back schema 10: ``photos`` as it was, its row ids used again."""
    (table,) = connection.execute("SELECT sql FROM sqlite_schema WHERE name = 'photos'").fetchone()
    connection.execute(table.replace('"photos"', "old", 1).replace(" AUTOINCREMENT", ""))
    connection.execute("INSERT INTO old SELECT * FROM photos")
    connection.execute("DROP TABLE photos")
    connection.execute("ALTER TABLE old RENAME TO photos")
    connection.execute("DELETE FROM schema_migrations WHERE version >= 10")
    connection.execute("PRAGMA user_version = 9")
    migrate.install_undo_triggers(connection)


@pytest.mark.parametrize("step", ["delete", "add", "change"])
def test_undo_steps_from_before_the_migration(path: Path, step: str) -> None:
    """The row ids they name aren't used for new links either."""
    with ListDatabase.open(path) as old:
        before_photo_row_ids(old.connection)
        trip = "(SELECT id FROM trips WHERE xml_id = 'trip2')"
        add = f"INSERT INTO photos(trip_id, ord, uri) VALUES ({trip}, 0, '{A}')"
        remove = f"DELETE FROM photos WHERE uri = '{A}'"
        update = f"UPDATE photos SET uri = '{C}' WHERE uri = '{A}'"
        steps = {"delete": remove, "add": add, "change": update}
        if step != "add":
            old.connection.execute(add)
        with old.action("Step") as c:
            c.execute(steps[step])
        old.connection.execute(f"DELETE FROM photos WHERE uri IN ('{A}', '{C}')")
        assert "AUTOINCREMENT" not in str(old.connection.execute(
            "SELECT sql FROM sqlite_schema WHERE name = 'photos'").fetchone())  # fmt: skip
        before = dump(old.connection)
    with ListDatabase.open(path) as pipit:
        assert migrate.current_version(pipit.connection) == migrate.latest_version()
        assert dump(pipit.connection) == before
        change(path, AddLink(TRIP, B))
        assert pipit.undo() == "Step"
    assert set(links(path, TRIP)) == set(plain(A, B) if step == "delete" else plain(B))


# ------------------------------------------------------------------ export


@pytest.mark.scythebill
def test_scythebill_reads_the_links_from_an_export(pack: Any, tmp_path: Path) -> None:
    """Scythebill's own load and save of the export gives the same bytes."""
    maker = Path(__file__).parents[2] / "tools" / "oracle" / "make_photo_links_fixture.py"
    spec = importlib.util.spec_from_file_location("make_photo_links_fixture", maker)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    make: Callable[[Any, Path, Path], None] = module.make
    make(pack, tmp_path, tmp_path / "out.bsxm")
    exported = (tmp_path / "out.bsxm").read_bytes()
    assert exported.count(b"file:///home/x/") == 9
    assert exported == (FIXTURES / "photo_links.scythebill.bsxm").read_bytes()
