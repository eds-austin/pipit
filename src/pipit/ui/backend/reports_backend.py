"""The Reports screen for QML: a query built row by row (Scythebill's query fields, kept as
the very JSON Scythebill stores), run with ``pipit.query`` as soon as it changes, and the
results: Scythebill's totals line, the taxa (family headings, countable or not, lifers),
and the sightings of the chosen taxon.
"""

from __future__ import annotations

import copy
import datetime
import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QLocale, QMimeData, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from pipit.browse.species import place_label_parts
from pipit.domain import gson
from pipit.domain.partial_date import PartialDate
from pipit.domain.place_labels import PlaceLabel
from pipit.output.export_jobs import (
    CsvJob,
    EBirdJob,
    ExportKind,
    MadeTripReport,
    Outcome,
    PrintJob,
    SpreadsheetJob,
    TripReportJob,
    WordJob,
    letter_paper,
    print_options,
    spreadsheet_options,
    trip_report_options,
    uses_miles,
)
from pipit.output.names import display_names
from pipit.output.print_html import (
    NameSources,
    query_name,
    report_abbreviation,
    safe_file_name,
    short_date,
)
from pipit.query import stored
from pipit.query.engine import EngineContext, run_query
from pipit.query.engine import StoredQuery as ParsedQuery
from pipit.query.model import QSighting, QueryList
from pipit.query.other_taxonomies import OtherTaxonomy
from pipit.query.results import QueryResults
from pipit.query.session import Refused
from pipit.query.sorting import SORT_TYPES, SPECIES_SORT_LABELS
from pipit.query.stored import StoredQuery
from pipit.query.synthetic import REGION_NAMES, regions_for
from pipit.special.total_ticks import TYPES as TICK_TYPES
from pipit.storage.home_reports import follow_saved_reports, hidden_on_home, show_on_home
from pipit.storage.stored_query_ops import stored_queries, write_stored_queries
from pipit.storage.taxonomy_ops import list_taxonomies
from pipit.taxa.model import TaxonType, full_name
from pipit.taxa.sighting_taxon import Resolved, SightingTaxonType
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.export_runner import ExportRunner
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.sighting_rows import STATUS_CHOICES, sighting_row

log = logging.getLogger(__name__)
RUN_DELAY_MS = 150
HYBRID_SIGN = " \u00d7 "  # a multiplication sign between a hybrid's parents
CHOICE_LIMIT = 40

#: The field types in Scythebill's menu order (``QueryPanel.FIELD_TYPE_TO_TITLE``), each
#: with its label, the editor QML shows, its comparisons ("type" in the JSON) and the
#: value a new field starts with.
FIELD_TYPES: list[dict[str, Any]] = [
    {"type": "LOCATION", "label": "Location", "editor": "place",
     "options": [["IN", "is in"], ["NOT_IN", "is not in"], ["IS", "is"], ["IS_NOT", "is not"],
                 ["IS_NEARER_THAN", "is nearer than"], ["IS_NOT_SET", "is not set"]],
     "default": {"type": "IN"}},
    {"type": "DATE", "label": "Date", "editor": "dates",
     "options": [["DURING", "is during"], ["BETWEEN", "is between"], ["AFTER", "is after"],
                 ["BEFORE", "is before"], ["THIS_YEAR", "is this year"], ["TODAY", "is today"],
                 ["NOT_DURING", "is not during"], ["NOT_SET", "is not set"]],
     "default": {"type": "DURING"}},
    {"type": "USER", "label": "Observers", "editor": "user",
     "options": [["INCLUDES", "include"], ["DOES_NOT_INCLUDE", "do not include"],
                 ["IS_ONLY", "are only"], ["ARE_EMPTY", "are empty"]],
     "default": {"type": "INCLUDES"}},
    {"type": "FIRST_SIGHTINGS", "label": "First records (lifers)", "editor": "none",
     "options": [["HIGHLIGHTED", "highlighted"], ["INCLUDED", "included"]],
     "default": {"type": "HIGHLIGHTED"}},
    {"type": "ALLOW_HEARD_ONLY", "label": "Heard only", "editor": "heard",
     "options": [], "default": False},
    {"type": "SPECIES_STATUS", "label": "IUCN Redlist", "editor": "iucn",
     "options": [["IS", "is"], ["IS_NOT", "is not"], ["IS_OR_WORSE", "is or worse"]],
     "default": {"type": "IS", "statusId": "LC"}},
    {"type": "SIGHTING_STATUS", "label": "Status", "editor": "status",
     "options": [["IS", "is"], ["IS_NOT", "is not"], ["ANY", "is any"]],
     "default": {"type": "IS", "statusId": "none"}},
    {"type": "BREEDING_CODE", "label": "Breeding code", "editor": "breeding",
     "options": [["IS", "is"], ["IS_AT_LEAST", "is at least"], ["IS_NOT", "is not"],
                 ["ANY", "is any"]],
     "default": {"type": "IS", "level": "CONFIRMED"}},
    {"type": "PHOTOGRAPHED", "label": "Photographed", "editor": "none",
     "options": [["HAS_PHOTO", "has a photo"], ["HAS_NO_PHOTO", "has no photo"],
                 ["HAS_FAVORITE", "has a favorite photo"],
                 ["HAS_NO_FAVORITE", "has no favorite photo"]],
     "default": {"type": "HAS_PHOTO"}},
    {"type": "SIGHTING_NOTES", "label": "Sighting notes", "editor": "text",
     "options": [["CONTAINS", "contains"], ["DOES_NOT_CONTAIN", "does not contain"],
                 ["IS_EXACTLY", "is exactly"], ["STARTS_WITH_WORD", "starts with the word"],
                 ["CONTAINS_CASE_SENSITIVE", "contains (case-sensitive)"],
                 ["DOES_NOT_CONTAIN_CASE_SENSITIVE", "does not contain (case-sensitive)"],
                 ["IS_EXACTLY_CASE_SENSITIVE", "is exactly (case-sensitive)"],
                 ["STARTS_WTIH_WORD_CASE_SENSITIVE", "starts with the word (case-sensitive)"]],
     "default": {"type": "CONTAINS", "text": ""}},
    {"type": "VISIT_COMMENTS", "label": "Visit comments", "editor": "text",
     "options": None, "default": {"type": "CONTAINS", "text": ""}},
    {"type": "SEX_AGE", "label": "Sex and age", "editor": "none",
     "options": [["IS_FEMALE", "is female"], ["IS_MALE", "is male"], ["IS_ADULT", "is adult"],
                 ["IS_IMMATURE", "is immature"]],
     "default": {"type": "IS_FEMALE"}},
    {"type": "TIMES_SIGHTED", "label": "Times sighted", "editor": "count",
     "options": [["EXACTLY", "exactly"], ["AT_MOST", "at most"], ["AT_LEAST", "at least"],
                 ["LESS_THAN", "less than"], ["MORE_THAN", "more than"]],
     "default": {"type": "EXACTLY", "count": 1}},
    {"type": "FAMILY", "label": "Family or order", "editor": "family",
     "options": [["IS_IN", "is in"], ["IS_NOT_IN", "is not in"]],
     "default": {"type": "IS_IN"}},
    {"type": "SUBSPECIES_ALLOCATED", "label": "Subspecies", "editor": "none",
     "options": [["IS", "is assigned"], ["IS_NOT", "is not assigned"]],
     "default": {"type": "IS"}},
    {"type": "SP_OR_HYBRID", "label": "Sp./Hybrid", "editor": "sphybrid",
     "options": [["IS", "is"], ["IS_NOT", "is not"]],
     "default": {"type": "IS", "statusType": "SP"}},
]  # fmt: skip
FIELD_TYPES[10]["options"] = FIELD_TYPES[9]["options"]  # visit comments: same as notes
_BY_TYPE = {spec["type"]: spec for spec in FIELD_TYPES}
#: Each value's keys in its Scythebill ``Persisted`` class's field order (Gson writes them so).
_VALUE_ORDER = {
    "LOCATION": ("type", "id", "milesOrKilometers", "distance"),
    "DATE": ("type", "from", "to"),
    "USER": ("type", "id"),
    "FIRST_SIGHTINGS": ("type", "id", "query"),
    "SPECIES_STATUS": ("type", "statusId"),
    "SIGHTING_STATUS": ("type", "statusId"),
    "BREEDING_CODE": ("type", "level"),
    "SIGHTING_NOTES": ("type", "text"),
    "VISIT_COMMENTS": ("type", "text"),
    "TIMES_SIGHTED": ("type", "count"),
    "FAMILY": ("type", "id"),
    "SP_OR_HYBRID": ("type", "statusType"),
}
OPERATIONS = [["ALL", "And"], ["ANY", "Or"], ["NEVER", "Never"], ["NEVER_ALL", "Never All"]]
DEPTHS = [["species", "Species"], ["group", "Groups"], ["subspecies", "Subspecies"]]
IUCN_CHOICES = [["LC", "Least concern"], ["NE", "Not evaluated"], ["DD", "Data deficient"],
                ["NT", "Near threatened"], ["VU", "Vulnerable"], ["EN", "Endangered"],
                ["CR", "Critically endangered"], ["EW", "Extinct in the wild"],
                ["EX", "Extinct"]]  # fmt: skip
