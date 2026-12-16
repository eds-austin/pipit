"""The family report (Scythebill's ``FamilyReportPanel``): the Reports screen's query counted
by order, family or genus against the checklist of the query's locations. QML:
``special.family``."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.output.names import PlaceNames
from pipit.query.session import QueryRun
from pipit.query.synthetic import REGION_NAMES
from pipit.special.family import (
    GROUP_TYPES,
    FamilyReport,
    FamilyTotals,
    GroupTotal,
    family_report,
)
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport
from pipit_taxonomy.taxa.model import TaxonType, full_name, parent_of_type_or_none

GROUP_BY = [["ORDER", "Order"], ["FAMILY", "Family"], ["GENUS", "Genus"]]
SORTS = [["TAXONOMIC", "Taxonomic order"], ["SPECIES_SEEN", "Species seen"],
         ["FRACTION_SEEN", "Fraction seen"], ["SPECIES_UNSEEN", "Species unseen"],
         ["TOTAL_SPECIES", "Total species"]]  # fmt: skip
_GROUPS_OF = {"ORDER": "Orders", "FAMILY": "Families", "GENUS": "Genera"}


def join_names(names: list[str]) -> str:
    """``Messages.join``: "A", "A and B", "A, B, and C"."""
    if len(names) <= 2:
        return " and ".join(names)
    return ", ".join(names[:-1]) + ", and " + names[-1]


def count_text(number: int) -> str:
    return f"{number:,}"


class FamilyReportBackend(SpecialReport):
    updated = Signal()
    optionsChanged = Signal()
    selectionChanged = Signal()
    foundChanged = Signal()

    key = "family"
    label = "family report"

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._group_by = "FAMILY"
        self._sort = "TAXONOMIC"
        self._descending = True
        self._report: FamilyReport | None = None
        self._totals: FamilyTotals | None = None
        self._shown: list[GroupTotal] = []
        self._checklist_name = ""
        self._selected = -1
        self._species_ids: list[str] = []
        self._species_index = -1
        self._found: list[str] = []
        self.found_model = DictListModel(["name", "scientific"])
        self.groups_model = DictListModel(["groupId", "name", "scientific", "seen", "total",
                                           "percent", "fraction", "counts"])  # fmt: skip
        self.species_model = DictListModel(["taxonId", "name", "scientific", "seen"])

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._report = None
        self._checklist_name = ""

    def compute(self, run: QueryRun) -> FamilyReport:
        assert run.checklists is not None  # there's a pack whenever there's a context
        return family_report(run.context, run.checklists, run.query)

    def show(self, found: FamilyReport | None) -> None:
        if found is not None:
            self._report = found
            places = self.place_names()
            names = [self._place_name(places, xml_id) for xml_id in found.scope.places]
            self._checklist_name = join_names(names)
        self._recount()

    @staticmethod
    def _place_name(places: PlaceNames, xml_id: str) -> str:
        if xml_id in REGION_NAMES:
            return REGION_NAMES[xml_id]
        if xml_id in places.places:
            return places.disambiguated_name(xml_id)
        return xml_id

    def _recount(self) -> None:
        self._totals = None if self._report is None else self._report.totals(self._group_by)
        self._resort()

    def _resort(self) -> None:
        self._shown = (
            [] if self._totals is None else self._totals.sorted(self._sort, self._descending)
        )
        self.groups_model.replace_all([self._group_row(group) for group in self._shown])
        self._selected = -1
        self._species_ids = []
        self._species_index = -1
        self.species_model.replace_all([])
        self.updated.emit()
        self.selectionChanged.emit()

    @staticmethod
    def _group_row(group: GroupTotal) -> dict[str, Any]:
        common = group.common_name
        return {
            "groupId": group.group.id,
            "name": common or group.group.name,
            "scientific": group.group.name if common else "",
            "seen": group.seen,
            "total": group.total,
            "percent": group.percent_text,
            "fraction": group.fraction,
            "counts": f"{count_text(group.seen)}/{count_text(group.total)}",
        }

    # ------------------------------------------------------------ the summary

    @Property(bool, notify=updated)
    def ready(self) -> bool:
        return self._totals is not None

    @Property(str, notify=updated)
    def checklistName(self) -> str:
        """Empty for the whole world."""
        return self._checklist_name

    @Property(str, notify=updated)
    def groupsSummary(self) -> str:
        if self._totals is None:
            return ""
        return (f"{_GROUPS_OF[self._group_by]}: {count_text(self._totals.seen_groups)} of "
                f"{count_text(len(self._totals.groups))}")  # fmt: skip

    @Property(str, notify=updated)
    def speciesSummary(self) -> str:
        if self._totals is None:
            return ""
        return (f"Species: {count_text(self._totals.seen_species)} of "
                f"{count_text(self._totals.total_species)}")  # fmt: skip

    @Property(int, notify=updated)
    def seenSpecies(self) -> int:
        return 0 if self._totals is None else self._totals.seen_species

    @Property(int, notify=updated)
    def totalSpecies(self) -> int:
        return 0 if self._totals is None else self._totals.total_species

    @Property(int, notify=updated)
    def seenGroups(self) -> int:
        return 0 if self._totals is None else self._totals.seen_groups

    @Property(int, notify=updated)
    def totalGroups(self) -> int:
        return 0 if self._totals is None else len(self._totals.groups)

    @Property(str, notify=updated)
    def groupsLabel(self) -> str:
        """ "Orders", "Families" or "Genera"."""
        return _GROUPS_OF[self._group_by]

    @Property(float, notify=updated)
    def speciesFraction(self) -> float:
        if self._totals is None or self._totals.total_species == 0:
            return 0.0
        return self._totals.seen_species / self._totals.total_species

    @Property(QObject, constant=True)
    def groups(self) -> DictListModel:
        return self.groups_model

    # ------------------------------------------------------------ options

    @Property("QVariantList", constant=True)
    def groupByChoices(self) -> list[list[str]]:
        return GROUP_BY

    @Property("QVariantList", constant=True)
    def sortChoices(self) -> list[list[str]]:
        return SORTS

    @Property(str, notify=optionsChanged)
    def groupBy(self) -> str:
        return self._group_by

    @Slot(str)
    def setGroupBy(self, group_by: str) -> None:
        if group_by == self._group_by or group_by not in _GROUPS_OF:
            return
        species = self.selectedSpeciesId
        self._group_by = group_by
        self.optionsChanged.emit()
        self._recount()
        if species:  # it stays chosen, under its new group
            self._select_species(species)

    @Property(str, notify=optionsChanged)
    def sort(self) -> str:
        return self._sort

    @Slot(str)
    def setSort(self, sort: str) -> None:
        if sort == self._sort:
            return
        self._sort = sort
        self.optionsChanged.emit()
        self._resort()

    @Property(bool, notify=optionsChanged)
    def descending(self) -> bool:
        return self._descending

    @Slot(bool)
    def setDescending(self, descending: bool) -> None:
        if descending == self._descending:
            return
        self._descending = descending
        self.optionsChanged.emit()
        self._resort()

    # ------------------------------------------------------------ one group's species

    @Property(int, notify=selectionChanged)
    def selectedIndex(self) -> int:
        return self._selected

    @Property(str, notify=selectionChanged)
    def selectedName(self) -> str:
        if not 0 <= self._selected < len(self._shown):
            return ""
        group = self._shown[self._selected]
        return group.common_name or group.group.name

    @Property(QObject, constant=True)
    def species(self) -> DictListModel:
        return self.species_model

    @Slot(int)
    def select(self, index: int) -> None:
        """The group's possible species in taxonomic order, seen ones marked (as Scythebill's
        browser lists them, unseen ones grayed)."""
        if not 0 <= index < len(self._shown) or self._report is None:
            index = -1
        self._selected = index
        rows: list[dict[str, Any]] = []
        report = self._report
        if index >= 0 and report is not None:
            for taxon, seen in report.group_species(self._shown[index].group):
                scientific = full_name(taxon)
                rows.append({"taxonId": taxon.id, "name": taxon.common_name or scientific,
                             "scientific": scientific, "seen": seen})  # fmt: skip
        self._species_ids = [row["taxonId"] for row in rows]
        self._species_index = -1
        self.species_model.replace_all(rows)
        self.selectionChanged.emit()

    @Slot(int, int)
    def selectStep(self, index: int, step: int) -> None:
        if not self._shown:
            return
        target = max(0, min(len(self._shown) - 1, index + step))
        self.select(target)

    # ------------------------------------------------------------ one species

    @Property(int, notify=selectionChanged)
    def speciesIndex(self) -> int:
        return self._species_index

    @Property(str, notify=selectionChanged)
    def selectedSpeciesId(self) -> str:
        if not 0 <= self._species_index < len(self._species_ids):
            return ""
        return self._species_ids[self._species_index]

    @Slot(int)
    def selectSpecies(self, index: int) -> None:
        """Choose a species in the chosen group's list (-1: none)."""
        if not 0 <= index < len(self._species_ids):
            index = -1
        if index != self._species_index:
            self._species_index = index
            self.selectionChanged.emit()

    @Slot(int, int)
    def speciesStep(self, index: int, step: int) -> None:
        if self._species_ids:
            self.selectSpecies(max(0, min(len(self._species_ids) - 1, index + step)))

    def _select_species(self, taxon_id: str) -> bool:
        """``selectSpecies``: choose the species' order, family or genus in the list, then the
        species in it. False if it isn't in a listed group."""
        report = self._report
        taxon = None if report is None else report.taxonomy.get(taxon_id)
        group = parent_of_type_or_none(taxon, GROUP_TYPES[self._group_by])
        if group is None:
            return False
        for index, shown in enumerate(self._shown):
            if shown.group.id == group.id:
                self.select(index)
                if taxon_id in self._species_ids:
                    self.selectSpecies(self._species_ids.index(taxon_id))
                return True
        return False

    # ------------------------------------------------------------ jump to species

    @Property(QObject, notify=foundChanged)
    def found(self) -> DictListModel:
        return self.found_model

    @Slot(str)
    def findSpecies(self, text: str) -> None:
        """ "Jump to species": the species matching ``text`` that the report counts, as
        Scythebill's indexer offers only ``FamilyReportTotals.isPossible`` species."""
        taxa, report = self._app.browse_taxa, self._report
        found: list[str] = []
        if taxa is not None and report is not None and text.strip():

            def possible(taxon_id: str) -> bool:
                taxon = report.taxonomy.get(taxon_id)
                return (taxon is not None and taxon.type is TaxonType.SPECIES
                        and report.possible(taxon))  # fmt: skip

            # Filtered before the limit: on a small checklist, a common word ("warbler")
            # could otherwise leave its few possible species past the first matches.
            found = [match.taxon_id for match in taxa.search(text, limit=20, keep=possible)]
        self._found = found
        rows = []
        if report is not None:
            for taxon_id in found:
                taxon = report.taxonomy[taxon_id]
                scientific = full_name(taxon)
                rows.append({"name": taxon.common_name or scientific, "scientific": scientific})
        self.found_model.replace_all(rows)
        self.foundChanged.emit()

    @Slot(int, result=bool)
    def jumpToFound(self, index: int) -> bool:
        """Choose a found species: its group in the list, then the species in it."""
        if not 0 <= index < len(self._found):
            return False
        jumped = self._select_species(self._found[index])
        self.findSpecies("")
        return jumped
