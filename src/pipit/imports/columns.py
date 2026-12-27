"""What each column of a spreadsheet is imported as, and the rows that makes.

Ported from Scythebill ``ui/.../imports/SpreadsheetField.java`` and ``ColumnMapping.java``:
the table becomes the rows of a Scythebill CSV, with its columns renamed and its cells
written the way that format has them, so all the parsing is ``ScythebillCsvFile``'s.

A column of ticks for a location (``PLACE_SEEN``) has no header there: the import adds its
sightings (``ImportRun.read_sightings``), and first the location, if it's a new one
(``NewLocation``).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from enum import Enum

from pipit.imports.spreadsheet import SheetCell
from pipit.imports.taxa import WHITESPACE


class Kind(Enum):
    """How a field's cells are written."""

    TEXT = "text"
    DATE = "date"  # date cells as yyyy-MM-dd
    TIME = "time"  # date cells as HH:mm
    YES_NO = "yes/no"  # check marks as TRUE
    TICKS = "ticks"  # ticks as TRUE, anything else as nothing


class Field(Enum):
    """A field a column can be imported as: the header Scythebill's CSV has for it, how its
    cells are written, and its group and name on the column page. In the page's order."""

    COMMON = ("Common", Kind.TEXT, "Species", "Common name")
    SCIENTIFIC = ("Scientific", Kind.TEXT, "Species", "Scientific name")
    GENUS = ("Genus", Kind.TEXT, "Species", "Genus")
    SPECIES = ("Species", Kind.TEXT, "Species", "Species (second word)")
    SUBSPECIES = ("Subspecies", Kind.TEXT, "Species", "Subspecies")
    DATE = ("Date", Kind.DATE, "Date and time", "Date")
    #: Not a header of the CSV's: ``ColumnMapping`` writes the trip's dates instead.
    END_DATE = ("End date", Kind.DATE, "Date and time", "End date")
    START_TIME = ("Start time", Kind.TIME, "Date and time", "Start time")
    END_TIME = ("End time", Kind.TIME, "Date and time", "End time")
    DURATION = ("Duration", Kind.TEXT, "Date and time", "Duration (minutes)")
    REGION = ("Region", Kind.TEXT, "Location", "Region")
    COUNTRY = ("Country", Kind.TEXT, "Location", "Country")
    STATE = ("State", Kind.TEXT, "Location", "State or province")
    COUNTY = ("County", Kind.TEXT, "Location", "County")
    CITY = ("City", Kind.TEXT, "Location", "City")
    LOCATION = ("Location", Kind.TEXT, "Location", "Location (as written)")
    #: One of the numbered location columns, from the outermost in; the header is numbered.
    LOCATION_LEVEL = ("Location %d", Kind.TEXT, "Location", "Location %d")
    LATITUDE = ("Latitude", Kind.TEXT, "Location", "Latitude")
    LONGITUDE = ("Longitude", Kind.TEXT, "Location", "Longitude")
    LOCATION_DESCRIPTION = (
        "Location description",
        Kind.TEXT,
        "Location",
        "Location description",
    )
    #: A column of ticks for one location, which its ``Target`` names. Not a header of the CSV's.
    LOCATION_SEEN = ("Place seen", Kind.TICKS, "Location", "Location seen")
    NUMBER = ("Number", Kind.TEXT, "Sighting", "Count")
    DESCRIPTION = ("Description", Kind.TEXT, "Sighting", "Sighting notes")
    STATUS = ("Status", Kind.TEXT, "Sighting", "Status")
    BREEDING = ("Breeding", Kind.TEXT, "Sighting", "Breeding code")
    HEARD_ONLY = ("Heard only", Kind.YES_NO, "Sighting", "Heard only")
    PHOTOGRAPHED = ("Photographed", Kind.YES_NO, "Sighting", "Photographed")
    PHOTOS = ("Photos", Kind.TEXT, "Sighting", "Photo files or links")
    MALE = ("Male", Kind.YES_NO, "Sighting", "Male")
    FEMALE = ("Female", Kind.YES_NO, "Sighting", "Female")
    ADULT = ("Adult", Kind.YES_NO, "Sighting", "Adult")
    IMMATURE = ("Immature", Kind.YES_NO, "Sighting", "Immature")
    OBSERVATION_TYPE = ("Observation type", Kind.TEXT, "Visit", "Observation type")
    DISTANCE = ("Distance", Kind.TEXT, "Visit", "Distance (km)")
    AREA = ("Area", Kind.TEXT, "Visit", "Area (hectares)")
    PARTY_SIZE = ("Party size", Kind.TEXT, "Visit", "Party size")
    COMPLETE_LIST = ("Complete list", Kind.YES_NO, "Visit", "Complete list")
    VISIT_COMMENTS = ("Visit comments", Kind.TEXT, "Visit", "Visit or trip notes")
    OBSERVER_NAMES = ("Observer names", Kind.TEXT, "Observers and trips", "Observers")
    TRIP_NAME = ("Trip name", Kind.TEXT, "Observers and trips", "Trip name")

    def __init__(self, header: str, kind: Kind, group: str, label: str) -> None:
        self.header = header
        self.kind = kind
        self.group = group
        self.label = label


