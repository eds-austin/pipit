"""Every sighting's permanent id (``sightings.uuid``, #82): made once, kept by every change to
the sighting and by undo and redo, never given to another. Editing in Enter is tested in
tests/entry/test_edit_visit.py, and a taxonomy upgrade in tests/upgrade/test_pack_upgrade.py."""

from __future__ import annotations

import copy
import sqlite3
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

import pytest
from test_storage import BASE, FIXTURES, AnyTaxon, before_regions, dump

from pipit.storage import backup, integrity, migrate
from pipit.storage.database import ListDatabase, connect
from pipit.storage.import_ops import store_import
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.location_ops import delete_location, merge_location, move_location, row_of
from pipit.storage.move_sightings import (
    paste_onto_location,
    paste_onto_species,
    paste_onto_trip,
)
from pipit.storage.repository import load_report, new_sighting_uuid
from pipit.storage.sighting_ops import delete_sighting, read_details, update_details
from pipit.storage.trip_ops import create_trip, delete_trip, merge_trips
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

MALLARD = SightingTaxon.single("spAnaspla")
BLACK_DUCK = SightingTaxon.single("spAnasrub")


def ids(connection: sqlite3.Connection) -> dict[int, str]:
    return dict(connection.execute("SELECT id, uuid FROM sightings").fetchall())


def add(database: ListDatabase, location: str = "lake", taxon: str = "spAnaspla") -> int:
    with database.action("add") as connection:
        cursor = connection.execute(
            "INSERT INTO sightings(ord, kind, taxon_id, location_xml_id, date, date_y, date_m, "
            "date_d, uuid) VALUES ((SELECT coalesce(max(ord), -1) + 1 FROM sightings), 'single', "
            "?, ?, '2026-05-01', 2026, 5, 1, ?)",
            (taxon, location, new_sighting_uuid()),
        )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def to_schema_6(path: Path) -> None:
    """The list as Pipit left it before sightings had ids, its undo history included."""
    connection = sqlite3.connect(path, isolation_level=None)
    before_regions(connection)
    for (name,) in connection.execute(
        "SELECT name FROM sqlite_schema WHERE type = 'trigger' "
        "AND (name LIKE 'undo_%' OR name LIKE 'sightings_uuid_%')"
    ).fetchall():
        connection.execute(f'DROP TRIGGER "{name}"')
    connection.execute("DROP INDEX sightings_uuid")
    connection.execute("ALTER TABLE sightings DROP COLUMN uuid")
    connection.execute("DELETE FROM schema_migrations WHERE version >= 7")
    connection.execute("PRAGMA user_version = 6")
    migrate.install_undo_triggers(connection)
    connection.close()


@pytest.fixture
def database(tmp_path: Path) -> ListDatabase:
    database = ListDatabase.create(tmp_path / "list.pipit")
    with database.bulk("setup") as connection:
        connection.execute("INSERT INTO meta VALUES ('taxonomy_id', ?)", (BASE,))
        connection.executemany(
            "INSERT INTO locations(id, xml_id, parent_id, ord, name) VALUES (?, ?, ?, ?, ?)",
            [(1, "county", None, 0, "County"), (2, "lake", 1, 0, "Lake"),
             (3, "marsh", 1, 1, "Marsh")],
        )  # fmt: skip
    return database


@pytest.fixture
def imported(tmp_path: Path) -> Path:
    return import_bsxm(
        FIXTURES / "edge_cases.bsxm", tmp_path / "edge.pipit", BASE, AnyTaxon()
    ).list_path


def test_every_imported_sighting_has_its_own_id(imported: Path, tmp_path: Path) -> None:
    again = import_bsxm(FIXTURES / "edge_cases.bsxm", tmp_path / "again.pipit", BASE, AnyTaxon())
    with ListDatabase.open(imported) as one, ListDatabase.open(again.list_path) as two:
        first, second = ids(one.connection), ids(two.connection)
        assert first
        assert all(UUID(uuid).version == 4 for uuid in first.values())
        assert len(set(first.values())) == len(first)
        assert not set(first.values()) & set(second.values())  # a new list, so new ids
        export_bsxm(one, tmp_path / "out.bsxm")
    exported = (tmp_path / "out.bsxm").read_bytes()
    assert exported == (FIXTURES / "edge_cases.expected.bsxm").read_bytes()


def test_the_database_refuses_a_missing_repeated_or_changed_id(database: ListDatabase) -> None:
    connection = database.connection
    sighting = add(database)
    uuid = ids(connection)[sighting]
    insert = "INSERT INTO sightings(ord, kind, taxon_id, uuid) VALUES (9, 'single', 'x', ?)"
    before = dump(connection)
    with pytest.raises(sqlite3.IntegrityError, match="needs a uuid"):
        connection.execute(insert, (None,))
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        connection.execute(insert, (uuid,))
    for changed in (None, new_sighting_uuid()):
        with pytest.raises(sqlite3.IntegrityError, match="never changes"):
            connection.execute("UPDATE sightings SET uuid = ? WHERE uuid = ?", (changed, uuid))
    assert dump(connection) == before


def test_a_deleted_sightings_id_is_not_used_again(database: ListDatabase) -> None:
    connection = database.connection
    add(database)
    newest = add(database)
    gone = ids(connection)[newest]
    with database.action("delete") as c:
        delete_sighting(c, newest)
    assert add(database) == newest  # SQLite does give the row id again
    assert ids(connection)[newest] != gone


def _edit(c: sqlite3.Connection, sighting: int) -> None:
    details = read_details(c, sighting)
    details = copy.replace(details, count="7")
    update_details(c, sighting, details)


