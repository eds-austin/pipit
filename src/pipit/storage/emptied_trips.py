"""Trips left without sightings are deleted, as Scythebill's ``ReportSetMutatorImpl
.deleteEmptiedTrips`` does after every change that removes sightings (Scythebill 7973e567c).

A trip is a candidate when a removed sighting was part of it: attached to it, or inside its
place (anywhere, if it has none) within its dates (``SightingPredicates.isPartOfTrip``). Once
the change is done, a candidate that no remaining sighting is part of is deleted, with its
links and photos. Find the candidates before deleting the sightings (``trips_of``), and
delete after the change's sightings are all added (``delete_emptied_trips``).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from pipit.domain.partial_date import (
    PartialDate,
    after_or_equals,
    before_or_equals,
    parse_partial_date,
)


@dataclass(frozen=True, slots=True)
class TripSpan:
    """What decides a trip's sightings: its ID, place and dates."""

    xml_id: str
    location_xml_id: str | None
    start: PartialDate
    end: PartialDate


def part_of_trip(
    connection: sqlite3.Connection, trip: TripSpan, among: Collection[int] | None = None
) -> list[int]:
    """The sightings (of ``among``, if given) that are part of the trip, in list order: those
    attached to it, and those inside its place (anywhere, if it has none) whose dates fall
    within its own (an undated sighting on a trip takes that trip's dates)."""
    only = "" if among is None else " AND s.id IN (SELECT value FROM json_each(?))"
    chosen: tuple[object, ...] = () if among is None else (json.dumps(list(among)),)
    if trip.location_xml_id is None:
        candidates = connection.execute(
            f"SELECT s.id, s.date, s.trip_xml_id FROM sightings s WHERE 1{only} ORDER BY s.ord",
            chosen,
        )
    else:
        candidates = connection.execute(
            "SELECT s.id, s.date, s.trip_xml_id FROM sightings s "
            "WHERE (s.trip_xml_id = ? OR s.location_xml_id IN ("
            " SELECT l.xml_id FROM location_closure c JOIN locations l ON l.id = c.descendant"
            f" JOIN locations a ON a.id = c.ancestor WHERE a.xml_id = ?)){only} ORDER BY s.ord",
            (trip.xml_id, trip.location_xml_id, *chosen),
        )
    rows = candidates.fetchall()
    trip_dates: dict[str, tuple[PartialDate, PartialDate]] = {}
    if any(date is None and own is not None for _, date, own in rows):
        trip_dates = {
            xml_id: (parse_partial_date(start), parse_partial_date(end))
            for xml_id, start, end in connection.execute(
                "SELECT xml_id, start_date, end_date FROM trips"
            )
        }
    parsed: dict[str, PartialDate] = {}
    found = []
    for sighting, date, own_trip in rows:
        if own_trip == trip.xml_id:
            found.append(sighting)
            continue
        if date is not None:
            start = end = parsed.setdefault(date, parse_partial_date(date))
        elif own_trip is not None and own_trip in trip_dates:
            start, end = trip_dates[own_trip]
        else:
            continue
        if after_or_equals(trip.start, start) and before_or_equals(trip.end, end):
            found.append(sighting)
    return found


def _spans(connection: sqlite3.Connection, xml_ids: Iterable[str] | None = None) -> list[TripSpan]:
    rows = connection.execute(
        "SELECT xml_id, location_xml_id, start_date, end_date FROM trips ORDER BY ord"
    ).fetchall()
    wanted = None if xml_ids is None else set(xml_ids)
    return [
        TripSpan(xml_id, location, parse_partial_date(start), parse_partial_date(end))
        for xml_id, location, start, end in rows
        if wanted is None or xml_id in wanted
    ]


def trip_span(connection: sqlite3.Connection, xml_id: str) -> TripSpan | None:
    """The trip's span, or None if there's no such trip."""
    found = _spans(connection, [xml_id])
    return found[0] if found else None


def trips_of(connection: sqlite3.Connection, sighting_ids: Collection[int]) -> set[str]:
    """The trips (XML IDs) any of the sightings, about to be removed, is part of."""
    if not sighting_ids:
        return set()
    return {
        trip.xml_id
        for trip in _spans(connection)
        if part_of_trip(connection, trip, among=sighting_ids)
    }


def delete_emptied_trips(connection: sqlite3.Connection, candidates: Iterable[str]) -> list[str]:
    """Delete each candidate trip no sighting is part of any more; returns their XML IDs."""
    deleted = []
    for trip in _spans(connection, candidates):
        if not part_of_trip(connection, trip):
            connection.execute("DELETE FROM trips WHERE xml_id = ?", (trip.xml_id,))
            deleted.append(trip.xml_id)
    return deleted
