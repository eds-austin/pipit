"""Moving sightings by cut and paste (#38), as Scythebill's ``PastedSightings`` does: a pasted
sighting is filed where it's going, merging into one of its species already there
(``Sighting.mergeWith``); one already there is left as it is. No Qt."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from test_storage import dump

from pipit.storage.database import ListDatabase
from pipit.storage.move_sightings import (
    already_in_trip,
    paste_onto_location,
    paste_onto_species,
    paste_onto_trip,
)
from pipit.storage.repository import new_sighting_uuid
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.taxon_rows import decode, encode, part_rows, taxon_columns

MALLARD = SightingTaxon.single("spAnaspla")
BLACK_DUCK = SightingTaxon.single("spAnasrub")


@pytest.fixture
def database(tmp_path: Path) -> ListDatabase:
    database = ListDatabase.create(tmp_path / "list.pipit")
    with database.action("setup") as connection:
        connection.executemany(
            "INSERT INTO locations(xml_id, ord, name) VALUES (?, ?, ?)",
            [("lake", 0, "Lake"), ("marsh", 1, "Marsh"), ("pond", 2, "Pond")],
        )
    return database


def add(database: ListDatabase, taxon: SightingTaxon = MALLARD, *, location: str | None = "lake",
        date: str | None = "2026-05-01", time: str | None = None, trip: str | None = None,
        **columns: object) -> int:  # fmt: skip
    """A sighting, as an import writes it; ``columns`` are its other columns."""
    stored = encode(taxon)
    names = ["ord", "kind", "taxon_id", "subspecies", "location_xml_id", "date", "time",
             "trip_xml_id", "uuid", *columns]  # fmt: skip
    with database.action("add") as connection:
        ord_ = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM sightings").fetchone()[0]
        cursor = connection.execute(
            f"INSERT INTO sightings({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
            (ord_, stored.kind, stored.taxon_id, stored.subspecies, location, date, time, trip,
             new_sighting_uuid(), *columns.values()),
        )  # fmt: skip
        row = cursor.lastrowid
        assert row is not None
        connection.executemany(
            "INSERT INTO sighting_taxa(sighting_id, ord, taxon_id) VALUES (?, ?, ?)",
            part_rows(row, stored),
        )
    return row


def taxon_of(connection: sqlite3.Connection, sighting: int) -> SightingTaxon:
    found = connection.execute(
        f"SELECT {taxon_columns()} FROM sightings WHERE id = ?", (sighting,)
    ).fetchone()
    return decode(*found)


def test_a_pasted_sighting_becomes_the_species_in_one_undo_step(database: ListDatabase) -> None:
    sighting = add(database, MALLARD)
    before = dump(database.connection)
    with database.action("Move") as connection:
        pasted = paste_onto_species(connection, [sighting], BLACK_DUCK, None)
    assert taxon_of(database.connection, sighting) == BLACK_DUCK
    assert (pasted.moved, pasted.merged, pasted.already) == (1, 0, 0)
    assert database.undo() == "Move"
    assert dump(database.connection) == before


def details(connection: sqlite3.Connection, sighting: int) -> dict[str, object]:
    found = connection.execute(
        "SELECT count, heard_only, male, female, adult, immature, photographed, status, "
        "breeding, description FROM sightings WHERE id = ?",
        (sighting,),
    ).fetchone()
    names = ("count", "heard_only", "male", "female", "adult", "immature", "photographed",
             "status", "breeding", "description")  # fmt: skip
    return dict(zip(names, found, strict=True))


def ids(connection: sqlite3.Connection) -> list[int]:
    return [row for (row,) in connection.execute("SELECT id FROM sightings ORDER BY ord")]


def test_a_sighting_pasted_onto_a_visit_with_its_species_merges_into_it(
    database: ListDatabase,
) -> None:
    there = add(database, BLACK_DUCK, count="2", heard_only=1, male=1, status="notByMe",
                description="First note")  # fmt: skip
    pasted = add(database, MALLARD, count="3", heard_only=1, female=1, photographed=1,
                 breeding="FL", description="Second note")  # fmt: skip
    with database.action("Move") as connection:
        result = paste_onto_species(connection, [pasted], BLACK_DUCK, None)
    assert (result.moved, result.merged, result.already) == (1, 1, 0)
    assert ids(database.connection) == [there]
    assert details(database.connection, there) == {
        "count": "5", "heard_only": 1, "male": 1, "female": 1, "adult": 0, "immature": 0,
        "photographed": 1, "status": "none", "breeding": "FL",
        "description": "First note\nSecond note",
    }  # fmt: skip


def test_merging_keeps_the_only_count_and_heard_only_when_both_were(
    database: ListDatabase,
) -> None:
    there = add(database, BLACK_DUCK, heard_only=1, breeding="NY")
    pasted = add(database, MALLARD, count="~20", breeding="FL")
    with database.action("Move") as connection:
        paste_onto_species(connection, [pasted], BLACK_DUCK, None)
    found = details(database.connection, there)
    assert (found["count"], found["heard_only"], found["breeding"]) == ("~20", 0, "NY")


def attach(database: ListDatabase, sighting: int, *, photos: tuple[str, ...] = (),
           observers: tuple[str, ...] = ()) -> None:  # fmt: skip
    with database.action("attach") as connection:
        for ord_, uri in enumerate(photos):
            connection.execute(
                "INSERT INTO photos(sighting_id, ord, uri) VALUES (?, ?, ?)", (sighting, ord_, uri)
            )
        for ord_, user in enumerate(observers):
            connection.execute(
                "INSERT OR IGNORE INTO users(xml_id, name, ord) VALUES (?, ?, "
                "(SELECT count(*) FROM users))",
                (user, user),
            )
            connection.execute(
                "INSERT INTO sighting_users(sighting_id, ord, user_xml_id) VALUES (?, ?, ?)",
                (sighting, ord_, user),
            )


def photos(connection: sqlite3.Connection, sighting: int) -> list[str]:
    return [uri for (uri,) in connection.execute(
        "SELECT uri FROM photos WHERE sighting_id = ? ORDER BY ord", (sighting,))]  # fmt: skip


def observers(connection: sqlite3.Connection, sighting: int) -> list[str]:
    return [user for (user,) in connection.execute(
        "SELECT user_xml_id FROM sighting_users WHERE sighting_id = ? ORDER BY ord",
        (sighting,))]  # fmt: skip


def test_merging_keeps_one_photo_of_each_file_and_every_observer(
    database: ListDatabase,
) -> None:
    there = add(database, BLACK_DUCK)
    attach(database, there, photos=("file:///a.jpg", "file:///b.jpg"), observers=("ann",))
    pasted = add(database, MALLARD)
    attach(database, pasted, photos=("file:///b.jpg", "file:///c.jpg"), observers=("bo", "ann"))
    with database.action("Move") as connection:
        paste_onto_species(connection, [pasted], BLACK_DUCK, None)
    assert photos(database.connection, there) == ["file:///a.jpg", "file:///b.jpg",
                                                  "file:///c.jpg"]  # fmt: skip
    assert observers(database.connection, there) == ["ann", "bo"]


def test_a_sighting_with_no_observers_takes_the_pasted_ones(database: ListDatabase) -> None:
    there = add(database, BLACK_DUCK)
    pasted = add(database, MALLARD)
    attach(database, pasted, observers=("bo", "ann"))
    with database.action("Move") as connection:
        paste_onto_species(connection, [pasted], BLACK_DUCK, None)
    assert observers(database.connection, there) == ["bo", "ann"]


def test_a_sighting_already_of_the_species_is_left_as_it_is(database: ListDatabase) -> None:
    subspecies = add(database, SightingTaxon.with_secondary_subspecies("spAnasrub", "x"))
    other = add(database, MALLARD, date="2026-05-02")
    with database.action("Move") as connection:
        result = paste_onto_species(connection, [subspecies, other], BLACK_DUCK, None,
                                    already={subspecies})  # fmt: skip
    assert (result.moved, result.merged, result.already) == (1, 0, 1)
    assert taxon_of(database.connection, subspecies).subspecies == "x"


def test_only_the_same_visit_merges(database: ListDatabase) -> None:
    add(database, BLACK_DUCK, time="07:00")
    later = add(database, MALLARD, time="09:00")
    elsewhere = add(database, MALLARD, location="marsh")
    with database.action("Move") as connection:
        result = paste_onto_species(connection, [later, elsewhere], BLACK_DUCK, None)
    assert result.merged == 0
    assert len(ids(database.connection)) == 3


def test_two_pasted_sightings_going_to_one_visit_merge_together(database: ListDatabase) -> None:
    first = add(database, MALLARD, count="1")
    second = add(database, SightingTaxon.single("spAnasful"), count="2")
    with database.action("Move") as connection:
        result = paste_onto_species(connection, [first, second], BLACK_DUCK, None)
    assert (result.moved, result.merged) == (2, 1)
    assert ids(database.connection) == [first]
    assert details(database.connection, first)["count"] == "3"


def add_trip(database: ListDatabase, xml_id: str) -> None:
    with database.action("trip") as connection:
        connection.execute(
            "INSERT INTO trips(xml_id, start_date, end_date, name, ord) VALUES (?, ?, ?, ?, 0)",
            (xml_id, "2026-06-01", "2026-06-02", xml_id.title()),
        )


def test_a_visit_merges_whatever_trip_the_sightings_are_on(database: ListDatabase) -> None:
    add_trip(database, "spring")
    there = add(database, BLACK_DUCK)
    pasted = add(database, MALLARD, trip="spring")
    with database.action("Move") as connection:
        result = paste_onto_species(connection, [pasted], BLACK_DUCK, None)
    assert result.merged == 1
    assert ids(database.connection) == [there]


def test_undated_sightings_merge_on_the_same_trip_and_location(database: ListDatabase) -> None:
    add_trip(database, "spring")
    add_trip(database, "fall")
    there = add(database, BLACK_DUCK, date=None, trip="spring")
    pasted = add(database, MALLARD, date=None, trip="spring")
    other_trip = add(database, MALLARD, date=None, trip="fall")
    with database.action("Move") as connection:
        result = paste_onto_species(connection, [pasted, other_trip], BLACK_DUCK, None)
    assert result.merged == 1
    assert ids(database.connection) == [other_trip, there]


def test_a_trip_a_merge_leaves_empty_is_deleted(database: ListDatabase) -> None:
    add_trip(database, "spring")
    add(database, BLACK_DUCK, location="marsh")
    pasted = add(database, MALLARD, location="marsh", trip="spring")
    with database.action("Move") as connection:
        result = paste_onto_species(connection, [pasted], BLACK_DUCK, None)
    assert result.trips_deleted == ("Spring",)
    assert database.connection.execute("SELECT count(*) FROM trips").fetchone()[0] == 0


# ------------------------------------------------------------------ onto a location (slice B)


def where(connection: sqlite3.Connection, sighting: int) -> tuple[str, str, str | None]:
    return connection.execute(
        "SELECT location_xml_id, date, trip_xml_id FROM sightings WHERE id = ?", (sighting,)
    ).fetchone()


def add_visit(database: ListDatabase, location: str, date: str = "2026-05-01") -> None:
    with database.action("visit") as connection:
        connection.execute(
            "INSERT INTO visits(ord, location_xml_id, date, observation_type, comments) "
            "VALUES (0, ?, ?, 'incidental', 'calm')",
            (location, date),
        )


def visit_places(connection: sqlite3.Connection) -> list[str]:
    return [row for (row,) in connection.execute("SELECT location_xml_id FROM visits")]


def test_a_sighting_pasted_onto_a_location_moves_there_in_one_undo_step(
    database: ListDatabase,
) -> None:
    add_trip(database, "spring")
    sighting = add(database, MALLARD, trip="spring")
    before = dump(database.connection)
    with database.action("Move") as connection:
        pasted = paste_onto_location(connection, [sighting], "marsh")
    assert where(database.connection, sighting) == ("marsh", "2026-05-01", "spring")
    assert taxon_of(database.connection, sighting) == MALLARD
    assert (pasted.moved, pasted.merged, pasted.already) == (1, 0, 0)
    assert database.undo() == "Move"
    assert dump(database.connection) == before


def test_a_sighting_already_at_the_location_is_left_as_it_is(database: ListDatabase) -> None:
    there = add(database, MALLARD, location="marsh")
    moving = add(database, BLACK_DUCK)
    with database.action("Move") as connection:
        pasted = paste_onto_location(connection, [there, moving], "marsh")
    assert (pasted.moved, pasted.already) == (1, 1)
    assert ids(database.connection) == [there, moving]


def test_a_sighting_pasted_onto_a_visit_of_its_species_merges(database: ListDatabase) -> None:
    there = add(database, MALLARD, location="marsh", count="2")
    pasted = add(database, MALLARD, count="3")
    with database.action("Move") as connection:
        result = paste_onto_location(connection, [pasted], "marsh")
    assert result.merged == 1
    assert ids(database.connection) == [there]
    assert details(database.connection, there)["count"] == "5"


def test_an_emptied_visit_loses_its_details_and_they_dont_follow(
    database: ListDatabase,
) -> None:
    add_visit(database, "lake")
    add_visit(database, "pond")
    moving = add(database, MALLARD)
    add(database, BLACK_DUCK, location="pond")
    with database.action("Move") as connection:
        paste_onto_location(connection, [moving], "marsh")
        paste_onto_location(connection, [moving], "pond")
    assert visit_places(database.connection) == ["pond"]


def test_a_visit_keeping_sightings_keeps_its_details(database: ListDatabase) -> None:
    add_visit(database, "lake")
    moving = add(database, MALLARD)
    add(database, BLACK_DUCK)
    with database.action("Move") as connection:
        paste_onto_location(connection, [moving], "marsh")
    assert visit_places(database.connection) == ["lake"]


def test_a_trip_whose_place_a_move_leaves_empty_is_deleted(database: ListDatabase) -> None:
    with database.action("trip") as connection:
        connection.execute(
            "INSERT INTO trips(xml_id, start_date, end_date, name, ord, location_xml_id) "
            "VALUES ('lakes', '2026-05-01', '2026-05-02', 'Lakes', 0, 'lake')"
        )
    moving = add(database, MALLARD)
    with database.action("Move") as connection:
        result = paste_onto_location(connection, [moving], "marsh")
    assert result.trips_deleted == ("Lakes",)


# ------------------------------------------------------------------ onto a trip (slice C)


def add_placed_trip(database: ListDatabase, xml_id: str, location: str | None) -> None:
    with database.action("trip") as connection:
        connection.execute(
            "INSERT INTO trips(xml_id, start_date, end_date, name, ord, location_xml_id) "
            "VALUES (?, '2026-06-01', '2026-06-07', ?, 0, ?)",
            (xml_id, xml_id.title(), location),
        )


def filed(connection: sqlite3.Connection, sighting: int) -> tuple[object, ...]:
    return connection.execute(
        "SELECT location_xml_id, date, date_y, time, trip_xml_id FROM sightings WHERE id = ?",
        (sighting,),
    ).fetchone()


def test_a_sighting_pasted_onto_a_trip_is_filed_into_it_in_one_undo_step(
    database: ListDatabase,
) -> None:
    add_placed_trip(database, "june", "marsh")
    sighting = add(database, MALLARD, time="07:00")
    before = dump(database.connection)
    with database.action("Move") as connection:
        pasted = paste_onto_trip(connection, [sighting], "june")
    assert filed(database.connection, sighting) == ("marsh", None, None, None, "june")
    assert taxon_of(database.connection, sighting) == MALLARD
    assert (pasted.moved, pasted.merged, pasted.already) == (1, 0, 0)
    assert database.undo() == "Move"
    assert dump(database.connection) == before


def test_a_trip_with_no_location_keeps_the_sightings_location(database: ListDatabase) -> None:
    add_placed_trip(database, "june", None)
    sighting = add(database, MALLARD, location="pond")
    with database.action("Move") as connection:
        paste_onto_trip(connection, [sighting], "june")
    assert filed(database.connection, sighting) == ("pond", None, None, None, "june")


def test_a_sighting_already_part_of_the_trip_is_left_as_it_is(database: ListDatabase) -> None:
    add_placed_trip(database, "june", "marsh")
    attached = add(database, MALLARD, date=None, trip="june")
    within = add(database, BLACK_DUCK, location="marsh", date="2026-06-03")
    outside = add(database, BLACK_DUCK, location="marsh", date="2026-07-03")
    cut = [attached, within, outside]
    assert already_in_trip(database.connection, cut, "june") == {attached, within}
    with database.action("Move") as connection:
        pasted = paste_onto_trip(connection, cut, "june")
    assert (pasted.moved, pasted.already) == (1, 2)
    assert filed(database.connection, within) == ("marsh", "2026-06-03", None, None, None)
    assert filed(database.connection, outside) == ("marsh", None, None, None, "june")


def test_a_sighting_pasted_onto_a_trip_with_its_species_there_merges(
    database: ListDatabase,
) -> None:
    add_placed_trip(database, "june", "marsh")
    there = add(database, MALLARD, location="marsh", date=None, trip="june", count="2")
    pasted = add(database, MALLARD, count="3")
    with database.action("Move") as connection:
        result = paste_onto_trip(connection, [pasted], "june")
    assert result.merged == 1
    assert ids(database.connection) == [there]
    assert details(database.connection, there)["count"] == "5"


def test_the_trip_a_sighting_leaves_empty_is_deleted(database: ListDatabase) -> None:
    add_placed_trip(database, "june", "marsh")
    add_trip(database, "spring")
    moving = add(database, MALLARD, date=None, trip="spring")
    add_visit(database, "lake")
    dated = add(database, BLACK_DUCK)
    with database.action("Move") as connection:
        result = paste_onto_trip(connection, [moving, dated], "june")
    assert result.trips_deleted == ("Spring",)
    assert visit_places(database.connection) == []
