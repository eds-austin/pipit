"""The Trips screen's data: trips newest first, the inferred ones among them, and which
sightings belong to a trip.

A trip's sightings are, as in Scythebill's Trips screen (``SightingPredicates.isPartOfTrip``),
those attached to it, plus any sighting inside its place (anywhere, if it has none) whose
dates fall within the trip's (``afterOrEquals`` its start and ``beforeOrEquals`` its end,
comparing only the fields the trip's dates have). An undated sighting on a trip takes that
trip's dates. An inferred trip has none attached, so it has those inside its place and dates.

``trips_at`` and ``trips_in`` are the trips other screens show: those at a place (Locations), and
those in a year or day (the timeline).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cmp_to_key

from pipit.browse.dates import display_date
from pipit.domain.partial_date import (
    PartialDate,
    after_or_equals,
    before_or_equals,
    compare_partial_dates,
    parse_partial_date,
)
from pipit.inference.trips import InferredTrip
from pipit.storage.emptied_trips import TripSpan, part_of_trip

DATE_RANGE = " \u2013 "  # an en dash between two dates
NO_NAME = "(No name)"


@dataclass(frozen=True, slots=True)
class TripRow:
    row: int  # negative for an inferred trip (``inferred_row``)
    xml_id: str
    name: str
    start: PartialDate
    end: PartialDate
    start_text: str
    end_text: str
    start_time: str
    location_xml_id: str | None
    notes: str
    links: int
    photos: int
    inferred: InferredTrip | None = None

    @property
    def shown_name(self) -> str:
        return self.name or NO_NAME

    @property
    def dates(self) -> str:
        """Its start and end as shown: one date if they're the same."""
        if self.start_text == self.end_text:
            return self.start_text
        return f"{self.start_text}{DATE_RANGE}{self.end_text}"


def inferred_row(trip: InferredTrip) -> int:
    """What identifies an inferred trip among the rows, as its ID does: its first day."""
    return -trip.start.toordinal()


def _shown(date: PartialDate) -> str:
    return display_date(date.year, date.month, date.day)


def _inferred(trip: InferredTrip) -> TripRow:
    as_trip = trip.as_trip()
    return TripRow(inferred_row(trip), trip.id, trip.name, as_trip.start, as_trip.end,
                   _shown(as_trip.start), _shown(as_trip.end), "", trip.location_id, "", 0, 0,
                   trip)  # fmt: skip


def trip_rows(
    connection: sqlite3.Connection, query: str = "", inferred: Iterable[InferredTrip] = ()
) -> list[TripRow]:
    """The list's trips and the ``inferred`` ones by start date, newest first (Scythebill's
    order: ``comparePartialDates`` reversed, ties in list order, then inferred ones).
    ``query`` keeps trips whose name or notes contain it."""
    needle = query.strip().casefold()
    rows = []
    for (row, xml_id, name, start, end, start_time, location, notes, links,
         photos) in connection.execute(
        "SELECT t.id, t.xml_id, t.name, t.start_date, t.end_date, t.start_time, "
        "t.location_xml_id, t.notes, (SELECT count(*) FROM links l WHERE l.trip_id = t.id), "
        "(SELECT count(*) FROM photos p WHERE p.trip_id = t.id) FROM trips t ORDER BY t.ord"
    ):  # fmt: skip
        if (
            needle
            and needle not in (name or "").casefold()
            and needle not in (notes or "").casefold()
        ):
            continue
        start_date = parse_partial_date(start)
        end_date = parse_partial_date(end)
        rows.append(TripRow(row, xml_id, name or "", start_date, end_date, _shown(start_date),
                            _shown(end_date), start_time or "", location, notes or "", links,
                            photos))  # fmt: skip
    rows += [_inferred(trip) for trip in inferred if needle in trip.name.casefold()]
    return sorted(rows, key=cmp_to_key(_by_start), reverse=True)


def _by_start(left: TripRow, right: TripRow) -> int:
    return compare_partial_dates(left.start, right.start)


def trip_sighting_ids(connection: sqlite3.Connection, trip: TripRow) -> list[int]:
    """The trip's sightings in list order (see the module docstring)."""
    span = TripSpan(trip.xml_id, trip.location_xml_id, trip.start, trip.end)
    return part_of_trip(connection, span)


def trips_at(
    connection: sqlite3.Connection, place: str, inferred: Iterable[InferredTrip] = ()
) -> list[TripRow]:
    """The trips whose place is ``place`` or inside it, newest first (Scythebill's
    ``LocationBrowsePanel.tripsIn``). A trip without a place is at none."""
    inside = _inside(connection, place)
    return [trip for trip in trip_rows(connection, "", inferred)
            if trip.location_xml_id in inside]  # fmt: skip


def trips_in(
    connection: sqlite3.Connection, when: PartialDate, place: str | None,
    inferred: Iterable[InferredTrip] = (),
) -> list[TripRow]:  # fmt: skip
    """The trips that start and end within ``when`` (a year or day), and are at ``place`` or
    inside it if one is given, newest first (Scythebill's ``TimelinePanel.tripsIn``)."""
    trips = (trip_rows(connection, "", inferred) if place is None
             else trips_at(connection, place, inferred))  # fmt: skip
    return [trip for trip in trips
            if after_or_equals(when, trip.start) and before_or_equals(when, trip.end)]  # fmt: skip


def _inside(connection: sqlite3.Connection, place: str) -> set[str]:
    return {xml_id for (xml_id,) in connection.execute(
        "SELECT l.xml_id FROM location_closure c JOIN locations l ON l.id = c.descendant "
        "JOIN locations a ON a.id = c.ancestor WHERE a.xml_id = ?", (place,)
    )}  # fmt: skip
