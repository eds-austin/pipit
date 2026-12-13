"""The query being edited, row by row, as Scythebill's query builder keeps it: each field's
type, its ``bool`` (And, Or, Never, Never All) and its JSON value, written back exactly as
Scythebill stores it (``StoredQueries.persist``). No Qt: the Reports screen and the Special
screen's reports share one draft, and the Reports backend turns its change notification into
its own signals.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from typing import Any

from pipit.domain import gson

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
BY_TYPE = {spec["type"]: spec for spec in FIELD_TYPES}
#: Each value's keys in its Scythebill ``Persisted`` class's field order (Gson writes them so).
VALUE_ORDER = {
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


Row = dict[str, Any]


def new_row(field_type: str, operation: str = "ALL") -> Row:
    """A field of this type with the value Scythebill starts it with."""
    return {"type": field_type, "bool": operation,
            "value": copy.deepcopy(BY_TYPE[field_type]["default"])}  # fmt: skip


class QueryDraft:
    """The query's rows, and the edits the query builder makes to them. Every edit that
    changes the rows tells the listeners (``subscribe``), with no arguments."""

    def __init__(self) -> None:
        self._rows: list[Row] = [new_row("LOCATION")]
        self._listeners: list[Callable[[], None]] = []

    def subscribe(self, listener: Callable[[], None]) -> None:
        self._listeners.append(listener)

    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    @property
    def rows(self) -> list[Row]:
        """The rows as they stand (``type``, ``bool``, ``value``): read them, don't change them."""
        return self._rows

    # ------------------------------------------------------------ the JSON

    def to_json(self) -> str:
        """The query exactly as Scythebill stores it (``StoredQueries.persist``): each field as
        type, value, bool; each value's keys in its ``Persisted`` class order (Gson), with
        nulls left out."""
        fields = []
        for row in self._rows:
            value = row["value"]
            if isinstance(value, dict):
                order = VALUE_ORDER.get(row["type"], ("type",))
                value = {key: value[key] for key in order if value.get(key) is not None}
            fields.append({"type": row["type"], "value": value, "bool": row["bool"]})
        return gson.dumps({"fields": fields})

    def load_json(self, text: str) -> None:
        """Replace the rows with a stored query's. An older query has one ``type`` for all its
        fields rather than a ``bool`` on each. Raises (and changes nothing) if it can't be
        read: ``ValueError``, ``KeyError``, ``TypeError`` or ``AttributeError``."""
        data = json.loads(text)
        legacy = data.get("type")
        self._rows = [
            {"type": field["type"], "bool": field.get("bool", legacy) or "ALL",
             "value": field.get("value")}
            for field in data["fields"]
        ]  # fmt: skip
        self._changed()

    # ------------------------------------------------------------ the edits

    def reset(self) -> None:
        """Back to a new query: one Location row."""
        self._rows = [new_row("LOCATION")]
        self._changed()

    def add(self) -> None:
        """Scythebill adds the first field type not used yet (Date if all are)."""
        used = {row["type"] for row in self._rows}
        field_type = next((spec["type"] for spec in FIELD_TYPES if spec["type"] not in used),
                          "DATE")  # fmt: skip
        self._rows.append(new_row(field_type))
        self._changed()

    def remove(self, index: int) -> None:
        """Remove a row; removing the last leaves a new Location row."""
        if 0 <= index < len(self._rows):
            del self._rows[index]
            if not self._rows:
                self._rows = [new_row("LOCATION")]
            self._changed()

    def set_type(self, index: int, field_type: str) -> None:
        """Make a row another field type, with that type's starting value (its ``bool``
        kept). The same type changes nothing."""
        if (0 <= index < len(self._rows) and field_type in BY_TYPE
                and self._rows[index]["type"] != field_type):  # fmt: skip
            self._rows[index] = new_row(field_type, self._rows[index]["bool"])
            self._changed()

    def set_operation(self, index: int, operation: str) -> None:
        if 0 <= index < len(self._rows):
            self._rows[index]["bool"] = operation
            self._changed()

    def set_value(self, index: int, key: str, value: Any) -> None:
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
        self._changed()

    def compare_at(self, place_id: str) -> None:
        """``YearComparisonPanel.compareAt``: the query's (first) place row becomes "is in"
        ``place_id``, keeping its other rows; with no place row, one is added."""
        value = {"type": "IN", "id": place_id}
        for row in self._rows:
            if row["type"] == "LOCATION":
                row["value"] = value
                break
        else:
            self._rows.append({"type": "LOCATION", "bool": "ALL", "value": value})
        self._changed()
