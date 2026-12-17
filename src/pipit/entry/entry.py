"""One entry in progress on the Enter screen: a day or a trip, until it's saved or discarded.

``Entry`` owns the entry's record (an ``EntrySession``) and every rule about its life: what
a recorded visit or trip opens as, when opening one is refused, what a taxonomy switch
keeps, what "Before saving" warns about, what saving says, and what the screen's rows show.
It has no Qt: the Enter screen's backend is its adapter, which copies the rows into list
models, saves ``draft()`` on a timer and shows each ``Outcome``'s message.

Built once per open list (``taxa`` changes through ``adopt``); see docs/ENTERING.md, "How the
screen keeps an entry".
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from pipit.domain.partial_date import PartialDate, parse_partial_date
from pipit.domain.place_labels import location_label
from pipit.domain.report import BREEDING_CODES, SIGHTING_STATUSES, ObservationType
from pipit.domain.values import (
    java_float_to_string,
    kotlin_int_or_none,
    parse_float32,
    parse_time,
)
from pipit.entry.commit import CommitError, commit_session, make_resolver, recorded_trip
from pipit.entry.context import ListContext, seen_cutoff
from pipit.entry.existing import is_unedited, load_existing, open_trip, sync_slot, trip_details
from pipit.entry.session import (
    COUNT_TOKEN,
    SLOT_LETTERS,
    EntrySession,
    LocationChoice,
    LocationKind,
    ProblemKind,
    SlotSighting,
    needs_start_time,
    parse_clock,
    parse_count,
    parse_duration,
)
from pipit.entry.session import Slot as SessionSlot
from pipit.entry.taxa import EntryTaxa
from pipit.query.engine import CountingPreferences
from pipit.storage.database import ListDatabase
from pipit.storage.observer_ops import chosen_observers, in_chip_order
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType

log = logging.getLogger(__name__)

#: Protocol by its first letter (Scythebill's types; F and R for the two less common ones).
PROTOCOL_KEYS = {
    "T": ObservationType.TRAVELING, "S": ObservationType.STATIONARY,
    "I": ObservationType.INCIDENTAL, "H": ObservationType.HISTORICAL,
    "A": ObservationType.AREA, "P": ObservationType.PELAGIC, "N": ObservationType.NOCTURNAL,
    "B": ObservationType.BANDING, "F": ObservationType.FLIGHT_CALL, "R": ObservationType.RANDOM,
}  # fmt: skip
#: A sighting's flags, in the order the list shows them.
FLAGS = ("heard_only", "male", "female", "adult", "immature", "photographed")
_FLAG_LETTERS = {"heard_only": "H", "male": "♂", "female": "♀", "adult": "ad",
                 "immature": "im", "photographed": "📷"}  # fmt: skip
_COUNTING = CountingPreferences()  # Scythebill's defaults
#: Checklist statuses the list leaves out unless asked (or already recorded).
_HIDDEN_STATUSES = frozenset({"rarity", "rarity-from-introduced", "escaped", "extinct"})
_BADGES = {"endemic": "ENDEMIC", "introduced": "INTRODUCED",
           "provisionally-introduced": "PROVISIONALLY INTRODUCED",
           "rarity": "RARITY", "rarity-from-introduced": "RARITY", "escaped": "ESCAPED",
           "extinct": "EXTINCT"}  # fmt: skip
_COLUMNS = SLOT_LETTERS[:4]  # the list's count columns, A to D

TaxaLookup = Callable[[str], EntryTaxa | None]
SightingTaxaLookup = Callable[[str | None], EntryTaxa | None]


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a verb did. ``ok`` False is a refusal (nothing changed), with or without a
    message saying why; ``ok`` True is a change, with or without a notice.
    ``remember_protocol``: saved, and the next visit's first start time should bring this
    type (the setting to update)."""

    ok: bool
    message: str = ""
    remember_protocol: ObservationType | None = None
    #: The entry row a verb made or moved to (``add_bird``, ``choose_subspecies``,
    #: ``details_row``), or -1.
    row: int = -1
    #: The location a verb added (``add_slot``), or "".
    letter: str = ""


@dataclass(frozen=True, slots=True)
class SlotRow:
    """One location card."""

    letter: str
    label: str
    has_location: bool
    protocol: ObservationType
    #: The protocol menu, (key letter, type): types that need a start time only once
    #: there is one.
    protocol_choices: tuple[tuple[str, ObservationType], ...]
    start_time: str
    duration: str
    distance: str
    area: str
    party: str
    complete: bool
    comments: str
    species_count: int
    needs: tuple[str, ...]
    hides: tuple[str, ...]
    active: bool
    #: Recorded sightings saving replaces; -1 when not editing a recorded visit.
    editing: int


@dataclass(frozen=True, slots=True)
class ListRow:
    """One bird in the list: a row of the entry (``row`` is its index in the entry) or a
    checklist species not yet entered (``row`` -1)."""

    key: str  # "<taxonomy>:<taxon>"
    row: int
    taxon: str
    name: str
    scientific: str
    counts: tuple[str, ...]  # per column, A to D
    details: tuple[str, ...]  # flag letters, per column, A to D
    badges: tuple[str, ...]
    notes: str
    ticked: bool


