"""Moving sightings by cut and paste (#38), as Scythebill's ``PastedSightings`` does: each
pasted sighting is filed where it's going, and one going where its species already has one
(a visit, or a trip outside its visits at one place) merges into it (``Sighting.mergeWith``,
as imports do). Each call runs inside the caller's ``ListDatabase.action``, so a paste is one
undo step.

A paste goes onto a species (``paste_onto_species``), a location (``paste_onto_location``) or
a trip (``paste_onto_trip``; ``paste_onto_inferred_trip`` saves an inferred one first).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace

from pipit.domain.report import SIGHTING_STATUSES
from pipit.domain.values import ApproximateNumber
from pipit.inference.trips import InferredTrip
from pipit.storage.emptied_trips import (
    TripSpan,
    delete_emptied_trips,
    part_of_trip,
    trip_span,
    trips_of,
)
from pipit.storage.sighting_ops import (
    SightingError,
    drop_emptied_visits,
    move_to_end,
    set_taxon,
    visit_keys,
)
from pipit.storage.trip_ops import save_inferred_trip
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.taxon_rows import decode, taxon_columns

_FLAGS = ("male", "female", "adult", "immature", "photographed")


@dataclass(frozen=True, slots=True)
class Pasted:
    """What a paste did: ``moved`` sightings filed somewhere new (``merged`` of them into one
    already there), and ``already`` left where they were."""

    moved: int
    merged: int
    already: int
    #: The names of trips left without sightings, so deleted (``deleteEmptiedTrips``).
    trips_deleted: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Filing:
    """Where a sighting is: its taxonomy (None: the base), taxon, place, date, time, trip."""

    taxonomy_id: str | None
    taxon: SightingTaxon
    location: str | None
    date: str | None
    time: str | None
    trip: str | None

    def place(self) -> tuple[object, ...] | None:
        """``PastedSightings.Place``: where its species can have only one sighting (a visit,
        or a trip and place outside any visit), or None."""
        if self.location is not None and self.date is not None:
            return ("visit", self.taxonomy_id, self.taxon, self.location, self.date,
                    self.time or "")  # fmt: skip
        if self.trip is not None:
            return ("trip", self.taxonomy_id, self.taxon, self.trip, self.location)
        return None


def paste_onto_species(connection: sqlite3.Connection, sighting_ids: Sequence[int],
                       taxon: SightingTaxon, taxonomy_id: str | None,
                       already: Collection[int] = ()) -> Pasted:  # fmt: skip
    """Re-identify the sightings as ``taxon`` (in ``taxonomy_id``; None: the base), except
    those ``already`` of it (``PastedSightings.isAlreadyOf``: it, or a subspecies of it)."""
    return _paste(
        connection, sighting_ids, already,
        lambda filed: replace(filed, taxonomy_id=taxonomy_id, taxon=taxon),
        lambda sighting: set_taxon(connection, sighting, taxon, taxonomy_id),
    )  # fmt: skip


def already_at(connection: sqlite3.Connection, sighting_ids: Collection[int],
               location_xml_id: str) -> frozenset[int]:  # fmt: skip
    """The sightings already at the location (not one inside it): pasting there leaves them
    as they are."""
    return frozenset(row for (row,) in connection.execute(
        "SELECT id FROM sightings WHERE id IN (SELECT value FROM json_each(?)) "
        "AND location_xml_id = ?",
        (json.dumps(list(sighting_ids)), location_xml_id),
    ))  # fmt: skip


def paste_onto_location(connection: sqlite3.Connection, sighting_ids: Sequence[int],
                        location_xml_id: str) -> Pasted:  # fmt: skip
    """Move the sightings to the location, their species, date, time and trip kept, except
    those already there (``already_at``). A visit left without sightings loses its details;
    they don't follow the sightings."""
    return _paste(
        connection, sighting_ids, already_at(connection, sighting_ids, location_xml_id),
        lambda filed: replace(filed, location=location_xml_id),
        lambda sighting: connection.execute(
            "UPDATE sightings SET location_xml_id = ? WHERE id = ?", (location_xml_id, sighting)
        ),
    )  # fmt: skip


