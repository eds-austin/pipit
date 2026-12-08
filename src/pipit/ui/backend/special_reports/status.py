"""Checklist status (Scythebill's ``ChecklistStatusReportPanel``, reworked in c4a8d8b62 and
5cab0ddca): the locations whose checklist gives sightings the chosen status, as a tree; the
species with that status at the chosen one; their sightings, each of which can be edited or
deleted here (one undo step each). Under them, the chosen species' information as it stands
at the location and, for a status that suggests a misidentification, its possible
alternatives: a name shows that species' information instead, to compare (Reset goes back);
Change re-identifies the chosen species' sightings there, or only the chosen sighting, as
that species (one undo step). A sighting that's fixed stays listed, marked Resolved, as does
a species with none left and the location once its last one is fixed (a Resolved
location), until another location is chosen, the status or taxonomy changes, or another
list opens. Beside them, the range map of the species shown
(``pipit.special.range_map``): each region in its status there, the location outlined. It
doesn't use the Reports query.
QML: ``special.status``, shown by ``StatusReport.qml``.

The browsing itself is ``pipit.special.status_browser.StatusBrowser``; this adapts it to Qt
and adds the sightings' rows and details from the list (as the Species screen shows them).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QMimeData, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication

from pipit.browse.species import SightingRow, sighting_rows
from pipit.maps.projection import WORLD
from pipit.output.species_info import Description, Display, LocalChecklist, SpeciesDescriber
from pipit.query.engine import EngineContext
from pipit.special.checklist_status import (
    CHOICES,
    Alternative,
    stored_taxon,
    suggests_misidentification,
)
from pipit.special.lifers_map import species_range
from pipit.special.range_map import MIN_FIT_SPAN_DEGREES, RangeMap, range_map, status_text
from pipit.special.status_browser import StatusBrowser
from pipit.storage.sighting_ops import change_taxa
from pipit.taxa.mapped import MappedTaxonomy
from pipit.taxa.model import Taxon, TaxonType, full_name
from pipit.ui.backend import sighting_editing as editing
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport
from pipit.ui.backend.special_reports.family import count_text
from pipit.ui.backend.special_reports.lifers import POPUP_LINK, POPUP_MUTED
from pipit.ui.map_view import HAS_COUNT, ZERO, LayerRegion, MapLayer, MarkedRegion

#: Scythebill's ``Species`` class: species, groups and subspecies.
_BELOW_GENUS = (TaxonType.SPECIES, TaxonType.GROUP, TaxonType.SUBSPECIES)
#: An alternative's status as the list shows it (none for a native species).
ALTERNATIVE_STATUS = {
    "ENDEMIC": "Endemic",
    "INTRODUCED": "Introduced",
    "PROVISIONALLY_INTRODUCED": "Provisionally introduced",
    "RARITY": "Rarity",
    "RARITY_FROM_INTRODUCED": "Rarity (introduced)",
}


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
    infoChanged = Signal()  # the species information, the alternatives and the change's scope
    rangeChanged = Signal()  # the range map's legend and note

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
        self._extended: str | None = None
        self._alternatives: list[Alternative] = []
        self._preview = -1  # the alternative shown in place of the chosen species
        self._range_expanded = False
        self._change_one = False  # Change: only the chosen sighting (else all of them here)
        self._fresh = False  # another list: the next run keeps nothing
        self._tree_shown: list[Any] | None = None  # the browser's tree the model shows
        self.range_layer = MapLayer()
        self._range: RangeMap | None = None
        self._range_key: tuple[Any, ...] | None = None
        self._range_name = ""
        self._marked_name = ""
        self.tree_model = DictListModel(["xmlId", "name", "depth", "problem", "species",
                                         "custom", "resolved"])  # fmt: skip
        self.species_model = DictListModel(["name", "scientific", "range", "sightings",
                                            "resolved"])  # fmt: skip
        self.sightings_model = DictListModel(editing.LIST_ROLES)
        self.alternatives_model = DictListModel(["name", "scientific", "status", "statusLabel",
                                                 "previewed"])  # fmt: skip
        self._app.listChanged.connect(self._start_fresh)

    def _start_fresh(self) -> None:
        """Another list: the next run keeps nothing of this one's."""
        self._fresh = True

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._no_checklists = False

    def count(self, context: EngineContext) -> StatusBrowser | None:
        checklists = self.checklists()
        if not checklists.has_checklists(context.taxonomy):
            self._no_checklists = True
            return None
        self._built_in_taxonomy = context.extended is None
        self._extended = context.extended
        return StatusBrowser(context.query_list, checklists, context.taxonomy, self._choice,
                             self.place_names(), resolver=context.resolve)  # fmt: skip

    def show(self, found: StatusBrowser | None) -> None:
        old, self._browser = self._browser, found
        if found is not None and old is not None and not self._fresh:
            found.keep(old)
        self._fresh = False
        self._show_tree()
        self._show_chosen()

    def _show_tree(self) -> None:
        browser = self._browser
        self._tree_shown = None if browser is None else browser.tree
        self.tree_model.replace_all([
            {"xmlId": row.xml_id, "name": row.name, "depth": row.depth, "problem": row.problem,
             "species": row.species, "custom": row.custom, "resolved": row.resolved}
            for row in (browser.tree if browser is not None else [])
        ])  # fmt: skip
        self.updated.emit()

    def _chose(self) -> None:
        """Another location chosen: the tree without the Resolved location, if it had one."""
        self._sighting = None
        if self._browser is not None and self._browser.tree is not self._tree_shown:
            self._show_tree()
        self._show_chosen()

    def _show_chosen(self) -> None:
        """The chosen location's species, then the chosen species' sightings."""
        browser = self._browser
        self.species_model.replace_all([
            {"name": row.species.common_name or row.species.name,
             "scientific": full_name(row.species),
             "range": expected_range(row.species) or "", "sightings": row.problems,
             "resolved": row.resolved}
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
        fixed = frozenset() if chosen is None else chosen.fixed
        self.sightings_model.replace_all([editing.list_row(row, row.sighting_id in fixed)
                                          for row in self._rows])  # fmt: skip
        ids = [row.sighting_id for row in self._rows]
        if self._sighting not in ids:
            self._sighting = ids[max(0, min(old_index, len(ids) - 1))] if ids else None
        self._show_details()
        self._show_alternatives()

    def _show_details(self) -> None:
        row = next((row for row in self._rows if row.sighting_id == self._sighting), None)
        database = self._app.database
        found = None
        if row is not None and database is not None:
            found = editing.details(database.connection, row)
        self._details = found or {}
        self.sightingChanged.emit()
        self.infoChanged.emit()  # the change's scope names the chosen sighting

    def _show_alternatives(self) -> None:
        """The chosen species' alternatives, keeping the previewed one if it's still there
        for the same species (a change elsewhere), else showing the species itself."""
        old = self._previewed()
        self._alternatives = [] if self._browser is None else self._browser.alternatives()
        keys = [a.species.id for a in self._alternatives]
        self._preview = keys.index(old.id) if old is not None and old.id in keys else -1
        self._fill_alternatives()

    def _fill_alternatives(self) -> None:
        self.alternatives_model.replace_all([
            {"name": a.species.common_name or a.species.name, "scientific": full_name(a.species),
             "status": a.status, "statusLabel": ALTERNATIVE_STATUS.get(a.status, ""),
             "previewed": i == self._preview}
            for i, a in enumerate(self._alternatives)
        ])  # fmt: skip
        self.infoChanged.emit()
        self._show_range()

    def _show_range(self) -> None:
        """The shown species' range (the previewed alternative's, else the chosen
        species'), the location outlined; fitted to them when either changes."""
        browser, geography, context = self._browser, self.geography, self.shown_context
        chosen = None if browser is None else browser.chosen
        species = self._previewed() or (None if chosen is None else chosen.species)
        if (browser is None or species is None or geography is None or context is None
                or not geography.has_map()):  # fmt: skip
            if self._range_key is not None:
                self._range, self._range_key = None, None
                self.range_layer.set_regions([], None, lambda _level: [])
                self.rangeChanged.emit()
            return
        key = (species.id, browser.location, id(browser.taxonomy), id(geography))
        if key == self._range_key:
            return
        self._range_key = key
        checklists = self.checklists()
        codes = self.map_codes(checklists)
        result = species_range(checklists, browser.taxonomy, species.id, codes)
        names = geography.names(self.place_names())
        found = self._range = range_map(geography, result, codes, names, browser.location_code())
        self._range_name = species.common_name or species.name
        self._marked_name = browser.location_name() if found.marked else ""
        regions = [
            LayerRegion(r.piece.code, r.name, geography.piece_extent(r.piece),
                        HAS_COUNT if r.status else ZERO, 1 if r.status else 0, r.piece.group,
                        color=r.status or "", label=status_text(r.status) if r.status else "")
            for r in found.regions
        ]  # fmt: skip
        pieces = [r.piece for r in found.regions]
        marked = None
        if found.marked:
            extents = [geography.piece_extent(piece) for piece in found.marked]
            marked = MarkedRegion(
                lambda level: geography.piece_outlines(found.marked, level),
                (min(e[0] for e in extents), min(e[1] for e in extents),
                 max(e[2] for e in extents), max(e[3] for e in extents)),
            )  # fmt: skip
        self.range_layer.set_regions(
            regions, ("range", tuple(pieces), id(geography)),
            lambda level: geography.piece_outlines(pieces, level),
            [] if found.empty else found.fit, marked=marked,
            min_fit_span=WORLD * MIN_FIT_SPAN_DEGREES / 360,
            fit_margin=0.7, refit=True,
        )  # fmt: skip
        self.rangeChanged.emit()

    def _previewed(self) -> Taxon | None:
        if 0 <= self._preview < len(self._alternatives):
            return self._alternatives[self._preview].species
        return None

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
        """There are problems (the summary counts them; what they are and how to fix them)."""
        return self._browser is not None and bool(self._browser.problems.locations)

    @Property(bool, notify=updated)
    def hasTree(self) -> bool:
        """There's a location to show: one with problems, or the Resolved one after the
        last problem was fixed (else the empty state)."""
        return self._browser is not None and bool(self._browser.tree)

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
            text += (" If one is wrong, edit or delete it, or change it to one of the possible"
                     " alternatives below.")  # fmt: skip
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
            self._chose()
        return True

    @Slot(int)
    def stepLocation(self, rows: int) -> None:
        """The location ``rows`` rows on, skipping the greyed ones."""
        browser = self._browser
        if browser is not None and browser.step(rows):
            self._chose()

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
    def locationResolved(self) -> bool:
        """Its last problem is fixed (a Resolved location)."""
        return self._browser is not None and self._browser.location_resolved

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

    @Slot()
    def cutSighting(self) -> None:
        """Ctrl+X: the chosen sighting into the cut (#38), or out of it."""
        if self._sighting is not None:
            self._app.cut.toggle(self._sighting)

    @Slot()
    def extendCut(self) -> None:
        """Shift+Up/Down: the chosen sighting into the cut too."""
        if self._sighting is not None:
            self._app.cut.add(self._sighting)

    @Property("QStringList", constant=True)
    def statuses(self) -> list[str]:
        return editing.STATUSES

    @Property("QStringList", constant=True)
    def statusLabels(self) -> list[str]:
        return editing.STATUS_LABEL_LIST

    @Property("QStringList", constant=True)
    def breedingCodes(self) -> list[str]:
        return editing.BREEDING

    # ------------------------------------------------------------ species information

    def _describe(self) -> Description | None:
        """The chosen species', or the previewed alternative's, information as it stands at
        the location (``SpeciesInfoDescriber`` with the location's checklist)."""
        browser = self._browser
        chosen = None if browser is None else browser.chosen
        checklist = None if browser is None else browser.checklist
        birds = self._app.taxa.get("avilist")
        if (browser is None or chosen is None or checklist is None
                or birds is None or not isinstance(birds.display, MappedTaxonomy)):  # fmt: skip
            return None
        species = self._previewed() or chosen.species
        local = LocalChecklist(checklist, browser.location_name())
        display = Display(muted=POPUP_MUTED, link=POPUP_LINK,
                          range_expanded=self._range_expanded)  # fmt: skip
        describer = SpeciesDescriber(birds.base, birds.display)
        return describer.describe(species, include_family=False, display=display, local=local)

    @Property(str, notify=infoChanged)
    def info(self) -> str:
        found = self._describe()
        return "" if found is None else found.html

    @Property(str, notify=infoChanged)
    def infoName(self) -> str:
        """Whose information it is: the previewed alternative, else the chosen species."""
        species = self._previewed()
        return self.speciesName if species is None else species.common_name or species.name

    @Slot()
    def copyInfo(self) -> None:
        """The information in full, as HTML and plain text."""
        found = self._describe()
        if found is None:
            return
        data = QMimeData()
        data.setHtml(found.html)
        data.setText(found.plain_text)
        QGuiApplication.clipboard().setMimeData(data)
        self._app.message.emit("Copied the species' description")

    @Slot()
    def toggleRange(self) -> None:
        """ "more" and "less": a long range in full, or cut short again."""
        self._range_expanded = not self._range_expanded
        self.infoChanged.emit()

    # ------------------------------------------------------------ the range map

    @Property(QObject, constant=True)
    def rangeLayer(self) -> MapLayer:
        return self.range_layer

    @Property(bool, notify=rangeChanged)
    def rangeShown(self) -> bool:
        """There's a species to map (a list with problems, and a pack with a map)."""
        return self._range is not None

    @Property(str, notify=rangeChanged)
    def rangeNote(self) -> str:
        """``SPECIES_RANGE_NO_DATA``, when no checklist lists the species."""
        if self._range is None or not self._range.empty:
            return ""
        return f"No range data is available for {self._range_name}."

    @Property("QVariantList", notify=rangeChanged)
    def rangeLegend(self) -> list[dict[str, str]]:
        """``StatusLegend``: each status the species has, highest priority first."""
        statuses = [] if self._range is None else self._range.statuses
        return [{"status": status, "label": status_text(status)} for status in statuses]

    @Property(str, notify=rangeChanged)
    def rangeMarked(self) -> str:
        """The location outlined (empty: it isn't on the map)."""
        return self._marked_name

    # ------------------------------------------------------------ possible alternatives

    @Property(QObject, constant=True)
    def alternatives(self) -> DictListModel:
        return self.alternatives_model

    @Property(bool, notify=infoChanged)
    def hasAlternatives(self) -> bool:
        return bool(self._alternatives)

    @Property(int, notify=infoChanged)
    def previewIndex(self) -> int:
        return self._preview

    @Slot(int)
    def previewAlternative(self, index: int) -> None:
        """Show the alternative's information in place of the chosen species', to compare."""
        if 0 <= index < len(self._alternatives) and index != self._preview:
            self._preview = index
            self._fill_alternatives()

    @Slot()
    def resetPreview(self) -> None:
        """Show the chosen species again."""
        if self._preview != -1:
            self._preview = -1
            self._fill_alternatives()

    @Property(bool, notify=infoChanged)
    def changeOne(self) -> bool:
        return self._change_one

    @Slot(bool)
    def setChangeOne(self, one: bool) -> None:
        """What Change changes: the chosen sighting (the sightings were last focused), else
        all the species' sightings at the location (as Scythebill's selected row)."""
        if one != self._change_one:
            self._change_one = one
            self.infoChanged.emit()

    def _targets(self) -> list[int]:
        browser = self._browser
        if browser is None:
            return []
        one = self._sighting if self._change_one else None
        return [s.row for s in browser.change_targets(one)]

    @Property(str, notify=infoChanged)
    def changeScope(self) -> str:
        """What Change changes, in words."""
        rows = self._targets()
        if not rows:
            return ""
        if self._change_one:
            return f"Change applies to the sighting on {self._details.get('date', '')}."
        if len(rows) == 1:
            return "Change applies to its 1 sighting here."
        return f"Change applies to all {len(rows)} of its sightings here."

    @Slot(int, result=bool)
    def changeTo(self, index: int) -> bool:
        """Re-identify the sightings ``changeScope`` names as alternative ``index``, as one
        undo step; they're resolved unless it has the same status."""
        if not 0 <= index < len(self._alternatives):
            return False
        rows = self._targets()
        if not rows:
            return False
        species = self._alternatives[index].species
        try:
            taxon, stored_in = stored_taxon(species, self._extended)
        except ValueError:
            self._app.message.emit(f"Can't change to {species.common_name or species.name}: "
                                   "it has no Clements species")  # fmt: skip
            return False
        name = species.common_name or species.name
        what = "1 sighting" if len(rows) == 1 else f"{len(rows)} sightings"
        return self._app.edits.apply(
            f"Change {what} to {name}",
            lambda connection: change_taxa(connection, [(row, taxon) for row in rows], stored_in),
            done=f"{what.capitalize()} now {name}",
        ) is not None  # fmt: skip

    def _label(self, verb: str) -> str:
        return f"{verb} {self.speciesName or 'sighting'}, {self._details.get('date', '')}"

    @Slot(int, "QVariantMap", result=bool)
    def saveSighting(self, sighting_id: int, values: dict[str, Any]) -> bool:
        return editing.save(self._app, self._label("Edit"), sighting_id, values)

    @Slot(int, result=bool)
    def deleteSighting(self, sighting_id: int) -> bool:
        return editing.delete(self._app, self._label("Delete"), sighting_id)
