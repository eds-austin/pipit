"""Editing a place's own checklist (Scythebill's ``EditChecklistPanel``) for QML: open it,
change statuses, add and remove species, then save (one undo step, written as Scythebill
writes it) or delete it. Nothing is stored until Save.

A new checklist starts empty, from your sightings there (Scythebill's Create checklist,
``CreateChecklistPanel.yourSightings``), from text you paste (``ChecklistFromText``), or from
the species eBird lists there (``checklist_from_ebird``): the editor opens with them, still
to be saved.
"""

from __future__ import annotations

import logging
import sqlite3

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.checklist_sources import ChecklistFromText, checklist_from_ebird
from pipit.browse.checklists import (
    ChecklistRow,
    add_species,
    checklist_from_sightings,
    checklist_rows,
    with_status,
)
from pipit.domain.locations import location_code
from pipit.entry.taxa import Match
from pipit.storage import checklist_ops
from pipit.storage.checklist_ops import ChecklistEntry
from pipit.storage.repository import load_locations
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.list_model import DictListModel
from pipit_taxonomy.taxa.model import TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

log = logging.getLogger(__name__)


def _species(count: int) -> str:
    return "1 species" if count == 1 else f"{count} species"


#: The status menu, in Scythebill's order and words (``STATUS_INDICES``).
STATUS_CHOICES: tuple[tuple[str | None, str], ...] = (
    (None, "Regular"), ("introduced", "Introduced"), ("provisionally-introduced",
    "Provisionally introduced"),
    ("escaped", "Not established"), ("rarity", "Rarity"),
    ("rarity-from-introduced", "Rarity, from introduced pop."), ("endemic", "Endemic"),
    ("extinct", "Extinct"),
)  # fmt: skip
_INDEX = {status: index for index, (status, _label) in enumerate(STATUS_CHOICES)}


