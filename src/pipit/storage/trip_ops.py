"""Changing trips, with Scythebill's exact rules (each call runs inside the caller's
``ListDatabase.action``, so it is one undo step).

Ported from Scythebill:
- ``TripInfoBrowsePanel.save`` (edit): name, dates and notes as typed (empty notes are
  removed); a new place moves the trip's sightings that were at its old place to the new
  one (Scythebill removes and re-adds them, so they go to the end of the list); sightings
  elsewhere stay where they are. The end date may not come before the start date.
- A new trip (``Trips.newTripBuilder``, as Scythebill's Create trip and the Enter screen
  make one): the same checks as an edit; added after the other trips, with an ID from its
  name (``Trips.newId``) and no times. Which sightings it covers follows from its dates and
  place (``isPartOfTrip``), so none are changed.
- ``InferredTrips.saveIfInferred`` (the first edit of an inferred trip): it's added as a new
  trip, named with its date (``TripUtils.nameWithDate``), then edited as above. A name typed
  over the inferred one replaces the dated name, but the ID still comes from that.
- ``TripUtils.mergeTrips`` (merge): a new trip from several, in the order given: the names
  joined with ", " (each once), the notes joined with new lines, the earliest start (with
  its start time) and the latest end, the place they're all in (none if one has none), and
  their links and photos (each photo once). Unlike Scythebill, which only adds that trip,
  the merged trips are then deleted with it as their replacement (``deleteTrips(trips,
  merged)``, as its commented-out code would): their sightings, dated or not, move to it and
  to the end of the list. A trip without a name adds none (Scythebill fails on it). Inferred
  trips can be merged too, by the names inference gives them; nothing of theirs is deleted.
- ``ReportSet.deleteTrips`` (delete): no sighting is deleted. Each of the trip's sightings
  loses the trip and goes to the end of the list; one without its own date gets the date
  the trip's start and end share (``getCommonPartialDate``), else the start year.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from pipit.domain.partial_date import (
    PartialDate,
    PartialField,
    common_partial_date,
    compare_partial_dates,
    format_partial_date,
    parse_partial_date,
)
from pipit.imports.trips import end_to_int, new_trip_id, start_to_int
from pipit.inference.trips import InferredTrip
from pipit.output.print_html import trip_name_with_date
from pipit.storage.errors import EditRefusedError
from pipit.storage.sighting_ops import move_to_end


class TripError(EditRefusedError):
    pass


@dataclass(frozen=True, slots=True)
class _Trip:
    row: int | None  # None: inferred, so not in the list
    xml_id: str
    location_xml_id: str | None
    start: PartialDate
    end: PartialDate
    name: str
    notes: str


def _trip(connection: sqlite3.Connection, trip: int | InferredTrip) -> _Trip:
    """A trip as it is now: a saved one by row."""
    if isinstance(trip, InferredTrip):
        shown = trip.as_trip()
        return _Trip(None, shown.xml_id, shown.location_xml_id, shown.start, shown.end,
                     trip.name, "")  # fmt: skip
    found = connection.execute(
        "SELECT id, xml_id, location_xml_id, start_date, end_date, name, notes FROM trips "
        "WHERE id = ?",
        (trip,),
    ).fetchone()
    if found is None:
        raise TripError("That trip no longer exists.")
    return _Trip(found[0], found[1], found[2], parse_partial_date(found[3]),
                 parse_partial_date(found[4]), found[5] or "", found[6] or "")  # fmt: skip


def _checked(
    connection: sqlite3.Connection, name: str, start: str, end: str, location_xml_id: str | None
) -> tuple[PartialDate, PartialDate]:
    """A trip's name, dates and location as ``TripInfoBrowsePanel`` allows them: the dates."""
    if not name.strip():
        raise TripError("A trip needs a name.")
    try:
        start_date = parse_partial_date(start.strip())
        end_date = parse_partial_date(end.strip())
    except ValueError as error:
        raise TripError(f"Invalid date: {error}") from error
    if not start_date.fields or not end_date.fields:
        raise TripError("A trip needs a start and an end date.")
    if compare_partial_dates(start_date, end_date) > 0:
        raise TripError("The end date must not come before the start date.")
    if (
        location_xml_id is not None
        and not connection.execute(
            "SELECT 1 FROM locations WHERE xml_id = ?", (location_xml_id,)
        ).fetchone()
    ):
        raise TripError("That location no longer exists.")
    return start_date, end_date


