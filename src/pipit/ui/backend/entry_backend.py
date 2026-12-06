"""Enter Sightings for QML: the adapter for ``pipit.entry.entry.Entry``.

The QML screen only displays models and calls these slots. The entry in progress and its
rules live in ``Entry``; this class copies its rows into list models, shows each outcome's
message, and saves the entry as a draft half a second after every change, so closing the
window or a crash loses nothing. The species and location fields, the eBird hotspot offer
and the Who pickers are still here, and change the entry through it.
"""

from __future__ import annotations

import builtins
import logging
import re
from datetime import date, timedelta
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from pipit.domain.partial_date import PartialDate, format_partial_date, parse_partial_date
from pipit.domain.report import BREEDING_CODES, SIGHTING_STATUSES, ObservationType
from pipit.domain.values import (
    format_time,
    kotlin_int_or_none,
    parse_float32,
)
from pipit.ebird.hotspots import Hotspot, county_name, lookup_region, place_for
from pipit.entry.context import seen_cutoff
from pipit.entry.entry import FLAGS, PROTOCOL_KEYS, Entry, Outcome, count_text, own_taxonomy
from pipit.entry.session import (
    COUNT_TOKEN,
    EntrySession,
    LocationChoice,
    LocationKind,
    SlotSighting,
    parse_clock,
    parse_count,
    parse_duration,
    parse_species_input,
)
from pipit.entry.taxa import Match
from pipit.storage.observer_ops import (
    Observer,
    in_chip_order,
    matching_observers,
    observer_choices,
    observers,
)
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.list_model import DictListModel

log = logging.getLogger(__name__)

DRAFT_DELAY_MS = 500
_LIST_ROLES = ("key", "row", "name", "scientific", "counts", "details", "badges", "notes",
               "ticked")  # fmt: skip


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


