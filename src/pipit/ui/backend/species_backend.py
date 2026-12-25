"""The Species screen for QML: the taxonomy as a list (families as headings), the sightings
of the chosen entry, and the chosen sighting's details, which can be edited or deleted
(each one undo step). A sighting's visit opens in Enter sightings for anything more.

The roll-up of the whole list is rebuilt after every change (about 0.15 s for 24,000
sightings); the taxonomy rows after a filter change (under 50 ms for all 11,000 species).
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.locations import SpeciesRollup, SpeciesSeen, species_at
from pipit.browse.species import SightingRow, TaxonRow, sightings_of, taxonomy_rows
from pipit.special.checklist_status import stored_taxon
from pipit.storage.move_sightings import paste_onto_species
from pipit.ui.backend import sighting_editing as editing
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.list_edit import READ_ONLY
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.sighting_cut import pasted_text, sightings_text
from pipit_taxonomy.taxa.model import TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _SpeciesPaste:
    """Pasting the cut onto a species: its name, how a sighting of it is stored, the cut
    sightings already of it, those that would change, and their species (rollup keys)."""

    name: str
    taxon: SightingTaxon
    taxonomy_id: str | None
    already: frozenset[int]
    moving: list[int]
    species: frozenset[str]


class SpeciesBackend(QObject):
    listChanged = Signal()  # the taxonomy rows
    selectionChanged = Signal()
    sightingChanged = Signal()
    filterChanged = Signal()

    def __init__(self, app: AppController) -> None:
        super().__init__()
        self._app = app
        self._seen: dict[str, SpeciesSeen] = {}
        self._rows: list[TaxonRow] = []
        self._only_seen = True
        self._filter = ""
        self._selected: str | None = None
        self._sightings: list[SightingRow] = []
        self._sighting: int | None = None
        self._details: dict[str, Any] = {}
        self.taxa_model = DictListModel(
            ["key", "heading", "common", "scientific", "sightings", "first", "last",
             "isSpecies"]
        )  # fmt: skip
        self.sightings_model = DictListModel(editing.LIST_ROLES)
        app.listChanged.connect(self._reload)
        app.dataChanged.connect(self._reload)
        app.taxaReadyChanged.connect(self._reload)
        self._reload()

    @property
    def _connection(self) -> sqlite3.Connection | None:
        database = self._app.database
        return None if database is None else database.connection

    # ------------------------------------------------------------ the taxonomy list

    @Slot()
    def _reload(self) -> None:
        connection = self._connection
        taxa = self._app.browse_taxa
        if connection is None or taxa is None:
            self._seen = {}
        else:
            entries = species_at(
                connection, taxa, None, SpeciesRollup(taxa), taxonomy_id=self._app.browse_extended
            )
            self._seen = {entry.key: entry for entry in entries}
        self._rebuild()
        selected = self._selected
        if selected is None or not any(row.key == selected for row in self._rows):
            selected = next((row.key for row in self._rows if not row.heading), None)
        self._selected = None  # refresh the panes
        self._select(selected, keep_sighting=True)

    def _rebuild(self) -> None:
        taxa = self._app.browse_taxa
        self._rows = (
            [] if taxa is None
            else taxonomy_rows(taxa, self._seen.values(), only_seen=self._only_seen,
                               query=self._filter)
        )  # fmt: skip
        self.taxa_model.replace_all([
            {"key": row.key, "heading": row.heading, "common": row.common,
             "scientific": row.scientific, "sightings": row.sightings,
             "first": row.first_text, "last": row.last_text, "isSpecies": row.is_species}
            for row in self._rows
        ])  # fmt: skip
        self.listChanged.emit()
        self.selectionChanged.emit()

    @Property(int, notify=listChanged)
    def speciesSeen(self) -> int:
        """Species of the display taxonomy with at least one sighting (any status)."""
        return sum(1 for key, entry in self._seen.items()
                   if entry.is_species and not key.startswith("ext:"))  # fmt: skip

    @Property(bool, notify=filterChanged)
    def onlySeen(self) -> bool:
        return self._only_seen

    @Slot(bool)
    def setOnlySeen(self, only: bool) -> None:
        if only != self._only_seen:
            self._only_seen = only
            self.filterChanged.emit()
            self._rebuild()
            self._keep_selection_visible()

    @Property(str, notify=filterChanged)
    def filterText(self) -> str:
        return self._filter

    @Slot(str)
    def setFilter(self, text: str) -> None:
        self._filter = text.strip()
        self.filterChanged.emit()
        self._rebuild()
        self._keep_selection_visible()

    def _keep_selection_visible(self) -> None:
        taxa = self._app.browse_taxa
        coded = frozenset() if taxa is None or not self._filter else (
            taxa.banding_species(self._filter)
        )  # fmt: skip
        first_coded = next((row.key for row in self._rows if row.key in coded), None)
        if first_coded is not None:  # a banding code: its species, listed first
            self._select(first_coded)
            return
        if self._selected is not None and any(row.key == self._selected for row in self._rows):
            return
        self._select(next((row.key for row in self._rows if not row.heading), None))

    # ------------------------------------------------------------ choosing an entry

    @Property(int, notify=selectionChanged)
    def currentIndex(self) -> int:
        for index, row in enumerate(self._rows):
            if row.key == self._selected and not row.heading:
                return index
        return -1

    @Slot(int, int)
    def selectIndex(self, index: int, step: int) -> None:
        """Choose the row at ``index``; headings are skipped in the direction of ``step``."""
        if not self._rows:
            return
        index = max(0, min(index, len(self._rows) - 1))
        direction = 1 if step >= 0 else -1
        while 0 <= index < len(self._rows) and self._rows[index].heading:
            index += direction
        if not 0 <= index < len(self._rows):  # ran off an end: search back the other way
            index = max(0, min(index, len(self._rows) - 1))
            while 0 <= index < len(self._rows) and self._rows[index].heading:
                index -= direction
        if 0 <= index < len(self._rows):
            self._select(self._rows[index].key)

    @Slot(str)
    def select(self, key: str) -> None:
        self._select(key)

    def _select(self, key: str | None, keep_sighting: bool = False) -> None:
        if key == self._selected:
            return
        previous_sighting = self._sighting
        self._selected = key
        connection = self._connection
        taxa = self._app.browse_taxa
        entry = None if key is None else self._seen.get(key)
        if connection is None or taxa is None or entry is None:
            self._sightings = []
        else:
            self._sightings = sightings_of(connection, taxa, entry)
        self.sightings_model.replace_all([editing.list_row(row) for row in self._sightings])
        self.selectionChanged.emit()
        ids = [row.sighting_id for row in self._sightings]
        if keep_sighting and previous_sighting in ids:
            self._select_sighting(previous_sighting)
        else:
            self._select_sighting(ids[0] if ids else None)

    @Property("QVariantMap", notify=selectionChanged)
    def entry(self) -> dict[str, Any]:
        taxa = self._app.browse_taxa
        if self._selected is None or taxa is None:
            return {}
        seen = self._seen.get(self._selected)
        if seen is not None:
            return {"key": seen.key, "common": seen.common, "scientific": seen.scientific,
                    "sightings": seen.sightings, "first": seen.first_text,
                    "last": seen.last_text, "places": len(seen.places)}  # fmt: skip
        common, scientific = taxa.names(self._selected)
        return {"key": self._selected, "common": common, "scientific": scientific,
                "sightings": 0, "first": "", "last": "", "places": 0}  # fmt: skip

    # ------------------------------------------------------------ one sighting

    @Slot(int)
    def selectSighting(self, sighting_id: int) -> None:
        self._select_sighting(sighting_id)

    @Slot(int)
    def selectSightingIndex(self, index: int) -> None:
        if self._sightings:
            index = max(0, min(index, len(self._sightings) - 1))
            self._select_sighting(self._sightings[index].sighting_id)

    @Property(int, notify=sightingChanged)
    def sightingIndex(self) -> int:
        for index, row in enumerate(self._sightings):
            if row.sighting_id == self._sighting:
                return index
        return -1

    def show_sighting(self, sighting_id: int, taxonomy_id: str | None) -> bool:
        """Choose a sighting and its species, browsing the taxonomy it's in (None: the birds)
        and clearing a filter that hides it. False if it can't be listed."""
        if self._app.browse_extended != taxonomy_id:
            self._app.setBrowseTaxonomy(taxonomy_id or self._app.settings.display_taxonomy)
        key = next(
            (key for key, entry in self._seen.items() if sighting_id in entry.sighting_ids), None
        )
        if key is None:
            return False
        if self._filter and not self._listed(key):
            self.setFilter("")
        if not self._listed(key):
            return False
        self._select(key)
        self._select_sighting(sighting_id)
        return True

    def _listed(self, key: str) -> bool:
        return any(row.key == key for row in self._rows)

    def _select_sighting(self, sighting_id: int | None) -> None:
        self._sighting = sighting_id
        row = next((row for row in self._sightings if row.sighting_id == sighting_id), None)
        connection = self._connection
        self._details = (
            {} if row is None or connection is None else editing.details(connection, row)
        )
        self.sightingChanged.emit()

    @Property("QVariantMap", notify=sightingChanged)
    def sighting(self) -> dict[str, Any]:
        return self._details

    @Property("QStringList", constant=True)
    def statuses(self) -> list[str]:
        return editing.STATUSES

    @Property("QStringList", constant=True)
    def statusLabels(self) -> list[str]:
        return editing.STATUS_LABEL_LIST

    @Property("QStringList", constant=True)
    def breedingCodes(self) -> list[str]:
        return editing.BREEDING

    def _label(self, verb: str) -> str:
        entry = self.entry
        return f"{verb} {entry.get('common', 'sighting')}, {self._details.get('date', '')}"

    @Slot(int, "QVariantMap", result=bool)
    def saveSighting(self, sighting_id: int, values: dict[str, Any]) -> bool:
        return editing.save(self._app, self._label("Edit"), sighting_id, values)

    @Slot(int, result=bool)
    def deleteSighting(self, sighting_id: int) -> bool:
        return editing.delete(self._app, self._label("Delete"), sighting_id)

    # ------------------------------------------------------------ cut and paste (#38)

    @Slot()
    def cutSighting(self) -> None:
        """Ctrl+X: the chosen sighting into the cut, or out of it."""
        if self._sighting is not None:
            self._app.cut.toggle(self._sighting)

    @Slot()
    def extendCut(self) -> None:
        """Shift+Up/Down: the chosen sighting into the cut too."""
        if self._sighting is not None:
            self._app.cut.add(self._sighting)

    @Slot(int, result=str)
    def pasteQuestion(self, index: int) -> str:
        """What to ask before pasting onto row ``index``: "" unless the cut sightings that
        would change are of two or more species (``confirmSpeciesChange``)."""
        plan = self._paste_plan(index)
        if isinstance(plan, str) or len(plan.species) < 2:
            return ""
        return (f"Change {sightings_text(len(plan.moving))} of {len(plan.species)} species "
                f"to {plan.name}?")  # fmt: skip

    @Slot(int, result=bool)
    def pasteOnto(self, index: int) -> bool:
        """Ctrl+V on row ``index``: the cut sightings become its species, one undo step;
        those already of it stay as they are. False (and the status bar says why) if
        nothing changed."""
        plan = self._paste_plan(index)
        if isinstance(plan, str):
            self._app.message.emit(plan)
            return False
        cut = self._app.cut.sighting_ids
        saved = self._app.edits.apply(
            f"Move {sightings_text(len(plan.moving))} to {plan.name}",
            lambda connection: paste_onto_species(
                connection, cut, plan.taxon, plan.taxonomy_id, plan.already
            ),
            done=lambda pasted: pasted_text(pasted, plan.name),
        )
        if saved is None:
            return False
        self._app.cut.pasted()
        return True

    def _paste_plan(self, index: int) -> _SpeciesPaste | str:
        """What pasting the cut onto row ``index`` would do, or why it can't."""
        cut = self._app.cut.sighting_ids
        taxa = self._app.browse_taxa
        connection = self._connection
        if not cut:
            return "Nothing cut: Ctrl+X on a sighting cuts it"
        if self._app.readOnly:
            return READ_ONLY
        if taxa is None or connection is None or not 0 <= index < len(self._rows):
            return "Choose a species to paste onto"
        row = self._rows[index]
        species = None if row.heading else taxa.display.get(row.key)
        if species is None or species.type is not TaxonType.SPECIES:
            return "Paste onto a species"
        name = species.common_name or species.name
        try:
            taxon, taxonomy_id = stored_taxon(species, taxa.extended)
        except ValueError:
            return f"Can't paste onto {name}: it has no Clements species"
        marks = ",".join("?" * len(cut))
        other = connection.execute(
            f"SELECT count(*) FROM sightings WHERE id IN ({marks}) AND taxonomy_id IS NOT ?",
            (*cut, taxonomy_id),
        ).fetchone()[0]
        if other:
            return f"Can't paste onto {name}: the cut sightings are of another taxonomy"
        seen = self._seen.get(row.key)
        already = frozenset(cut).intersection(() if seen is None else seen.sighting_ids)
        moving = [sighting for sighting in cut if sighting not in already]
        if not moving:
            return f"Already {name}: nothing to move"
        entry_of = {
            sighting: key for key, entry in self._seen.items() for sighting in entry.sighting_ids
        }
        return _SpeciesPaste(
            name, taxon, taxonomy_id, already, moving,
            frozenset(entry_of.get(sighting, str(sighting)) for sighting in moving),
        )  # fmt: skip

    # ------------------------------------------------------------ models

    @Property(QObject, constant=True)
    def taxaList(self) -> DictListModel:
        return self.taxa_model

    @Property(QObject, constant=True)
    def sightings(self) -> DictListModel:
        return self.sightings_model
