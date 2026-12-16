"""What is already recorded for a visit, loaded into Enter Sightings so it can be edited.

Ported from Scythebill ``SingleLocationEdit.snapshotExistingSightings``:

- the sightings at the place on the date whose time equals the start time; if there are
  none, those at the place on the date with no time (so a start time can be added to an
  untimed visit);
- each is shown in the taxonomy being entered, or, for a sighting of another taxonomy (the
  mammals while entering birds, the birds while entering mammals), in its own (the birds'
  in eBird/Clements), to be kept as it is; when two sightings show as the same taxon, only
  the first (in list order) is loaded, and the others are left alone;
- the visit record (eBird checklist details) for that place, date and start time.

Saving such a slot replaces exactly the loaded sightings (see ``commit``), as Scythebill
does.

A recorded trip (``load_trip``) loads only its list: its sightings at the trip's location
with no date or time of their own, shown as above. Scythebill loads every sighting on the
trip and, saving, moves them all to the trip's location without their dates; Pipit leaves
the trip's dated sightings, and those elsewhere, as they are.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import time
from typing import Any

from pipit.browse.trips import trip_rows, trip_sighting_ids
from pipit.domain.partial_date import PartialDate, format_partial_date, parse_partial_date
from pipit.domain.report import ObservationType
from pipit.domain.values import ApproximateNumber, format_time, parse_float32, parse_time
from pipit.entry.commit import visit_has_data
from pipit.entry.session import EntrySession, LocationChoice, Slot, SlotSighting
from pipit.entry.taxa import EntryTaxa
from pipit.storage.observer_ops import in_chip_order
from pipit_taxonomy.taxa.taxon_rows import decode, taxon_columns


@dataclass(frozen=True, slots=True)
class LoadedRow:
    taxonomy_id: str  # the display taxonomy's ID, or the ID of the sighting's own
    taxon_id: str  # as a row of that taxonomy ("a/b" for a sp., "a+b" for a hybrid)
    sighting: SlotSighting  # with ``source_id`` set


@dataclass(frozen=True, slots=True)
class LoadedVisitInfo:
    observation_type: ObservationType
    duration_minutes: int | None
    distance_km: float | None
    area_hectares: float | None
    party_size: int | None
    complete: bool
    comments: str


@dataclass(frozen=True, slots=True)
class ExistingVisit:
    sighting_ids: list[int]  # exactly the sightings saving will replace
    rows: list[LoadedRow]
    visit: LoadedVisitInfo | None
    # The observers of the visit's sightings (``Users.usersForVisitInfoKey``), in chip order
    observers: list[str] = field(default_factory=list)


def visit_key(location_id: str, date: PartialDate, start: time | None) -> str:
    return "|".join((location_id, format_partial_date(date), format_time(start) if start else ""))


_COLUMNS = (
    f"id, taxonomy_id, {taxon_columns()}, count, male, female, immature, adult, "
    "heard_only, photographed, status, breeding, description"
)


#: The taxa of another taxonomy, by the sighting's ``taxonomy_id`` (None: the birds' base).
OtherTaxa = Callable[["str | None"], "EntryTaxa | None"]


def load_existing(
    connection: sqlite3.Connection,
    taxa: EntryTaxa,
    location_id: str,
    date: PartialDate,
    start: time | None,
    *,
    others: OtherTaxa | None = None,
) -> ExistingVisit:
    date_text = format_partial_date(date)
    time_text = format_time(start) if start else None
    found = connection.execute(
        f"SELECT {_COLUMNS} FROM sightings WHERE location_xml_id = ? AND date = ? "
        "AND time IS ? ORDER BY ord",
        (location_id, date_text, time_text),
    ).fetchall()
    if not found and time_text is not None:
        found = connection.execute(
            f"SELECT {_COLUMNS} FROM sightings WHERE location_xml_id = ? AND date = ? "
            "AND time IS NULL ORDER BY ord",
            (location_id, date_text),
        ).fetchall()
    ids, rows = _loaded(found, taxa, others)
    _with_observers(connection, rows)
    at_visit = [sighting_id for (sighting_id,) in connection.execute(
        "SELECT id FROM sightings WHERE location_xml_id = ? AND date = ? AND time IS ? "
        "ORDER BY ord",
        (location_id, date_text, time_text),
    )]  # fmt: skip
    return ExistingVisit(ids, rows, _visit(connection, location_id, date_text, time_text),
                         observers_of(connection, at_visit))  # fmt: skip


def observers_of(connection: sqlite3.Connection, sighting_ids: list[int]) -> list[str]:
    """Everyone who saw any of these sightings, in the Who field's order (Scythebill's
    chips: ``User.comparator``)."""
    if not sighting_ids:
        return []
    marks = ",".join("?" * len(sighting_ids))
    return in_chip_order(connection, (
        user_id
        for (user_id,) in connection.execute(
            f"SELECT DISTINCT user_xml_id FROM sighting_users WHERE sighting_id IN ({marks})",
            sighting_ids,
        )
    ))  # fmt: skip


@dataclass(frozen=True, slots=True)
class ExistingTrip:
    sighting_ids: list[int]  # exactly the sightings saving will replace
    rows: list[LoadedRow]
    left_alone: int  # the trip's other sightings (dated, elsewhere, or a second of a taxon)
    # The observers of all its sightings (``Users.usersForTrip``), in chip order
    observers: list[str] = field(default_factory=list)


def load_trip(
    connection: sqlite3.Connection,
    taxa: EntryTaxa,
    trip_id: str,
    location_id: str,
    *,
    others: OtherTaxa | None = None,
) -> ExistingTrip:
    """The trip's list: its sightings at its location with no date or time of their own."""
    found = connection.execute(
        f"SELECT {_COLUMNS} FROM sightings WHERE trip_xml_id = ? AND location_xml_id = ? "
        "AND date IS NULL AND time IS NULL ORDER BY ord",
        (trip_id, location_id),
    ).fetchall()
    ids, rows = _loaded(found, taxa, others)
    _with_observers(connection, rows)
    total = connection.execute(
        "SELECT count(*) FROM sightings WHERE trip_xml_id = ?", (trip_id,)
    ).fetchone()[0]
    trip = next(row for row in trip_rows(connection) if row.xml_id == trip_id)
    return ExistingTrip(ids, rows, total - len(ids),
                        observers_of(connection, trip_sighting_ids(connection, trip)))  # fmt: skip