BREEDING_CHOICES = [["CONFIRMED", "Confirmed"], ["CONFIRMED_PROBABLE", "Confirmed or probable"],
                    ["PROBABLE", "Probable"], ["POSSIBLE", "Possible"]]  # fmt: skip
SP_CHOICES = [["SP", "a sp."], ["HYBRID", "a hybrid"], ["NEITHER", "neither"]]


#: Total ticks' kinds by name (``TotalTickType``): "COUNTRY" is "Country".
TICK_LABELS = dict(TICK_TYPES)


def _with_commas(number: int) -> str:
    return f"{number:,d}"


def totals_text(results: QueryResults, depth: TaxonType) -> str:
    """``ReportsPanel.queryResultsUpdated``: "Total species: 1,234 (groups: 1,300, 5 "sp.")"."""
    species = results.countable_species_size(False)
    total = f"Total species: {_with_commas(species)}"
    others = []
    if depth is not TaxonType.SPECIES:
        groups = results.countable_groups_size(False)
        if groups != species:
            others.append(f"groups: {_with_commas(groups)}")
        if depth is TaxonType.SUBSPECIES:
            subspecies = results.countable_subspecies_size(False)
            if subspecies != groups:
                others.append(f"ssps: {_with_commas(subspecies)}")
    spuh = results.spuh_count()
    if spuh:
        others.append(f'{_with_commas(spuh)} "sp."')
    return total + (f" ({', '.join(others)})" if others else "")