@dataclass(frozen=True, slots=True)
class TallyLine:
    """One bird entered, with its counts ("A 3 · B x", or "3" with one location)."""

    key: str
    name: str
    counts: str


@dataclass(slots=True)
class _View:
    slots: list[SlotRow] = field(default_factory=list)
    rows: list[ListRow] = field(default_factory=list)
    tally: list[TallyLine] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class Entry:
    """The entry in progress for one open list."""

    def __init__(
        self,
        database: ListDatabase,
        context: ListContext,
        taxa: EntryTaxa,
        *,
        taxa_for_row: TaxaLookup,
        taxa_for_sighting: SightingTaxaLookup,
        timed_protocol: ObservationType = ObservationType.TRAVELING,
        read_only: bool = False,
        today: date | None = None,
        draft: str | None = None,
    ) -> None:
        """``draft``: the JSON of an entry kept from before (``draft()``); an unreadable
        one is logged and a blank entry starts instead. ``timed_protocol``: the type a new
        visit takes with its first start time. ``today`` fixes the date (tests)."""
        self._database = database
        self._context = context
        self._taxa = taxa
        self._taxa_for_row = taxa_for_row
        self._taxa_for_sighting = taxa_for_sighting
        self._timed_protocol = timed_protocol
        self._read_only = read_only
        self._today = today
        self._active = "A"
        self._show_rarities = False
        self._opened = False  # a recorded visit or trip was just opened: prepare() keeps it
        self._view: _View | None = None
        session = None
        if draft:
            try:
                session = EntrySession.from_json(draft)
            except (ValueError, KeyError, TypeError):
                log.warning("ignoring an unreadable draft")
        self._session = session if session is not None else self._new_session()
        self.adopt(taxa)

    # ------------------------------------------------------------ state

    @property
    def taxa(self) -> EntryTaxa:
        return self._taxa

    @property
    def read_only(self) -> bool:
        return self._read_only

    @property
    def timed_protocol(self) -> ObservationType:
        return self._timed_protocol

    @property
    def record(self) -> EntrySession:
        """The entry's record, to read (the screen's fields, tests). Never change it: every
        change is a verb here, which keeps the rows and a recorded visit in step."""
        return self._session

    def draft(self) -> str:
        """The entry as JSON, to keep between edits and restarts."""
        return self._session.to_json()

    def today(self) -> date:
        return self._today or date.today()

    @property
    def active(self) -> str:
        """The active location's letter (the last one, if the active one was removed)."""
        letters = self._session.letters()
        return self._active if self._active in letters else letters[-1]

    def set_active(self, letter: str) -> bool:
        if letter not in self._session.letters():
            return False
        if letter != self._active:
            self._active = letter
            self._view = None
        return True

    @property
    def show_rarities(self) -> bool:
        return self._show_rarities

    def set_show_rarities(self, show: bool) -> bool:
        """Whether the list shows the checklists' rarities, escapes and extinct birds.
        True when that changed."""
        if show == self._show_rarities:
            return False
        self._show_rarities = show
        self._view = None
        return True

    def _edited(self, **result: Any) -> Outcome:
        """The record changed: keep a recorded visit opened for editing in step with its
        location, date and start time (saying what was loaded), and show the change."""
        return Outcome(True, "; ".join(self._sync_existing()), **result)

    # ------------------------------------------------------------ lifecycle

    def adopt(self, taxa: EntryTaxa) -> None:
        """Enter in ``taxa`` from now on. Rows chosen in the other bird taxonomy (AviList or
        eBird/Clements) are shown in this one, as Scythebill converts entered taxa; rows of
        another kind (mammals while entering birds) stay in their own, and save as such."""
        self._taxa = taxa
        self._view = None
        session = self._session
        previous = session.display_taxonomy_id
        if previous == taxa.display.id:
            return
        old = self._taxa_for_row(previous)
        if old is not None and old.extended is None and taxa.extended is None:
            for row in session.rows:
                if row.taxonomy_id != previous:
                    continue
                stored = old.stored(row.taxon_id)
                shown = None if stored is None else taxa.row_id(stored.taxon)
                if shown is not None:
                    row.taxonomy_id, row.taxon_id = taxa.display.id, shown
        session.display_taxonomy_id = taxa.display.id

    def set_trip(self, on: bool) -> Outcome:
        """Switch between a day and a trip (one location, start and end dates, name and
        notes; Scythebill's Visit/Trip choice). Refused while a recorded visit or trip is
        being edited; nothing to do is not ok, with no message."""
        session = self._session
        if on == (session.trip is not None):
            return Outcome(False)
        if on and any(slot.loaded_key is not None for slot in session.slots):
            return Outcome(False, "Save or discard the recorded visit being edited first")
        if not on and session.trip is not None and session.trip.editing is not None:
            return Outcome(False, "Save or discard the recorded trip being edited first")
        session.set_trip(on)
        self._active = "A"
        return self._edited()

    def open_visit(self, xml_id: str, date_text: str, start: str) -> Outcome:
        """Start editing a recorded visit (from Locations, Species, Home or a special
        report): a fresh day with the visit's location, date and start time at location A,
        its sightings loaded. Refused while typed, unsaved sightings are in the list."""
        if self._read_only:
            return Outcome(False)
        if self._has_typed_work():
            return Outcome(
                False, "Save (Ctrl+Enter) or clear the day being entered before opening a visit"
            )
        location = self._context.location(xml_id)
        if location is None:
            return Outcome(False)
        try:
            date_value = parse_partial_date(date_text)
        except ValueError:
            return Outcome(False)
        fresh = self._new_session(date_value)
        fresh.slot("A").location = LocationChoice(
            LocationKind.EXISTING, location.name, location_label(location).text, xml_id=xml_id
        )
        fresh.slot("A").start_time = parse_time(start) if start else None
        self._session = fresh
        self._active = "A"
        sync_slot(self._database.connection, self._taxa, fresh, "A",
                  others=self._taxa_for_sighting)  # fmt: skip
        self._opened = True
        return self._edited()

    def open_trip(self, xml_id: str) -> Outcome:
        """Start editing a recorded trip (from Trips or a special report): its location,
        dates, name and notes, and its list (its sightings there with no date of their
        own). Refused while typed, unsaved sightings are in the list, or when the trip has
        no location."""
        if self._read_only:
            return Outcome(False)
        if self._has_typed_work():
            return Outcome(
                False, "Save (Ctrl+Enter) or clear the entry in progress before opening a trip"
            )
        connection = self._database.connection
        details = trip_details(connection, xml_id)
        if details is None:
            return Outcome(False)
        location = None if details.location_id is None else self._context.location(
            details.location_id)  # fmt: skip
        if location is None:
            return Outcome(
                False, "This trip has no location: choose one (Ctrl+P), then edit its list"
            )
        choice = LocationChoice(
            LocationKind.EXISTING, location.name, location_label(location).text, xml_id=location.id
        )
        fresh, existing = open_trip(connection, self._taxa, details, choice,
                                    others=self._taxa_for_sighting)  # fmt: skip
        self._session = fresh
        self._active = "A"
        self._opened = True
        synced = self._edited()
        loaded = len(existing.sighting_ids)
        text = f"Trip loaded: {loaded} sighting{'s' * (loaded != 1)}; saving replaces them"
        if existing.left_alone:
            text += f". {existing.left_alone} with their own date or location stay as they are"
        return Outcome(True, "; ".join(m for m in (synced.message, text) if m))

    def prepare(self) -> bool:
        """The screen is shown: a blank entry for today, unless one is in progress (typed,
        not saved or discarded) or a recorded visit or trip was just opened. True when a
        blank entry was started (the kept draft should go)."""
        if self._opened:
            self._opened = False
            return False
        if self._in_progress():
            return False
        self._start_fresh()
        return True

    def discard(self) -> None:
        """Throw the entry away (nothing recorded changes): a blank one for today."""
        self._start_fresh()

    def finish(self) -> Outcome:
        """Save the entry into the list, as one undo step, and start a blank one. Refused
        (with the reason) when it can't be saved."""
        if self._read_only:
            return Outcome(False)
        session = self._session
        try:
            result = commit_session(self._database, session,
                                    make_resolver(self._taxa, self._taxa_for_row))  # fmt: skip
        except CommitError as error:
            return Outcome(False, str(error))
        remember = self._timed_protocol_saved(session)
        if remember is not None:
            self._timed_protocol = remember
        self._session = self._new_session()
        self._active = "A"
        self._view = None
        saved = result.sightings + result.updated
        if session.trip is not None:
            trip = "new trip" if result.trip_created else "trip"
            name = session.trip_name()
            text = (
                f"Saved {saved} sighting{'s' * (saved != 1)} on the {trip}"
                + (f" “{name}”" if name else "")
                + ". Ctrl+Z undoes."
            )
        else:
            visits = f"{result.visits} visit{'s' if result.visits != 1 else ''}"
            removed = f", removed {result.removed}" if result.removed else ""
            text = f"Saved {saved} sightings{removed}, {visits}. Ctrl+Z undoes."
        return Outcome(True, text, remember)

    # ------------------------------------------------------------ the day and the trip

    def set_date(self, text: str) -> Outcome:
        """The date, as typed (``parse_date_input``); refused when it isn't one."""
        if self._read_only:
            return Outcome(False)
        parsed = parse_date_input(text, self._session.date, self.today())
        if parsed is None:
            return Outcome(False)
        self._session.date = parsed
        return self._edited()

    def set_trip_field(self, name: str, text: str) -> Outcome:
        """One of a trip's own fields: "end" (its end date, as the date takes it, "+" and
        "-" counting from the end typed so far, or else from the start; "" clears),
        "name" (left as suggested, it keeps following the location and dates; cleared,
        it goes back to the suggestion), "notes", or "startTime" (typed as a visit's;
        "" clears; the time it has already is fine). Refused without a trip, for what
        can't be read, and when a name or notes don't change."""
        trip = self._session.trip
        if self._read_only or trip is None:
            return Outcome(False)
        if name == "end":
            if not text.strip():
                trip.end_date = None
                return self._edited()
            parsed = parse_date_input(text, trip.end_date or self._session.date, self.today())
            if parsed is None:
                return Outcome(False)
            trip.end_date = parsed
        elif name == "name":
            if not trip.name_edited and text == self._session.trip_name():
                return Outcome(False)
            trip.name_edited = bool(text.strip())
            trip.name = text if trip.name_edited else ""
        elif name == "notes":
            if trip.notes == text:
                return Outcome(False)
            trip.notes = text
        elif name == "startTime":
            stripped = text.strip()
            value = parse_clock(stripped) if stripped else None
            if stripped and value is None:
                return Outcome(False)
            if trip.start_time == value:
                return Outcome(True)  # as it was: fine, nothing to do
            trip.start_time = value
        else:
            return Outcome(False)
        return self._edited()

    # ------------------------------------------------------------ locations

    def add_slot(self) -> Outcome:
        """Another location card (up to D), made the active one: its letter."""
        if self._read_only:
            return Outcome(False)
        letter = self._session.add_slot()
        if letter is None:
            return Outcome(False)
        self._active = letter
        return self._edited(letter=letter)

    def remove_slot(self, letter: str) -> Outcome:
        if self._read_only or letter not in self._session.letters():
            return Outcome(False)
        self._session.remove_slot(letter)
        return self._edited()

    def set_location(self, letter: str, choice: LocationChoice) -> Outcome:
        """A location chosen for a card (one of the list's, a built-in one, or a new one),
        which becomes the active card."""
        if self._read_only or letter not in self._session.letters():
            return Outcome(False)
        self._session.slot(letter).location = choice
        self._active = letter
        return self._edited()

    def set_protocol(self, letter: str, protocol: ObservationType) -> Outcome:
        """A card's checklist type. One that needs a start time the visit hasn't got waits
        for it (``waits_for_start_time``), with a notice saying so."""
        if self._read_only or letter not in self._session.letters():
            return Outcome(False)
        if self._session.slot(letter).choose_protocol(protocol):
            return self._edited()
        waiting = self._edited()
        return Outcome(True, "; ".join(m for m in (
            waiting.message,
            f"{protocol.label} needs a start time: type it and the visit becomes "
            f"{protocol.label}",
        ) if m))  # fmt: skip

    def waits_for_start_time(self, letter: str) -> bool:
        """Whether the card's chosen checklist type waits for a start time."""
        return letter in self._session.letters() and self._session.slot(
            letter).timed_type is not None  # fmt: skip

    def set_slot_field(self, letter: str, name: str, text: str) -> Outcome:
        """A visit detail of a card: "startTime", "duration", "distance", "area",
        "party" or "comments", as typed; "" clears. Refused for what can't be read."""
        if self._read_only or letter not in self._session.letters():
            return Outcome(False)
        slot = self._session.slot(letter)
        stripped = text.strip()
        if name == "comments":
            slot.comments = text
        elif name == "startTime":
            value = parse_clock(stripped) if stripped else None
            if stripped and value is None:
                return Outcome(False)
            slot.set_start_time(value, self._timed_protocol)
        elif name == "duration":
            minutes = parse_duration(stripped) if stripped else None
            if stripped and minutes is None:
                return Outcome(False)
            slot.duration_minutes = minutes
        elif name in ("distance", "area"):
            amount = parse_float32(stripped) if stripped else None
            if stripped and (amount is None or amount <= 0):
                return Outcome(False)
            if name == "distance":
                slot.distance_km = amount
            else:
                slot.area_hectares = amount
        elif name == "party":
            party = kotlin_int_or_none(stripped) if stripped else None
            if stripped and (party is None or party <= 0):
                return Outcome(False)
            slot.party_size = party
        else:
            return Outcome(False)
        return self._edited()

    def toggle_complete(self, letter: str) -> Outcome:
        if self._read_only or letter not in self._session.letters():
            return Outcome(False)
        slot = self._session.slot(letter)
        slot.complete = not slot.complete
        return self._edited()

    # ------------------------------------------------------------ the birds

    def add_bird(self, taxon_id: str, counts: dict[str | None, str]) -> Outcome:
        """A bird chosen in the display taxonomy (a new row, or the one it has), with the
        counts typed after it by location (None: the active one; no counts ticks the
        active one). ``row``: its row."""
        if self._read_only:
            return Outcome(False)
        session = self._session
        row, _ = session.add_species(session.display_taxonomy_id, taxon_id)
        for letter, count in (counts or {None: ""}).items():
            session.set_count(row, letter or self.active, count)
        return self._edited(row=row)

    def apply_counts(self, row: int, text: str) -> Outcome:
        """Counts typed after a bird recorded with Space ("12", "a3 b1"): a bare count goes
        to the active location. Refused when none could be set."""
        session = self._session
        if self._read_only or not self._is_row(row):
            return Outcome(False)
        changed = False
        for word in text.split():
            match = COUNT_TOKEN.fullmatch(word)
            if match is None:
                continue
            slot = match.group("slot")
            letter = slot.upper() if slot else self.active
            if letter in session.letters():
                changed |= session.set_count(row, letter, match.group("count").lower())
        return self._edited() if changed else Outcome(False)

    def set_count(self, row: int, letter: str, text: str) -> Outcome:
        """A row's count at a location ("" ticks it without one); refused for what isn't a
        count."""
        if self._read_only or not self._is_row(row):
            return Outcome(False)
        if not self._session.set_count(row, letter, text):
            return Outcome(False)
        return self._edited()

    def untick(self, row: int, letter: str) -> Outcome:
        if self._read_only or not self._is_row(row):
            return Outcome(False)
        self._session.untick(row, letter)
        return self._edited()

    def remove_row(self, row: int) -> Outcome:
        if self._read_only or not self._is_row(row):
            return Outcome(False)
        self._session.remove_row(row)
        return self._edited()

    def set_sighting(self, row: int, letter: str, *, flag: str | None = None,
                     notes: str | None = None, status: str | None = None,
                     breeding: str | None = None) -> Outcome:  # fmt: skip
        """One bird's details at a location: ``flag`` (one of ``FLAGS``) turned on or off,
        its notes, its status (``SIGHTING_STATUSES``) or breeding code
        (``BREEDING_CODES``). Refused for a bird not ticked there or an unknown value."""
        sighting = self._sighting(row, letter)
        if self._read_only or sighting is None:
            return Outcome(False)
        if flag is not None:
            if flag not in FLAGS:
                return Outcome(False)
            setattr(sighting, flag, not getattr(sighting, flag))
        if status is not None:
            if status not in SIGHTING_STATUSES:
                return Outcome(False)
            sighting.status = status
        if breeding is not None:
            if breeding not in BREEDING_CODES:
                return Outcome(False)
            sighting.breeding = breeding
        if notes is not None:
            sighting.notes = notes
        return self._edited()

    def choose_subspecies(self, row: int, letter: str, taxon_id: str) -> Outcome:
        """Make the bird at ``letter`` one of its subspecies or groups (or its species
        again), keeping its details: Scythebill's subspecies column. ``row``: the row it is
        now. Refused, saying so, when that taxon is already ticked there."""
        if self._read_only or not self._is_row(row):
            return Outcome(False)
        moved = self._session.choose_subspecies(row, letter, taxon_id, self._taxa)
        if moved is None:
            name, _ = self._taxa.names(taxon_id)
            return Outcome(False, f"{name} is already ticked at location {letter}")
        return self._edited(row=moved)

    # ------------------------------------------------------------ the list's entries

    def toggle_tick(self, index: int) -> Outcome:
        """Space on list entry ``index``: tick it at the active location, or untick it."""
        row = self._row_of(index)
        if row < 0:
            return Outcome(False)
        if self.active in self._session.rows[row].seen:
            self._session.untick(row, self.active)
        else:
            self._session.set_count(row, self.active, "")
        return self._edited(row=row)

    def set_entry_count(self, index: int, letter: str, text: str) -> Outcome:
        """A count typed on list entry ``index`` (ticking it)."""
        if self._read_only or not parse_count(text)[0]:
            return Outcome(False)
        row = self._row_of(index)
        if row < 0 or not self._session.set_count(row, letter, text):
            return Outcome(False)
        return self._edited(row=row)

    def details_row(self, index: int) -> Outcome:
        """The row to show details for, for list entry ``index``: ticked at the active
        location first. ``row``: the row."""
        row = self._row_of(index)
        if row < 0:
            return Outcome(False)
        if self.active not in self._session.rows[row].seen:
            self._session.set_count(row, self.active, "")
        return self._edited(row=row)

    # ------------------------------------------------------------ observers

    def add_observer(self, xml_id: str) -> Outcome:
        """Another observer in Who (each new sighting is theirs), kept in chip order."""
        session = self._session
        if self._read_only or xml_id in session.observers:
            return Outcome(False)
        session.observers = in_chip_order(self._database.connection,
                                          [*session.observers, xml_id])  # fmt: skip
        return self._edited()

    def remove_observer(self, xml_id: str) -> Outcome:
        session = self._session
        if self._read_only or xml_id not in session.observers:
            return Outcome(False)
        session.observers = [o for o in session.observers if o != xml_id]
        return self._edited()

    def change_bird_observers(self, row: int, letter: str, *, add: str = "",
                              remove: str = "") -> Outcome:  # fmt: skip
        """One bird's own observers (its details), kept in chip order (Scythebill's
        ``SightingInfoPanel`` chips)."""
        session = self._session
        sighting = self._sighting(row, letter)
        if self._read_only or sighting is None:
            return Outcome(False)
        wanted = [o for o in session.bird_observers(sighting) if o != remove]
        if add:
            wanted.append(add)
        if not session.set_bird_observers(
            row, letter, in_chip_order(self._database.connection, wanted)
        ):
            return Outcome(False)
        return self._edited()

    # ------------------------------------------------------------ what the screen shows

    def slot_rows(self) -> list[SlotRow]:
        return self._shown().slots

    def list_rows(self) -> list[ListRow]:
        """The checklist species of the entry's locations (rarities, escapes and extinct
        birds left out unless shown) and every bird entered, in taxonomic order."""
        return self._shown().rows

    def tally(self) -> list[TallyLine]:
        return self._shown().tally

    def problems(self) -> list[str]:
        """What stops saving, then "Note: …" for what saving will do to recorded
        sightings."""
        return [
            ("" if problem.kind is ProblemKind.ERROR else "Note: ") + problem.message
            for problem in self._session.problems()
        ] + [f"Note: {note}" for note in self._shown().notes]

    def can_save(self) -> bool:
        return self._session.can_save() and not self._read_only

    def has_rows(self) -> bool:
        return bool(self._session.rows)

    def summary(self) -> str:
        """Birds per location and species in all: "A 3 · B 1 · 4 species"."""
        session = self._session
        parts = [f"{letter} {sum(1 for row in session.rows if letter in row.seen)}"
                 for letter in session.letters()]  # fmt: skip
        return " · ".join([*parts, f"{len(session.rows)} species"])

    # ------------------------------------------------------------ inside

    def _is_row(self, row: int) -> bool:
        return 0 <= row < len(self._session.rows)

    def _sighting(self, row: int, letter: str) -> SlotSighting | None:
        return self._session.rows[row].seen.get(letter) if self._is_row(row) else None

    def _row_of(self, index: int) -> int:
        """The row for list entry ``index``: a checklist species not yet entered gets one
        (unticked). -1 for no such entry, or read-only."""
        rows = self.list_rows()
        if self._read_only or not 0 <= index < len(rows):
            return -1
        entry = rows[index]
        if entry.row >= 0:
            return entry.row
        row, _ = self._session.add_species(self._session.display_taxonomy_id, entry.taxon)
        return row

    def _new_session(self, day: PartialDate | None = None) -> EntrySession:
        """A blank entry; Who is the observers last chosen (Scythebill's ChosenUsers)."""
        if day is None:
            today = self.today()
            day = PartialDate.of(today.year, today.month, today.day)
        session = EntrySession(self._taxa.display.id, day)
        connection = self._database.connection
        session.observers = in_chip_order(connection, chosen_observers(connection))
        return session

    def _start_fresh(self) -> None:
        self._session = self._new_session()
        self._active = "A"
        self._view = None

    def _timed_protocol_saved(self, session: EntrySession) -> ObservationType | None:
        """Saved a day: the last visit's type that needs a start time, if it isn't the
        remembered one already."""
        if session.trip is not None:
            return None
        timed = [
            slot.observation_type
            for slot in session.slots
            if slot.location is not None and needs_start_time(slot.observation_type)
        ]
        if timed and timed[-1].type_id != self._timed_protocol.type_id:
            return timed[-1]
        return None

    def _sync_existing(self) -> list[str]:
        """Keep a recorded visit opened for editing (``open_visit``) in step with its slot's
        location, date and start time. A location and date typed for a new entry never load
        what's recorded there: saving adds to it (the "Before saving" notes say so)."""
        self._view = None
        session = self._session
        messages = []
        for letter in session.letters():
            if session.slot(letter).loaded_key is None:
                continue
            loaded = sync_slot(self._database.connection, self._taxa, session, letter,
                               others=self._taxa_for_sighting)  # fmt: skip
            if loaded:
                slot = session.slot(letter)
                place = slot.location.name if slot.location else ""
                messages.append(
                    f"Location {letter}: {loaded} recorded sighting{'s' * (loaded != 1)} at "
                    f"{place} loaded; saving replaces them"
                )
        return messages

    def _in_progress(self) -> bool:
        """Anything typed: species ticked, or a location or visit detail entered (a recorded
        visit opened and left as it was doesn't count)."""
        session = self._session
        if session.trip is not None:
            return True
        for letter, slot in zip(session.letters(), session.slots, strict=True):
            if slot.loaded_key is not None and is_unedited(session, letter):
                continue
            if any(letter in row.seen for row in session.rows) or slot != SessionSlot():
                return True
        return False

    def _has_typed_work(self) -> bool:
        """Anything in the list besides visits loaded and left as they were."""
        session = self._session
        for letter in session.letters():
            in_use = any(letter in row.seen for row in session.rows)
            slot = session.slot(letter)
            if in_use and not (slot.replaces is not None and is_unedited(session, letter)):
                return True
        return False

    def _shown(self) -> _View:
        if self._view is None:
            rows = self._list_rows()
            self._view = _View(self._slot_rows(), rows, self._tally(rows), self._notes())
        return self._view

    def _slot_rows(self) -> list[SlotRow]:
        session = self._session
        active = self.active
        result = []
        for letter, slot in zip(session.letters(), session.slots, strict=True):
            protocol = slot.observation_type
            result.append(SlotRow(
                letter=letter,
                label=slot.location.label if slot.location else "",
                has_location=slot.location is not None,
                protocol=protocol,
                protocol_choices=tuple(
                    (key, kind) for key, kind in PROTOCOL_KEYS.items()
                    if slot.start_time is not None or not needs_start_time(kind)
                ),
                start_time="" if slot.start_time is None else slot.start_time.strftime("%H:%M"),
                duration=_minutes_text(slot.duration_minutes),
                distance=_float_text(slot.distance_km),
                area=_float_text(slot.area_hectares),
                party="" if slot.party_size is None else str(slot.party_size),
                complete=slot.complete,
                comments=slot.comments,
                species_count=sum(1 for row in session.rows if letter in row.seen),
                needs=tuple(f.value for f in protocol.required),
                hides=tuple(f.value for f in protocol.hidden),
                active=letter == active,
                editing=-1 if slot.replaces is None else len(slot.replaces),
            ))  # fmt: skip
        return result

    def _list_rows(self) -> list[ListRow]:
        session = self._session
        taxa = self._taxa
        context = self._context
        own = own_taxonomy(taxa)
        seen = context.seen_species(taxa.display, session.observers, seen_cutoff(session))
        checklists = {
            letter: context.checklist_for(slot.location, taxa.display.id, own)
            for letter, slot in zip(session.letters(), session.slots, strict=True)
        }
        active = checklists.get(self.active)
        rows: dict[str, tuple[int, ListRow]] = {}  # by key, with the taxonomic order
        for index, row in enumerate(session.rows):
            first_part = row.taxon_id.replace("+", "/").split("/")[0]
            taxon = taxa.display.get(first_part)
            if row.taxonomy_id != taxa.display.id or taxon is None:
                # Another taxonomy (loaded with a visit): shown, never dropped.
                other = self._taxa_for_row(row.taxonomy_id)
                name, scientific = (
                    (row.taxon_id, "") if other is None else other.names(row.taxon_id)
                )
                order, badges = 10**9 + index, []
            else:
                name, scientific = taxa.names(row.taxon_id)
                single = first_part == row.taxon_id
                order = taxa.order(row.taxon_id) * 2 + (0 if single else 1)
                badges = _row_badges(taxon, single, seen, row.seen, active=active,
                                     checklists=checklists)  # fmt: skip
            key = f"{row.taxonomy_id}:{row.taxon_id}"
            rows[key] = (order, ListRow(
                key=key, row=index, taxon=row.taxon_id, name=name, scientific=scientific,
                counts=tuple(count_text(row.seen.get(letter)) for letter in _COLUMNS),
                details=tuple(_details(row.seen.get(letter)) for letter in _COLUMNS),
                badges=tuple(badges),
                notes=" / ".join(s.notes for s in row.seen.values() if s.notes),
                ticked=bool(row.seen),
            ))  # fmt: skip
        for checklist in checklists.values():
            for taxon_id, status in (checklist or {}).items():
                key = f"{taxa.display.id}:{taxon_id}"
                if key in rows:
                    continue
                if status in _HIDDEN_STATUSES and not self._show_rarities:
                    continue
                found = taxa.display.get(taxon_id)
                if found is None or found.disabled:
                    continue
                name, scientific = taxa.names(taxon_id)
                status_here = None if active is None else active.get(taxon_id)
                badges = [] if taxon_id in seen else ["LIFER"]
                if status_here in _BADGES:
                    badges.append(_BADGES[status_here])
                rows[key] = (taxa.order(taxon_id) * 2, ListRow(
                    key=key, row=-1, taxon=taxon_id, name=name, scientific=scientific,
                    counts=("",) * len(_COLUMNS), details=("",) * len(_COLUMNS),
                    badges=tuple(badges), notes="", ticked=False,
                ))  # fmt: skip
        return [row for _key, (_order, row) in sorted(rows.items(),
                                                      key=lambda i: (i[1][0], i[0]))]  # fmt: skip

    def _tally(self, rows: list[ListRow]) -> list[TallyLine]:
        several = len(self._session.slots) > 1
        return [
            TallyLine(row.key, row.name, " · ".join(
                f"{letter} {count}" if several else count
                for letter, count in zip(_COLUMNS, row.counts, strict=True) if count))
            for row in rows if row.ticked
        ]  # fmt: skip

    def _notes(self) -> list[str]:
        """A heads-up for each location already recorded on the date (and start time):
        saving adds to what's there."""
        session = self._session
        if session.date is None:
            return []
        if session.trip is not None:
            return self._trip_notes()
        notes = []
        for letter, slot in zip(session.letters(), session.slots, strict=True):
            location = slot.location
            if slot.loaded_key is not None or location is None or location.xml_id is None:
                continue
            existing = load_existing(self._database.connection, self._taxa, location.xml_id,
                                     session.date, slot.start_time,
                                     others=self._taxa_for_sighting)  # fmt: skip
            count = len(existing.sighting_ids)
            if count:
                notes.append(
                    f"Location {letter}: {count} sighting{'s' * (count != 1)} already recorded "
                    f"at {location.name} on this date. Saving adds to them (a species already "
                    "there is updated)."
                )
        return notes

    def _trip_notes(self) -> list[str]:
        """A heads-up when the trip is already recorded (same location and dates): saving
        adds to it; or, editing one, what wasn't loaded."""
        session = self._session
        connection = self._database.connection
        location = session.slots[0].location
        trip = session.trip
        if trip is None or trip.end_date is None or session.date is None:
            return []
        if trip.editing is not None:
            total = connection.execute(
                "SELECT count(*) FROM sightings WHERE trip_xml_id = ?", (trip.editing,)
            ).fetchone()[0]
            left = total - len(session.slots[0].replaces or ())
            if not left:
                return []
            return [
                f"Not loaded: {left} of the trip's sightings with their own date or location "
                "(or a second sighting of a bird). Saving leaves them as they are."
            ]
        if location is None or location.xml_id is None:
            return []
        found = recorded_trip(connection, location.xml_id, session.date, trip.end_date)
        if found is None:
            return []
        count = found.sightings
        name = f"“{found.name}”" if found.name else "with no name"
        return [
            f"The trip {name} is already recorded for this location and these dates, with "
            f"{count} sighting{'s' * (count != 1)}. Saving adds to it (a species already "
            "there is updated); its name, notes and start time stay as they are."
        ]