def _loaded(
    found: list[Any], taxa: EntryTaxa, others: OtherTaxa | None
) -> tuple[list[int], list[LoadedRow]]:
    """The sightings each shown as a row, the first of a taxon only (Scythebill's
    ``snapshotExistingSightings``)."""
    ids: list[int] = []
    rows: list[LoadedRow] = []
    seen_keys: set[tuple[str, str]] = set()
    for (sighting_id, taxonomy_id, kind, taxon_id, subspecies, parts, count, male, female,
         immature, adult, heard_only, photographed, status, breeding,
         description) in found:  # fmt: skip
        stored = decode(kind, taxon_id, subspecies, parts)
        if taxonomy_id == taxa.extended:  # the taxonomy being entered
            shown_in: EntryTaxa | None = taxa
        else:  # another (Scythebill resolves it in its own taxonomy, and keeps it)
            shown_in = None if others is None else others(taxonomy_id)
        shown = None if shown_in is None else shown_in.row_id(stored)
        if shown_in is None or shown is None:
            continue  # can't be shown: left alone
        row_taxonomy, row_id = shown_in.display.id, shown
        key = (row_taxonomy, _canonical(row_id))
        if key in seen_keys:
            continue  # a second sighting of the same taxon stays as it is
        seen_keys.add(key)
        ids.append(sighting_id)
        rows.append(
            LoadedRow(
                row_taxonomy, row_id,
                SlotSighting(
                    count=None if count is None else ApproximateNumber.parse(count),
                    heard_only=bool(heard_only), male=bool(male), female=bool(female),
                    adult=bool(adult), immature=bool(immature),
                    photographed=bool(photographed), status=status, breeding=breeding,
                    notes=description or "", source_id=sighting_id,
                ),
            )
        )  # fmt: skip
    return ids, rows