class ReportsBackend(QObject):
    queryChanged = Signal()
    resultsChanged = Signal()
    selectionChanged = Signal()
    savedChanged = Signal()
    printingChanged = Signal()  # the export options
    exportsChanged = Signal()  # an export started or finished
    tripReportChanged = Signal()

    def __init__(
        self, app: AppController, open_url: Callable[[QUrl], object] = QDesktopServices.openUrl
    ) -> None:
        super().__init__()
        self._app = app
        self._open_url = open_url
        self.exports = ExportRunner(self._app.message.emit)
        self.exports.busyChanged.connect(self.exportsChanged)
        self._trip_report: MadeTripReport | None = None
        self._rows: list[dict[str, Any]] = []
        self._depth = TaxonType.SPECIES
        self._results: QueryResults | None = None
        self._error = ""
        self._totals = ""
        self._families = ""
        self._selected = -1
        self._places: dict[str, PlaceLabel] | None = None  # loaded when first needed
        self._place_texts: dict[str, str] | None = None
        self.rows_model = DictListModel(["type", "operation", "label", "editor", "options",
                                         "value"])  # fmt: skip
        self.results_model = DictListModel(
            ["heading", "name", "scientific", "countable", "lifer", "sightings"]
        )
        self.sightings_model = DictListModel(["date", "time", "place", "count", "details"])
        self.choices_model = DictListModel(["key", "name", "path"])
        self.saved_model = DictListModel(["name", "kind", "loadable", "onHome"])
        self._saved: list[StoredQuery] = []
        self._current_saved = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(RUN_DELAY_MS)
        self._timer.timeout.connect(self.run)
        app.listChanged.connect(self._list_changed)
        app.dataChanged.connect(self._data_changed)
        app.taxaReadyChanged.connect(self._data_changed)
        self._rows = [self._new_row("LOCATION", "ALL")]
        self._publish_rows()
        self._load_saved()

    # ------------------------------------------------------------ the list

    @Slot()
    def _list_changed(self) -> None:
        self._rows = [self._new_row("LOCATION", "ALL")]
        self._current_saved = ""
        self._publish_rows()
        self._data_changed()

    @Slot()
    def _data_changed(self) -> None:
        self._load_saved()
        self._places = self._place_texts = None
        self._schedule()

    def _query_list(self) -> QueryList | None:
        session = self._app.list_session
        return None if session is None else session.query_list

    def _place_label_parts(self) -> dict[str, PlaceLabel]:
        database = self._app.database
        if database is None:
            return {}
        if self._places is None:
            self._places = place_label_parts(database.connection)
        return self._places

    def _place_labels(self) -> dict[str, str]:
        if self._place_texts is None or self._places is None:
            parts = self._place_label_parts()
            self._place_texts = {xml_id: label.text for xml_id, label in parts.items()}
        return self._place_texts

    def _birds_only(self, what: str) -> bool:
        """Save for eBird is always of the birds, as in Scythebill: say so when one of the
        list's own taxonomies is being browsed (True: don't go on). Everything else works in
        it."""
        if self._app.browse_extended is None:
            return False
        self._app.message.emit(f"{what} works in the birds; choose AviList or "
                               "eBird/Clements on Taxonomies (Ctrl+8)")  # fmt: skip
        return True

    def _context(self) -> EngineContext | None:
        """The birds, or the list's own taxonomy being browsed, at the chosen depth."""
        return self._app.browse_context(self._depth)

    # ------------------------------------------------------------ the query rows

    def _new_row(self, field_type: str, operation: str) -> dict[str, Any]:
        return {"type": field_type, "bool": operation,
                "value": copy.deepcopy(_BY_TYPE[field_type]["default"])}  # fmt: skip

    def _publish_rows(self) -> None:
        self.rows_model.replace_all([
            {"type": row["type"], "operation": row["bool"],
             "label": _BY_TYPE[row["type"]]["label"], "editor": _BY_TYPE[row["type"]]["editor"],
             "options": _BY_TYPE[row["type"]]["options"],
             "value": row["value"] if isinstance(row["value"], dict) else {"value": row["value"]}}
            for row in self._rows
        ])  # fmt: skip
        self.queryChanged.emit()
        self._schedule()

    def query_json(self) -> str:
        """The query exactly as Scythebill stores it (``StoredQueries.persist``): each field as
        type, value, bool; each value's keys in its ``Persisted`` class order (Gson)."""
        fields = []
        for row in self._rows:
            value = row["value"]
            if isinstance(value, dict):
                order = _VALUE_ORDER.get(row["type"], ("type",))
                value = {key: value[key] for key in order if value.get(key) is not None}
            fields.append({"type": row["type"], "value": value, "bool": row["bool"]})
        return gson.dumps({"fields": fields})

    @Slot(str)
    def showQuery(self, text: str) -> None:
        """Put this query in the builder (not tied to a saved report)."""
        self._current_saved = ""
        self.set_query_json(text)
        self.savedChanged.emit()

    def set_query_json(self, text: str) -> None:
        data = json.loads(text)
        legacy = data.get("type")
        self._rows = [
            {"type": field["type"], "bool": field.get("bool", legacy) or "ALL",
             "value": field.get("value")}
            for field in data["fields"]
        ]  # fmt: skip
        self._publish_rows()

    @Property(str, notify=queryChanged)
    def queryJson(self) -> str:
        return self.query_json()

    @Slot()
    def addRow(self) -> None:
        """Scythebill adds the first field type not used yet (Date if all are)."""
        used = {row["type"] for row in self._rows}
        field_type = next((spec["type"] for spec in FIELD_TYPES if spec["type"] not in used),
                          "DATE")  # fmt: skip
        self._rows.append(self._new_row(field_type, "ALL"))
        self._publish_rows()

    @Slot(int)
    def removeRow(self, index: int) -> None:
        if 0 <= index < len(self._rows):
            del self._rows[index]
            if not self._rows:
                self._rows = [self._new_row("LOCATION", "ALL")]
            self._publish_rows()

    @Slot(int, str)
    def setRowType(self, index: int, field_type: str) -> None:
        if (0 <= index < len(self._rows) and field_type in _BY_TYPE
                and self._rows[index]["type"] != field_type):  # fmt: skip
            self._rows[index] = self._new_row(field_type, self._rows[index]["bool"])
            self._publish_rows()

    @Slot(int, str)
    def setRowOperation(self, index: int, operation: str) -> None:
        if 0 <= index < len(self._rows):
            self._rows[index]["bool"] = operation
            self._publish_rows()

    @Slot(int, str, "QVariant")
    def setRowValue(self, index: int, key: str, value: Any) -> None:
        """Set one key of the row's JSON value ("" or None removes it, as Gson omits nulls);
        the heard-only field's value is the whole value (true, false or null)."""
        if not 0 <= index < len(self._rows):
            return
        row = self._rows[index]
        if key == "count" and value is not None:
            value = int(value)  # Gson writes an int ("5", not "5.0")
        elif key == "distance" and value is not None:
            value = float(value)  # a Float ("150.0")
        if row["type"] == "ALLOW_HEARD_ONLY":
            row["value"] = value
        elif value is None or value == "":
            row["value"].pop(key, None)
        else:
            row["value"][key] = value
        self._publish_rows()

    @Slot(str)
    def compareAt(self, place_id: str) -> None:
        """``YearComparisonPanel.compareAt``: the query's (first) place row becomes "is in"
        ``place_id``, keeping its other rows; with no place row, one is added."""
        value = {"type": "IN", "id": place_id}
        for row in self._rows:
            if row["type"] == "LOCATION":
                row["value"] = value
                break
        else:
            self._rows.append({"type": "LOCATION", "bool": "ALL", "value": value})
        self._publish_rows()

    @Slot()
    def resetQuery(self) -> None:
        self._rows = [self._new_row("LOCATION", "ALL")]
        self._publish_rows()

    # ------------------------------------------------------------ saved reports

    def _load_saved(self) -> None:
        database = self._app.database
        self._saved = stored_queries(database.connection) if database is not None else []
        hidden = hidden_on_home(database.connection) if database is not None else set()
        if self._current_saved not in {query.name for query in self._saved}:
            self._current_saved = ""
        self.saved_model.reset([
            {"name": query.name,
             "loadable": query.type == stored.REPORTS
             or (query.ticks_type or "") in TICK_LABELS,
             "onHome": query.type == stored.REPORTS and query.name not in hidden,
             "kind": "" if query.type == stored.REPORTS
             else f"Total ticks ({TICK_LABELS.get(query.ticks_type or '', '?')})"}
            for query in self._saved
        ])  # fmt: skip
        self.savedChanged.emit()
        self.queryChanged.emit()

    def _save(self, queries: list[StoredQuery], label: str,
              renamed: tuple[str, str] | None = None) -> bool:  # fmt: skip
        """Write the saved reports; Home's setting follows a renamed or deleted one."""

        def write(connection: Any) -> None:
            write_stored_queries(connection, queries)
            follow_saved_reports(connection, [query.name for query in queries], renamed)

        return self._app.edits.apply(label, write) is not None

    @Property(str, notify=savedChanged)
    def currentSaved(self) -> str:
        """The saved report the query was loaded from or saved as ("" if none)."""
        return self._current_saved

    @Property(int, notify=savedChanged)
    def currentSavedIndex(self) -> int:
        return next((i for i, q in enumerate(self._saved) if q.name == self._current_saved), -1)

    @Property(bool, notify=queryChanged)
    def savedEdited(self) -> bool:
        """The query differs from the saved report it came from."""
        saved = next((q for q in self._saved if q.name == self._current_saved), None)
        return (
            saved is not None
            and stored.canonicalize_query_json(self.query_json()) != saved.query_json
        )

    @Slot(str, result=bool)
    def nameTaken(self, name: str) -> bool:
        return any(query.name == name for query in self._saved)

    @Slot(int, result=str)
    def loadSaved(self, index: int) -> str:
        """Load a saved report into the query. For a total ticks report (``StoredQueriesPanel
        .openReport``), its kind ("COUNTRY"), for the caller to open total ticks with; else ""."""
        if not 0 <= index < len(self._saved):
            return ""
        query = self._saved[index]
        kind = query.ticks_type or ""
        if query.type == stored.TOTAL_TICKS and kind not in TICK_LABELS:
            self._app.message.emit(f"“{query.name}” can't be read")
            return ""
        try:
            self.set_query_json(query.query_json)
        except (ValueError, KeyError, TypeError, AttributeError):
            self._app.message.emit(f"“{query.name}” can't be read")
            return ""
        self._current_saved = query.name
        self.savedChanged.emit()
        self.queryChanged.emit()
        return kind

    @Slot(str, str, result=bool)
    def saveTicks(self, name: str, kind: str) -> bool:
        """``addTotalTicksQuery``: the query as a total ticks report of this kind, persisted as
        "COUNTRY/" + its JSON (one of the same name is replaced, in place)."""
        name = name.strip()
        if not name or kind not in TICK_LABELS:
            return False
        verb = "Replaced" if self.nameTaken(name) else "Saved"
        persisted = f"{kind}/{self.query_json()}"
        return self._save(stored.add(self._saved, name, persisted, stored.TOTAL_TICKS),
                          f"{verb} report “{name}”")  # fmt: skip

    @Slot(str, result=bool)
    def saveAs(self, name: str) -> bool:
        """Save the query under this name (one of the same name is replaced, in place)."""
        name = name.strip()
        if not name:
            return False
        verb = "Replaced" if self.nameTaken(name) else "Saved"
        if not self._save(stored.add(self._saved, name, self.query_json()),
                          f"{verb} report “{name}”"):  # fmt: skip
            return False
        self._current_saved = name
        self.savedChanged.emit()
        self.queryChanged.emit()
        return True

    @Slot(int, str, result=bool)
    def renameSaved(self, index: int, name: str) -> bool:
        name = name.strip()
        if not 0 <= index < len(self._saved) or not name or self.nameTaken(name):
            return False
        old = self._saved[index].name
        if not self._save(stored.rename(self._saved, old, name), f"Renamed report “{name}”",
                          (old, name)):  # fmt: skip
            return False
        if self._current_saved == old:
            self._current_saved = name
            self.savedChanged.emit()
        return True

    @Slot(int)
    def deleteSaved(self, index: int) -> None:
        if 0 <= index < len(self._saved):
            name = self._saved[index].name
            self._save(stored.remove(self._saved, name), f"Deleted report “{name}”")

    @Slot(int)
    def toggleOnHome(self, index: int) -> None:
        """Show a saved report on Home, or take it off (Pipit's own setting, outside the
        file Scythebill reads)."""
        if not 0 <= index < len(self._saved) or self._saved[index].type != stored.REPORTS:
            return
        database = self._app.database
        if database is None:
            return
        name = self._saved[index].name
        shown = name in hidden_on_home(database.connection)
        label = f"Showed “{name}” on Home" if shown else f"Took “{name}” off Home"
        self._app.edits.apply(label, lambda c: show_on_home(c, name, shown))

    @Slot(int, int)
    def moveSaved(self, from_index: int, to_index: int) -> None:
        moved = stored.move(self._saved, from_index, to_index)
        if moved != self._saved:
            self._save(moved, f"Moved report “{self._saved[from_index].name}”")

    @Property(QObject, constant=True)
    def saved(self) -> DictListModel:
        return self.saved_model

    @Property(int, notify=savedChanged)
    def loadableSavedCount(self) -> int:
        return sum(1 for row in self.saved_model.rows() if row["loadable"])

    @Slot(int, int, result=int)
    def savedLoadableFrom(self, index: int, by: int) -> int:
        """The next saved report that can be loaded, ``by`` (1 or -1) from ``index`` (from
        -1: the first); ``index`` itself at either end, -1 with none."""
        rows = self.saved_model.rows()
        loadable = [i for i, row in enumerate(rows) if row["loadable"]]
        if not loadable:
            return -1
        if index < 0:
            return loadable[0]
        following = [i for i in loadable if (i > index if by > 0 else i < index)]
        if not following:
            return index if index in loadable else loadable[0]
        return following[0] if by > 0 else following[-1]

    # ------------------------------------------------------------ choices for editors

    @Slot(str, str)
    def findChoices(self, kind: str, text: str) -> None:
        """Places (with synthetic regions), families and orders, or observers matching
        ``text``, for a row's picker."""
        needle = text.strip().casefold()
        found: list[dict[str, str]] = []  # "key" is the id (QML reserves "id")
        query_list = self._query_list()
        if kind == "place" and query_list is not None:
            for region, _places in regions_for(query_list).items():
                name = REGION_NAMES.get(region, region)
                if not needle or needle in name.casefold():
                    found.append({"key": region, "name": name, "path": "Region"})
            for xml_id, place in query_list.places.items():
                if not needle or needle in place.name.casefold():
                    label = self._place_label_parts().get(xml_id)
                    found.append({"key": xml_id, "name": place.name,
                                  "path": "" if label is None else label.where})  # fmt: skip
        elif kind == "family":
            taxa = self._app.browse_taxa
            if taxa is not None:
                for taxon in taxa.display.walk():
                    if taxon.type in (TaxonType.FAMILY, TaxonType.ORDER):
                        common = taxon.common_name or ""
                        if (
                            not needle
                            or needle in taxon.name.casefold()
                            or (needle in common.casefold())
                        ):
                            kind_name = "Order" if taxon.type is TaxonType.ORDER else "Family"
                            found.append({"key": taxon.id, "name": common or taxon.name,
                                          "path": f"{kind_name} · {taxon.name}"})  # fmt: skip
        elif kind == "user":
            database = self._app.database
            if database is not None:
                for xml_id, name, abbreviation in database.connection.execute(
                    "SELECT xml_id, name, abbreviation FROM users ORDER BY ord"
                ):
                    label = name or abbreviation or xml_id
                    if not needle or needle in label.casefold():
                        found.append({"key": xml_id, "name": label, "path": abbreviation or ""})
        self.choices_model.replace_all(found[:CHOICE_LIMIT])

    @Slot(str, str, result=str)
    def choiceName(self, kind: str, choice_id: str) -> str:
        """The name shown for a row's chosen place, family or observer."""
        if not choice_id:
            return ""
        if kind == "place":
            if choice_id in REGION_NAMES:
                return REGION_NAMES[choice_id]
            query_list = self._query_list()
            place = None if query_list is None else query_list.places.get(choice_id)
            return place.name if place else choice_id
        if kind == "family":
            taxa = self._app.browse_taxa
            taxon = None if taxa is None else taxa.display.get(choice_id)
            return (taxon.common_name or taxon.name) if taxon else choice_id
        database = self._app.database
        if database is not None:
            found = database.connection.execute(
                "SELECT coalesce(name, abbreviation) FROM users WHERE xml_id = ?", (choice_id,)
            ).fetchone()
            if found:
                return str(found[0])
        return choice_id

    # ------------------------------------------------------------ running

    def _schedule(self) -> None:
        self._timer.start()

    def run_now(self) -> None:
        """Tests and screenshots: skip the settle delay."""
        self._timer.stop()
        self.run()

    @Slot()
    def run(self) -> None:
        context = self._context()
        self._selected = -1
        if context is None:
            self._results = None
            self._error = ""
            self._totals = ""
            self.results_model.replace_all([])
            self.sightings_model.replace_all([])
            self.resultsChanged.emit()
            self.selectionChanged.emit()
            return
        session = self._app.list_session
        assert session is not None  # there's a context
        results = session.run(context, self.query_json(),
                              lambda run: run_query(run.query, context), "query")  # fmt: skip
        if isinstance(results, Refused):
            self._results = None
            self._error = results.message
            self._totals = ""
            self.results_model.replace_all([])
        else:
            self._results = results
            self._error = ""
            self._totals = totals_text(results, self._depth)
            self._families = f"Families: {_with_commas(results.family_count())}"
            lifers = {row for row, note in results.annotations.items() if note == "lifer"}
            self.results_model.replace_all([self._row(results, r, lifers) for r in results.taxa])
        self.sightings_model.replace_all([])
        self.resultsChanged.emit()
        self.selectionChanged.emit()

    def _row(self, results: QueryResults, resolved: Resolved, lifers: set[int]) -> dict[str, Any]:
        heading = resolved.smallest_type is TaxonType.FAMILY
        if heading:
            taxon = resolved.taxon
            return {"heading": True, "name": taxon.common_name or taxon.name,
                    "scientific": taxon.name, "countable": True, "lifer": False,
                    "sightings": 0}  # fmt: skip
        found = self._sightings_of(results, resolved)
        separator = HYBRID_SIGN if resolved.type is SightingTaxonType.HYBRID else "/"
        common = separator.join(t.common_name or t.name for t in resolved.taxa)
        scientific = separator.join(full_name(t) for t in resolved.taxa)
        return {"heading": False, "name": common, "scientific": scientific,
                "countable": results.is_countable(resolved),
                "lifer": any(s.row in lifers for s in found), "sightings": len(found)}  # fmt: skip

    @staticmethod
    def _sightings_of(results: QueryResults, resolved: Resolved) -> list[QSighting]:
        if resolved.type is SightingTaxonType.SINGLE:
            return results.sightings.get(resolved.taxon.id, [])
        return results.non_single.get(resolved.sighting_taxon, [])

    @Property(str, notify=resultsChanged)
    def totals(self) -> str:
        return self._totals

    @Property(str, notify=resultsChanged)
    def families(self) -> str:
        return self._families if self._results is not None else ""

    @Property(str, notify=resultsChanged)
    def error(self) -> str:
        return self._error

    @Property(int, notify=resultsChanged)
    def sightingCount(self) -> int:
        return 0 if self._results is None else self._results.sightings_count()

    # ------------------------------------------------------------ depth

    @Property(str, notify=queryChanged)
    def depth(self) -> str:
        return self._depth.name.lower()

    @Slot(str)
    def setDepth(self, depth: str) -> None:
        wanted = TaxonType[depth.upper()]
        if wanted is not self._depth:
            self._depth = wanted
            self.queryChanged.emit()
            self._schedule()

    # ------------------------------------------------------------ chosen taxon

    @Property(int, notify=selectionChanged)
    def selectedIndex(self) -> int:
        return self._selected

    @Slot(int)
    def select(self, index: int) -> None:
        results = self._results
        if results is None or not 0 <= index < len(results.taxa):
            return
        if results.taxa[index].smallest_type is TaxonType.FAMILY:
            return
        self._selected = index
        found = self._sightings_of(results, results.taxa[index])
        rows = sorted(found, key=lambda s: s.recency, reverse=True)
        labels = self._place_labels()
        self.sightings_model.replace_all([sighting_row(s, labels) for s in rows])
        self.selectionChanged.emit()

    @Slot(int, int)
    def selectStep(self, index: int, step: int) -> None:
        """Choose the row at ``index``, skipping family headings in the direction of
        ``step``."""
        results = self._results
        if results is None or not results.taxa:
            return
        index = max(0, min(index, len(results.taxa) - 1))
        direction = 1 if step >= 0 else -1
        while 0 <= index < len(results.taxa) and (
            results.taxa[index].smallest_type is TaxonType.FAMILY
        ):
            index += direction
        if 0 <= index < len(results.taxa):
            self.select(index)

    # ------------------------------------------------------------ printing

    @Property("QVariantMap", notify=printingChanged)
    def printOptions(self) -> dict[str, Any]:
        """Scythebill's Print options, as last chosen."""
        settings = self._app.settings
        return {key: getattr(settings, f"print_{name}") for key, name in _PRINT_SETTINGS.items()}

    @Property(bool, notify=exportsChanged)
    def printing(self) -> bool:
        return self.exports.busy(ExportKind.PRINT)

    @Property("QVariantList", constant=True)
    def sortTypes(self) -> list[list[str]]:
        """Each sort: [key, label for species, label for sightings]."""
        return [[key, SPECIES_SORT_LABELS[key], _SIGHTING_SORT_LABELS[key]]
                for key in SORT_TYPES]  # fmt: skip

    @Slot("QVariantMap")
    def printReport(self, options: dict[str, Any]) -> None:
        """Print as Scythebill does: the page is written to a temporary file named after the
        report, and the browser opens it and prints."""
        database = self._app.database
        taxa = self._app.browse_taxa
        pack = self._app.pack
        if database is None or taxa is None or pack is None or self.printing:
            return
        self._app.update_settings(**{f"print_{name}": options[key]
                                     for key, name in _PRINT_SETTINGS.items()
                                     if key in options})  # fmt: skip
        job = PrintJob(Path(database.path), pack.path, taxa.display, self._depth,
                       self.query_json(), Path(database.path).stem,
                       short_date(PartialDate.of(*_today())), print_options(self._app.settings),
                       self._app.browse_extended)  # fmt: skip
        self.exports.start(ExportKind.PRINT, job, self.open_written)

    def open_written(self, outcome: Outcome | None) -> None:
        """Open what an export wrote (the page to print, the spreadsheet, the document)."""
        if outcome is not None and outcome.path is not None:
            self._open_url(QUrl.fromLocalFile(str(outcome.path)))

    # ------------------------------------------------------------ spreadsheets

    @Property("QVariantMap", notify=printingChanged)
    def spreadsheetOptions(self) -> dict[str, Any]:
        """Scythebill's Save as spreadsheet options, as last chosen."""
        settings = self._app.settings
        return {key: getattr(settings, f"xlsx_{name}") for key, name in _XLSX_SETTINGS.items()}

    def _other_taxonomies(self, extended: str | None, wanted: bool) -> tuple[OtherTaxonomy, ...]:
        """The list's taxonomies other than ``extended`` (the birds' None among them), each
        in the taxonomy its sightings are shown in on their own; none unless ``wanted``."""
        database = self._app.database
        if not wanted or database is None:
            return ()
        ids = [None, *(found.taxonomy_id for found in list_taxonomies(database.connection))]
        found: list[OtherTaxonomy] = []
        for taxonomy_id in ids:
            taxa = self._app.taxa_for_sighting(taxonomy_id) if taxonomy_id != extended else None
            if taxa is not None:
                found.append((taxonomy_id, taxa.display))
        return tuple(found)

    @Property(bool, notify=queryChanged)
    def hasOtherTaxonomies(self) -> bool:
        """Whether the list has a taxonomy of its own, so a report has others to show
        (Scythebill's dialogs only offer "show all taxonomies" then)."""
        database = self._app.database
        return database is not None and bool(list_taxonomies(database.connection))

    @Property(bool, notify=queryChanged)
    def hasObservers(self) -> bool:
        database = self._app.database
        if database is None:
            return False
        return database.connection.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

    @Property(bool, notify=exportsChanged)
    def savingSpreadsheet(self) -> bool:
        return self.exports.busy(ExportKind.SPREADSHEET)

    def _query_names(self) -> tuple[ParsedQuery, NameSources] | None:
        """The query and what names its fields, or None without a list or a usable query."""
        context = self._context()
        session = self._app.list_session
        if context is None or session is None:
            return None
        query = session.parse(self.query_json())
        if isinstance(query, Refused):
            return None
        users = session.user_names()
        place_names = {xml_id: place.name for xml_id, place in context.query_list.places.items()}
        pack = self._app.pack
        if pack is not None:
            bundle = pack.location_display_names()
            place_names.update(display_names(context.query_list.places, bundle))
        place_names.update(REGION_NAMES)
        return query, NameSources(place_names, users, context.taxonomy)

    @Slot(result=str)
    def spreadsheetFileName(self) -> str:
        """``SaveAsXlsAction``'s suggestion: "report-<abbreviation>.xlsx", else "report.xlsx"."""
        found = self._query_names()
        abbreviation = None if found is None else report_abbreviation(*found)
        if abbreviation is None:
            return "report.xlsx"
        return f"{safe_file_name(f'report-{abbreviation}', 'report')}.xlsx"

    @Slot(result=str)
    def queryName(self) -> str:
        """``QueryPanel.getQueryName``: "Washington 2024", or "" for a query that names
        nothing."""
        found = self._query_names()
        return "" if found is None else query_name(*found) or ""

    @Slot("QVariantMap", QUrl)
    def saveSpreadsheet(self, options: dict[str, Any], url: QUrl) -> None:
        """Save as spreadsheet, as Scythebill does: the .xlsx is written, then opened."""
        database = self._app.database
        taxa = self._app.browse_taxa
        pack = self._app.pack
        if database is None or taxa is None or pack is None or self.savingSpreadsheet:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".xlsx":
            path = path.with_name(path.name + ".xlsx")
        self._app.update_settings(**{f"xlsx_{name}": options[key]
                                     for key, name in _XLSX_SETTINGS.items()
                                     if key in options})  # fmt: skip
        job = SpreadsheetJob(
            Path(database.path),
            pack.path,
            taxa.display,
            self._depth,
            self.query_json(),
            spreadsheet_options(self._app.settings),
            path,
            self._app.browse_extended,
            self._other_taxonomies(
                self._app.browse_extended, self._app.settings.xlsx_show_all_taxonomies
            ),
        )
        self.exports.start(ExportKind.SPREADSHEET, job, self.open_written)

    # ------------------------------------------------------------ eBird

    @Property(bool, notify=exportsChanged)
    def savingEBird(self) -> bool:
        return self.exports.busy(ExportKind.EBIRD)

    @Slot(result=str)
    def ebirdFileName(self) -> str:
        """``EbirdExportAction``'s suggestion: "eBird-export-<abbreviation>.csv"."""
        name = str(self.spreadsheetFileName())  # "report-<abbreviation>.xlsx" or "report.xlsx"
        if name == "report.xlsx":
            return "eBird-export.csv"
        return "eBird-export-" + name.removeprefix("report-").removesuffix(".xlsx") + ".csv"

    @Slot(QUrl)
    def saveForEBird(self, url: QUrl) -> None:
        """Save for eBird, as Scythebill does: Record Format CSV, split past 900K into
        "name-1.csv" and so on."""
        if self._birds_only("Saving for eBird"):
            return
        database = self._app.database
        pack = self._app.pack
        if database is None or pack is None or self.savingEBird:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".csv":
            path = path.with_name(path.name + ".csv")
        job = EBirdJob(Path(database.path), pack.path, self.query_json(), path)
        self.exports.start(ExportKind.EBIRD, job)

    # ------------------------------------------------------------ Scythebill CSV

    @Property(bool, notify=exportsChanged)
    def savingCsv(self) -> bool:
        return self.exports.busy(ExportKind.CSV)

    @Slot(result=str)
    def scythebillCsvFileName(self) -> str:
        """``ScythebillCsvExportAction``: "export-<list>-<abbreviation or today>.csv"."""
        database = self._app.database
        list_name = Path(database.path).stem if database is not None else "list"
        name = str(self.spreadsheetFileName())
        if name == "report.xlsx":
            year, month, day = _today()
            suffix = f"{year:04d}-{month:02d}-{day:02d}"
        else:
            suffix = name.removeprefix("report-").removesuffix(".xlsx")
        return f"export-{list_name}-{suffix}.csv"

    @Slot(result=str)
    def scythebillCsvAllFileName(self) -> str:
        """The same for every taxonomy: "export-<list>-<abbreviation or today>-all.csv"."""
        return str(self.scythebillCsvFileName()).removesuffix(".csv") + "-all.csv"

    @Property(bool, notify=resultsChanged)
    def spansSeveralTaxonomies(self) -> bool:
        """Whether the query's sightings are in more than one taxonomy (the birds count as
        one), so "Scythebill CSV (all taxonomies)" has something to add."""
        return self._results is not None and self._results.spans_several_taxonomies()

    @Slot(QUrl)
    def saveScythebillCsv(self, url: QUrl) -> None:
        """Save as Scythebill CSV: every detail of the query's sightings."""
        self._save_csv(url, all_taxonomies=False)

    @Slot(QUrl)
    def saveScythebillCsvAllTaxonomies(self, url: QUrl) -> None:
        """Save as Scythebill CSV (all taxonomies): the query's sightings in every taxonomy,
        the birds in the bird taxonomy shown (Settings' when a list's own one is shown)."""
        self._save_csv(url, all_taxonomies=True)

    def _save_csv(self, url: QUrl, *, all_taxonomies: bool) -> None:
        database = self._app.database
        taxa = self._app.browse_taxa
        birds = self._app.entry_taxa
        pack = self._app.pack
        if database is None or taxa is None or birds is None or pack is None or self.savingCsv:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".csv":
            path = path.with_name(path.name + ".csv")
        extended = self._app.browse_extended
        job = CsvJob(Path(database.path), pack.path, taxa.display, self._depth,
                     self.query_json(), path, self._app.settings.csv_excel_compatible,
                     extended, all_taxonomies=all_taxonomies, birds=birds.display,
                     others=self._other_taxonomies(extended, all_taxonomies))  # fmt: skip
        self.exports.start(ExportKind.CSV, job)

    # ------------------------------------------------------------ trip reports

    @Property("QVariantMap", notify=tripReportChanged)
    def tripReportOptions(self) -> dict[str, Any]:
        """Scythebill's trip report options, as last chosen, the distance unit, and the
        depth (the screen's)."""
        settings = self._app.settings
        options: dict[str, Any] = {key: getattr(settings, f"trip_{name}")
                                   for key, name in _TRIP_SETTINGS.items()}  # fmt: skip
        options["useMiles"] = uses_miles(settings.distance_unit, _country())
        options["depth"] = self.depth
        return options

    @Property(bool, notify=exportsChanged)
    def makingTripReport(self) -> bool:
        return self.exports.busy(ExportKind.TRIP_REPORT)

    @Property(bool, notify=tripReportChanged)
    def hasTripReport(self) -> bool:
        return self._trip_report is not None

    @Property(str, notify=tripReportChanged)
    def tripReportTitle(self) -> str:
        made = self._trip_report
        return "" if made is None else (made.report.name or "Trip report")

    @Property("QVariantList", notify=tripReportChanged)
    def tripReportSummary(self) -> list[list[str]]:
        made = self._trip_report
        return [] if made is None else [list(item) for item in made.summary]

    @Slot("QVariantMap")
    def makeTripReport(self, options: dict[str, Any]) -> None:
        """Save as trip report, as Scythebill does: the report is copied to the clipboard
        (HTML and plain text) and opened in the browser to read."""
        self._start_trip_report(options, ())

    @Slot("QVariantMap", "QVariantList")
    def makeTripsTripReport(self, options: dict[str, Any], trip_ids: list[str]) -> None:
        """The same from the Trips screen, for the trips chosen there."""
        self._start_trip_report(options, tuple(str(xml_id) for xml_id in trip_ids))

    def _start_trip_report(self, options: dict[str, Any], trip_ids: tuple[str, ...]) -> None:
        # The Trips screen stays on the birds; the Reports screen reports in what's browsed.
        extended = None if trip_ids else self._app.browse_extended
        database = self._app.database
        taxa = self._app.entry_taxa if trip_ids else self._app.browse_taxa
        pack = self._app.pack
        if database is None or taxa is None or pack is None or self.makingTripReport:
            return
        self._app.update_settings(**{f"trip_{name}": options[key]
                                     for key, name in _TRIP_SETTINGS.items()
                                     if key in options})  # fmt: skip
        if "useMiles" in options:
            self._app.update_settings(distance_unit="mi" if options["useMiles"] else "km")
        depth = TaxonType[str(options.get("depth", self.depth)).upper()]
        job = TripReportJob(
            Path(database.path),
            pack.path,
            taxa.display,
            depth,
            self.query_json(),
            trip_report_options(self._app.settings, _country()),
            trip_ids,
            extended,
            self._other_taxonomies(extended, self._app.settings.trip_show_all_taxonomies),
        )
        self.exports.start(ExportKind.TRIP_REPORT, job, self._trip_report_made)

    def _trip_report_made(self, outcome: Outcome | None) -> None:
        """Copied and opened; QML shows the result once ``makingTripReport`` is false."""
        if outcome is not None:
            made: MadeTripReport = outcome.payload
            self._trip_report = made
            self._copy(made)
            self._open_url(QUrl.fromLocalFile(str(made.page)))
        self.tripReportChanged.emit()

    @staticmethod
    def _copy(made: MadeTripReport) -> None:
        data = QMimeData()
        data.setHtml(made.html)
        data.setText(made.text)
        QGuiApplication.clipboard().setMimeData(data)

    @Slot()
    def openTripReport(self) -> None:
        if self._trip_report is not None:
            self._open_url(QUrl.fromLocalFile(str(self._trip_report.page)))

    @Slot()
    def copyTripReport(self) -> None:
        if self._trip_report is not None:
            self._copy(self._trip_report)
            self._app.message.emit("Trip report copied to the clipboard")

    @Slot(result=str)
    def tripReportFileName(self) -> str:
        """``saveAsWordDocument``'s suggestion: the report's name, else "trip-report"."""
        made = self._trip_report
        name = (made.report.name or "").strip() if made is not None else ""
        if not name:
            return "trip-report.docx"
        return re.sub(r'[\\/:*?"<>|]', "-", name) + ".docx"

    @Property(bool, notify=exportsChanged)
    def savingWord(self) -> bool:
        return self.exports.busy(ExportKind.WORD)

    @Slot(QUrl)
    def saveTripReportAsWord(self, url: QUrl) -> None:
        made = self._trip_report
        if made is None or self.savingWord:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".docx":
            path = path.with_name(path.name + ".docx")
        job = WordJob(made.report, path, letter_paper(_country()))
        self.exports.start(ExportKind.WORD, job, self.open_written)

    # ------------------------------------------------------------ models and lists

    @Property("QVariantList", constant=True)
    def fieldTypes(self) -> list[list[str]]:
        return [[spec["type"], spec["label"]] for spec in FIELD_TYPES]

    @Property("QVariantList", constant=True)
    def operations(self) -> list[list[str]]:
        return OPERATIONS

    @Property("QVariantList", constant=True)
    def depths(self) -> list[list[str]]:
        return DEPTHS

    @Property("QVariantList", constant=True)
    def statusChoices(self) -> list[list[str]]:
        return STATUS_CHOICES

    @Property("QVariantList", constant=True)
    def iucnChoices(self) -> list[list[str]]:
        return IUCN_CHOICES

    @Property("QVariantList", constant=True)
    def breedingChoices(self) -> list[list[str]]:
        return BREEDING_CHOICES

    @Property("QVariantList", constant=True)
    def spChoices(self) -> list[list[str]]:
        return SP_CHOICES

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Property(QObject, constant=True)
    def results(self) -> DictListModel:
        return self.results_model

    @Property(QObject, constant=True)
    def sightings(self) -> DictListModel:
        return self.sightings_model

    @Property(QObject, constant=True)
    def choices(self) -> DictListModel:
        return self.choices_model