class EntryBackend(QObject):
    changed = Signal()  # anything in the session
    matchesChanged = Signal()
    placesChanged = Signal()
    saved = Signal(str)
    startTimeNeeded = Signal(str)  # a slot letter: its checklist type waits for a start time

    def __init__(self, app: AppController, today: date | None = None) -> None:
        super().__init__()
        self._app = app
        self._today = today
        self._entry: Entry | None = None
        self._query_counts: dict[str | None, str] = {}
        self._combine = ""
        self._earlier_parts: list[str] = []
        self._matches: list[Match] = []
        self._places: list[LocationChoice] = []
        self._new_name = ""  # the last search's "Add … as a new location" row, if any
        # eBird hotspots matching a new location's name, offered on its card
        self._hotspot_choice: LocationChoice | None = None  # the new location asked about
        self._hotspots: list[Hotspot] = []
        self._hotspot_status = ""
        self._space_records = False
        self.slots_model = DictListModel([
            "letter", "label", "hasLocation", "protocol", "protocolLabel", "protocolChoices",
            "startTime", "duration", "distance", "area", "party", "complete", "comments",
            "speciesCount", "needs", "hides", "active", "editing",
        ])  # fmt: skip
        self.matches_model = DictListModel(["name", "scientific", "detail", "status", "seen"])
        self.places_model = DictListModel(["label", "kind"])
        self.list_model = DictListModel(list(_LIST_ROLES))
        self.tally_model = DictListModel(["key", "name", "counts"])
        self.who_model = DictListModel(["xmlId", "label", "detail"])  # observers to add to Who
        self._who_choices: list[str] = []
        # observers to add to one bird (its details)
        self.bird_who_model = DictListModel(["xmlId", "label", "detail"])
        self._bird_who_choices: list[str] = []
        self._draft_timer = QTimer(self)
        self._draft_timer.setSingleShot(True)
        self._draft_timer.setInterval(DRAFT_DELAY_MS)
        self._draft_timer.timeout.connect(self.save_draft_now)
        app.listChanged.connect(self._list_changed)
        app.taxaReadyChanged.connect(self._taxonomy_changed)
        self._list_changed()

    # ------------------------------------------------------------ lifecycle

    @property
    def _session(self) -> EntrySession | None:
        """The entry's record, for the edits that still change it directly (until they
        move into ``Entry``)."""
        return None if self._entry is None else self._entry.record

    @property
    def _active(self) -> str:
        return "A" if self._entry is None else self._entry.active

    def _today_date(self) -> date:
        return self._today or date.today()

    @Slot()
    def _list_changed(self) -> None:
        self._entry = None
        taxa = self._app.browse_taxa
        database = self._app.database
        context = self._app.context
        if self._app.hasList and taxa is not None and database is not None and context is not None:
            self._entry = Entry(
                database, context, taxa,
                taxa_for_row=self._app.taxa_for_row,
                taxa_for_sighting=self._app.taxa_for_sighting,
                timed_protocol=self._timed_protocol(),
                read_only=self._app.readOnly, today=self._today,
                draft=self._app.load_draft(),
            )  # fmt: skip
        self._refresh()

    @Slot()
    def _taxonomy_changed(self) -> None:
        """Another taxonomy chosen (on Taxonomies): the day being entered is kept."""
        if self._entry is None:
            self._list_changed()
            return
        taxa = self._app.browse_taxa
        if taxa is not None:
            self._entry.adopt(taxa)
            self._draft_timer.start()
        self._refresh()

    def _timed_protocol(self) -> ObservationType:
        """The type a new visit takes with its first start time."""
        found = ObservationType.from_id(self._app.settings.entry_timed_protocol)
        return ObservationType.TRAVELING if found is None else found

    def _show(self, outcome: Outcome) -> bool:
        """Show what an ``Entry`` verb did: its message, and, when it did something, the
        entry as it is now (saved as the draft shortly)."""
        if outcome.message:
            self._app.message.emit(outcome.message)
        if outcome.ok:
            self._refresh()
            self._draft_timer.start()
        return outcome.ok

    @Property(bool, notify=changed)
    def ready(self) -> bool:
        return self._entry is not None and not self._app.readOnly

    @Property(bool, notify=changed)
    def hasDraft(self) -> bool:
        return self._entry is not None and self._entry.has_rows()

    def _touch(self) -> None:
        """The record changed (an edit made here)."""
        if self._entry is not None:
            self._show(self._entry.edited())

    @Slot()
    def save_draft_now(self) -> None:
        if self._entry is not None:
            self._app.save_draft(self._entry.draft())

    # ------------------------------------------------------------ date

    @Property(str, notify=changed)
    def dateText(self) -> str:
        session = self._session
        return "" if session is None or session.date is None else format_partial_date(session.date)

    @Slot(str, result=bool)
    def setDate(self, text: str) -> bool:
        if self._session is None:
            return False
        parsed = parse_date_input(text, self._session.date, self._today_date())
        if parsed is None:
            return False
        self._session.date = parsed
        self._touch()
        return True

    # ------------------------------------------------------------ trip

    @Property(bool, notify=changed)
    def isTrip(self) -> bool:
        return self._session is not None and self._session.trip is not None

    @Slot(bool)
    def setTrip(self, on: bool) -> None:
        """Switch between a day and a trip (``Entry.set_trip``)."""
        if self._entry is not None:
            self._show(self._entry.set_trip(on))

    @Property(str, notify=changed)
    def endDateText(self) -> str:
        trip = None if self._session is None else self._session.trip
        if trip is None or trip.end_date is None:
            return ""
        return format_partial_date(trip.end_date)

    @Slot(str, result=bool)
    def setEndDate(self, text: str) -> bool:
        """The trip's end: as the date field takes it ("t", "+", "2026-07"), "+" and "-"
        counting from the end typed so far, or else from the start."""
        session = self._session
        if session is None or session.trip is None:
            return False
        if not text.strip():
            session.trip.end_date = None
            self._touch()
            return True
        current = session.trip.end_date or session.date
        parsed = parse_date_input(text, current, self._today_date())
        if parsed is None:
            return False
        session.trip.end_date = parsed
        self._touch()
        return True

    @Property(str, notify=changed)
    def tripName(self) -> str:
        return "" if self._session is None else self._session.trip_name()

    @Property(bool, notify=changed)
    def tripNameSuggested(self) -> bool:
        trip = None if self._session is None else self._session.trip
        return trip is not None and not trip.name_edited

    @Slot(str)
    def setTripName(self, text: str) -> None:
        """A name typed for the trip. Left as suggested, it keeps following the location and
        dates; cleared, it goes back to the suggestion."""
        session = self._session
        if session is None or session.trip is None:
            return
        trip = session.trip
        if not trip.name_edited and text == session.trip_name():
            return
        trip.name_edited = bool(text.strip())
        trip.name = text if trip.name_edited else ""
        self._touch()

    @Property(str, notify=changed)
    def tripNotes(self) -> str:
        trip = None if self._session is None else self._session.trip
        return "" if trip is None else trip.notes

    @Slot(str)
    def setTripNotes(self, text: str) -> None:
        session = self._session
        if session is None or session.trip is None or session.trip.notes == text:
            return
        session.trip.notes = text
        self._touch()

    @Property(str, notify=changed)
    def tripStartTime(self) -> str:
        trip = None if self._session is None else self._session.trip
        return "" if trip is None or trip.start_time is None else format_time(trip.start_time)

    @Slot(str, result=bool)
    def setTripStartTime(self, text: str) -> bool:
        """The trip's start time, typed as a visit's ("0730", "7:30"); "" clears it.
        False (and nothing changes) for what isn't a time."""
        session = self._session
        if session is None or session.trip is None:
            return False
        stripped = text.strip()
        value = parse_clock(stripped) if stripped else None
        if stripped and value is None:
            return False
        if session.trip.start_time != value:
            session.trip.start_time = value
            self._touch()
        return True

    @Slot(str, result=bool)
    def openTrip(self, xml_id: str) -> bool:
        """Start editing a recorded trip (``Entry.open_trip``)."""
        return self._entry is not None and self._show(self._entry.open_trip(xml_id))

    @Slot(str, str, str, result=bool)
    def openVisit(self, xml_id: str, date_text: str, start: str) -> bool:
        """Start editing a recorded visit (``Entry.open_visit``)."""
        return self._entry is not None and self._show(
            self._entry.open_visit(xml_id, date_text, start))  # fmt: skip

    @Slot()
    def prepareEntry(self) -> None:
        """The screen is opened (``Entry.prepare``)."""
        if self._entry is not None and self._entry.prepare():
            self._app.clear_draft()
            self._refresh()

    # ------------------------------------------------------------ slots

    @Property(str, notify=changed)
    def activeSlot(self) -> str:
        return self._active

    @Property(int, notify=changed)
    def slotCount(self) -> int:
        return 0 if self._session is None else len(self._session.slots)

    @Slot(str)
    def setActiveSlot(self, letter: str) -> None:
        if self._entry is not None and self._entry.set_active(letter):
            self._refresh()

    @Slot(result=str)
    def addSlot(self) -> str:
        if self._session is None:
            return ""
        letter = self._session.add_slot() or ""
        if letter and self._entry is not None:
            self._entry.set_active(letter)
            self._touch()
        return letter

    @Slot(str)
    def removeSlot(self, letter: str) -> None:
        if self._session is None:
            return
        self._session.remove_slot(letter)
        self._touch()

    @Slot(str, bool)
    def searchPlaces(self, text: str, offer_new: bool = True) -> None:
        """Places matching ``text``; with ``offer_new``, and no place of exactly that name,
        a last row that adds it as a new location (``newPlaceNameAt``)."""
        context = self._app.context
        self._places = [] if context is None else context.find_places(text)
        rows = [{"label": place.label, "kind": place.kind.value} for place in self._places]
        name = " ".join(text.split())
        self._new_name = ""
        if offer_new and context is not None and name and not context.has_place_named(name):
            self._new_name = name
            rows.append({"label": f"Add “{name}” as a new location", "kind": "new"})
        self.places_model.reset(rows)
        self.placesChanged.emit()

    @Slot(int, result=str)
    def newPlaceNameAt(self, index: int) -> str:
        """The name to add when row ``index`` of the last search is "Add … as a new
        location"; otherwise ""."""
        return self._new_name if self._new_name and index == len(self._places) else ""

    @Slot(str, int, result=bool)
    def choosePlace(self, letter: str, index: int) -> bool:
        if self._session is None or not 0 <= index < len(self._places):
            return False
        self._session.slot(letter).location = self._places[index]
        if self._entry is not None:
            self._entry.set_active(letter)
        self._touch()
        return True

    @Slot(str, str, int, result=bool)
    def newPlace(self, letter: str, name: str, parent_index: int) -> bool:
        """A new place called ``name`` inside a place from the last search: one of the
        list's own, or a built-in one not yet in it (created first, when the day is saved)."""
        name = " ".join(name.split())
        if self._session is None or not name or not 0 <= parent_index < len(self._places):
            return False
        parent = self._places[parent_index]
        label = f"{name} · {parent.label.replace(' · ', ', ', 1)} (new)"
        if parent.kind is LocationKind.EXISTING:
            choice = LocationChoice(LocationKind.NEW, name, label, parent_xml_id=parent.xml_id)
        elif parent.kind is LocationKind.PREDEFINED:
            choice = LocationChoice(LocationKind.NEW, name, label,
                                    parent_xml_id=parent.parent_xml_id, inside=parent)  # fmt: skip
        else:
            return False
        self._session.slot(letter).location = choice
        if self._entry is not None:
            self._entry.set_active(letter)
        self._touch()
        self._ask_hotspots(choice)
        return True

    # ------------------------------------------------------------ eBird hotspots

    def _ask_hotspots(self, choice: LocationChoice) -> None:
        """Ask eBird which hotspots match a new location's name (``EBirdGeocoder.geocode``),
        when the user has turned eBird on; the answer is offered on its card."""
        self._hotspot_choice = None
        self._hotspots = []
        self._hotspot_status = ""
        context = self._app.context
        lookup = self._app.hotspots
        placement = None if context is None else context.placement_of(choice)
        region = None if placement is None else lookup_region(placement)
        if not lookup.enabled or region is None:
            return
        self._hotspot_choice = choice
        self._hotspot_status = "Looking up eBird hotspots…"
        self.changed.emit()

        def done(found: list[Hotspot] | None, problem: str) -> None:
            if self._hotspot_choice is not choice:
                return  # another location since
            if not found:  # nothing to offer: say why on the status line
                self._app.message.emit(problem or f"No eBird hotspot matches “{choice.name}”")
                self.dismissHotspots()
                return
            self._hotspots = found
            self._hotspot_status = ""
            self.changed.emit()

        lookup.find(region, choice.name, done)

    def _hotspot_slot(self) -> str:
        session = self._session
        if session is None or self._hotspot_choice is None:
            return ""
        return next((letter for letter, slot in zip(session.letters(), session.slots, strict=True)
                     if slot.location is self._hotspot_choice), "")  # fmt: skip

    @Property(str, notify=changed)
    def hotspotLetter(self) -> str:
        """The location card whose new location the hotspot matches are for, or ""."""
        return self._hotspot_slot()

    @Property(str, notify=changed)
    def hotspotName(self) -> str:
        """The new location's name as typed, while hotspots are offered for it."""
        choice = self._hotspot_choice
        return choice.name if choice is not None and self._hotspot_slot() else ""

    @Property(str, notify=changed)
    def hotspotStatus(self) -> str:
        """ "Looking up eBird hotspots…" until the matches arrive, then ""."""
        return self._hotspot_status if self._hotspot_slot() else ""

    @Property("QVariantList", notify=changed)
    def hotspotMatches(self) -> list[dict[str, str]]:
        """Matching hotspots: {name, detail} with the county and coordinates."""
        context = self._app.context
        if not self._hotspot_slot() or context is None:
            return []
        rows = []
        for hotspot in self._hotspots:
            county = county_name(hotspot, context.predefined, context.by_code)
            where = f"{hotspot.latitude}, {hotspot.longitude}"
            rows.append(
                {"name": hotspot.name, "detail": f"{county} · {where}" if county else where}
            )
        return rows

    @Slot(int, result=bool)
    def useHotspot(self, index: int) -> bool:
        """Make the new location that hotspot: its name, coordinates and eBird ID, inside
        its county where that's a built-in location (``findPreferredParent``)."""
        letter = self._hotspot_slot()
        context = self._app.context
        choice = self._hotspot_choice
        if not letter or context is None or choice is None or not 0 <= index < len(self._hotspots):
            return False
        placement = context.placement_of(choice)
        if placement is None or self._session is None:
            return False
        hotspot = self._hotspots[index]
        placement = place_for(placement, hotspot, context.predefined, context.by_code)
        self._session.slot(letter).location = context.new_choice(
            placement, hotspot.name, latitude=hotspot.latitude, longitude=hotspot.longitude,
            hotspot=hotspot.location_id,
        )  # fmt: skip
        self.dismissHotspots()
        self._touch()
        return True

    @Slot()
    def dismissHotspots(self) -> None:
        """ "None of these": the new location stays as typed."""
        self._hotspot_choice = None
        self._hotspots = []
        self._hotspot_status = ""
        self.changed.emit()

    @Slot(str, str, result=bool)
    def setProtocolKey(self, letter: str, key: str) -> bool:
        """The checklist type by its letter. One that needs a start time the visit hasn't
        got waits for it: startTimeNeeded is emitted and False returned."""
        protocol = PROTOCOL_KEYS.get(key.upper())
        if protocol is None:
            return False
        return bool(self.setProtocol(letter, protocol.type_id))

    @Slot(str, str, result=bool)
    def setProtocol(self, letter: str, type_id: str) -> bool:
        protocol = ObservationType.from_id(type_id)
        if self._session is None or protocol is None:
            return False
        taken = self._session.slot(letter).choose_protocol(protocol)
        self._touch()
        if not taken:
            self._app.message.emit(
                f"{protocol.label} needs a start time: type it and the visit becomes "
                f"{protocol.label}"
            )
            self.startTimeNeeded.emit(letter)
        return taken

    @Slot(str, str, str, result=bool)
    def setField(self, letter: str, field: str, text: str) -> bool:
        """Start time, duration, distance, area, party size or comments; "" clears."""
        entry = self._entry
        if entry is None:
            return False
        slot = entry.record.slot(letter)
        stripped = text.strip()
        if field == "comments":
            slot.comments = text
        elif field == "startTime":
            value = parse_clock(stripped) if stripped else None
            if stripped and value is None:
                return False
            slot.set_start_time(value, entry.timed_protocol)
        elif field == "duration":
            minutes = parse_duration(stripped) if stripped else None
            if stripped and minutes is None:
                return False
            slot.duration_minutes = minutes
        elif field in ("distance", "area"):
            amount = parse_float32(stripped) if stripped else None
            if stripped and (amount is None or amount <= 0):
                return False
            if field == "distance":
                slot.distance_km = amount
            else:
                slot.area_hectares = amount
        elif field == "party":
            party = kotlin_int_or_none(stripped) if stripped else None
            if stripped and (party is None or party <= 0):
                return False
            slot.party_size = party
        else:
            return False
        self._touch()
        return True

    @Slot(str)
    def toggleComplete(self, letter: str) -> None:
        if self._session is not None:
            slot = self._session.slot(letter)
            slot.complete = not slot.complete
            self._touch()

    # ------------------------------------------------------------ species

    @Slot(str)
    def searchSpecies(self, text: str) -> None:
        taxa = self._app.browse_taxa
        context = self._app.context
        session = self._session
        if taxa is None or context is None or session is None:
            return
        query, self._query_counts = parse_species_input(text)
        # "a/b" (a sp.) or "a+b" (a hybrid): suggestions are for the last part.
        self._combine = "/" if "/" in query else "+" if "+" in query else ""
        self._earlier_parts = []
        location = session.slot(self._active).location
        checklist = context.checklist_for(location, taxa.display.id, own_taxonomy(taxa))
        # Scythebill's LocationTaxonScorer: by where and when you've seen each bird.
        month = None if session.date is None else session.date.month
        scores = context.scores(location, taxa.display, month, own_taxonomy(taxa) is not None)
        if self._combine:
            *earlier, query = query.split(self._combine)
            for part in earlier:
                found = taxa.search(part, checklist, limit=1, scores=scores) if part.strip() else []
                if found:
                    self._earlier_parts.append(found[0].taxon_id)
        seen = context.seen_species(taxa.display, session.observers, seen_cutoff(session))
        self._matches = taxa.search(query, checklist, seen, limit=30, scores=scores)
        word = text.strip()
        self._space_records = bool(
            self._matches and word and " " not in word and not self._combine
            and taxa.is_exact(word, self._matches[0].taxon_id)
        )  # fmt: skip
        self.matches_model.reset([
            {
                "name": match.common_name,
                "scientific": match.scientific_name,
                "detail": match.matched_name or ("" if match.rank == "species" else match.rank),
                "status": _status_text(match.checklist_status, checklist is not None),
                "seen": match.seen,
            }
            for match in self._matches
        ])  # fmt: skip
        self.matchesChanged.emit()

    @Slot(int, result=int)
    def chooseSpecies(self, index: int) -> int:
        """Add (or reuse) the row for a suggestion, with the counts typed after the species
        ("mall 12", "amro a3 b1"); without counts the active slot is ticked. Returns the row."""
        session = self._session
        if session is None or not 0 <= index < len(self._matches):
            return -1
        match = self._matches[index]
        taxon_id = match.taxon_id
        if self._combine and self._earlier_parts:
            parts = sorted({*self._earlier_parts, taxon_id})
            if len(parts) > 1:
                taxon_id = self._combine.join(parts)
        row, _ = session.add_species(session.display_taxonomy_id, taxon_id)
        counts = self._query_counts or {None: ""}
        for letter, count in counts.items():
            session.set_count(row, letter or self._active, count)
        self._matches = []
        self._space_records = False
        self.matches_model.reset([])
        self.matchesChanged.emit()
        self._touch()
        return row

    @Slot(str, result=bool)
    def isCountText(self, text: str) -> bool:
        """Whether ``text`` is counts being typed after a species recorded with Space: "12",
        "~30", "a3 b1", or a location letter about to get one ("a3 b")."""
        words = text.split()
        if not words:
            return False
        *complete, last = words
        if not all(COUNT_TOKEN.fullmatch(word) for word in complete):
            return False
        return bool(COUNT_TOKEN.fullmatch(last)) or (
            len(last) == 1 and last.upper() in self._letters()
        )  # fmt: skip

    def _letters(self) -> list[str]:
        return [] if self._session is None else list(self._session.letters())

    @Slot(int, str, result=bool)
    def applyCounts(self, row: int, text: str) -> bool:
        """Counts typed after a species recorded with Space ("12", "a3 b1"): set them on the
        row (a bare count goes to the active location)."""
        session = self._session
        if session is None or not 0 <= row < len(session.rows):
            return False
        changed = False
        for word in text.split():
            match = COUNT_TOKEN.fullmatch(word)
            if match is None:
                continue
            slot = match.group("slot")
            letter = slot.upper() if slot else self._active
            if letter in session.letters():
                changed |= session.set_count(row, letter, match.group("count").lower())
        if changed:
            self._touch()
        return changed

    @Slot(int, result=str)
    def rowName(self, row: int) -> str:
        session = self._session
        if session is None or not 0 <= row < len(session.rows):
            return ""
        return self._row_names(row)[0]

    @Slot(int, str, str, result=bool)
    def setCount(self, row: int, letter: str, text: str) -> bool:
        if self._session is None or not 0 <= row < len(self._session.rows):
            return False
        ok = self._session.set_count(row, letter, text)
        if ok:
            self._touch()
        return ok

    @Slot(int, str)
    def untick(self, row: int, letter: str) -> None:
        if self._session is not None and 0 <= row < len(self._session.rows):
            self._session.untick(row, letter)
            self._touch()

    @Slot(int, str, str)
    def toggleFlag(self, row: int, letter: str, flag: str) -> None:
        if self._session is None or flag not in FLAGS or not 0 <= row < len(self._session.rows):
            return
        sighting = self._session.rows[row].seen.get(letter)
        if sighting is None:
            return
        setattr(sighting, flag, not getattr(sighting, flag))
        self._touch()

    @Slot(int, str, str)
    def setNotes(self, row: int, letter: str, text: str) -> None:
        if self._session is None or not 0 <= row < len(self._session.rows):
            return
        sighting = self._session.rows[row].seen.get(letter)
        if sighting is not None:
            sighting.notes = text
            self._touch()

    @Slot(int)
    def removeRow(self, row: int) -> None:
        if self._session is not None and 0 <= row < len(self._session.rows):
            self._session.remove_row(row)
            self._touch()

    # ------------------------------------------------------------ the list

    @Property(bool, notify=changed)
    def showRarities(self) -> bool:
        return self._entry is not None and self._entry.show_rarities

    @Slot(bool)
    def setShowRarities(self, show: bool) -> None:
        if self._entry is not None and self._entry.set_show_rarities(show):
            self._refresh()

    @Property(bool, notify=matchesChanged)
    def spaceRecords(self) -> bool:
        """Whether Space in the species field records the first suggestion: the text is one
        word naming it outright: its banding code ("mall", "bbwd"), eBird code or whole name
        ("osprey"). Anything else ("rock", "black") lets Space continue the name."""
        return self._space_records

    def _row_of(self, index: int, create: bool) -> int:
        """The session row for list entry ``index`` (added, unticked, if ``create``)."""
        session = self._session
        rows = [] if self._entry is None else self._entry.list_rows()
        if session is None or not 0 <= index < len(rows):
            return -1
        entry = rows[index]
        if entry.row >= 0 or not create:
            return entry.row
        row, _ = session.add_species(session.display_taxonomy_id, entry.taxon)
        return row

    @Slot(int)
    def toggleTick(self, index: int) -> None:
        """Space on a list entry: tick it at the active location, or untick it."""
        session = self._session
        if session is None:
            return
        row = self._row_of(index, create=True)
        if row < 0:
            return
        if self._active in session.rows[row].seen:
            session.untick(row, self._active)
        else:
            session.set_count(row, self._active, "")
        self._touch()

    @Slot(int, str, str, result=bool)
    def setEntryCount(self, index: int, letter: str, text: str) -> bool:
        """A count typed on a list entry (ticking it)."""
        session = self._session
        if session is None:
            return False
        valid, _ = parse_count(text)
        if not valid:
            return False
        row = self._row_of(index, create=True)
        if row < 0 or not session.set_count(row, letter, text):
            return False
        self._touch()
        return True

    @Slot(int, result=int)
    def detailsRow(self, index: int) -> int:
        """The session row to show details for (ticked at the active location first)."""
        session = self._session
        row = self._row_of(index, create=True)
        if session is None or row < 0:
            return -1
        if self._active not in session.rows[row].seen:
            session.set_count(row, self._active, "")
            self._touch()
        return row

    @Slot(int, result=int)
    def indexOfRow(self, row: int) -> int:
        """The list entry showing session row ``row`` (-1 if none)."""
        rows = [] if self._entry is None else self._entry.list_rows()
        return next((i for i, entry in enumerate(rows) if entry.row == row), -1)

    def taxa_name(self, taxon_id: str) -> str:
        """Tests: a row's common name."""
        taxa = self._app.browse_taxa
        return "" if taxa is None else taxa.names(taxon_id)[0]

    @Slot(str, result=int)
    def indexOfKey(self, key: str) -> int:
        """The list entry with ``key`` ("<taxonomy>:<taxon>"), or -1."""
        rows = [] if self._entry is None else self._entry.list_rows()
        return next((i for i, entry in enumerate(rows) if entry.key == key), -1)

    @Slot(int, str, result="QVariantMap")
    def sightingDetails(self, row: int, letter: str) -> dict[str, Any]:
        session = self._session
        if session is None or not 0 <= row < len(session.rows):
            return {}
        sighting = session.rows[row].seen.get(letter)
        if sighting is None:
            return {}
        name, _scientific = self._row_names(row)
        entry_row = session.rows[row]
        taxa = self._app.browse_taxa
        choices: list[str] = []
        if taxa is not None and entry_row.taxonomy_id == taxa.display.id:
            choices = taxa.subspecies_choices(entry_row.taxon_id)
        known = {o.xml_id: o for o in self._observers()}
        return {
            "observers": [{"xmlId": xml_id, "label": known[xml_id].label}
                          for xml_id in session.bird_observers(sighting) if xml_id in known],
            "name": name, "count": count_text(sighting), "status": sighting.status,
            "breeding": sighting.breeding, "notes": sighting.notes,
            **{flag: getattr(sighting, flag) for flag in FLAGS},
            "subspeciesIds": choices,
            "subspeciesLabels": [taxa.subspecies_label(c) for c in choices] if taxa else [],
            "subspecies": choices.index(entry_row.taxon_id) if choices else -1,
        }  # fmt: skip

    @Slot(int, str, str, result=int)
    def chooseSubspecies(self, row: int, letter: str, taxon_id: str) -> int:
        """Make the bird at ``letter`` one of its subspecies or groups (or its species
        again), keeping its details: Scythebill's subspecies column. Returns the row it is
        now, or -1 if that taxon is already ticked there."""
        session = self._session
        taxa = self._app.browse_taxa
        if session is None or taxa is None or not 0 <= row < len(session.rows):
            return -1
        moved = session.choose_subspecies(row, letter, taxon_id, taxa)
        if moved is None:
            name, _ = taxa.names(taxon_id)
            self._app.message.emit(f"{name} is already ticked at location {letter}")
            return -1
        self._touch()
        return moved

    def _other_names(self, taxonomy_id: str, taxon_id: str) -> tuple[str, str]:
        other = self._app.taxa_for_row(taxonomy_id)
        return (taxon_id, "") if other is None else other.names(taxon_id)

    def _row_names(self, row: int) -> tuple[str, str]:
        session = self._session
        taxa = self._app.browse_taxa
        assert session is not None
        entry = session.rows[row]
        if taxa is None or entry.taxonomy_id != taxa.display.id:
            return self._other_names(entry.taxonomy_id, entry.taxon_id)
        return taxa.names(entry.taxon_id)

    @Slot(int, str, str)
    def setStatus(self, row: int, letter: str, status: str) -> None:
        sighting = self._sighting(row, letter)
        if sighting is not None and status in SIGHTING_STATUSES:
            sighting.status = status
            self._touch()

    @Slot(int, str, str)
    def setBreeding(self, row: int, letter: str, code: str) -> None:
        sighting = self._sighting(row, letter)
        if sighting is not None and code in BREEDING_CODES:
            sighting.breeding = code
            self._touch()

    def _sighting(self, row: int, letter: str) -> SlotSighting | None:
        session = self._session
        if session is None or not 0 <= row < len(session.rows):
            return None
        return session.rows[row].seen.get(letter)

    @Property("QStringList", constant=True)
    def statuses(self) -> list[str]:
        return list(SIGHTING_STATUSES)

    @Property("QStringList", constant=True)
    def statusLabels(self) -> list[str]:
        from pipit.ui.backend.species_backend import STATUS_LABELS  # noqa: PLC0415

        return [STATUS_LABELS.get(status, status) for status in SIGHTING_STATUSES]

    @Property("QStringList", constant=True)
    def breedingCodes(self) -> list[str]:
        return list(BREEDING_CODES)

    # ------------------------------------------------------------ finish

    @Property("QStringList", notify=changed)
    def problems(self) -> list[str]:
        return [] if self._entry is None else self._entry.problems()

    @Property(bool, notify=changed)
    def canSave(self) -> bool:
        return self._entry is not None and self._entry.can_save() and not self._app.readOnly

    @Property(str, notify=changed)
    def summary(self) -> str:
        return "" if self._entry is None else self._entry.summary()

    @Slot(result=bool)
    def finish(self) -> bool:
        if self._entry is None:
            return False
        outcome = self._entry.finish()
        if not outcome.ok:
            if outcome.message:
                self._app.message.emit(outcome.message)
            return False
        if outcome.remember_protocol is not None:
            self._app.update_settings(entry_timed_protocol=outcome.remember_protocol.type_id)
        self._app.clear_draft()
        self._app.changed()
        self._app.message.emit(outcome.message)
        self.saved.emit(outcome.message)
        self._refresh()
        return True

    @Slot()
    def discard(self) -> None:
        """Throw away the entry in progress (nothing recorded changes): a blank one for
        today."""
        if self._entry is not None:
            self._entry.discard()
            self._app.clear_draft()
            self._refresh()

    # ------------------------------------------------------------ models

    def _refresh(self) -> None:
        """Copy the entry's rows into the models."""
        entry = self._entry
        if entry is None:
            self.slots_model.reset([])
            self.list_model.reset([])
            self.tally_model.reset([])
            self.changed.emit()
            return
        self.slots_model.reset([{
            "letter": slot.letter, "label": slot.label, "hasLocation": slot.has_location,
            "protocol": slot.protocol.type_id, "protocolLabel": slot.protocol.label,
            "protocolChoices": [{"id": kind.type_id, "text": f"{kind.label} ({key})"}
                                for key, kind in slot.protocol_choices],
            "startTime": slot.start_time, "duration": slot.duration,
            "distance": slot.distance, "area": slot.area, "party": slot.party,
            "complete": slot.complete, "comments": slot.comments,
            "speciesCount": slot.species_count, "needs": builtins.list(slot.needs),
            "hides": builtins.list(slot.hides), "active": slot.active, "editing": slot.editing,
        } for slot in entry.slot_rows()])  # fmt: skip
        self.list_model.reset([{
            "key": row.key, "row": row.row, "name": row.name, "scientific": row.scientific,
            "counts": builtins.list(row.counts), "details": builtins.list(row.details),
            "badges": builtins.list(row.badges), "notes": row.notes, "ticked": row.ticked,
        } for row in entry.list_rows()])  # fmt: skip
        self.tally_model.reset([{"key": line.key, "name": line.name, "counts": line.counts}
                                for line in entry.tally()])  # fmt: skip
        self.changed.emit()

    @Property(QObject, constant=True)
    def list(self) -> DictListModel:
        return self.list_model

    @Property(QObject, constant=True)
    def tally(self) -> DictListModel:
        return self.tally_model

    @Property(QObject, constant=True)
    def slots(self) -> DictListModel:
        return self.slots_model

    @Property(QObject, constant=True)
    def whoChoices(self) -> DictListModel:
        return self.who_model

    # ------------------------------------------------------------ Who

    def _observers(self) -> builtins.list[Observer]:
        database = self._app.database
        return [] if database is None else observers(database.connection)

    @Property(bool, notify=changed)
    def hasObservers(self) -> bool:
        """The list has observers: the Who field shows."""
        database = self._app.database
        return (
            database is not None
            and database.connection.execute("SELECT 1 FROM users").fetchone() is not None
        )

    @Property("QVariantList", notify=changed)
    def who(self) -> builtins.list[dict[str, str]]:
        """Who saw the birds: each new sighting is theirs."""
        session = self._session
        if session is None:
            return []
        known = {o.xml_id: o for o in self._observers()}
        return [{"xmlId": xml_id, "label": known[xml_id].label}
                for xml_id in session.observers if xml_id in known]  # fmt: skip

    @Slot(str)
    def findWho(self, query: str) -> None:
        """Observers not in Who whose name or abbreviation matches."""
        session = self._session
        found = self._matching(query, set() if session is None else set(session.observers))
        self._who_choices = [o.xml_id for o in found]
        self.who_model.replace_all(observer_choices(found))

    def _matching(self, query: str, chosen: set[str]) -> builtins.list[Observer]:
        return matching_observers(self._observers(), query, chosen)

    @Slot(int)
    def addWho(self, index: int) -> None:
        session = self._session
        database = self._app.database
        if session is None or database is None or not 0 <= index < len(self._who_choices):
            return
        session.observers = in_chip_order(
            database.connection, [*session.observers, self._who_choices[index]]
        )
        self._touch()

    # ------------------------------------------------------------ one bird's observers

    @Property(QObject, constant=True)
    def birdWhoChoices(self) -> DictListModel:
        return self.bird_who_model

    @Slot(int, str, str)
    def findBirdObserver(self, row: int, letter: str, query: str) -> None:
        """Observers this bird doesn't have whose name or abbreviation matches."""
        session = self._session
        sighting = self._sighting(row, letter)
        own = set() if session is None or sighting is None else set(
            session.bird_observers(sighting))  # fmt: skip
        found = self._matching(query, own)
        self._bird_who_choices = [o.xml_id for o in found]
        self.bird_who_model.replace_all(observer_choices(found))

    @Slot(int, str, int)
    def addBirdObserver(self, row: int, letter: str, index: int) -> None:
        if 0 <= index < len(self._bird_who_choices):
            self._set_bird_observers(row, letter, add=self._bird_who_choices[index])

    @Slot(int, str, str)
    def removeBirdObserver(self, row: int, letter: str, xml_id: str) -> None:
        self._set_bird_observers(row, letter, remove=xml_id)

    def _set_bird_observers(self, row: int, letter: str, *, add: str = "",
                            remove: str = "") -> None:  # fmt: skip
        """One bird's observers changed in its details: kept in chip order
        (``SightingInfoPanel``'s chips)."""
        session = self._session
        database = self._app.database
        sighting = self._sighting(row, letter)
        if session is None or database is None or sighting is None:
            return
        wanted = [o for o in session.bird_observers(sighting) if o != remove]
        if add:
            wanted.append(add)
        if session.set_bird_observers(row, letter, in_chip_order(database.connection, wanted)):
            self._touch()

    @Slot(str)
    def removeWho(self, xml_id: str) -> None:
        session = self._session
        if session is None or xml_id not in session.observers:
            return
        session.observers = [o for o in session.observers if o != xml_id]
        self._touch()

    @Property(QObject, constant=True)
    def matches(self) -> DictListModel:
        return self.matches_model

    @Property(QObject, constant=True)
    def places(self) -> DictListModel:
        return self.places_model

    @property
    def session(self) -> EntrySession | None:
        return self._session


def _status_text(status: str | None, has_checklist: bool) -> str:
    if not has_checklist:
        return ""
    if status is None:
        return "not on checklist"
    return {"": "", "rarity-from-introduced": "rarity"}.get(status, status)
