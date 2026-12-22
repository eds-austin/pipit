"""Save an Enter Sightings session into a list, as one undoable action.

Follows Scythebill's ``SingleLocationEdit.apply`` for each slot:

- the slot's location is created first if it is a built-in place not yet in the list
  (ID "_scyco_<code>") or a new place (ID from its name), appended to its parent; a new
  place inside a built-in one not yet in the list creates that one first;
- each species is stored with the slot's location, the date and the start time; new
  sightings are appended to the list in taxonomic order;
- a slot loaded from a recorded visit (``pipit.entry.existing``) replaces exactly the
  sightings it loaded, as Scythebill does: those still in the grid are re-added at the end
  of the list in taxonomic order (keeping their database rows, so observers and photos
  stay attached), the rest are deleted;
- a slot that loaded nothing deletes nothing: a species already recorded at that visit
  (same place, date and start time) is updated in place, everything else is added;
- the visit record is stored when it has data (``VisitInfo.hasData``), else removed;
  fields hidden by the protocol are dropped.

A trip (``EntrySession.trip``) is one slot whose sightings take the location and the trip,
with no date, time or visit record. The trip is the recorded one with the same location,
start and end date (``findMatchingTrip``), whose name, notes and start time are kept, or
else a new one, added after the others with an ID from its name (``Trips.newId``). Birds
already recorded on that trip at that location are updated in place, as for a visit. A
recorded trip opened for editing (``trip.editing``) takes the location, dates, name, start
time and notes as entered
(``snapshotTrip``), and its loaded list is replaced exactly, as a loaded visit is.

Everything happens in one transaction, so one undo takes back the whole day or trip.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import cmp_to_key
from typing import TYPE_CHECKING

from pipit.domain.locations import PREDEFINED_PREFIX, create_id
from pipit.domain.partial_date import PartialDate, format_partial_date
from pipit.domain.report import ObservationType, VisitField
from pipit.domain.values import LatLong, float32, format_time
from pipit.entry.session import EntrySession, LocationChoice, LocationKind, Slot, SlotSighting
from pipit.imports.trips import new_trip_id
from pipit.storage.database import ListDatabase
from pipit.storage.emptied_trips import delete_emptied_trips, trips_of
from pipit.storage.observer_ops import set_chosen_observers
from pipit.storage.repository import new_sighting_uuid
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.taxon_rows import decode, encode, part_rows, taxon_columns

if TYPE_CHECKING:
    from pipit.entry.taxa import EntryTaxa

#: Maps (taxonomy id, taxon id) chosen in the session to the base sighting taxon to store
#: and its taxonomic position; None for taxa that cannot be stored.
TaxonResolver = Callable[[str, str], "StoredTaxon | None"]


@dataclass(frozen=True, slots=True)
class StoredTaxon:
    taxon: SightingTaxon
    extended_taxonomy_id: str | None  # None: the base taxonomy
    order: int  # taxonomic position, for the saved order
    # As shown in its taxonomy, for Scythebill's ``ResolvedComparator``: the position of each
    # taxon (in the row's order) and "single", "sp" or "hybrid".
    positions: tuple[int, ...] = ()
    display_type: str = "single"
    #: Not in the taxonomy being entered (the birds while entering mammals, or the other
    #: way round): kept as it is, and saved after the entered taxa, as Scythebill's
    #: ``SingleLocationEdit.syncTaxa`` keeps them, in their own taxonomic order.
    other: bool = False


def _compare_items(
    left: tuple[StoredTaxon, SlotSighting], right: tuple[StoredTaxon, SlotSighting]
) -> int:
    return compare_stored(left[0], right[0])


_TYPE_ORDER = {"single": 0, "sp": 1, "hybrid": 2}


def compare_stored(left: StoredTaxon, right: StoredTaxon) -> int:
    """``ResolvedComparator.compare``: the order Scythebill saves a visit's sightings in.
    A single taxon goes before a sp. or hybrid unless it comes after all of its taxa. The
    taxonomy entered comes first, then the others (``syncTaxa``)."""
    if left.other != right.other:
        return 1 if left.other else -1
    if not left.positions or not right.positions:
        if bool(left.positions) != bool(right.positions):
            return -1 if left.positions else 1
        return (left.order > right.order) - (left.order < right.order)
    if left.display_type == "single":
        if right.display_type == "single":
            return left.positions[0] - right.positions[0]
        return -1 if left.positions[0] <= max(right.positions) else 1
    if right.display_type == "single":
        return -1 if max(left.positions) < right.positions[0] else 1
    if max(left.positions) != max(right.positions):
        return max(left.positions) - max(right.positions)
    for left_position, right_position in zip(left.positions, right.positions, strict=False):
        if left_position != right_position:
            return left_position - right_position
    if len(left.positions) != len(right.positions):
        return 1 if len(left.positions) > len(right.positions) else -1
    return _TYPE_ORDER[left.display_type] - _TYPE_ORDER[right.display_type]


class CommitError(ValueError):
    pass


@dataclass
class CommitResult:
    visits: int = 0
    sightings: int = 0
    updated: int = 0
    removed: int = 0
    locations_created: list[str] = field(default_factory=list)
    trip_created: str | None = None  # the new trip's ID


@dataclass(frozen=True, slots=True)
class RecordedTrip:
    xml_id: str
    name: str
    sightings: int


def recorded_trip(
    connection: sqlite3.Connection, location_id: str, start: PartialDate, end: PartialDate
) -> RecordedTrip | None:
    """``SingleLocationEdit.findMatchingTrip``: the first trip (in list order) with exactly
    this location, start and end date."""
    found = connection.execute(
        "SELECT xml_id, name FROM trips WHERE location_xml_id = ? AND start_date = ? "
        "AND end_date = ? ORDER BY ord LIMIT 1",
        (location_id, format_partial_date(start), format_partial_date(end)),
    ).fetchone()
    if found is None:
        return None
    count = connection.execute(
        "SELECT count(*) FROM sightings WHERE trip_xml_id = ?", (found[0],)
    ).fetchone()[0]
    return RecordedTrip(found[0], found[1] or "", count)


@dataclass(frozen=True, slots=True)
class _Where:
    """Where a slot's sightings go: a visit (location, date and start time), or a trip
    (location and trip; no date or time of their own)."""

    location_id: str
    date: PartialDate | None
    time: str | None
    trip_id: str | None = None

    @property
    def date_columns(self) -> tuple[str | None, int | None, int | None, int | None]:
        date = self.date
        if date is None:
            return None, None, None, None
        return format_partial_date(date), date.year, date.month, date.day


def _label(session: EntrySession) -> str:
    if session.trip is not None:
        return f"Enter trip {session.trip_name() or 'with no name'}"
    date = format_partial_date(session.date) if session.date else "no date"
    used = len({letter for row in session.rows for letter in row.seen})
    return f"Enter sightings {date}" + (f" ({used} locations)" if used > 1 else "")


def commit_session(
    database: ListDatabase, session: EntrySession, resolve: TaxonResolver
) -> CommitResult:
    problems = [p.message for p in session.problems() if p.kind.value == "error"]
    if problems:
        raise CommitError(" ".join(problems))
    assert session.date is not None
    result = CommitResult()
    session.sync_observers()  # the species list as last shown
    with database.action(_label(session)) as connection:
        known = {xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM users")}
        who = [xml_id for xml_id in session.observers if xml_id in known]  # none undone since
        emptied: set[str] = set()  # trips a removed sighting was part of

        for letter, slot in zip(session.letters(), session.slots, strict=True):
            rows = [row for row in session.rows if letter in row.seen]
            replacing = slot.replaces is not None
            if not rows and not replacing:
                continue
            location_id = _ensure_location(connection, slot, result)
            if session.trip is None:
                where = _Where(location_id, session.date, _time_text(slot))
            else:
                where = _Where(location_id, None, None,
                               _ensure_trip(connection, session, location_id, result))  # fmt: skip
            stored: list[tuple[StoredTaxon, SlotSighting]] = []
            for row in rows:
                taxon = resolve(row.taxonomy_id, row.taxon_id)
                if taxon is None:
                    raise CommitError(f"{row.taxon_id} cannot be stored")
                stored.append((taxon, row.seen[letter]))
            stored.sort(key=cmp_to_key(_compare_items))
            leftover = set(slot.replaces or ())
            loaded_who = slot.observers_loaded
            for taxon, sighting in stored:
                if (
                    replacing
                    and sighting.source_id in leftover
                    and _exists(connection, sighting.source_id)
                ):
                    leftover.discard(sighting.source_id)
                    _readd(connection, taxon, sighting=sighting, where=where)
                    if (
                        bird := _own(sighting, known)
                    ) is not None and sighting.source_id is not None:
                        _set_observers(connection, sighting.source_id, bird)
                    elif loaded_who is not None and sighting.source_id is not None:
                        _change_observers(
                            connection, sighting.source_id,
                            add=[xml_id for xml_id in who if xml_id not in loaded_who],
                            remove=set(loaded_who) - set(who),
                        )  # fmt: skip
                    result.updated += 1
                elif (
                    not replacing
                    and (
                        updated := _update_existing(
                            connection, taxon, sighting=sighting, where=where
                        )
                    )
                    is not None
                ):
                    bird = _own(sighting, known)
                    _change_observers(connection, updated, add=who if bird is None else bird)
                    result.updated += 1
                else:
                    inserted = _insert_sighting(connection, taxon, sighting=sighting, where=where)
                    bird = _own(sighting, known)
                    _set_observers(connection, inserted, who if bird is None else bird)
                    result.sightings += 1
            result.removed += _remove(connection, leftover, emptied)
            if session.trip is None and _store_visit(connection, location_id, session.date, slot):
                result.visits += 1
        # SingleLocationEdit's mutator: a trip left without sightings goes (Scythebill 7973e567c)
        delete_emptied_trips(connection, emptied)
        if known:  # SingleLocationEditPanel saves the observers chosen, for the next entry
            set_chosen_observers(connection, who)
    return result


def _remove(connection: sqlite3.Connection, leftover: set[int], emptied: set[str]) -> int:
    """Delete the sightings the entry no longer has, noting the trips they were part of."""
    emptied |= trips_of(connection, leftover)
    for sighting_id in sorted(leftover):
        connection.execute("DELETE FROM sightings WHERE id = ?", (sighting_id,))
    return len(leftover)


def _ensure_trip(
    connection: sqlite3.Connection, session: EntrySession, location_id: str, result: CommitResult
) -> str:
    """The recorded trip with this location and dates, or a new one (``SingleLocationEdit
    .apply``, ``Trips.newTripBuilder``: empty name and notes are left out). A new or edited
    trip takes the start time as entered; a matching trip keeps its own, as its name."""
    trip = session.trip
    assert trip is not None and session.date is not None and trip.end_date is not None
    start_time = None if trip.start_time is None else format_time(trip.start_time)
    if trip.editing is not None:
        updated = connection.execute(
            "UPDATE trips SET location_xml_id = ?, start_date = ?, end_date = ?, start_time = ?, "
            "name = ?, notes = ? WHERE xml_id = ?",
            (location_id, format_partial_date(session.date), format_partial_date(trip.end_date),
             start_time, session.trip_name() or None, trip.notes or None, trip.editing),
        )  # fmt: skip
        if updated.rowcount == 0:
            raise CommitError("That trip no longer exists.")
        return trip.editing
    found = recorded_trip(connection, location_id, session.date, trip.end_date)
    if found is not None:
        return found.xml_id
    name = session.trip_name() or None
    taken = {xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM trips")}
    xml_id = new_trip_id(name, taken)
    order = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM trips").fetchone()[0]
    connection.execute(
        "INSERT INTO trips(xml_id, location_xml_id, start_date, end_date, start_time, name, "
        "notes, ord) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (xml_id, location_id, format_partial_date(session.date),
         format_partial_date(trip.end_date), start_time, name, trip.notes or None, order),
    )  # fmt: skip
    result.trip_created = xml_id
    return xml_id


# ------------------------------------------------------------------ locations


def _ensure_location(connection: sqlite3.Connection, slot: Slot, result: CommitResult) -> str:
    if slot.location is None:
        raise CommitError("a location is missing")
    return _ensure_choice(connection, slot.location, result)


def _ensure_choice(
    connection: sqlite3.Connection, choice: LocationChoice, result: CommitResult
) -> str:
    if choice.kind is LocationKind.EXISTING:
        assert choice.xml_id is not None
        if not connection.execute(
            "SELECT 1 FROM locations WHERE xml_id = ?", (choice.xml_id,)
        ).fetchone():
            raise CommitError(f"location {choice.label} no longer exists")
        return choice.xml_id
    parent_xml_id = (
        choice.parent_xml_id if choice.inside is None
        else _ensure_choice(connection, choice.inside, result)
    )  # fmt: skip
    parent = connection.execute(
        "SELECT id FROM locations WHERE xml_id = ?", (parent_xml_id,)
    ).fetchone()
    if parent is None:
        raise CommitError(f"the parent of {choice.label} no longer exists")
    parent_row = parent[0]
    if choice.kind is LocationKind.PREDEFINED:
        existing = connection.execute(
            "SELECT xml_id FROM locations WHERE ebird_code = ?", (choice.code,)
        ).fetchone()
        if existing is not None:  # created meanwhile (possibly moved elsewhere)
            return str(existing[0])
    same_name = connection.execute(
        "SELECT xml_id FROM locations WHERE parent_id = ? AND name = ?", (parent_row, choice.name)
    ).fetchone()
    if same_name is not None:
        return str(same_name[0])
    ids = {xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM locations")}
    predefined = choice.kind is LocationKind.PREDEFINED
    xml_id = create_id(
        choice.name,
        ids,
        PREDEFINED_PREFIX if predefined else None,
        choice.code if predefined else None,
    )
    lat_long = None
    if choice.latitude and choice.longitude:
        lat_long = LatLong.parse(choice.latitude, choice.longitude)
    order = connection.execute(
        "SELECT coalesce(max(ord), -1) + 1 FROM locations WHERE parent_id = ?", (parent_row,)
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO locations(xml_id, parent_id, ord, type, name, ebird_code, latitude, "
        "longitude, ebird_hotspot_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (xml_id, parent_row, order, choice.type, choice.name, choice.code if predefined else None,
         lat_long.latitude if lat_long else None, lat_long.longitude if lat_long else None,
         None if predefined else choice.hotspot),
    )  # fmt: skip
    result.locations_created.append(xml_id)
    return xml_id


# ------------------------------------------------------------------ sightings


def _time_text(slot: Slot) -> str | None:
    return None if slot.start_time is None else format_time(slot.start_time)


def _existing_ids(connection: sqlite3.Connection, stored: StoredTaxon, where: _Where) -> list[int]:
    """Sightings of the same taxon at the same visit (place, date and start time), or on
    the same trip at its place with no date of their own."""
    taxon = stored.taxon
    rows = connection.execute(
        f"SELECT id, {taxon_columns()} FROM sightings WHERE location_xml_id = ? "
        "AND date IS ? AND time IS ? AND trip_xml_id IS ? AND taxonomy_id IS ?",
        (where.location_id, where.date_columns[0], where.time, where.trip_id,
         stored.extended_taxonomy_id),
    ).fetchall()  # fmt: skip
    return [sighting_id for sighting_id, *columns in rows if decode(*columns) == taxon]


def _update_existing(
    connection: sqlite3.Connection,
    stored: StoredTaxon,
    *,
    sighting: SlotSighting,
    where: _Where,
) -> int | None:
    """The sighting of this taxon already at this visit (or on this trip there), updated;
    None if there is none."""
    ids = _existing_ids(connection, stored, where)
    if not ids:
        return None
    connection.execute(
        "UPDATE sightings SET count = ?, male = ?, female = ?, immature = ?, adult = ?, "
        "heard_only = ?, photographed = ?, status = ?, breeding = ?, "
        "description = coalesce(?, description) WHERE id = ?",
        (None if sighting.count is None else str(sighting.count), int(sighting.male),
         int(sighting.female), int(sighting.immature), int(sighting.adult),
         int(sighting.heard_only), int(sighting.photographed), sighting.status,
         sighting.breeding, sighting.notes.rstrip() or None, ids[0]),
    )  # fmt: skip
    return ids[0]


def _exists(connection: sqlite3.Connection, sighting_id: int | None) -> bool:
    """Loaded sightings may be gone since (an undo): then they are added afresh."""
    return (
        connection.execute("SELECT 1 FROM sightings WHERE id = ?", (sighting_id,)).fetchone()
        is not None
    )


def _readd(
    connection: sqlite3.Connection,
    stored: StoredTaxon,
    *,
    sighting: SlotSighting,
    where: _Where,
) -> None:
    """Scythebill removes a loaded sighting and adds it again at the end of the list. Same
    result, but the row (and its observers and photos) is kept: it gets the new place,
    date, time, taxon and details, and the next position in the list."""
    assert sighting.source_id is not None
    row = encode(stored.taxon)
    order = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM sightings").fetchone()[0]
    connection.execute(
        "UPDATE sightings SET ord = ?, taxonomy_id = ?, kind = ?, taxon_id = ?, subspecies = ?, "
        "location_xml_id = ?, date = ?, date_y = ?, date_m = ?, date_d = ?, time = ?, "
        "trip_xml_id = ?, count = ?, male = ?, female = ?, immature = ?, adult = ?, "
        "heard_only = ?, photographed = ?, status = ?, breeding = ?, description = ? "
        "WHERE id = ?",
        (order, stored.extended_taxonomy_id, row.kind, row.taxon_id, row.subspecies,
         where.location_id, *where.date_columns, where.time, where.trip_id,
         None if sighting.count is None else str(sighting.count), int(sighting.male),
         int(sighting.female), int(sighting.immature), int(sighting.adult),
         int(sighting.heard_only), int(sighting.photographed), sighting.status,
         sighting.breeding, sighting.notes.rstrip() or None, sighting.source_id),
    )  # fmt: skip
    current = tuple(
        taxon_id
        for (taxon_id,) in connection.execute(
            "SELECT taxon_id FROM sighting_taxa WHERE sighting_id = ? ORDER BY ord",
            (sighting.source_id,),
        )
    )
    if current != row.parts:
        connection.execute("DELETE FROM sighting_taxa WHERE sighting_id = ?", (sighting.source_id,))
        connection.executemany(
            "INSERT INTO sighting_taxa(sighting_id, ord, taxon_id) VALUES (?, ?, ?)",
            part_rows(sighting.source_id, row),
        )


def _insert_sighting(
    connection: sqlite3.Connection,
    stored: StoredTaxon,
    *,
    sighting: SlotSighting,
    where: _Where,
) -> int:
    row = encode(stored.taxon)
    order = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM sightings").fetchone()[0]
    cursor = connection.execute(
        "INSERT INTO sightings(ord, taxonomy_id, kind, taxon_id, subspecies, location_xml_id, "
        "date, date_y, date_m, date_d, time, trip_xml_id, count, male, female, immature, adult, "
        "heard_only, photographed, status, breeding, description, uuid) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (order, stored.extended_taxonomy_id, row.kind, row.taxon_id, row.subspecies,
         where.location_id, *where.date_columns, where.time, where.trip_id,
         None if sighting.count is None else str(sighting.count),
         int(sighting.male), int(sighting.female), int(sighting.immature), int(sighting.adult),
         int(sighting.heard_only), int(sighting.photographed), sighting.status, sighting.breeding,
         sighting.notes.rstrip() or None, new_sighting_uuid()),
    )  # fmt: skip
    assert cursor.lastrowid is not None
    connection.executemany(
        "INSERT INTO sighting_taxa(sighting_id, ord, taxon_id) VALUES (?, ?, ?)",
        part_rows(cursor.lastrowid, row),
    )
    return cursor.lastrowid


def _own(sighting: SlotSighting, known: set[str]) -> list[str] | None:
    """The bird's own observers that the list still has (None: a draft's bird from before
    birds had their own, which takes Who)."""
    if sighting.observers is None:
        return None
    return [xml_id for xml_id in sighting.observers if xml_id in known]


def _set_observers(connection: sqlite3.Connection, sighting_id: int, wanted: list[str]) -> None:
    """The sighting's observers exactly ``wanted``, in that order."""
    wanted = list(dict.fromkeys(wanted))
    current = [
        user_id
        for (user_id,) in connection.execute(
            "SELECT user_xml_id FROM sighting_users WHERE sighting_id = ? ORDER BY ord",
            (sighting_id,),
        )
    ]
    if wanted == current:
        return
    connection.execute("DELETE FROM sighting_users WHERE sighting_id = ?", (sighting_id,))
    connection.executemany(
        "INSERT INTO sighting_users(sighting_id, ord, user_xml_id) VALUES (?, ?, ?)",
        [(sighting_id, index, user_id) for index, user_id in enumerate(wanted)],
    )