@dataclass(frozen=True, slots=True)
class NewLocation:
    """A location to add when the import runs (Scythebill's ``Target.newPlace``), such as a
    yard: its name, and the ID of the location it's inside. Each is "" until it's given."""

    name: str = ""
    parent_id: str = ""

    @property
    def complete(self) -> bool:
        return bool(self.name and self.parent_id)


@dataclass(frozen=True, slots=True)
class Target:
    """What a column is imported as. ``level`` orders ``LOCATION_LEVEL`` columns, from the
    outermost in, and is 0 for every other field. ``location_id`` is a ``LOCATION_SEEN``
    column's location, and "" for every other field (and until one is picked: such a column
    isn't in the mapping yet); ``new_location`` is given instead for one still to be added."""

    field: Field
    level: int = 0
    location_id: str = ""
    new_location: NewLocation | None = None

    def __post_init__(self) -> None:
        if (self.field is Field.LOCATION_LEVEL) != (self.level > 0):
            raise ValueError(f"only location levels have a level: {self.field} {self.level}")
        if self.field is not Field.LOCATION_SEEN and (self.location_id or self.new_location):
            raise ValueError(f"only locations seen have a location: {self.field}")
        if self.location_id and self.new_location:
            raise ValueError(f"a location seen is there or new, not both: {self.location_id}")


CHECK_MARKS = frozenset("xX✓✔")
#: In a location's column: also Y, or 1 (so a sum is a total). Anything else ("0", "N", notes)
#: isn't a sighting there.
TICKS = CHECK_MARKS | frozenset("1Yy")
#: Headers the CSV importer reads that no ``Field`` writes.
_OTHER_HEADERS = frozenset({
    "observers", "visitphotos", "tripstartdate", "tripenddate", "tripstarttime", "tripendtime",
    "tripnotes", "triplinks", "tripphotos", "taxonomy",
})  # fmt: skip
_LOCATION_HEADER = re.compile(r"location\d*")


def is_check_mark(cell: SheetCell) -> bool:
    return cell.text in CHECK_MARKS


def is_tick(cell: SheetCell) -> bool:
    return cell.text in TICKS


def _squeezed(header: str) -> str:
    """As the CSV importer matches headers: ignoring case and spaces."""
    return "".join(c for c in header if c not in WHITESPACE).lower()


_FIELD_HEADERS = frozenset(_squeezed(field.header) for field in Field)


def _is_read(header: str) -> bool:
    """``isScythebillHeader``: whether the CSV importer would read a column headed so."""
    squeezed = _squeezed(header)
    return (
        squeezed in _OTHER_HEADERS
        or squeezed in _FIELD_HEADERS
        or _LOCATION_HEADER.fullmatch(squeezed) is not None
    )


