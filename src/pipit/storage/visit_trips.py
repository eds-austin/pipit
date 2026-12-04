"""Trips from visits already recorded, with Scythebill's exact rules (each change runs inside
the caller's ``ListDatabase.action``, so it is one undo step).

A visit is Scythebill's ``VisitInfoKey``: a place, a date (whole or partial) and a start time
or none, with at least one sighting (``VisitInfoKey.forSighting``), whether or not it has
details (an eBird checklist's protocol and effort).

Ported from Scythebill:
- ``LocationBrowsePanel.createTrip`` with one visit (``convert_visit``, "Convert to a
  trip"): a trip on that day at that place, from its start time, named "Place, 1/1/26",
  with the visit's comments as its notes. The visit's sightings become the trip's, without
  a date or time of their own (removed and added back, so they go to the end of the list).
  The visit's details are kept, as Scythebill keeps them, though no sighting is on the
  visit any more: they come back if a sighting is entered there again.
- The same with several visits (``group_visits``, "Create trip"): a trip from the first
  visit (date and start time) to the last, at the place they are all in (none if they share
  none), named "Place, 1/2026-5/2026". No sighting changes: a trip covers the sightings its
  dates and place take in (``isPartOfTrip``).
- ``AutomaticTripsDialog.buildTrips`` and ``addTrip`` (``automatic_trips``, "Automatically
  create trips"): the visits in order, leaving out excluded places (and every place inside
  them) and days a trip already covers; a run of visits less than a month apart that share
  a place becomes one trip. Unlike Scythebill, the last run becomes a trip too (its
  ``buildTrips`` forgets it).

None of these trips gets an end time, which Scythebill gives from the last visit's start
time and duration: Scythebill's own reader would load it as the start time (see
docs/BROWSING.md, "Trips from visits").
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cmp_to_key

from pipit.domain.partial_date import (
    PartialDate,
    compare_partial_dates,
    parse_partial_date,
)
from pipit.domain.report import Location
from pipit.imports.trips import end_to_int, new_trip_id, range_to_user_string, start_to_int
from pipit.output.names import location_display_name
from pipit.output.print_html import short_date
from pipit.storage.errors import EditRefusedError
from pipit.storage.repository import load_locations
from pipit.storage.sighting_ops import move_to_end


class VisitTripError(EditRefusedError):
    pass


@dataclass(frozen=True, slots=True)
class Visit:
    """Scythebill's ``VisitInfoKey``: a place, a stored date and a start time ("HH:mm")."""

    location_xml_id: str
    date: str
    start_time: str | None = None

    @property
    def partial_date(self) -> PartialDate:
        return parse_partial_date(self.date)


@dataclass(frozen=True, slots=True)
class FoundTrip:
    """A trip ``automatic_trips`` would make: its first and last visits, and its place."""

    start: Visit
    end: Visit
    location_xml_id: str


def compare_visits(left: Visit, right: Visit) -> int:
    """``VisitInfoKeyOrdering``: by date, then start time (none first), then place ID."""
    dates = compare_partial_dates(left.partial_date, right.partial_date)
    if dates:
        return dates
    if (left.start_time is None) != (right.start_time is None):
        return -1 if left.start_time is None else 1
    if left.start_time != right.start_time:
        return -1 if (left.start_time or "") < (right.start_time or "") else 1
    return (left.location_xml_id > right.location_xml_id) - (
        left.location_xml_id < right.location_xml_id
    )


def all_visits(connection: sqlite3.Connection) -> list[Visit]:
    """Every visit with a sighting, in ``VisitInfoKeyOrdering``."""
    found = [
        Visit(location, date, time)
        for location, date, time in connection.execute(
            "SELECT DISTINCT location_xml_id, date, time FROM sightings "
            "WHERE location_xml_id IS NOT NULL AND date IS NOT NULL"
        )
    ]
    return sorted(found, key=cmp_to_key(compare_visits))


# ------------------------------------------------------------ places


class _Places:
    """The list's places by ID, with their parents and display names."""

    def __init__(self, connection: sqlite3.Connection, bundle: dict[str, str]) -> None:
        self.by_id: dict[str, Location] = {}
        pending = list(load_locations(connection))
        while pending:
            location = pending.pop()
            self.by_id[location.id] = location
            pending.extend(location.children)
        self._bundle = bundle

    def get(self, xml_id: str) -> Location:
        location = self.by_id.get(xml_id)
        if location is None:
            raise VisitTripError("That place no longer exists.")
        return location

    def name(self, location: Location) -> str:
        return location_display_name(location, self._bundle)

    def inside(self, xml_id: str) -> set[str]:
        """The place and every place inside it."""
        found: set[str] = set()
        pending = [self.get(xml_id)]
        while pending:
            location = pending.pop()
            found.add(location.id)
            pending.extend(location.children)
        return found