_PRINT_SETTINGS = {"includeScientific": "include_scientific", "showFamilies": "show_families",
                   "showStatus": "show_status", "maximumSightings": "maximum_sightings",
                   "sortType": "sort_type", "sortSightingsType": "sort_sightings_type",
                   "compact": "compact", "onlyCountable": "only_countable",
                   "omitSpAndHybrid": "omit_sp_and_hybrid"}  # fmt: skip
_TRIP_SETTINGS = {"includeScientific": "include_scientific", "itinerary": "itinerary",
                  "speciesTable": "species_table", "speciesList": "species_list",
                  "showStatus": "show_status", "lifersInBold": "lifers_in_bold",
                  "showAllTaxonomies": "show_all_taxonomies"}  # fmt: skip
_XLSX_SETTINGS = {"includeScientific": "include_scientific", "showFamilies": "show_families",
                  "showStatus": "show_status", "showNotes": "show_notes",
                  "onlyCountable": "only_countable", "omitSpAndHybrid": "omit_sp_and_hybrid",
                  "maximumSightings": "maximum_sightings", "sortType": "sort_type",
                  "sortSightingsType": "sort_sightings_type", "userOutput": "user_output",
                  "subspeciesInSeparateColumn": "subspecies_in_separate_column",
                  "showAllTaxonomies": "show_all_taxonomies"}  # fmt: skip
#: ``SortType.toString``: sorting a species' sightings.
_SIGHTING_SORT_LABELS = {"DEFAULT": "Best first", "BY_DATE": "Oldest first",
                         "BY_DATE_DESCENDING": "Newest first",
                         "BY_DAY_OF_YEAR": "Earliest in the year",
                         "BY_DAY_OF_YEAR_DESCENDING": "Latest in the year",
                         "BY_SIGHTING_COUNT": "Highest count"}  # fmt: skip


def _country() -> str:
    """The system locale's country ("US" for en_US)."""
    name = str(QLocale.system().name())
    return name.partition("_")[2].upper()


def _today() -> tuple[int, int, int]:
    today = datetime.date.today()
    return today.year, today.month, today.day