class ChecklistBackend(QObject):
    changed = Signal()  # rows, dirty state, or the open place
    matchesChanged = Signal()
    textChanged = Signal()  # the text search's state
    ebirdFinished = Signal(bool, str)  # whether the editor opened; why not

    def __init__(self, app: AppController) -> None:
        super().__init__()
        self._app = app
        self._place: str | None = None
        self._place_name = ""
        self._exists = False
        self._rows: list[ChecklistRow] = []
        self._original: list[ChecklistRow] = []
        self._matches: list[Match] = []
        self._from_sightings: tuple[str, list[ChecklistEntry]] | None = None  # place, entries
        self._text: ChecklistFromText | None = None
        self._text_message = ""
        self._ebird_waiting = False
        self.rows_model = DictListModel(["common", "scientific", "status", "statusIndex"])
        self.matches_model = DictListModel(["name", "scientific", "onList"])
        app.listChanged.connect(self.close)
        app.dataChanged.connect(self._forget_sightings)

    @property
    def _connection(self) -> sqlite3.Connection | None:
        database = self._app.database
        return None if database is None else database.connection

    # ------------------------------------------------------------ open and close

    def _sightings_entries(self, xml_id: str) -> list[ChecklistEntry]:
        """The checklist your sightings in ``xml_id`` make (in eBird/Clements, to subspecies,
        as Scythebill asks), kept until the list changes."""
        cached = self._from_sightings
        if cached is not None and cached[0] == xml_id:
            return cached[1]
        session = self._app.list_session
        clements = self._app.taxa.get("clements")
        entries: list[ChecklistEntry] = []
        if session is not None and clements is not None:
            context = session.context(clements.display, TaxonType.SUBSPECIES)
            entries = checklist_from_sightings(context, xml_id)
        self._from_sightings = (xml_id, entries)
        return entries

    @Slot()
    def _forget_sightings(self) -> None:
        self._from_sightings = None

    @Slot(str, result=int)
    def sightingsCount(self, xml_id: str) -> int:
        """How many species (and sp.) a checklist from your sightings in ``xml_id`` starts
        with."""
        return len(self._sightings_entries(xml_id))

    @Slot(str, str, result=bool)
    def open(self, xml_id: str, place_name: str) -> bool:
        """Start editing ``xml_id``'s checklist (a new, empty one if it has none)."""
        return self._open(xml_id, place_name, None)

    @Slot(str, str, result=bool)
    def openFromSightings(self, xml_id: str, place_name: str) -> bool:
        """Start a new checklist for ``xml_id`` from your sightings there: unsaved until
        Save."""
        return self._open(xml_id, place_name, self._sightings_entries(xml_id))

    # ------------------------------------------------------------ from text

    @Slot(str, result=bool)
    def startText(self, xml_id: str) -> bool:
        """Start finding species in text for ``xml_id``'s new checklist
        (``CreateChecklistFromTextPanel``)."""
        session = self._app.list_session
        taxa = self._app.entry_taxa
        checklists = None if session is None else session.checklists()
        if taxa is None or checklists is None:
            return False

        def store(row_id: str) -> SightingTaxon | None:
            stored = taxa.stored(row_id)
            return None if stored is None else stored.taxon

        self._text = ChecklistFromText(taxa.display, taxa.base, checklists, xml_id, store)
        self._text_message = ""
        self.textChanged.emit()
        return True

    @Slot()
    def textEdited(self) -> None:
        """New text was typed or pasted: the next search is for exact names again."""
        if self._text is not None and self._text.trying_harder:
            self._text.text_changed()
            self.textChanged.emit()

    @Slot(str, result=str)
    def findInText(self, text: str) -> str:
        """One "Find species": the text left; the message says what was found."""
        session = self._text
        if session is None:
            return text
        found, new, remaining = session.find(text)
        total = len(session.found)
        if found == 0:
            self._text_message = "Nothing found." if total == 0 else (
                f"Nothing new. Still {_species(total)} in all."
            )  # fmt: skip
        elif found == new:
            self._text_message = (
                f"Found {_species(found)}. What's left in the text wasn't recognized."
                if total == new else f"Found {_species(found)}. Now {total} in all."
            )  # fmt: skip
        else:
            self._text_message = f"Found {_species(found)} ({new} new). {total} in all."
        self.textChanged.emit()
        return remaining

    @Property(int, notify=textChanged)
    def textFound(self) -> int:
        return 0 if self._text is None else len(self._text.found)

    @Property(bool, notify=textChanged)
    def textTryingHarder(self) -> bool:
        return self._text is not None and self._text.trying_harder

    @Property(str, notify=textChanged)
    def textMessage(self) -> str:
        return self._text_message

    @Property(bool, notify=textChanged)
    def textLimited(self) -> bool:
        """Whether only the species of a checklist above are looked for."""
        return self._text is not None and self._text.checklist is not None

    @Slot(str, str, result=bool)
    def openFromText(self, xml_id: str, place_name: str) -> bool:
        """Open the editor with the species found (Create a checklist): unsaved until Save."""
        session = self._text
        if session is None or not session.found:
            return False
        self._text = None
        return self._open(xml_id, place_name, session.entries())

    # ------------------------------------------------------------ from eBird

    def _ebird_region(self, xml_id: str) -> tuple[str, bool] | None:
        """The place's eBird hotspot ID, else its eBird code (``Locations.getLocationCode``),
        and whether it is a hotspot."""
        connection = self._connection
        if connection is None:
            return None
        pending = list(load_locations(connection))
        while pending:
            location = pending.pop()
            if location.id == xml_id:
                if location.ebird_hotspot_id:
                    return location.ebird_hotspot_id, True
                code = location_code(location)
                return None if code is None else (code, False)
            pending.extend(location.children)
        return None

    @Slot(str, result=str)
    def ebirdRegion(self, xml_id: str) -> str:
        """What eBird is asked about for ``xml_id`` (a hotspot ID or an eBird code), or ""
        if it has neither (Scythebill offers eBird only then)."""
        found = self._ebird_region(xml_id)
        return "" if found is None else found[0]

    @Property(bool, notify=textChanged)
    def ebirdWaiting(self) -> bool:
        return self._ebird_waiting

    @Slot(str, str)
    def startFromEBird(self, xml_id: str, place_name: str) -> None:
        """Ask eBird for the place's species; the editor opens with them (``ebirdFinished``)."""
        found = self._ebird_region(xml_id)
        if found is None or self._ebird_waiting:
            return
        region, hotspot = found
        lookup = self._app.hotspots
        if not lookup.enabled:
            self.ebirdFinished.emit(
                False, "Turn on eBird in Settings to use eBird's species lists."
            )
            return
        self._ebird_waiting = True
        self.textChanged.emit()

        def done(codes: list[str] | None, why: str) -> None:
            self._ebird_waiting = False
            self.textChanged.emit()
            session = self._app.list_session
            clements = self._app.taxa.get("clements")
            checklists = None if session is None else session.checklists()
            if codes is None or clements is None or checklists is None:
                self.ebirdFinished.emit(False, why or "No list is open.")
                return
            entries = checklist_from_ebird(clements.base, checklists, xml_id, codes,
                                           hotspot=hotspot)  # fmt: skip
            if not entries:
                self.ebirdFinished.emit(False, f"eBird lists no species for {place_name} "
                                               "that its region's checklist has.")  # fmt: skip
                return
            self.ebirdFinished.emit(self._open(xml_id, place_name, entries), "")

        lookup.species_list(region, done)

    # ------------------------------------------------------------ the editor

    def _open(self, xml_id: str, place_name: str, entries: list[ChecklistEntry] | None) -> bool:
        """Open the editor on ``xml_id``'s checklist, or, if it has none and ``entries`` are
        given, on a new one with them."""
        connection = self._connection
        taxa = self._app.entry_taxa
        if connection is None or taxa is None:
            return False
        self._place = xml_id
        self._place_name = place_name
        self._exists = checklist_ops.has_checklist(connection, xml_id)
        stored = checklist_rows(taxa, checklist_ops.read_checklist(connection, xml_id))
        self._original = list(stored)
        self._rows = (
            checklist_rows(taxa, entries) if entries is not None and not self._exists else stored
        )
        self._matches = []
        self.matches_model.replace_all([])
        self._publish(reset=True)
        return True

    @Slot()
    def close(self) -> None:
        self._place = None
        self._from_sightings = None
        self._rows = self._original = []
        self._publish(reset=True)

    def _publish(self, reset: bool = False) -> None:
        rows = [
            {"common": row.common, "scientific": row.scientific,
             "status": STATUS_CHOICES[_INDEX.get(row.status, 0)][1] if row.status else "",
             "statusIndex": _INDEX.get(row.status, 0)}
            for row in self._rows
        ]  # fmt: skip
        if reset:
            self.rows_model.replace_all(rows)
        else:
            self.rows_model.reset(rows)
        self.changed.emit()

    @Property(bool, notify=changed)
    def isOpen(self) -> bool:
        return self._place is not None

    @Property(str, notify=changed)
    def placeName(self) -> str:
        return self._place_name

    @Property(bool, notify=changed)
    def exists(self) -> bool:
        """The place already has a checklist of its own (Delete is offered)."""
        return self._exists

    @Property(bool, notify=changed)
    def dirty(self) -> bool:
        return [row.entry for row in self._rows] != [row.entry for row in self._original]

    @Property(int, notify=changed)
    def count(self) -> int:
        return len(self._rows)

    @Property("QStringList", constant=True)
    def statusLabels(self) -> list[str]:
        return [label for _status, label in STATUS_CHOICES]

    # ------------------------------------------------------------ edits

    @Slot(int, int)
    def setStatus(self, row: int, status_index: int) -> None:
        if 0 <= row < len(self._rows) and 0 <= status_index < len(STATUS_CHOICES):
            self._rows[row] = with_status(self._rows[row], STATUS_CHOICES[status_index][0])
            self._publish()

    @Slot(int)
    def removeRow(self, row: int) -> None:
        if 0 <= row < len(self._rows):
            del self._rows[row]
            self._publish()

    @Slot(str)
    def searchSpecies(self, text: str) -> None:
        taxa = self._app.entry_taxa
        context = self._app.context
        if taxa is None or not text.strip():
            self._matches = []
        else:
            # Ranked as Scythebill's editor does: by the built-in checklists above the place.
            scores = None if context is None or self._place is None else (
                context.editor_scores(self._place, taxa.display))  # fmt: skip
            self._matches = taxa.search(text, limit=20, scores=scores, mix=False)
        on_list = {row.row_id for row in self._rows}
        self.matches_model.replace_all([
            {"name": match.common_name, "scientific": match.scientific_name,
             "onList": match.taxon_id in on_list}
            for match in self._matches
        ])  # fmt: skip
        self.matchesChanged.emit()

    @Slot(int, result=int)
    def addMatch(self, index: int) -> int:
        """Add a search match (as Regular); returns its row (an existing one if it was
        already on the list), or -1."""
        taxa = self._app.entry_taxa
        if taxa is None or not 0 <= index < len(self._matches):
            return -1
        try:
            self._rows, row = add_species(taxa, self._rows, self._matches[index].taxon_id)
        except ValueError as error:
            self._app.message.emit(str(error))
            return -1
        self._publish(reset=True)
        return row

    # ------------------------------------------------------------ save and delete

    @Slot(result=bool)
    def save(self) -> bool:
        place = self._place
        if place is None:
            return False
        if not self._rows:
            self._app.message.emit("A checklist needs at least one species (or delete it).")
            return False
        entries = [row.entry for row in self._rows]
        done = (
            self._app.edits.apply(
                f"Save checklist of {self._place_name}",
                lambda c: checklist_ops.save_checklist(c, place, entries),
            )
            is not None
        )
        if done:
            self.close()
        return done

    @Slot(result=bool)
    def deleteChecklist(self) -> bool:
        place = self._place
        if place is None or not self._exists:
            return False
        done = (
            self._app.edits.apply(
                f"Delete checklist of {self._place_name}",
                lambda c: checklist_ops.delete_checklist(c, place),
            )
            is not None
        )
        if done:
            self.close()
        return done

    # ------------------------------------------------------------ models

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Property(QObject, constant=True)
    def matches(self) -> DictListModel:
        return self.matches_model