def already_in_trip(connection: sqlite3.Connection, sighting_ids: Collection[int],
                    trip_xml_id: str) -> frozenset[int]:  # fmt: skip
    """The sightings already part of the trip (attached to it, or inside its location within
    its dates): pasting there leaves them as they are (``PastedSightings.fileIntoTrip``)."""
    span = trip_span(connection, trip_xml_id)
    if span is None:
        raise SightingError("That trip no longer exists.")
    return frozenset(part_of_trip(connection, span, among=sighting_ids))


def paste_onto_trip(connection: sqlite3.Connection, sighting_ids: Sequence[int],
                    trip_xml_id: str) -> Pasted:  # fmt: skip
    """File the sightings into the trip, whatever its dates, except those already part of it
    (``already_in_trip``), as ``PastedSightings.fileIntoTrip`` does: each is attached to the
    trip, its date and time cleared (it takes the trip's dates), and its location becomes the
    trip's, if the trip has one. Its species stays."""
    found = connection.execute(
        "SELECT location_xml_id FROM trips WHERE xml_id = ?", (trip_xml_id,)
    ).fetchone()
    if found is None:
        raise SightingError("That trip no longer exists.")
    location: str | None = found[0]
    return _paste(
        connection, sighting_ids, already_in_trip(connection, sighting_ids, trip_xml_id),
        lambda filed: replace(filed, date=None, time=None, trip=trip_xml_id,
                              location=location or filed.location),
        lambda sighting: connection.execute(
            "UPDATE sightings SET date = NULL, date_y = NULL, date_m = NULL, date_d = NULL, "
            "time = NULL, trip_xml_id = ?, location_xml_id = coalesce(?, location_xml_id) "
            "WHERE id = ?",
            (trip_xml_id, location, sighting),
        ),
    )  # fmt: skip


def in_inferred_trip(connection: sqlite3.Connection, sighting_ids: Collection[int],
                     trip: InferredTrip) -> frozenset[int]:  # fmt: skip
    """The sightings already part of an inferred trip, by its location and dates."""
    span = trip.as_trip()
    return frozenset(part_of_trip(
        connection, TripSpan(span.xml_id, span.location_xml_id, span.start, span.end),
        among=sighting_ids,
    ))  # fmt: skip


def paste_onto_inferred_trip(connection: sqlite3.Connection, sighting_ids: Sequence[int],
                             trip: InferredTrip) -> tuple[int, Pasted]:  # fmt: skip
    """``paste_onto_trip``, saving the inferred trip first; returns its row too."""
    row = save_inferred_trip(connection, trip)
    (xml_id,) = connection.execute("SELECT xml_id FROM trips WHERE id = ?", (row,)).fetchone()
    return row, paste_onto_trip(connection, sighting_ids, xml_id)


def _paste(connection: sqlite3.Connection, sighting_ids: Sequence[int],
           already: Collection[int], refile: Callable[[_Filing], _Filing],
           write: Callable[[int], object]) -> Pasted:  # fmt: skip
    """``PastedSightings.plan`` and the mutation: each sighting not ``already`` there is
    filed where ``refile`` sends it, merging into one of its species there or, if there's
    none, changed in place by ``write``. The changed sightings go to the end (Scythebill's
    remove-and-add); emptied visits lose their details, and emptied trips are deleted."""
    moving = [sighting for sighting in sighting_ids if sighting not in already]
    pending = set(moving)
    trips = trips_of(connection, moving)
    visits = visit_keys(connection, moving)
    names = dict(connection.execute("SELECT xml_id, coalesce(name, xml_id) FROM trips"))
    added: list[int] = []
    merged_into: list[int] = []
    for sighting in moving:
        pending.discard(sighting)
        filed = refile(_filing(connection, sighting))
        existing = _existing(connection, filed, exclude=pending | {sighting})
        if existing is None:
            write(sighting)
            added.append(sighting)
        else:
            _merge(connection, existing, sighting)
            if existing not in merged_into:
                merged_into.append(existing)
    move_to_end(connection, added + [row for row in merged_into if row not in added])
    drop_emptied_visits(connection, visits)
    deleted = delete_emptied_trips(connection, trips)
    return Pasted(len(moving), len(moving) - len(added), len(sighting_ids) - len(moving),
                  tuple(names[trip] for trip in deleted))  # fmt: skip


