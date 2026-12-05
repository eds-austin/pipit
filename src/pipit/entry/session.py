"""An Enter Sightings session: one date, up to four locations (slots A-D), and species rows
with a separate count (and details) for each slot the bird was seen in.

Each slot becomes its own Scythebill visit when saved: the sightings take the slot's
location, the shared date and the slot's start time, and the slot's protocol and effort
become the visit record (``SingleLocationEdit.apply``).

A trip (``EntrySession.trip``, Scythebill's "Trip" choice) has one location (slot A), the
date as its start and an end date, a name, a start time and notes; its sightings take the
location and the trip, with no date, time or visit record of their own. Pure data; no Qt,
no database.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import time
from enum import Enum
from typing import TYPE_CHECKING, Any

from pipit.domain.partial_date import (
    PartialDate,
    compare_partial_dates,
    format_partial_date,
    parse_partial_date,
)
from pipit.domain.report import ObservationType, VisitField
from pipit.domain.values import ApproximateNumber, format_time, parse_time
from pipit.imports.trips import range_to_user_string

if TYPE_CHECKING:
    from pipit.entry.taxa import EntryTaxa

SLOT_LETTERS = "ABCD"
MAX_SLOTS = 4
DRAFT_FORMAT = 1
#: Count tokens after a species query: "3", "~20", "a3", "c~12", "bx" (present, no count).
_COUNT_TOKEN = re.compile(r"(?P<slot>[a-dA-D])?(?P<count>[~<>]?[0-9]+|x)", re.IGNORECASE)
#: A count typed for a species: "12", "~30", "x", or with its location, "a3".
COUNT_TOKEN = _COUNT_TOKEN


class LocationKind(Enum):
    EXISTING = "existing"  # a location already in the list
    PREDEFINED = "predefined"  # a built-in state/county not yet in the list
    NEW = "new"  # a place the user is adding


@dataclass(frozen=True, slots=True)
class LocationChoice:
    kind: LocationKind
    name: str
    label: str  # the name with its parents, for display
    xml_id: str | None = None  # EXISTING
    parent_xml_id: str | None = None  # PREDEFINED and NEW: an existing parent
    type: str | None = None  # PREDEFINED: its type; NEW: optional
    code: str | None = None  # PREDEFINED: its eBird code
    latitude: str | None = None  # NEW, optional, as typed
    longitude: str | None = None
    hotspot: str | None = None  # NEW: its eBird hotspot ID ("L123456"), if chosen
    # NEW: a built-in parent not yet in the list (PREDEFINED), created first; parent_xml_id
    # is then its parent's
    inside: LocationChoice | None = None

    def to_json(self) -> dict[str, Any]:
        data = {**asdict(self), "kind": self.kind.value}
        data["inside"] = None if self.inside is None else self.inside.to_json()
        return data

    @staticmethod
    def from_json(data: dict[str, Any]) -> LocationChoice:
        inside = data.get("inside")
        return LocationChoice(**{
            **data,
            "kind": LocationKind(data["kind"]),
            "inside": None if inside is None else LocationChoice.from_json(inside),
        })  # fmt: skip


@dataclass(slots=True)
class Slot:
    location: LocationChoice | None = None
    observation_type: ObservationType = ObservationType.HISTORICAL
    start_time: time | None = None
    duration_minutes: int | None = None
    distance_km: float | None = None
    area_hectares: float | None = None
    party_size: int | None = None
    complete: bool = False
    comments: str = ""
    # Editing a recorded visit (``pipit.entry.existing``): the sightings saving replaces,
    # the visit they were loaded from, and the slot as loaded (to tell whether it was
    # edited). None when nothing was loaded: saving then only adds and updates.
    replaces: list[int] | None = None
    loaded_key: str | None = None
    loaded_signature: str | None = None
    # The observers (Who) when it was loaded: saving takes those removed from Who off the
    # loaded sightings and adds those added (``SingleLocationSpeciesListPanel.shown``).
    observers_loaded: list[str] | None = None
    # The checklist type: chosen by the user (a start time doesn't change it), and one that
    # needs a start time the slot hasn't got (chosen before it, or kept when it was
    # cleared), which the start time brings back (Scythebill's SingleLocationDetailsPanel).
    protocol_chosen: bool = False
    timed_type: ObservationType | None = None

    def choose_protocol(self, observation_type: ObservationType) -> bool:
        """The user's choice. One that needs a start time waits for it (False)."""
        self.protocol_chosen = True
        if self.start_time is None and needs_start_time(observation_type):
            self.timed_type = observation_type
            return False
        self.observation_type = observation_type
        self.timed_type = None
        return True

    def set_start_time(self, value: time | None, preferred: ObservationType) -> None:
        """Types that need a start time are offered only with one. Clearing it falls back to
        Historical, keeping the type for when a time comes back; a first start time gives a
        new visit ``preferred`` (the last such type saved) unless a type was chosen."""
        before = self.start_time
        self.start_time = value
        if value is None:
            if before is not None and needs_start_time(self.observation_type):
                self.timed_type = self.observation_type
                self.observation_type = ObservationType.HISTORICAL
        elif before is None:
            if self.timed_type is not None:
                self.observation_type, self.timed_type = self.timed_type, None
            elif not self.protocol_chosen and self.loaded_key is None:
                self.observation_type = preferred