def _row_badges(taxon: Taxon, single: bool, seen: frozenset[str] | set[str],
                sightings: dict[str, SlotSighting], *, active: dict[str, str] | None,
                checklists: dict[str, Any]) -> list[str]:  # fmt: skip
    """A row's badges: LIFER, and its status on each ticked location's checklist (or, not
    ticked, on the active one's)."""
    species = taxon
    while species.parent is not None and species.type is not TaxonType.SPECIES:
        species = species.parent
    badges = []
    # Scythebill's isSpeciesLifer: the row's own sighting must count too (an escape or an
    # uncertain ID isn't a lifer); with several places, one countable one is enough.
    countable = any(_COUNTING.recorded(s.status, s.heard_only) for s in sightings.values())
    if single and countable and species.id not in seen:
        badges.append("LIFER")
    for letter in sightings:
        checklist = checklists.get(letter)
        if checklist is None:
            continue
        status = checklist.get(species.id)
        if status is None:
            badges.append(f"NOT ON CHECKLIST {letter}")
        elif status in ("rarity", "rarity-from-introduced"):
            badges.append(f"RARE {letter}")
        elif status == "escaped":
            badges.append(f"ESCAPED {letter}")
        elif status == "endemic" and "ENDEMIC" not in badges:
            badges.append("ENDEMIC")
    if not sightings and active is not None:
        status = active.get(species.id)
        if status in _BADGES:
            badges.append(_BADGES[status])
    return badges


