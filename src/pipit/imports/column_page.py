"""The import dialog's column page: which sheet of the workbook, and what each of its columns
is imported as.

Ported from Scythebill's ``ui/.../imports/ImportColumnsPanel.java``: the columns it matched
come first, then the ones it didn't recognize, the locations seen, and those sightings don't
need; every guess can be changed. A column of ticks can be a location seen: a built-in one its
header names, or one searched for among the list's and the built-in ones; until one is picked
the column isn't imported. Or it can be a new location (a yard), which the import adds once it
has a name and the location it's inside.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from pipit.domain.report import Location
from pipit.imports.column_guesser import GuessKind, guess_columns
from pipit.imports.columns import ColumnMapping, Field, NewLocation, Target
from pipit.imports.location_headers import LocationHeaders
from pipit.imports.location_search import LocationSearch
from pipit.imports.places import Places, is_same_or_inside
from pipit.imports.scythebill_csv import ScythebillCsvFile
from pipit.imports.spreadsheet import SpreadsheetTable, read_table, sheet_names

EXAMPLES = 3
#: The most numbered location levels offered.
MAX_LOCATION_LEVELS = 9
#: The page's groups of columns, in its order.
SECTIONS = ("matched", "notRecognized", "locationsSeen", "notNeeded")
#: The choices for a column of ticks: a location already there, or one to add.
LOCATION_SEEN = Target(Field.LOCATION_SEEN)
NEW_LOCATION_SEEN = Target(Field.LOCATION_SEEN, new_location=NewLocation())


class SpreadsheetFile(ScythebillCsvFile):
    """The sheet read as a Scythebill CSV, its columns renamed (``SpreadsheetImporter``)."""

    format_name = "Spreadsheet"
    unreadable_message = (
        "Pipit could not read any sightings from this spreadsheet. Often the dates can't be "
        "read: check that the column imported as the date holds dates.")  # fmt: skip

    def __init__(self, path: Path, table: SpreadsheetTable, mapping: ColumnMapping) -> None:
        header = mapping.rewrite_header(table.header)
        super().__init__(path, [header, *(mapping.format_row(row) for row in table.rows)])
        self._locations_seen = mapping.locations_seen()
        self._new_locations_seen = mapping.new_locations_seen()

    def add_new_locations(self, places: Places) -> None:
        """``SpreadsheetImporter.parseLocationIds``: adds the new locations seen, or uses the
        one of that name already in the same parent. The import calls it once it has noted
        which locations there were, so its clean-up removes one that gets no sightings."""
        for column, new in self._new_locations_seen.items():
            parent = places.by_id[new.parent_id]
            location = parent.child_named(new.name) or places.new_location(new.name, None, parent)
            places.ensure_added(location)
            self._locations_seen[column] = location.id

    def locations_ticked(self, row: list[str]) -> list[str]:
        """``otherLocationIds``: the locations a row ticks, in the mapping's order, new ones
        last."""
        return [location_id for column, location_id in self._locations_seen.items()
                if row[column] == "TRUE"]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Column:
    """One of the page's rows."""

    index: int
    letter: str
    header: str
    examples: list[str]
    #: One of ``SECTIONS``, as guessed: changing it moves nothing.
    section: str


def column_letter(index: int) -> str:
    """Excel's name for a column: A, B, ... Z, AA, AB..."""
    letters = ""
    remaining = index + 1
    while remaining > 0:
        remaining, digit = divmod(remaining - 1, 26)
        letters = chr(ord("A") + digit) + letters
    return letters