def _filing(connection: sqlite3.Connection, sighting: int) -> _Filing:
    found = connection.execute(
        f"SELECT taxonomy_id, {taxon_columns()}, location_xml_id, date, time, trip_xml_id "
        "FROM sightings WHERE id = ?",
        (sighting,),
    ).fetchone()
    if found is None:
        raise SightingError("That sighting no longer exists.")
    taxonomy_id, kind, taxon_id, subspecies, parts, location, date, time, trip = found
    return _Filing(taxonomy_id, decode(kind, taxon_id, subspecies, parts), location, date,
                   time, trip)  # fmt: skip


def _existing(connection: sqlite3.Connection, filed: _Filing,
              exclude: Collection[int]) -> int | None:  # fmt: skip
    """The first sighting (in list order) already where ``filed`` goes, of its species."""
    place = filed.place()
    if place is None:
        return None
    if place[0] == "visit":
        where = "location_xml_id = ? AND date = ? AND coalesce(time, '') = ?"
        params: tuple[object, ...] = (filed.location, filed.date, filed.time or "")
    else:
        where = "trip_xml_id = ? AND location_xml_id IS ?"
        params = (filed.trip, filed.location)
    for row in connection.execute(
        f"SELECT id FROM sightings WHERE {where} AND taxonomy_id IS ? ORDER BY ord",
        (*params, filed.taxonomy_id),
    ).fetchall():
        candidate: int = row[0]
        if candidate in exclude:
            continue
        other = _filing(connection, candidate)
        if other.place() == place:
            return candidate
    return None


def _merge(connection: sqlite3.Connection, into: int, sighting: int) -> None:
    """``into.mergeWith(sighting)`` (``SightingInfo.mergeWith``), then ``sighting`` goes."""
    columns = ("count", "heard_only", *_FLAGS, "status", "breeding", "description")
    query = f"SELECT {', '.join(columns)} FROM sightings WHERE id = ?"
    mine = dict(zip(columns, connection.execute(query, (into,)).fetchone(), strict=True))
    theirs = dict(zip(columns, connection.execute(query, (sighting,)).fetchone(), strict=True))
    merged: dict[str, object] = {flag: int(bool(mine[flag] or theirs[flag])) for flag in _FLAGS}
    merged["heard_only"] = int(bool(mine["heard_only"] and theirs["heard_only"]))
    merged["breeding"] = mine["breeding"] or theirs["breeding"]
    merged["count"] = _added(mine["count"], theirs["count"])
    merged["status"] = min(mine["status"], theirs["status"], key=SIGHTING_STATUSES.index)
    notes = [note for note in (mine["description"], theirs["description"]) if note is not None]
    merged["description"] = "\n".join(notes) if notes else None
    assignments = ", ".join(f"{column} = ?" for column in merged)
    connection.execute(f"UPDATE sightings SET {assignments} WHERE id = ?", (*merged.values(), into))
    _take_over(connection, "photos", "uri", into, sighting)
    _take_over(connection, "sighting_users", "user_xml_id", into, sighting)
    connection.execute("DELETE FROM sightings WHERE id = ?", (sighting,))


def _take_over(connection: sqlite3.Connection, table: str, key: str, into: int,
               sighting: int) -> None:  # fmt: skip
    """``sighting``'s rows of ``table`` (its photos or observers) that ``into`` has none
    with the same ``key`` of go to ``into``, after its own, in order."""
    have = {value for (value,) in connection.execute(
        f"SELECT {key} FROM {table} WHERE sighting_id = ?", (into,))}  # fmt: skip
    next_ord = connection.execute(
        f"SELECT coalesce(max(ord), -1) + 1 FROM {table} WHERE sighting_id = ?", (into,)
    ).fetchone()[0]
    for row, value in connection.execute(
        f"SELECT id, {key} FROM {table} WHERE sighting_id = ? ORDER BY ord", (sighting,)
    ).fetchall():
        if value in have:
            continue
        have.add(value)
        connection.execute(
            f"UPDATE {table} SET sighting_id = ?, ord = ? WHERE id = ?", (into, next_ord, row)
        )
        next_ord += 1


def _added(mine: str | None, theirs: str | None) -> str | None:
    """``ApproximateNumber.plus``: the only count, or both added up (approximate if either
    is, with its prefix: this one's first)."""
    first = None if mine is None else ApproximateNumber.parse(mine)
    second = None if theirs is None else ApproximateNumber.parse(theirs)
    if first is None:
        return theirs
    if second is None:
        return mine
    prefix = first.prefix or second.prefix
    return str(ApproximateNumber(first.number + second.number, prefix))