def _with_observers(connection: sqlite3.Connection, rows: list[LoadedRow]) -> None:
    """Each loaded bird's own observers, in their recorded order."""
    for row in rows:
        row.sighting.observers = [
            user_id
            for (user_id,) in connection.execute(
                "SELECT user_xml_id FROM sighting_users WHERE sighting_id = ? ORDER BY ord",
                (row.sighting.source_id,),
            )
        ]


def _canonical(row_id: str) -> str:
    """Rows equal as taxa ("b/a" is "a/b")."""
    for separator in ("/", "+"):
        if separator in row_id:
            return separator.join(sorted(row_id.split(separator)))
    return row_id


def _visit(
    connection: sqlite3.Connection, location_id: str, date_text: str, time_text: str | None
) -> LoadedVisitInfo | None:
    found = connection.execute(
        "SELECT observation_type, duration_minutes, distance_km, area_hectares, party_size, "
        "complete, comments FROM visits WHERE location_xml_id = ? AND date = ? "
        "AND start_time = ?",
        (location_id, date_text, time_text or ""),
    ).fetchone()
    if found is None:
        return None
    kind, duration, distance, area, party, complete, comments = found
    observation_type = ObservationType.from_id(kind) or ObservationType.HISTORICAL
    return LoadedVisitInfo(
        observation_type, duration,
        None if distance is None else parse_float32(distance),
        None if area is None else parse_float32(area),
        party, bool(complete), comments or "",
    )  # fmt: skip


# ------------------------------------------------------------------ into a session


def load_into(session: EntrySession, letter: str, existing: ExistingVisit, key: str) -> int:
    """Put a recorded visit into slot ``letter``: its sightings as ticks of that slot and,
    if the slot has no visit details yet, its visit record (as Scythebill keeps typed visit
    details). Returns the number of sightings loaded."""
    slot = session.slot(letter)
    typed = any(letter in row.seen for row in session.rows)
    for loaded in existing.rows:
        index, _ = session.add_species(loaded.taxonomy_id, loaded.taxon_id)
        current = session.rows[index].seen.get(letter)
        if current is None:
            session.rows[index].seen[letter] = replace(loaded.sighting)
        else:  # typed before the place was chosen: what was typed wins, but its observers
            current.source_id = loaded.sighting.source_id  # are the recorded bird's
            current.observers = loaded.sighting.observers
    visit = existing.visit
    if visit is not None and not visit_has_data(slot):
        slot.observation_type = visit.observation_type
        slot.duration_minutes = visit.duration_minutes
        slot.distance_km = visit.distance_km
        slot.area_hectares = visit.area_hectares
        slot.party_size = visit.party_size
        slot.complete = visit.complete
        slot.comments = visit.comments
    slot.replaces = list(existing.sighting_ids)
    slot.loaded_key = key
    # Opened from afar, Who becomes the visit's observers, and the birds are taken to have
    # them already (``setVisitInfoKeyAndUsers``: ``setUsersOnSpeciesList``)
    session.observers = list(existing.observers)
    session.observers_applied = list(existing.observers)
    slot.observers_loaded = list(existing.observers)
    # Merged into typed sightings, it counts as edited (never taken back out unseen).
    slot.loaded_signature = None if typed else session.slot_signature(letter)
    return len(existing.sighting_ids)


def load_trip_into(session: EntrySession, existing: ExistingTrip) -> int:
    """Put a recorded trip's list into the session's one slot (a fresh session in trip
    mode, with ``trip.editing`` set). Returns the number of sightings loaded."""
    slot = session.slot("A")
    for loaded in existing.rows:
        index, _ = session.add_species(loaded.taxonomy_id, loaded.taxon_id)
        session.rows[index].seen["A"] = replace(loaded.sighting)
    slot.replaces = list(existing.sighting_ids)
    session.observers = list(existing.observers)  # setTripAndUsers
    session.observers_applied = list(existing.observers)
    slot.observers_loaded = list(existing.observers)
    return len(existing.sighting_ids)


