"""The days with sightings, and the places of each, as trip inference sees them (Scythebill's
``SightingDays``). Only sightings with a whole date count."""

from __future__ import annotations

import calendar
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, time
from typing import NamedTuple

from pipit.domain.partial_date import PartialDate, parse_partial_date
from pipit.domain.report import Location, Trip
from pipit.inference.places import OutlineOf, Positions, is_in
from pipit.storage.repository import load_locations


class DatedSighting(NamedTuple):
    """What inference needs of a sighting; one stands for all that share these."""

    location_id: str
    date: PartialDate
    time: time | str | None
    trip_id: str | None


@dataclass(frozen=True, slots=True)
class SightingDays:
    places: Mapping[str, Location]  # every place of the list, by ID
    by_day: Mapping[date, tuple[Location, ...]]  # oldest first
    saved_trip_days: frozenset[date]  # by a trip's dates and place, or a sighting attached to it
    visit_counts: Mapping[date, int]  # visits: a place and a start time
    positions: Positions

    @staticmethod
    def collect(roots: Iterable[Location], sightings: Iterable[DatedSighting],
                trips: Iterable[Trip], outline_of: OutlineOf) -> SightingDays:  # fmt: skip
        """The days of ``sightings``, in the list's order."""
        places: dict[str, Location] = {}
        pending = list(roots)
        while pending:
            place = pending.pop()
            places[place.id] = place
            pending.extend(place.children)

        found: dict[date, dict[Location, None]] = {}
        visits: dict[date, set[tuple[str, time | str | None]]] = {}
        saved: set[date] = set()
        for sighting in sightings:
            day = _whole_day(sighting.date)
            location = places.get(sighting.location_id)
            if day is None or location is None:
                continue
            found.setdefault(day, {})[location] = None
            visits.setdefault(day, set()).add((sighting.location_id, sighting.time))
            if sighting.trip_id is not None:
                saved.add(day)
        by_day = {day: tuple(found[day]) for day in sorted(found)}

        for trip in trips:
            first, last = _first_day(trip.start_date), _last_day(trip.end_date)
            if first is None or last is None:
                continue
            where = None if trip.location_id is None else places.get(trip.location_id)
            saved.update(
                day for day, locations in by_day.items()
                if first <= day <= last
                and (where is None or any(is_in(location, where) for location in locations))
            )  # fmt: skip
        return SightingDays(places, by_day, frozenset(saved),
                            {day: len(keys) for day, keys in visits.items()},
                            Positions(outline_of))  # fmt: skip

    @staticmethod
    def from_database(connection: sqlite3.Connection, outline_of: OutlineOf) -> SightingDays:
        """The days of an open list."""
        sightings = [
            DatedSighting(location, parse_partial_date(day), at, trip)
            for location, day, at, trip in connection.execute(
                "SELECT location_xml_id, date, time, trip_xml_id FROM sightings "
                "WHERE location_xml_id IS NOT NULL AND date_d IS NOT NULL "
                "GROUP BY location_xml_id, date, time, trip_xml_id ORDER BY min(ord)"
            )
        ]
        trips = [
            Trip(xml_id, parse_partial_date(start), parse_partial_date(end), location)
            for xml_id, start, end, location in connection.execute(
                "SELECT xml_id, start_date, end_date, location_xml_id FROM trips ORDER BY ord"
            )
        ]
        return SightingDays.collect(load_locations(connection), sightings, trips, outline_of)


def _date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:  # 30 February: Scythebill fails on one
        return None


def _whole_day(when: PartialDate) -> date | None:
    if when.year is None or when.month is None or when.day is None:
        return None
    return _date(when.year, when.month, when.day)


def _first_day(when: PartialDate) -> date | None:
    return None if when.year is None else _date(when.year, when.month or 1, when.day or 1)


def _last_day(when: PartialDate) -> date | None:
    if when.year is None:
        return None
    month = when.month or 12
    return _date(when.year, month, when.day or calendar.monthrange(when.year, month)[1])