def parse_date_input(text: str, current: PartialDate | None, today: date) -> PartialDate | None:
    """ "t"/"today", "y"/"yesterday", "+"/"-" (a day after/before the current date), or a
    full or partial date ("2026-11-24", "2026-11", "2026")."""
    stripped = text.strip().lower()
    base = today
    if current is not None and current.is_full_date:
        assert current.year and current.month and current.day
        base = date(current.year, current.month, current.day)
    if stripped in ("t", "today"):
        chosen = today
    elif stripped in ("y", "yesterday"):
        chosen = today - timedelta(days=1)
    elif re.fullmatch(r"[+-]+", stripped):
        chosen = base + timedelta(days=stripped.count("+") - stripped.count("-"))
    else:
        if not re.fullmatch(r"\d{4}(-\d{1,2}(-\d{1,2})?)?", stripped):
            return None
        parts = [int(part) for part in stripped.split("-")]
        try:
            if len(parts) == 3:
                date(*parts)  # a real day
            elif len(parts) == 2 and not 1 <= parts[1] <= 12:
                return None
        except ValueError:
            return None
        return parse_partial_date("-".join(f"{part:02d}" for part in parts))
    return PartialDate.of(chosen.year, chosen.month, chosen.day)


def own_taxonomy(taxa: EntryTaxa) -> Taxonomy | None:
    """The list's own taxonomy being entered (its checklists come from its taxa), or None."""
    return taxa.display if taxa.extended is not None else None


def count_text(sighting: SlotSighting | None) -> str:
    if sighting is None:
        return ""
    return "x" if sighting.count is None else str(sighting.count)


def _details(sighting: SlotSighting | None) -> str:
    if sighting is None:
        return ""
    return " ".join(_FLAG_LETTERS[flag] for flag in FLAGS if getattr(sighting, flag))


def _float_text(value: float | None) -> str:
    return "" if value is None else java_float_to_string(value)


def _minutes_text(minutes: int | None) -> str:
    if minutes is None:
        return ""
    hours, rest = divmod(minutes, 60)
    return f"{hours}h{rest:02d}" if hours else f"{rest}m"