@dataclass(frozen=True, slots=True)
class ColumnMapping:
    """What each imported column is imported as, by column index."""

    targets: dict[int, Target]

    def with_target(self, column: int, target: Target | None) -> ColumnMapping:
        """A copy importing the column so, or not at all. (Ticked locations' sightings are
        added in the targets' order, as in Scythebill: one changed keeps its place.)"""
        targets = dict(self.targets)
        if target is None:
            targets.pop(column, None)
        else:
            targets[column] = target
        return ColumnMapping(targets)

    def has_species(self) -> bool:
        """``hasRequiredFields``: a common name, a scientific name, or a genus and species.
        A date isn't needed; without one, sightings have none."""
        fields = {target.field for target in self.targets.values()}
        return bool(fields & {Field.COMMON, Field.SCIENTIFIC}) or fields >= {
            Field.GENUS,
            Field.SPECIES,
        }

    def duplicates(self) -> set[int]:
        """The columns imported as the same thing as another."""
        counts = Counter(self.targets.values())
        return {column for column, target in self.targets.items() if counts[target] > 1}

    def locations_seen(self) -> dict[int, str]:
        """``placeSeenColumns``: the columns of ticks for a location already there, with its
        ID."""
        return {column: target.location_id for column, target in self.targets.items()
                if target.location_id}  # fmt: skip

    def new_locations_seen(self) -> dict[int, NewLocation]:
        """``newPlaceColumns``: the columns of ticks for a location still to be added."""
        return {column: target.new_location for column, target in self.targets.items()
                if target.new_location is not None}  # fmt: skip

    def _column_of(self, field: Field) -> int | None:
        return next((i for i, target in self.targets.items() if target.field is field), None)

    def rewrite_header(self, header: list[str]) -> list[str]:
        """Each column's own header in the CSV. Location levels are numbered 1, 2, 3... in
        order, since the importer stops at the first missing number. A column not imported
        keeps its header, unless the importer would read it. Without a date column an empty
        one is added; with an end date, the trip's start and end dates are (``format_row``)."""
        levels = sorted((target.level, column) for column, target in self.targets.items()
                        if target.field is Field.LOCATION_LEVEL)  # fmt: skip
        numbers = {column: number for number, (_, column) in enumerate(levels, start=1)}
        rewritten = []
        for column, name in enumerate(header):
            target = self.targets.get(column)
            if target is None:
                rewritten.append("" if _is_read(name) else name)
            elif target.field in (Field.END_DATE, Field.LOCATION_SEEN):
                rewritten.append("")
            elif target.field is Field.LOCATION_LEVEL:
                rewritten.append(target.field.header % numbers[column])
            else:
                rewritten.append(target.field.header)
        if self._column_of(Field.DATE) is None:
            rewritten.append(Field.DATE.header)
        if self._column_of(Field.END_DATE) is not None:
            rewritten += ["Trip start date", "Trip end date"]
        return rewritten

    def format_row(self, row: list[SheetCell]) -> list[str]:
        """A row under ``rewrite_header``'s header. One with an end date other than its date
        is a trip: those become the trip's dates, and it has no date of its own (no visit), so
        its sightings go on the trip. An end date alone is the date."""
        formatted = []
        for column, cell in enumerate(row):
            target = self.targets.get(column)
            formatted.append(cell.text if target is None else _format(cell, target.field.kind))
        date_column = self._column_of(Field.DATE)
        if date_column is None:
            date_column = len(formatted)
            formatted.append("")
        end_column = self._column_of(Field.END_DATE)
        if end_column is None:
            return formatted
        start, end = formatted[date_column], formatted[end_column]
        if not end or start == end:
            return [*formatted, "", ""]
        if not start:
            formatted[date_column] = end
            return [*formatted, "", ""]
        formatted[date_column] = ""
        return [*formatted, start, end]


def _format(cell: SheetCell, kind: Kind) -> str:
    if kind is Kind.TICKS:
        return "TRUE" if is_tick(cell) else ""
    if kind is Kind.YES_NO and is_check_mark(cell):
        return "TRUE"
    if cell.moment is not None:
        if kind is Kind.DATE:
            return cell.moment.date().isoformat()
        if kind is Kind.TIME:
            return cell.moment.strftime("%H:%M")
    return cell.text