def common_ancestor(first: Location | None, second: Location | None) -> Location | None:
    """``Locations.getCommonAncestor``: the nearest place both are in (or are)."""
    if first is None or second is None:
        return None
    above: set[int] = set()
    current: Location | None = first
    while current is not None:
        above.add(id(current))
        current = current.parent
    current = second
    while current is not None:
        if id(current) in above:
            return current
        current = current.parent
    return None


# ------------------------------------------------------------ changes


def _new_trip(
    connection: sqlite3.Connection, *, name: str, location_xml_id: str | None,
    start: str, end: str, start_time: str | None, notes: str | None = None,
) -> tuple[int, str]:  # fmt: skip
    """``Trips.newTripBuilder().build()``: after the other trips, with an ID from its name.
    Returns its row and ID."""
    taken = {xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM trips")}
    xml_id = new_trip_id(name, taken)
    order = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM trips").fetchone()[0]
    cursor = connection.execute(
        "INSERT INTO trips(xml_id, location_xml_id, start_date, end_date, start_time, name, "
        "notes, ord) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (xml_id, location_xml_id, start, end, start_time, name, notes, order),
    )
    return int(cursor.lastrowid or 0), xml_id


def _check_visits(connection: sqlite3.Connection, visits: Iterable[Visit]) -> list[Visit]:
    wanted = list(dict.fromkeys(visits))
    if not wanted:
        raise VisitTripError("Choose a visit first.")
    for visit in wanted:
        if connection.execute(
            "SELECT 1 FROM sightings WHERE location_xml_id = ? AND date = ? AND time IS ? "
            "LIMIT 1",
            (visit.location_xml_id, visit.date, visit.start_time),
        ).fetchone() is None:  # fmt: skip
            raise VisitTripError("That visit no longer has any sightings.")
    return wanted


def visit_comments(connection: sqlite3.Connection, visit: Visit) -> str | None:
    found = connection.execute(
        "SELECT comments FROM visits WHERE location_xml_id = ? AND date = ? AND start_time = ?",
        (visit.location_xml_id, visit.date, visit.start_time or ""),
    ).fetchone()
    return None if found is None else found[0]


def loses_details(connection: sqlite3.Connection, visit: Visit) -> bool:
    """Whether converting the visit loses more than its comments (Scythebill warns then):
    a distance, an area, a complete checklist, or a protocol other than incidental or
    historical. (Its duration, start time and party size are lost too, without a warning.)"""
    found = connection.execute(
        "SELECT distance_km, area_hectares, complete, observation_type FROM visits "
        "WHERE location_xml_id = ? AND date = ? AND start_time = ?",
        (visit.location_xml_id, visit.date, visit.start_time or ""),
    ).fetchone()
    if found is None:
        return False
    distance, area, complete, kind = found
    return (
        distance is not None
        or area is not None
        or bool(complete)
        or kind not in ("incidental", "historical")
    )


def convert_visit(connection: sqlite3.Connection, visit: Visit, bundle: dict[str, str]) -> int:
    """One visit made a trip (Convert to a trip). Returns the trip's row."""
    _check_visits(connection, [visit])
    places = _Places(connection, bundle)
    location = places.get(visit.location_xml_id)
    name = f"{places.name(location)}, {short_date(visit.partial_date)}"
    row, trip_id = _new_trip(
        connection, name=name, location_xml_id=visit.location_xml_id, start=visit.date,
        end=visit.date, start_time=visit.start_time, notes=visit_comments(connection, visit),
    )  # fmt: skip
    moving = [
        sighting
        for (sighting,) in connection.execute(
            "SELECT id FROM sightings WHERE location_xml_id = ? AND date = ? AND time IS ? "
            "ORDER BY ord",
            (visit.location_xml_id, visit.date, visit.start_time),
        )
    ]
    connection.executemany(
        "UPDATE sightings SET date = NULL, date_y = NULL, date_m = NULL, date_d = NULL, "
        "time = NULL, trip_xml_id = ? WHERE id = ?",
        [(trip_id, sighting) for sighting in moving],
    )
    move_to_end(connection, moving)
    # The visit's details stay, though no sighting is left on it: Scythebill's mutator only
    # drops them when sightings are removed without others added (ReportSetMutatorImpl).
    return row


def group_visits(
    connection: sqlite3.Connection, visits: Iterable[Visit], bundle: dict[str, str]
) -> int:
    """A trip over several visits (Create trip). Returns the trip's row."""
    ordered = sorted(_check_visits(connection, visits), key=cmp_to_key(compare_visits))
    if len(ordered) < 2:
        raise VisitTripError("Choose two or more visits, or convert one visit to a trip.")
    places = _Places(connection, bundle)
    first, last = ordered[0], ordered[-1]
    location: Location | None = places.get(first.location_xml_id)
    for visit in ordered[1:]:
        location = common_ancestor(location, places.get(visit.location_xml_id))
    dates = range_to_user_string(first.partial_date, last.partial_date)
    if location is None:
        name = dates or ""
    else:
        name = places.name(location) if dates is None else f"{places.name(location)}, {dates}"
    row, _ = _new_trip(
        connection, name=name, location_xml_id=None if location is None else location.id,
        start=first.date, end=last.date, start_time=first.start_time,
    )  # fmt: skip
    return row


def automatic_trips(
    connection: sqlite3.Connection, excluded: Iterable[str] = ()
) -> list[FoundTrip]:
    """The trips Automatically create trips makes, excluding ``excluded`` places (and every
    place inside them); counting them is what its button says."""
    places = _Places(connection, {})
    left_out: set[str] = set()
    for xml_id in excluded:
        left_out |= places.inside(xml_id)
    covered = [
        (start_to_int(parse_partial_date(start)), end_to_int(parse_partial_date(end)))
        for start, end in connection.execute("SELECT start_date, end_date FROM trips")
    ]
    found: list[FoundTrip] = []
    start: Visit | None = None
    end: Visit | None = None
    location: Location | None = None
    for visit in all_visits(connection):
        day = start_to_int(visit.partial_date)
        if visit.location_xml_id in left_out or any(low <= day <= high for low, high in covered):
            if start is not None and end is not None and location is not None:
                found.append(FoundTrip(start, end, location.id))
                start = end = location = None
            continue
        here = places.get(visit.location_xml_id)
        if start is None or end is None or location is None:
            start = end = visit
            location = here
            continue
        shared = common_ancestor(location, here)
        if day - start_to_int(end.partial_date) >= 100 or shared is None:  # a month or more
            found.append(FoundTrip(start, end, location.id))
            start = end = visit
            location = here
        else:
            location = shared
            end = visit
    if start is not None and end is not None and location is not None:
        found.append(FoundTrip(start, end, location.id))  # Scythebill leaves this one out
    return found


def create_automatic_trips(
    connection: sqlite3.Connection, excluded: Iterable[str], bundle: dict[str, str]
) -> int:
    """Make the trips ``automatic_trips`` finds (``addTrip``). Returns how many."""
    found = automatic_trips(connection, excluded)
    places = _Places(connection, bundle)
    for trip in found:
        start_date = trip.start.partial_date
        end_date = trip.end.partial_date
        dates = range_to_user_string(start_date, end_date)
        end = trip.end.date
        # "Nov. 2015 to Nov. 7 2015" means nothing: just "Nov. 2015".
        if _is_strict_superset(start_date, end_date) and _same_where_known(start_date, end_date):
            end = trip.start.date
        name = places.name(places.get(trip.location_xml_id))
        _new_trip(
            connection, name=name if dates is None else f"{name}, {dates}",
            location_xml_id=trip.location_xml_id, start=trip.start.date, end=end,
            start_time=trip.start.start_time,
        )  # fmt: skip
    return len(found)


def _is_strict_superset(first: PartialDate, second: PartialDate) -> bool:
    """``PartialDatePredicates.isStrictSuperset``: ``first`` leaves out a field ``second``
    has, and has none ``second`` leaves out."""
    fields = [(first.year, second.year), (first.month, second.month), (first.day, second.day)]
    if any(mine is not None and theirs is None for mine, theirs in fields):
        return False
    return any(mine is None and theirs is not None for mine, theirs in fields)


def _same_where_known(first: PartialDate, second: PartialDate) -> bool:
    """``comparePartialsSubset(first, second) == 0``: equal in the fields both have."""
    fields = [(first.year, second.year), (first.month, second.month), (first.day, second.day)]
    return all(mine == theirs for mine, theirs in fields if mine is not None and theirs is not None)