class ColumnPage:
    """The page and its answers so far."""

    def __init__(self, path: Path, places: Places | None = None,
                 location_headers: LocationHeaders | None = None) -> None:  # fmt: skip
        """``places``: the list's, which the import then uses too. Without them, no column
        can be a location seen; without ``location_headers`` (on the same places), none
        is guessed to be."""
        self.path = path
        self._places = places
        self._location_headers = location_headers
        self._search = None if places is None else LocationSearch(places)
        self.sheets = sheet_names(path)
        self.sheet = self.sheets[0] if self.sheets else None
        self._show(read_table(path, self.sheet))

    def choose_sheet(self, name: str) -> None:
        """Another sheet, guessed afresh; one that can't be read (``SpreadsheetError``)
        leaves the page as it was."""
        self._show(read_table(self.path, name))
        self.sheet = name

    def _show(self, table: SpreadsheetTable) -> None:
        self.table = table
        #: The columns that are a location seen, but not which yet.
        self._unpicked: set[int] = set()
        #: The columns that are a new location seen, with what's given of it so far.
        self._new: dict[int, NewLocation] = {}
        guess = guess_columns(table, self._location_headers)
        self.mapping = guess.mapping
        levels = max(1, min(len(table.header), MAX_LOCATION_LEVELS))
        #: What a column can be imported as, in the page's order; None: not imported.
        self.choices: list[Target | None] = [None]
        for field in Field:
            if field is Field.LOCATION_LEVEL:
                self.choices += [Target(field, level) for level in range(1, levels + 1)]
            elif field is not Field.LOCATION_SEEN:
                self.choices.append(Target(field))
            elif self._places is not None:
                self.choices += [LOCATION_SEEN, NEW_LOCATION_SEEN]
        # A header may name a deeper level than those
        self.choices += [target for target in guess.mapping.targets.values()
                         if target.field is Field.LOCATION_LEVEL
                         and target not in self.choices]  # fmt: skip
        locations_seen = guess.mapping.locations_seen()
        columns = []
        for index, header in enumerate(table.header):
            filled = (row[index].text for row in table.rows if row[index].text)
            examples = [text for text, _ in zip(filled, range(EXAMPLES), strict=False)]
            if not header and not examples:
                continue  # nothing in it at all
            section = ("locationsSeen" if index in locations_seen
                       else "matched" if index in guess.mapping.targets
                       else "notNeeded" if guess.kind_of(index) is GuessKind.NOT_NEEDED
                       else "notRecognized")  # fmt: skip
            columns.append(Column(index, column_letter(index), header, examples, section))
        self.columns = sorted(columns, key=lambda column: SECTIONS.index(column.section))

    def choose(self, column: int, target: Target | None) -> None:
        """One of the ``choices``. A location seen isn't imported until ``choose_location``,
        nor a new one, called what the header says to begin with, until it's ``complete``."""
        if target == LOCATION_SEEN:
            if self.location_of(column) is None:
                self.choose_location(column, None)
            return
        if target == NEW_LOCATION_SEEN:
            if column not in self._new:
                self._unpicked.discard(column)
                self._set_new(column, NewLocation(self.table.header[column].strip()))
            return
        self._unpicked.discard(column)
        self._new.pop(column, None)
        self.mapping = self.mapping.with_target(column, target)

    def choice_of(self, column: int) -> Target | None:
        """Which of the ``choices`` a column is."""
        if column in self._new:
            return NEW_LOCATION_SEEN
        return LOCATION_SEEN if self.is_location_seen(column) else self.mapping.targets.get(column)

    # ------------------------------------------------------------ locations seen

    def is_location_seen(self, column: int) -> bool:
        """Whether a column is one of ticks for a location already there, picked yet or not."""
        return column in self._unpicked or column in self.mapping.locations_seen()

    def find_locations(self, query: str) -> list[Location]:
        return [] if self._search is None else self._search.find(query)

    def choose_location(self, column: int, location: Location | None) -> None:
        """Which location a column of ticks is for; None: not picked yet."""
        self._new.pop(column, None)
        if location is None:
            self._unpicked.add(column)
            self.mapping = self.mapping.with_target(column, None)
            return
        self._unpicked.discard(column)
        target = Target(Field.LOCATION_SEEN, location_id=location.id)
        self.mapping = self.mapping.with_target(column, target)

    def location_of(self, column: int) -> Location | None:
        """The location already there that a column of ticks is for, once picked."""
        location_id = self.mapping.locations_seen().get(column)
        if location_id is None or self._places is None:
            return None
        return self._places.by_id[location_id]

    def _set_new(self, column: int, new: NewLocation) -> None:
        self._new[column] = new
        target = Target(Field.LOCATION_SEEN, new_location=new) if new.complete else None
        self.mapping = self.mapping.with_target(column, target)

    def new_location_of(self, column: int) -> NewLocation | None:
        """What's given so far of the new location a column of ticks is for."""
        return self._new.get(column)

    def name_new_location(self, column: int, name: str) -> None:
        if column in self._new:
            self._set_new(column, replace(self._new[column], name=name.strip()))

    def put_new_location_in(self, column: int, parent: Location | None) -> None:
        """Which location the new one is inside; None: not picked yet."""
        if column in self._new:
            parent_id = "" if parent is None else parent.id
            self._set_new(column, replace(self._new[column], parent_id=parent_id))

    def parent_of_new(self, column: int) -> Location | None:
        new = self._new.get(column)
        if new is None or not new.parent_id or self._places is None:
            return None
        return self._places.by_id[new.parent_id]

    def already_there(self, column: int) -> Location | None:
        """The location of a new one's name already in the same parent: it's used instead."""
        parent = self.parent_of_new(column)
        return None if parent is None else parent.child_named(self._new[column].name)

    def duplicates(self) -> set[int]:
        """The columns imported as the same thing as another. The United States is one
        location in all its regions (as Scythebill takes it once importing, though its page
        doesn't say so): ticks for two of them would leave each other out."""
        found = self.mapping.duplicates()
        seen = {column: self.location_of(column) or self.already_there(column)
                for column in self.mapping.targets}  # fmt: skip
        for column, location in seen.items():
            for other, there in seen.items():
                if (column != other and location is not None and there is not None
                        and is_same_or_inside(location, there)
                        and is_same_or_inside(there, location)):  # fmt: skip
                    found.add(column)
        return found

    @property
    def problem(self) -> str:
        """Why the import can't go on yet: "duplicates", "species" or ""."""
        if self.duplicates():
            return "duplicates"
        return "" if self.mapping.has_species() else "species"

    def source(self) -> SpreadsheetFile:
        return SpreadsheetFile(self.path, self.table, self.mapping)


def target_label(target: Target | None) -> str:
    if target is None:
        return "Don't import"
    if target.new_location is not None:
        return "New location seen"
    if target.field is not Field.LOCATION_LEVEL:
        return target.field.label
    return target.field.label % target.level + (" (outermost)" if target.level == 1 else "")