def needs_start_time(observation_type: ObservationType) -> bool:
    return VisitField.START_TIME in observation_type.required


@dataclass(slots=True)
class SlotSighting:
    """One species at one slot."""

    count: ApproximateNumber | None = None  # None: present, no count
    heard_only: bool = False
    male: bool = False
    female: bool = False
    adult: bool = False
    immature: bool = False
    photographed: bool = False
    status: str = "none"
    breeding: str = ""
    notes: str = ""
    source_id: int | None = None  # the recorded sighting this was loaded from
    # Who saw this bird (observer IDs, in order): Who when it was ticked, or as recorded,
    # then changed with Who (``EntrySession.sync_observers``) or in its details. None only
    # in drafts from before birds had their own (saving then gives it Who).
    observers: list[str] | None = None


@dataclass(slots=True)
class EntryRow:
    taxonomy_id: str  # the taxonomy the taxon was chosen in (display or extended)
    taxon_id: str
    seen: dict[str, SlotSighting] = field(default_factory=dict)  # slot letter -> details


class ProblemKind(Enum):
    ERROR = "error"  # blocks saving
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Problem:
    kind: ProblemKind
    message: str
    slot: str | None = None  # letter to jump to
    row: int | None = None


def parse_species_input(text: str) -> tuple[str, dict[str | None, str]]:
    """Split "wiwa a3 c~12" into the species query and counts by slot (None = the active
    slot). Count tokens are only recognized at the end, so species words are never taken
    for counts."""
    words = text.split()
    counts: dict[str | None, str] = {}
    while words:
        match = _COUNT_TOKEN.fullmatch(words[-1])
        if match is None or len(words) == 1:
            break
        slot = match.group("slot")
        counts[slot.upper() if slot else None] = match.group("count").lower()
        words.pop()
    return " ".join(words), dict(reversed(list(counts.items())))


def parse_count(text: str) -> tuple[bool, ApproximateNumber | None]:
    """(valid, count). "x" or "" means present without a count."""
    stripped = text.strip()
    if stripped.lower() in ("", "x"):
        return True, None
    parsed = ApproximateNumber.parse(stripped)
    return parsed is not None, parsed


def parse_duration(text: str) -> int | None:
    """Minutes from "90", "1h30", "1:30", "2h"; None if invalid or not positive."""
    stripped = text.strip().lower().replace(" ", "")
    match = re.fullmatch(r"(?:(\d+)[h:])?(\d*)m?", stripped)
    if not stripped or match is None:
        return None
    hours = int(match.group(1)) if match.group(1) else 0
    minutes = int(match.group(2)) if match.group(2) else 0
    total = hours * 60 + minutes
    return total if total > 0 else None


def parse_clock(text: str) -> time | None:
    """A start time from "0730", "730", "7:30" or "07:30"."""
    stripped = text.strip()
    if re.fullmatch(r"\d{3,4}", stripped):
        stripped = f"{stripped[:-2]}:{stripped[-2:]}"
    return parse_time(stripped)


@dataclass(slots=True)
class TripEntry:
    """The trip being entered (the session's date is its start)."""

    end_date: PartialDate | None = None
    name: str = ""  # as typed; empty while ``name_edited`` is False: the suggested name
    name_edited: bool = False
    notes: str = ""
    start_time: time | None = None  # the trip's start time (it keeps no end time; see ENTERING.md)
    # A recorded trip opened for editing (``pipit.entry.existing.load_trip``): its ID.
    # Slot A's ``replaces`` holds the sightings of its list that saving replaces.
    editing: str | None = None


