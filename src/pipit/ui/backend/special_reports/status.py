"""Checklist status (Scythebill's ``ChecklistStatusReportPanel``): sightings with a chosen
status on their location's checklist. It doesn't use the Reports query. QML:
``special.status``."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.output.names import PlaceNames
from pipit.query.engine import EngineContext
from pipit.special.checklist_status import CHOICES, StatusPlace, checklist_status
from pipit.taxa.model import Taxon, TaxonType, full_name
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport
from pipit.ui.backend.special_reports.family import count_text

#: Countries Scythebill names with their parent in this report (``CODES_WITH_MULTIPLE_REGIONS``).
_NAMED_WITH_PARENT = frozenset({"XX", "RU", "ID"})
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
    updated = Signal()

    key = "status"
    label = "checklist status"
    uses_query = False

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._choice = "NOT_FOUND"
        self._places: list[StatusPlace] = []
        self._no_checklists = False
        self.rows_model = DictListModel(["heading", "placeId", "name", "scientific", "range",
                                         "custom"])  # fmt: skip

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._places = []
        self._no_checklists = False

    def count(self, context: EngineContext) -> list[StatusPlace] | None:
        checklists = self.checklists()
        if not checklists.has_checklists(context.taxonomy):
            self._no_checklists = True
            return None
        return checklist_status(context.query_list, checklists, context.taxonomy, self._choice,
                                context.resolve)  # fmt: skip

    def show(self, found: list[StatusPlace] | None) -> None:
        self._places = found or []
        rows: list[dict[str, Any]] = []
        if self._places:
            names = self.place_names()
            for place in self._places:
                rows.append({"heading": True, "placeId": place.xml_id,
                             "name": self._place_name(names, place.xml_id),
                             "scientific": "", "range": "", "custom": place.custom})  # fmt: skip
                for species in place.species:
                    found_range = expected_range(species)
                    rows.append({"heading": False, "placeId": place.xml_id,
                                 "name": species.common_name or species.name,
                                 "scientific": full_name(species),
                                 "range": found_range or "", "custom": place.custom})  # fmt: skip
        self.rows_model.replace_all(rows)
        self.updated.emit()

    @staticmethod
    def _place_name(names: PlaceNames, xml_id: str) -> str:
        """Its name, with its parent's for countries split across regions (Russia, Indonesia)."""
        place = names.places.get(xml_id)
        if place is None:
            return xml_id
        name = names.name(place)
        parent = names.places.get(place.parent) if place.parent else None
        if place.code in _NAMED_WITH_PARENT and parent is not None:
            return f"{name} ({names.name(parent)})"
        return name

    # ------------------------------------------------------------ for QML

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
        if not self._places:
            return f"No sightings with the status “{label}” on their location's checklist."
        species = sum(len(place.species) for place in self._places)
        places = len(self._places)
        where = "locations" if places != 1 else "location"
        return f"{count_text(species)} species at {count_text(places)} {where}"

    @Property(str, notify=updated)
    def note(self) -> str:
        """Scythebill's warning for species not on the checklist."""
        if self._choice != "NOT_FOUND" or not self._places:
            return ""
        return "These may be mistakes in your data: the wrong location, or the wrong species."

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Slot(int, result=bool)
    def isHeading(self, index: int) -> bool:
        rows = self.rows_model.rows()
        return not 0 <= index < len(rows) or bool(rows[index]["heading"])

    @Slot(int, result=str)
    def place(self, index: int) -> str:
        """The location a row is listed under (its ID)."""
        rows = self.rows_model.rows()
        return str(rows[index]["placeId"]) if 0 <= index < len(rows) else ""
