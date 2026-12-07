"""Checklist status (Scythebill's ``ChecklistStatusReportPanel``, reworked in c4a8d8b62 and
5cab0ddca): the locations whose checklist gives sightings the chosen status, as a tree; the
species with that status at the chosen one; their sightings, each of which can be edited or
deleted here (one undo step each). An edit that fixes a sighting drops it from the report,
which keeps the same location and species where it can. It doesn't use the Reports query.
QML: ``special.status``, shown by ``StatusReport.qml``.

The browsing itself is ``pipit.special.status_browser.StatusBrowser``; this adapts it to Qt
and adds the sightings' rows and details from the list (as the Species screen shows them).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.species import SightingRow, sighting_rows
from pipit.query.engine import EngineContext
from pipit.special.checklist_status import CHOICES, suggests_misidentification
from pipit.special.status_browser import StatusBrowser
from pipit.taxa.model import Taxon, TaxonType, full_name
from pipit.ui.backend import sighting_editing as editing
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport
from pipit.ui.backend.special_reports.family import count_text

#: Scythebill's ``Species`` class: species, groups and subspecies.
_BELOW_GENUS = (TaxonType.SPECIES, TaxonType.GROUP, TaxonType.SUBSPECIES)


def expected_range(species: Taxon) -> str | None:
    """``TaxonUtils.getRange``: the species' range, else its groups' and subspecies' joined
    with ";"."""
    if species.range is not None:
        return species.range
    ranges = [found for child in species.children
              if child.type in _BELOW_GENUS and (found := expected_range(child))]  # fmt: skip
    return ";".join(ranges) if ranges else None


class StatusReportBackend(SpecialReport):
    updated = Signal()  # the status, summary, description and location tree
    chosenChanged = Signal()  # the chosen location and its species
    sightingChanged = Signal()  # the chosen species' sightings and the chosen one

    key = "status"
    label = "checklist status"
    uses_query = False

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._choice = "NOT_FOUND"
        self._browser: StatusBrowser | None = None
        self._no_checklists = False
        self._built_in_taxonomy = True
        self._rows: list[SightingRow] = []
        self._sighting: int | None = None
        self._details: dict[str, Any] = {}
        self.tree_model = DictListModel(["xmlId", "name", "depth", "problem", "species",
                                         "custom"])  # fmt: skip
        self.species_model = DictListModel(["name", "scientific", "range", "sightings"])
        self.sightings_model = DictListModel(editing.LIST_ROLES)

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._no_checklists = False

    def count(self, context: EngineContext) -> StatusBrowser | None:
        checklists = self.checklists()
        if not checklists.has_checklists(context.taxonomy):
            self._no_checklists = True
            return None
        self._built_in_taxonomy = context.extended is None
        return StatusBrowser(context.query_list, checklists, context.taxonomy, self._choice,
                             self.place_names(), resolver=context.resolve)  # fmt: skip

    def show(self, found: StatusBrowser | None) -> None:
        old, self._browser = self._browser, found
        if found is not None and old is not None:
            found.keep(old)
        self.tree_model.replace_all([
            {"xmlId": row.xml_id, "name": row.name, "depth": row.depth, "problem": row.problem,
             "species": row.species, "custom": row.custom}
            for row in (found.tree if found is not None else [])
        ])  # fmt: skip
        self.updated.emit()
        self._show_chosen()

    def _show_chosen(self) -> None:
        """The chosen location's species, then the chosen species' sightings."""
        browser = self._browser
        self.species_model.replace_all([
            {"name": row.species.common_name or row.species.name,
             "scientific": full_name(row.species),
             "range": expected_range(row.species) or "", "sightings": len(row.sightings)}
            for row in (browser.species if browser is not None else [])
        ])  # fmt: skip
        self.chosenChanged.emit()
        self._show_sightings()

    def _show_sightings(self) -> None:
        """The chosen species' sightings, newest first, keeping the chosen one if it's still
        there, else the one now at its place."""
        old_index = self.sightingIndex
        chosen = None if self._browser is None else self._browser.chosen
        database, taxa = self._app.database, self._app.browse_taxa
        if chosen is None or database is None or taxa is None:
            self._rows = []
        else:
            self._rows = sighting_rows(database.connection, taxa, chosen.species.id,
                                       [s.row for s in chosen.sightings])  # fmt: skip
        self.sightings_model.replace_all([editing.list_row(row) for row in self._rows])
        ids = [row.sighting_id for row in self._rows]
        if self._sighting not in ids:
            self._sighting = ids[max(0, min(old_index, len(ids) - 1))] if ids else None
        self._show_details()

    def _show_details(self) -> None:
        row = next((row for row in self._rows if row.sighting_id == self._sighting), None)
        database = self._app.database
        found = None
        if row is not None and database is not None:
            found = editing.details(database.connection, row)
        self._details = found or {}
        self.sightingChanged.emit()

    # ------------------------------------------------------------ the status

    @Property("QVariantList", constant=True)
    def choices(self) -> list[list[str]]:
        return [list(choice) for choice in CHOICES]

    @Property(str, notify=updated)
    def choice(self) -> str:
        return self._choice

    @Slot(str)
    def setChoice(self, choice: str) -> None:
        if choice == self._choice or choice not in dict(CHOICES):
            return
        self._choice = choice
        self.updated.emit()
        self.invalidate()

    @Property(str, notify=updated)
    def summary(self) -> str:
        label = dict(CHOICES)[self._choice]
        if self._no_checklists:  # CHECKLIST_REPORT_NO_CHECKLISTS
            return "This taxonomy has no checklists, so there's nothing to compare with."
        browser = self._browser
        if browser is None or not browser.problems.locations:
            return f"No sightings with the status “{label}” on their location's checklist."
        found = browser.problems
        species = sum(found.species_count(location) for location in found.locations)
        places = len(found.locations)
        where = "locations" if places != 1 else "location"
        return f"{count_text(species)} species at {count_text(places)} {where}"

    @Property(bool, notify=updated)
    def hasResults(self) -> bool:
        return self._browser is not None and bool(self._browser.problems.locations)

    @Property(str, notify=updated)
    def explanation(self) -> str:
        """What these sightings are (``CHECKLIST_REPORT_*_SUMMARY``)."""
        if not self.hasResults:
            return ""
        if self._choice == "NOT_FOUND":
            gap = "" if self._built_in_taxonomy else " or a gap in this taxonomy's checklists"
            return ("These sightings aren't on their location's checklist, which may mean a "
                    f"mistake in your data{gap}.")  # fmt: skip
        label = dict(CHOICES)[self._choice]
        return f"These sightings have the status “{label}” on their location's checklist."

    @Property(bool, notify=updated)
    def explanationIsWarning(self) -> bool:
        """Only a species not on the checklist is likely a mistake (Scythebill sets it bold)."""
        return self._choice == "NOT_FOUND"

    @Property(str, notify=updated)
    def howTo(self) -> str:
        """``CHECKLIST_REPORT_HOW_TO*``, in Pipit's words."""
        if not self.hasResults:
            return ""
        text = "Choose a location, then a species, to see its sightings."
        if suggests_misidentification(self._choice):
            text += " If one is wrong, edit or delete it."
        return text

    # ------------------------------------------------------------ the location tree

    @Property(QObject, constant=True)
    def tree(self) -> DictListModel:
        return self.tree_model

    @Property(int, notify=chosenChanged)
    def treeIndex(self) -> int:
        return -1 if self._browser is None else self._browser.row

    @Slot(int, result=bool)
    def chooseRow(self, row: int) -> bool:
        """Choose the location on tree row ``row`` (False: a greyed one, not chosen)."""
        browser = self._browser
        if browser is None or not 0 <= row < len(browser.tree):
            return False
        before = browser.location
        if not browser.choose(browser.tree[row].xml_id):
            return False
        if browser.location != before:
            self._sighting = None
            self._show_chosen()
        return True

    @Slot(int)
    def stepLocation(self, rows: int) -> None:
        """The location ``rows`` rows on, skipping the greyed ones."""
        browser = self._browser
        if browser is not None and browser.step(rows):
            self._sighting = None
            self._show_chosen()

    @Slot(int, result=str)
    def locationId(self, row: int) -> str:
        browser = self._browser
        if browser is None or not 0 <= row < len(browser.tree):
            return ""
        return browser.tree[row].xml_id

    @Property(str, notify=chosenChanged)
    def locationName(self) -> str:
        """The chosen location, named as the browser names it (Russia with its parent)."""
        browser = self._browser
        if browser is None or browser.location is None:
            return ""
        return browser.checklist_name(browser.location)

    @Property(bool, notify=chosenChanged)
    def locationCustom(self) -> bool:
        browser = self._browser
        return browser is not None and browser.row >= 0 and browser.tree[browser.row].custom

    # ------------------------------------------------------------ the species there

    @Property(QObject, constant=True)
    def species(self) -> DictListModel:
        return self.species_model

    @Property(int, notify=chosenChanged)
    def speciesIndex(self) -> int:
        return -1 if self._browser is None else self._browser.species_index

    @Property(str, notify=chosenChanged)
    def speciesName(self) -> str:
        chosen = None if self._browser is None else self._browser.chosen
        return "" if chosen is None else chosen.species.common_name or chosen.species.name

    @Slot(int)
    def selectSpecies(self, index: int) -> None:
        browser = self._browser
        if browser is None or not browser.species:
            return
        before = browser.species_index
        browser.choose_species(index)
        if browser.species_index != before:
            self._sighting = None
            self.chosenChanged.emit()
            self._show_sightings()

    # ------------------------------------------------------------ its sightings
    # The slots SightingList.qml and SightingEditor.qml use (as SpeciesBackend's).

    @Property(QObject, constant=True)
    def sightings(self) -> DictListModel:
        return self.sightings_model

    @Property(int, notify=sightingChanged)
    def sightingIndex(self) -> int:
        ids = [row.sighting_id for row in self._rows]
        return ids.index(self._sighting) if self._sighting in ids else -1

    @Slot(int)
    def selectSighting(self, sighting_id: int) -> None:
        ids = [row.sighting_id for row in self._rows]
        if sighting_id != self._sighting and sighting_id in ids:
            self._sighting = sighting_id
            self._show_details()

    @Slot(int)
    def selectSightingIndex(self, index: int) -> None:
        if self._rows:
            self.selectSighting(self._rows[max(0, min(index, len(self._rows) - 1))].sighting_id)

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
        return f"{verb} {self.speciesName or 'sighting'}, {self._details.get('date', '')}"

    @Slot(int, "QVariantMap", result=bool)
    def saveSighting(self, sighting_id: int, values: dict[str, Any]) -> bool:
        return editing.save(self._app, self._label("Edit"), sighting_id, values)

    @Slot(int, result=bool)
    def deleteSighting(self, sighting_id: int) -> bool:
        return editing.delete(self._app, self._label("Delete"), sighting_id)