def create_trip(
    connection: sqlite3.Connection,
    *,
    name: str,
    start: str,
    end: str,
    location_xml_id: str | None,
    notes: str,
) -> int:
    """A new trip; returns its row."""
    start_date, end_date = _checked(connection, name, start, end, location_xml_id)
    return _add_trip(connection, name, start_date, end_date, location_xml_id=location_xml_id,
                     notes=notes)  # fmt: skip


def _add_trip(
    connection: sqlite3.Connection, name: str, start: PartialDate, end: PartialDate, *,
    location_xml_id: str | None, notes: str = "",
) -> int:  # fmt: skip
    taken = {xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM trips")}
    order = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM trips").fetchone()[0]
    cursor = connection.execute(
        "INSERT INTO trips(xml_id, location_xml_id, start_date, end_date, start_time, name, "
        "notes, ord) VALUES (?, ?, ?, ?, NULL, ?, ?, ?)",
        (new_trip_id(name, taken), location_xml_id, format_partial_date(start),
         format_partial_date(end), name, notes or None, order),
    )  # fmt: skip
    return int(cursor.lastrowid or 0)


def save_inferred_trip(connection: sqlite3.Connection, trip: InferredTrip) -> int:
    """Add the inferred trip to the list, named with its date; returns its row."""
    new = trip.as_trip()
    return _add_trip(connection, trip_name_with_date(new), new.start, new.end,
                     location_xml_id=new.location_xml_id)  # fmt: skip


def update_inferred_trip(
    connection: sqlite3.Connection,
    trip: InferredTrip,
    *,
    name: str,
    start: str,
    end: str,
    location_xml_id: str | None,
    notes: str,
) -> int:
    """Save the inferred trip with these edits to what it showed; returns its row."""
    row = save_inferred_trip(connection, trip)
    if name == trip.name:  # not typed over: the saved trip keeps its dated name
        name = _trip(connection, row).name
    update_trip(connection, row, name=name, start=start, end=end,
                location_xml_id=location_xml_id, notes=notes)  # fmt: skip
    return row


def update_trip(
    connection: sqlite3.Connection,
    row: int,
    *,
    name: str,
    start: str,
    end: str,
    location_xml_id: str | None,
    notes: str,
) -> None:
    trip = _trip(connection, row)
    start_date, end_date = _checked(connection, name, start, end, location_xml_id)
    if name != trip.name:
        connection.execute("UPDATE trips SET name = ? WHERE id = ?", (name, row))
    if start_date != trip.start or end_date != trip.end:
        connection.execute(
            "UPDATE trips SET start_date = ?, end_date = ? WHERE id = ?",
            (format_partial_date(start_date), format_partial_date(end_date), row),
        )
    if notes != trip.notes:
        connection.execute("UPDATE trips SET notes = ? WHERE id = ?", (notes or None, row))
    if location_xml_id != trip.location_xml_id:
        if location_xml_id is not None:
            moving = [
                sighting
                for (sighting,) in connection.execute(
                    "SELECT id FROM sightings WHERE trip_xml_id = ? AND location_xml_id IS ? "
                    "ORDER BY ord",
                    (trip.xml_id, trip.location_xml_id),
                )
            ]
            for sighting in moving:
                connection.execute(
                    "UPDATE sightings SET location_xml_id = ? WHERE id = ?",
                    (location_xml_id, sighting),
                )
            move_to_end(connection, moving)
        connection.execute(
            "UPDATE trips SET location_xml_id = ? WHERE id = ?", (location_xml_id, row)
        )


def delete_trip(connection: sqlite3.Connection, row: int) -> int:
    """Delete the trip, keeping its sightings; returns how many sightings it had."""
    trip = _trip(connection, row)
    fallback = common_partial_date(trip.start, trip.end)
    if fallback is None and trip.start.get(PartialField.YEAR) is not None:
        fallback = PartialDate.of(trip.start.get(PartialField.YEAR))
    sightings = connection.execute(
        "SELECT id, date FROM sightings WHERE trip_xml_id = ? ORDER BY ord", (trip.xml_id,)
    ).fetchall()
    for sighting, date in sightings:
        if date is None and fallback is not None:
            connection.execute(
                "UPDATE sightings SET trip_xml_id = NULL, date = ?, date_y = ?, date_m = ?, "
                "date_d = ? WHERE id = ?",
                (format_partial_date(fallback), fallback.year, fallback.month, fallback.day,
                 sighting),
            )  # fmt: skip
        else:
            connection.execute("UPDATE sightings SET trip_xml_id = NULL WHERE id = ?", (sighting,))
    move_to_end(connection, [sighting for sighting, _ in sightings])
    connection.execute("DELETE FROM trips WHERE id = ?", (row,))
    return len(sightings)


def merge_trips(connection: sqlite3.Connection, chosen: Sequence[int | InferredTrip]) -> int:
    """Merge the trips (two or more, in this order; saved ones by row) into a new one; returns
    its row."""
    if len(chosen) < 2:
        raise TripError("Choose two or more trips to merge.")
    trips = [_trip(connection, trip) for trip in chosen]
    names: dict[str, None] = {}
    notes: list[str] = []
    first = trips[0]
    start, end = first.start, first.end
    start_time = _start_time(connection, first.row)
    location: str | None = first.location_xml_id
    for trip in trips:
        if trip.name:
            names.setdefault(trip.name)
        if trip.notes:
            notes.append(trip.notes)
        if trip is first:
            continue
        # The earliest start, unless only less precise ("2010-10" is not before "2010-10-05").
        if start_to_int(start) > start_to_int(trip.start):
            start, start_time = trip.start, _start_time(connection, trip.row)
        if end_to_int(end) < end_to_int(trip.end):
            end = trip.end
        location = None if location is None or trip.location_xml_id is None else (
            _common_ancestor(connection, location, trip.location_xml_id))  # fmt: skip
    name = ", ".join(names)
    taken = {xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM trips")}
    order = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM trips").fetchone()[0]
    xml_id = new_trip_id(name, taken)
    cursor = connection.execute(
        "INSERT INTO trips(xml_id, location_xml_id, start_date, end_date, start_time, name, "
        "notes, ord) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (xml_id, location, format_partial_date(start), format_partial_date(end), start_time,
         name or None, "\n".join(notes) or None, order),
    )  # fmt: skip
    merged = int(cursor.lastrowid or 0)
    links = 0
    photos: set[str] = set()
    for trip in trips:
        for uri, link_name in connection.execute(
            "SELECT uri, name FROM links WHERE trip_id = ? ORDER BY ord", (trip.row,)
        ).fetchall():
            connection.execute("INSERT INTO links(trip_id, ord, uri, name) VALUES (?, ?, ?, ?)",
                               (merged, links, uri, link_name))  # fmt: skip
            links += 1
        for uri, photo_name, favorite in connection.execute(
            "SELECT uri, name, favorite FROM photos WHERE trip_id = ? ORDER BY ord", (trip.row,)
        ).fetchall():
            if uri not in photos:
                connection.execute(
                    "INSERT INTO photos(trip_id, ord, uri, name, favorite) VALUES (?, ?, ?, ?, ?)",
                    (merged, len(photos), uri, photo_name, favorite),
                )
                photos.add(uri)
    # deleteTrips(trips, merged): every sighting of theirs moves to it, and to the end.
    marks = ",".join("?" * len(trips))
    moving = [sighting for (sighting,) in connection.execute(
        f"SELECT id FROM sightings WHERE trip_xml_id IN ({marks}) ORDER BY ord",
        [trip.xml_id for trip in trips],
    )]  # fmt: skip
    connection.executemany("UPDATE sightings SET trip_xml_id = ? WHERE id = ?",
                           [(xml_id, sighting) for sighting in moving])  # fmt: skip
    move_to_end(connection, moving)
    connection.executemany("DELETE FROM trips WHERE id = ?", [(trip.row,) for trip in trips])
    return merged


def _start_time(connection: sqlite3.Connection, row: int | None) -> str | None:
    found = connection.execute("SELECT start_time FROM trips WHERE id = ?", (row,)).fetchone()
    return None if found is None else found[0]


def _common_ancestor(connection: sqlite3.Connection, first: str, second: str) -> str | None:
    """``Locations.getCommonAncestor`` by IDs: the nearest place both are in (or are)."""
    parents = dict(connection.execute(
        "SELECT child.xml_id, parent.xml_id FROM locations child "
        "LEFT JOIN locations parent ON parent.id = child.parent_id"
    ).fetchall())  # fmt: skip
    above: set[str] = set()
    current: str | None = first
    while current is not None:
        above.add(current)
        current = parents.get(current)
    current = second
    while current is not None and current not in above:
        current = parents.get(current)
    return current