def _change_observers(
    connection: sqlite3.Connection,
    sighting_id: int,
    *,
    add: list[str],
    remove: set[str] | frozenset[str] = frozenset(),
) -> None:
    """The sighting's observers without ``remove``, then ``add`` (Scythebill's
    ``ImmutableSet.builder``: those it had keep their order, new ones go after)."""
    current = [
        user_id
        for (user_id,) in connection.execute(
            "SELECT user_xml_id FROM sighting_users WHERE sighting_id = ? ORDER BY ord",
            (sighting_id,),
        )
    ]
    kept = [user_id for user_id in current if user_id not in remove]
    wanted = kept + [user_id for user_id in dict.fromkeys(add) if user_id not in kept]
    if wanted == current:
        return
    connection.execute("DELETE FROM sighting_users WHERE sighting_id = ?", (sighting_id,))
    connection.executemany(
        "INSERT INTO sighting_users(sighting_id, ord, user_xml_id) VALUES (?, ?, ?)",
        [(sighting_id, index, user_id) for index, user_id in enumerate(wanted)],
    )


# ------------------------------------------------------------------ visits


def visit_has_data(slot: Slot) -> bool:
    """``VisitInfo.hasData``: worth keeping (incidental is always kept)."""
    return (
        slot.area_hectares is not None
        or slot.distance_km is not None
        or slot.duration_minutes is not None
        or bool(slot.comments.strip())
        or slot.party_size is not None
        or slot.complete
        or slot.observation_type is ObservationType.INCIDENTAL
    )