def _trips(c: sqlite3.Connection, sighting: int) -> None:
    rows = []
    for name in ("One", "Two"):
        create_trip(c, name=name, start="2026-06-01", end="2026-06-02", location_xml_id="lake",
                    notes="")  # fmt: skip
        rows.append(c.execute("SELECT max(id) FROM trips").fetchone()[0])
    xml_id = c.execute("SELECT xml_id FROM trips WHERE id = ?", (rows[0],)).fetchone()[0]
    paste_onto_trip(c, [sighting], xml_id)
    merged = merge_trips(c, rows)
    delete_trip(c, merged)


@pytest.mark.parametrize("change", [
    pytest.param(_edit, id="edit"),
    pytest.param(lambda c, s: paste_onto_location(c, [s], "marsh"), id="move"),
    pytest.param(lambda c, s: paste_onto_species(c, [s], BLACK_DUCK, None), id="re-identify"),
    pytest.param(_trips, id="trips"),
    pytest.param(lambda c, _: merge_location(c, row_of(c, "lake"), row_of(c, "marsh")),
                 id="merge location"),
    pytest.param(lambda c, _: move_location(c, row_of(c, "lake"), row_of(c, "marsh")),
                 id="move location"),
    pytest.param(lambda c, _: delete_location(c, row_of(c, "lake")), id="delete location"),
])  # fmt: skip
def test_changes_keep_the_id(
    database: ListDatabase, change: Callable[[sqlite3.Connection, int], object]
) -> None:
    connection = database.connection
    sighting = add(database)
    before, state = ids(connection), dump(connection)
    with database.action("change") as c:
        change(c, sighting)
    assert dump(connection) != state
    assert ids(connection) == before
    database.undo()
    assert dump(connection) == state
    database.redo()
    assert ids(connection) == before


def test_undo_and_redo_bring_the_same_id_back(database: ListDatabase) -> None:
    connection = database.connection
    sighting = add(database)
    before = ids(connection)
    database.undo()  # the addition
    assert ids(connection) == {}
    database.redo()
    assert ids(connection) == before
    with database.action("delete") as c:
        delete_sighting(c, sighting)
    assert ids(connection) == {}
    database.undo()
    assert ids(connection) == before


def test_merging_keeps_the_id_of_the_sighting_that_stays(database: ListDatabase) -> None:
    connection = database.connection
    stays, goes = add(database, "marsh"), add(database, "lake")
    before = ids(connection)
    with database.action("move") as c:
        paste_onto_location(c, [goes], "marsh")
    assert ids(connection) == {stays: before[stays]}
    database.undo()
    assert ids(connection) == before


def test_a_sighting_an_import_replaces_gets_a_new_id(database: ListDatabase) -> None:
    connection = database.connection
    kept, replaced = add(database), add(database, "marsh")
    before = ids(connection)
    report = load_report(connection)
    original = list(report.sightings)
    with database.action("import") as c:
        store_import(c, report, original, [original[1]], [copy.deepcopy(original[1])])
    after = ids(connection)
    assert len(after) == 2 and after[kept] == before[kept]
    assert before[replaced] not in after.values()
    database.undo()
    assert ids(connection) == before


def test_restoring_a_backup_restores_its_ids(database: ListDatabase, tmp_path: Path) -> None:
    add(database)
    newest = add(database)
    before = ids(database.connection)
    saved = backup.snapshot(database.connection, database.path, tmp_path / "backups", "test")
    with database.action("delete") as c:
        delete_sighting(c, newest)
    add(database)
    since = ids(database.connection)[newest]
    database.close()
    backup.restore(saved, database.path)
    with ListDatabase.open(database.path) as restored:
        assert ids(restored.connection) == before
        added = add(restored)
        assert ids(restored.connection)[added] not in {*before.values(), since}


def test_a_list_from_before_ids_gets_them_and_keeps_its_undo_history(imported: Path) -> None:
    to_schema_6(imported)
    old = connect(imported)
    history = ListDatabase(imported, old, read_only=False)
    awkward = "it's here) VALUES (1, NULL"
    with history.action("describe") as c:
        c.execute("UPDATE sightings SET description = ? WHERE ord = 0", (awkward,))
    states = [dump(old)]
    for order in (0, 1):  # two undo steps that put sightings back, one with sp. parts
        with history.action(f"delete {order}") as c:
            c.execute("DELETE FROM sightings WHERE ord = ?", (order,))
        states.append(dump(old))
    with history.action("delete the rest") as c:
        c.execute("DELETE FROM sightings WHERE ord > 5")
    with history.action("add") as c:
        c.execute("INSERT INTO sightings(ord, kind, taxon_id) VALUES (900, 'single', 'x')")
    history.undo()  # so redo would put a sighting back
    old.close()

    def without_ids(connection: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
        tables = dump(connection)
        tables["sightings"] = [row[:-1] for row in tables["sightings"]]  # uuid is last
        # Schema 8's regions, last too: never recorded for a taxonomy from before it.
        assert all(row[-1] is None for row in tables["ext_taxonomies"])
        tables["ext_taxonomies"] = [row[:-1] for row in tables["ext_taxonomies"]]
        # Schema 9's list id, which a list from before it didn't have.
        tables["meta"] = [row for row in tables["meta"] if row[1] != "list_id"]
        return tables

    with ListDatabase.open(imported) as opened:
        connection = opened.connection
        kept = ids(connection)
        assert kept and None not in kept.values()
        assert opened.redo() == "add"
        assert all(ids(connection).values())
        opened.undo()
        for state in reversed(states):
            assert opened.undo() is not None
            assert without_ids(connection) == state
        now = ids(connection)
        assert kept.items() <= now.items()
        assert all(UUID(uuid).version == 4 for uuid in now.values())
        assert len(set(now.values())) == len(now)
        for _ in range(3):
            opened.redo()
        assert ids(connection) == kept
        assert integrity.check(connection) == []