def changed_observers(own: list[str], before: list[str], after: list[str]) -> list[str]:
    """A bird's observers after Who changed from ``before`` to ``after``: its own in order
    without those taken out, then those put in, in Who's order (Scythebill's
    ``ImmutableSet.builder`` over ``Sets.difference``)."""
    removed = set(before) - set(after)
    kept = [xml_id for xml_id in own if xml_id not in removed]
    return kept + [xml_id for xml_id in after if xml_id not in before and xml_id not in kept]


def suggested_trip_name(
    location: str | None, start: PartialDate | None, end: PartialDate | None
) -> str:
    """Scythebill's ``defaultTripName``: "Costa Rica, 7/2026" (the location and
    ``TripUtils.rangeToUserString``), or either alone."""
    dates = None if start is None or end is None else range_to_user_string(start, end)
    if dates is None:
        return location or ""
    return f"{location}, {dates}" if location else dates


@dataclass(slots=True)
class EntrySession:
    display_taxonomy_id: str
    date: PartialDate | None = None
    slots: list[Slot] = field(default_factory=lambda: [Slot()])
    rows: list[EntryRow] = field(default_factory=list)
    trip: TripEntry | None = None  # None: a day
    # Who saw the birds (observer IDs, in Scythebill's chip order: by name, then
    # abbreviation); each new sighting gets them. Empty for a list without observers.
    observers: list[str] = field(default_factory=list)
    # Who as the birds last took it (Scythebill's ``usersOnSpeciesList``); None: as Who.
    observers_applied: list[str] | None = None

    # ------------------------------------------------------------ observers

    def sync_observers(self) -> None:
        """Give the birds Who's changes since they last took it, as one change
        (``SingleLocationSpeciesListPanel.shown``): each keeps its observers in order, without
        those taken out of Who, and gets those put in after them."""
        applied = self.observers if self.observers_applied is None else self.observers_applied
        if applied != self.observers:
            for row in self.rows:
                for sighting in row.seen.values():
                    if sighting.observers is not None:
                        sighting.observers = changed_observers(
                            sighting.observers, applied, self.observers
                        )
        self.observers_applied = list(self.observers)

    def bird_observers(self, sighting: SlotSighting) -> list[str]:
        """Who saw this bird, Who's latest changes included."""
        if sighting.observers is None:
            return list(self.observers)
        applied = self.observers if self.observers_applied is None else self.observers_applied
        return changed_observers(sighting.observers, applied, self.observers)

    def set_bird_observers(self, row: int, letter: str, observers: list[str]) -> bool:
        """A bird's own observers, set in its details (in chip order)."""
        sighting = self.rows[row].seen.get(letter)
        if sighting is None:
            return False
        self.sync_observers()
        sighting.observers = list(dict.fromkeys(observers))
        return True

    # ------------------------------------------------------------ trip

    def set_trip(self, on: bool) -> None:
        """Switch between a day and a trip. A trip has one location: B-D go, with the
        birds ticked only there."""
        if on == (self.trip is not None):
            return
        if not on:
            self.trip = None
            return
        self.trip = TripEntry()
        for letter in reversed(self.letters()[1:]):
            self.remove_slot(letter)

    def trip_name(self) -> str:
        """The name the trip is saved with: as typed, or the suggested one."""
        trip = self.trip
        if trip is None:
            return ""
        if trip.name_edited:
            return trip.name.strip()
        location = self.slots[0].location
        return suggested_trip_name(
            None if location is None else location.name, self.date, trip.end_date
        )

    # ------------------------------------------------------------ slots

    def letters(self) -> str:
        return SLOT_LETTERS[: len(self.slots)]

    def slot(self, letter: str) -> Slot:
        return self.slots[SLOT_LETTERS.index(letter)]

    def add_slot(self) -> str | None:
        """Add the next slot; returns its letter, or None when all four are in use (or on
        a trip, which has one location)."""
        if len(self.slots) >= MAX_SLOTS or self.trip is not None:
            return None
        self.slots.append(Slot())
        return SLOT_LETTERS[len(self.slots) - 1]

    def remove_slot(self, letter: str) -> None:
        """Remove a slot; later slots move up a letter, as do their sightings."""
        index = SLOT_LETTERS.index(letter)
        if index >= len(self.slots) or len(self.slots) == 1:
            return
        del self.slots[index]
        for row in self.rows:
            moved = {}
            for slot_letter, sighting in row.seen.items():
                position = SLOT_LETTERS.index(slot_letter)
                if position < index:
                    moved[slot_letter] = sighting
                elif position > index:
                    moved[SLOT_LETTERS[position - 1]] = sighting
            row.seen = moved
        self.rows = [row for row in self.rows if row.seen]

    # ------------------------------------------------------------ rows

    def find_row(self, taxonomy_id: str, taxon_id: str) -> int | None:
        for index, row in enumerate(self.rows):
            if row.taxonomy_id == taxonomy_id and row.taxon_id == taxon_id:
                return index
        return None

    def add_species(self, taxonomy_id: str, taxon_id: str) -> tuple[int, bool]:
        """(row index, created). An existing row is reused: never a silent duplicate."""
        existing = self.find_row(taxonomy_id, taxon_id)
        if existing is not None:
            return existing, False
        self.rows.append(EntryRow(taxonomy_id, taxon_id))
        return len(self.rows) - 1, True

    def set_count(self, row: int, letter: str, text: str) -> bool:
        """Tick ``letter`` for the row with a count ("" or "x" = present). False if the
        count is invalid (nothing changes)."""
        valid, count = parse_count(text)
        if not valid or letter not in self.letters():
            return False
        sighting = self.rows[row].seen.get(letter)
        if sighting is None:
            self.sync_observers()  # the list is shown before a bird goes on it
            sighting = self.rows[row].seen[letter] = SlotSighting(observers=list(self.observers))
        sighting.count = count
        return True

    def move_sighting(self, row: int, letter: str, taxonomy_id: str, taxon_id: str) -> int | None:
        """Make the bird at ``letter`` another taxon (a subspecies or group of it, say): its
        sighting there, with all its details, moves to that taxon's row (made if needed),
        and a row left with no sightings goes. Returns the row it moved to, or None if it
        wasn't ticked at ``letter`` or the other taxon already is."""
        sighting = self.rows[row].seen.get(letter)
        if sighting is None:
            return None
        target = self.find_row(taxonomy_id, taxon_id)
        if target == row:
            return row
        if target is not None and letter in self.rows[target].seen:
            return None
        if target is None:
            target, _ = self.add_species(taxonomy_id, taxon_id)
        self.rows[target].seen[letter] = sighting
        del self.rows[row].seen[letter]
        if not self.rows[row].seen:
            del self.rows[row]
            if target > row:
                target -= 1
        return target

    def choose_subspecies(
        self, row: int, letter: str, taxon_id: str, taxa: EntryTaxa
    ) -> int | None:
        """Scythebill's subspecies column (``updateSubspeciesOfCurrentItem``): make the bird
        at ``letter`` one of its species' groups or subspecies, or the species again, keeping
        its details; a feral or domestic form sets the status. Returns its row now, or None
        if ``taxon_id`` isn't one of the choices or is already ticked there."""
        old = self.rows[row]
        if old.taxonomy_id != taxa.display.id or taxon_id not in taxa.subspecies_choices(
            old.taxon_id
        ):
            return None
        moved = self.move_sighting(row, letter, taxa.display.id, taxon_id)
        if moved is not None:
            sighting = self.rows[moved].seen[letter]
            sighting.status = taxa.status_after_swap(old.taxon_id, taxon_id, sighting.status)
        return moved

    def untick(self, row: int, letter: str) -> None:
        self.rows[row].seen.pop(letter, None)

    def remove_row(self, row: int) -> None:
        del self.rows[row]

    # ------------------------------------------------------------ checks

    def problems(self) -> list[Problem]:
        found: list[Problem] = []
        error = ProblemKind.ERROR
        if self.trip is not None:
            return self._trip_problems()
        if self.date is None:
            found.append(Problem(error, "Enter a date."))
        elif not self.date.is_full_date and len(self.slots) > 1:
            found.append(Problem(error, "Several locations need a full date."))
        replacing = any(slot.replaces for slot in self.slots)
        if not self.rows and not replacing:
            found.append(Problem(error, "Enter at least one species."))
        used = {letter for row in self.rows for letter in row.seen}
        keys: dict[tuple[str, time | None], str] = {}
        for letter, slot in zip(self.letters(), self.slots, strict=True):
            if letter not in used and slot.location is None:
                continue
            if slot.location is None:
                found.append(Problem(error, f"Location {letter} has no location chosen.", letter))
            else:
                if letter not in used and slot.replaces:
                    count = len(slot.replaces)
                    found.append(Problem(
                        ProblemKind.WARNING,
                        f"Saving removes the {count} recorded sighting{'s' * (count != 1)} "
                        f"at location {letter}.",
                        letter,
                    ))  # fmt: skip
                elif letter not in used:
                    found.append(
                        Problem(ProblemKind.WARNING, f"No species at location {letter}.", letter)
                    )
                if slot.replaces and slot.loaded_key != self.slot_key(letter):
                    count = len(slot.replaces)
                    found.append(Problem(
                        ProblemKind.WARNING,
                        f"Saving moves the {count} recorded sighting{'s' * (count != 1)} "
                        f"loaded at location {letter} to this location, date and time.",
                        letter,
                    ))  # fmt: skip
                choice = slot.location
                inside = "" if choice.inside is None else f"{choice.inside.code}/"
                identity = choice.xml_id or f"{choice.parent_xml_id}/{inside}{choice.name}"
                key = (identity, slot.start_time)
                if key in keys:
                    same = f"Locations {keys[key]} and {letter} are the same location"
                    message = f"{same} at the same time."
                    found.append(Problem(error, message, letter))
                keys[key] = letter
            required = slot.observation_type.required
            label = slot.observation_type.label
            for visit_field, value, name in (
                (VisitField.START_TIME, slot.start_time, "a start time"),
                (VisitField.DURATION, slot.duration_minutes, "a duration"),
                (VisitField.DISTANCE, slot.distance_km, "a distance"),
                (VisitField.AREA, slot.area_hectares, "an area"),
                (VisitField.PARTY_SIZE, slot.party_size, "a party size"),
            ):
                if visit_field in required and value is None:
                    found.append(Problem(error, f"{label} at {letter} needs {name}.", letter))
            if self.date is not None and not self.date.is_full_date and slot.start_time:
                found.append(Problem(error, "A start time needs a full date.", letter))
        for index, row in enumerate(self.rows):
            if not row.seen:
                found.append(Problem(error, "A species is not ticked at any location.", row=index))
        return found

    def _trip_problems(self) -> list[Problem]:
        """A trip needs a start, an end not before it, a location and a species (its
        name may be empty, as in Scythebill)."""
        assert self.trip is not None
        error = ProblemKind.ERROR
        found: list[Problem] = []
        end = self.trip.end_date
        if self.date is None:
            found.append(Problem(error, "Enter the trip's start date."))
        if end is None:
            found.append(Problem(error, "Enter the trip's end date."))
        if self.date is not None and end is not None and compare_partial_dates(self.date, end) > 0:
            found.append(Problem(error, "The trip's end date must not come before its start."))
        if (
            self.trip.start_time is not None
            and self.date is not None
            and not self.date.is_full_date
        ):
            found.append(Problem(error, "A trip's start time needs a full start date."))
        if self.slots[0].location is None:
            found.append(Problem(error, "The trip has no location chosen.", "A"))
        replaces = self.slots[0].replaces
        if not self.rows and not replaces:
            found.append(Problem(error, "Enter at least one species."))
        elif not self.rows and replaces:
            count = len(replaces)
            found.append(Problem(
                ProblemKind.WARNING,
                f"Saving removes the trip's {count} recorded sighting{'s' * (count != 1)}.",
                "A",
            ))  # fmt: skip
        return found

    def slot_key(self, letter: str) -> str | None:
        """Place, date and start time of an existing place: which recorded visit the slot
        is (``existing.visit_key``); None until all are known."""
        slot = self.slot(letter)
        choice = slot.location
        if self.date is None or choice is None or choice.xml_id is None:
            return None
        start = format_time(slot.start_time) if slot.start_time else ""
        return "|".join((choice.xml_id, format_partial_date(self.date), start))

    def slot_signature(self, letter: str) -> str:
        """The slot's species and details, to tell whether loaded data was edited."""
        slot = self.slot(letter)
        visit = (slot.observation_type.type_id, slot.duration_minutes, slot.distance_km,
                 slot.area_hectares, slot.party_size, slot.complete, slot.comments)  # fmt: skip
        rows = [
            (row.taxonomy_id, row.taxon_id, repr(row.seen[letter]))
            for row in self.rows
            if letter in row.seen
        ]
        return repr((visit, rows))

    def can_save(self) -> bool:
        return not any(problem.kind is ProblemKind.ERROR for problem in self.problems())

    # ------------------------------------------------------------ drafts

    def to_json(self) -> str:
        def slot_json(slot: Slot) -> dict[str, Any]:
            data = asdict(slot)
            data["location"] = None if slot.location is None else slot.location.to_json()
            data["observation_type"] = slot.observation_type.type_id
            data["timed_type"] = None if slot.timed_type is None else slot.timed_type.type_id
            data["start_time"] = None if slot.start_time is None else format_time(slot.start_time)
            return data

        def row_json(row: EntryRow) -> dict[str, Any]:
            seen = {}
            for letter, sighting in row.seen.items():
                data = asdict(sighting)
                data["count"] = None if sighting.count is None else str(sighting.count)
                seen[letter] = data
            return {"taxonomy_id": row.taxonomy_id, "taxon_id": row.taxon_id, "seen": seen}

        return json.dumps(
            {
                "format": DRAFT_FORMAT,
                "display_taxonomy_id": self.display_taxonomy_id,
                "date": None if self.date is None else format_partial_date(self.date),
                "slots": [slot_json(slot) for slot in self.slots],
                "rows": [row_json(row) for row in self.rows],
                "observers": self.observers,
                "observers_applied": self.observers_applied,
                "trip": None
                if self.trip is None
                else {
                    "end_date": None
                    if self.trip.end_date is None
                    else format_partial_date(self.trip.end_date),
                    "name": self.trip.name,
                    "name_edited": self.trip.name_edited,
                    "notes": self.trip.notes,
                    "start_time": None
                    if self.trip.start_time is None
                    else format_time(self.trip.start_time),
                    "editing": self.trip.editing,
                },
            },
            ensure_ascii=False,
        )

    @staticmethod
    def from_json(text: str) -> EntrySession:
        data = json.loads(text)
        if data.get("format") != DRAFT_FORMAT:
            raise ValueError("unknown draft format")
        slots = []
        for raw in data["slots"]:
            location = raw["location"]
            observation_type = ObservationType.from_id(raw["observation_type"])
            if observation_type is None:
                raise ValueError("unknown protocol in draft")
            slots.append(
                Slot(
                    location=None if location is None else LocationChoice.from_json(location),
                    observation_type=observation_type,
                    start_time=None if raw["start_time"] is None else parse_time(raw["start_time"]),
                    duration_minutes=raw["duration_minutes"], distance_km=raw["distance_km"],
                    area_hectares=raw["area_hectares"], party_size=raw["party_size"],
                    complete=raw["complete"], comments=raw["comments"],
                    replaces=raw.get("replaces"), loaded_key=raw.get("loaded_key"),
                    loaded_signature=raw.get("loaded_signature"),
                    observers_loaded=raw.get("observers_loaded"),
                    protocol_chosen=raw.get("protocol_chosen", False),
                    timed_type=ObservationType.from_id(raw.get("timed_type") or ""),
                )
            )  # fmt: skip
        rows = []
        for raw in data["rows"]:
            seen = {}
            for letter, sighting in raw["seen"].items():
                count = sighting.pop("count")
                seen[letter] = SlotSighting(
                    count=None if count is None else ApproximateNumber.parse(count), **sighting
                )
            rows.append(EntryRow(raw["taxonomy_id"], raw["taxon_id"], seen))
        return EntrySession(
            display_taxonomy_id=data["display_taxonomy_id"],
            date=None if data["date"] is None else parse_partial_date(data["date"]),
            slots=slots or [Slot()],
            rows=rows,
            trip=_trip_from_json(data.get("trip")),
            observers=list(data.get("observers", [])),
            observers_applied=data.get("observers_applied"),
        )


def _trip_from_json(data: dict[str, Any] | None) -> TripEntry | None:
    if data is None:
        return None
    end = data["end_date"]
    start_time = data.get("start_time")
    return TripEntry(
        end_date=None if end is None else parse_partial_date(end),
        name=data["name"], name_edited=data["name_edited"], notes=data["notes"],
        start_time=None if start_time is None else parse_time(start_time),
        editing=data.get("editing"),
    )  # fmt: skip