@dataclass(frozen=True, slots=True)
class TripDetails:
    xml_id: str
    location_id: str | None
    start: PartialDate
    end: PartialDate
    name: str
    notes: str
    start_time: time | None = None


def trip_details(connection: sqlite3.Connection, xml_id: str) -> TripDetails | None:
    found = connection.execute(
        "SELECT location_xml_id, start_date, end_date, name, notes, start_time FROM trips "
        "WHERE xml_id = ?",
        (xml_id,),
    ).fetchone()
    if found is None:
        return None
    location_id, start, end, name, notes, start_time = found
    return TripDetails(xml_id, location_id, parse_partial_date(start), parse_partial_date(end),
                       name or "", notes or "",
                       None if start_time is None else parse_time(start_time))  # fmt: skip


def open_trip(
    connection: sqlite3.Connection,
    taxa: EntryTaxa,
    trip: TripDetails,
    location: LocationChoice,
    *,
    others: OtherTaxa | None = None,
) -> tuple[EntrySession, ExistingTrip]:
    """A fresh session editing a recorded trip: its location (``location``, the trip's),
    dates, name, start time and notes, and its list loaded into slot A."""
    assert trip.location_id is not None and location.xml_id == trip.location_id
    session = EntrySession(taxa.display.id, trip.start)
    session.set_trip(True)
    assert session.trip is not None
    session.trip.end_date = trip.end
    session.trip.name = trip.name
    session.trip.name_edited = True  # the recorded name, even an empty one
    session.trip.notes = trip.notes
    session.trip.start_time = trip.start_time
    session.trip.editing = trip.xml_id
    session.slot("A").location = location
    existing = load_trip(connection, taxa, trip.xml_id, trip.location_id, others=others)
    load_trip_into(session, existing)
    return session, existing


def sync_slot(
    connection: sqlite3.Connection,
    taxa: EntryTaxa,
    session: EntrySession,
    letter: str,
    *,
    others: OtherTaxa | None = None,
) -> int:
    """Keep slot ``letter`` in step with the recorded visit at its place, date and start
    time: load it when they first name one; when they change before anything loaded was
    edited, take it back out and load the new one; once edited, keep it (saving then moves
    it, and the problems list says so). Returns the number of sightings newly loaded."""
    slot = session.slot(letter)
    key = session.slot_key(letter)
    if slot.loaded_key == key:
        return 0
    if slot.loaded_key is not None:
        if not is_unedited(session, letter):
            return 0
        unload(session, letter)
    if key is None or session.date is None or slot.location is None:
        return 0
    assert slot.location.xml_id is not None
    existing = load_existing(connection, taxa, slot.location.xml_id, session.date,
                             slot.start_time, others=others)  # fmt: skip
    if not existing.sighting_ids and existing.visit is None:
        return 0
    return load_into(session, letter, existing, key)


def is_unedited(session: EntrySession, letter: str) -> bool:
    slot = session.slot(letter)
    return slot.loaded_signature is not None and (
        slot.loaded_signature == session.slot_signature(letter)
    )


def unload(session: EntrySession, letter: str) -> None:
    """Take an unedited loaded visit back out of slot ``letter`` (its place, date or start
    time changed before anything was edited)."""
    slot = session.slot(letter)
    for row in session.rows:
        row.seen.pop(letter, None)
    session.rows = [row for row in session.rows if row.seen]
    defaults = Slot()
    slot.observation_type = defaults.observation_type
    slot.protocol_chosen, slot.timed_type = defaults.protocol_chosen, defaults.timed_type
    slot.duration_minutes = slot.distance_km = slot.area_hectares = slot.party_size = None
    slot.complete = False
    slot.comments = ""
    slot.replaces = slot.loaded_key = slot.loaded_signature = None
    slot.observers_loaded = None