def _store_visit(
    connection: sqlite3.Connection, location_id: str, date: PartialDate, slot: Slot
) -> bool:
    date_text = format_partial_date(date)
    start = _time_text(slot) or ""
    existing = connection.execute(
        "SELECT id FROM visits WHERE location_xml_id = ? AND date = ? AND start_time = ?",
        (location_id, date_text, start),
    ).fetchone()
    if not visit_has_data(slot):
        if existing is not None:
            connection.execute("DELETE FROM visits WHERE id = ?", (existing[0],))
        return False
    hidden = slot.observation_type.hidden

    def shown(visit_field: VisitField, value: object) -> object:
        return None if visit_field in hidden else value

    area = shown(VisitField.AREA, slot.area_hectares)
    distance = shown(VisitField.DISTANCE, slot.distance_km)
    values = (
        slot.observation_type.type_id,
        None if area is None else repr(float32(float(area))),  # type: ignore[arg-type]
        None if distance is None else repr(float32(float(distance))),  # type: ignore[arg-type]
        shown(VisitField.DURATION, slot.duration_minutes),
        shown(VisitField.PARTY_SIZE, slot.party_size),
        slot.comments.strip() or None,
        int(slot.complete),
    )
    if existing is not None:
        connection.execute(
            "UPDATE visits SET observation_type = ?, area_hectares = ?, distance_km = ?, "
            "duration_minutes = ?, party_size = ?, comments = ?, complete = ? WHERE id = ?",
            (*values, existing[0]),
        )
    else:
        order = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM visits").fetchone()[0]
        connection.execute(
            "INSERT INTO visits(ord, location_xml_id, date, date_y, date_m, date_d, start_time, "
            "observation_type, area_hectares, distance_km, duration_minutes, party_size, "
            "comments, complete) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (order, location_id, date_text, date.year, date.month, date.day, start, *values),
        )
    return True


def make_resolver(taxa: EntryTaxa, others: Callable[[str], EntryTaxa | None]) -> TaxonResolver:
    """How a session's rows are stored: rows of the taxonomy entered (``taxa``), and rows of
    another (``others``, by the row's taxonomy ID) kept as they are and marked as such."""

    def resolve(taxonomy_id: str, taxon_id: str) -> StoredTaxon | None:
        if taxonomy_id == taxa.display.id:
            return taxa.stored(taxon_id)
        other = others(taxonomy_id)
        stored = None if other is None else other.stored(taxon_id)
        return None if stored is None else replace(stored, other=True)

    return resolve
