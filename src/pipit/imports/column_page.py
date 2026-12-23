"""The import dialog's column page: which sheet of the workbook, and what each of its columns
is imported as.

Ported from Scythebill's ``ui/.../imports/ImportColumnsPanel.java``: the columns it matched
come first, then the ones it didn't recognize, then those sightings don't need; every guess
can be changed.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pipit.imports.column_guesser import GuessKind, guess_columns
from pipit.imports.columns import ColumnMapping, Field, Target
from pipit.imports.scythebill_csv import ScythebillCsvFile
from pipit.imports.spreadsheet import SpreadsheetTable, read_table, sheet_names

EXAMPLES = 3
#: The most numbered location levels offered.
MAX_LOCATION_LEVELS = 9


class SpreadsheetFile(ScythebillCsvFile):
    """The sheet read as a Scythebill CSV, its columns renamed (``SpreadsheetImporter``)."""

    format_name = "Spreadsheet"
    unreadable_message = (
        "Pipit could not read any sightings from this spreadsheet. Often the dates can't be "
        "read: check that the column imported as the date holds dates.")  # fmt: skip

    def __init__(self, path: Path, table: SpreadsheetTable, mapping: ColumnMapping) -> None:
        header = mapping.rewrite_header(table.header)
        super().__init__(path, [header, *(mapping.format_row(row) for row in table.rows)])


@dataclass(frozen=True, slots=True)
class Column:
    """One of the page's rows."""

    index: int
    letter: str
    header: str
    examples: list[str]
    #: "matched", "notRecognized" or "notNeeded", as guessed: changing it moves nothing.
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

    def __init__(self, path: Path) -> None:
        self.path = path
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
        guess = guess_columns(table)
        self.mapping = guess.mapping
        levels = max(1, min(len(table.header), MAX_LOCATION_LEVELS))
        #: What a column can be imported as, in the page's order; None: not imported.
        self.choices: list[Target | None] = [None]
        for field in Field:
            if field is Field.LOCATION_LEVEL:
                self.choices += [Target(field, level) for level in range(1, levels + 1)]
            else:
                self.choices.append(Target(field))
        # A header may name a deeper level than those
        self.choices += [target for target in guess.mapping.targets.values()
                         if target not in self.choices]  # fmt: skip
        columns = []
        for index, header in enumerate(table.header):
            filled = (row[index].text for row in table.rows if row[index].text)
            examples = [text for text, _ in zip(filled, range(EXAMPLES), strict=False)]
            if not header and not examples:
                continue  # nothing in it at all
            section = ("matched" if index in guess.mapping.targets
                       else "notNeeded" if guess.kind_of(index) is GuessKind.NOT_NEEDED
                       else "notRecognized")  # fmt: skip
            columns.append(Column(index, column_letter(index), header, examples, section))
        order = ["matched", "notRecognized", "notNeeded"]
        self.columns = sorted(columns, key=lambda column: order.index(column.section))

    def choose(self, column: int, target: Target | None) -> None:
        self.mapping = self.mapping.with_target(column, target)

    @property
    def problem(self) -> str:
        """Why the import can't go on yet: "duplicates", "species" or ""."""
        if self.mapping.duplicates():
            return "duplicates"
        return "" if self.mapping.has_species() else "species"

    def source(self) -> SpreadsheetFile:
        return SpreadsheetFile(self.path, self.table, self.mapping)


def target_label(target: Target | None) -> str:
    if target is None:
        return "Don't import"
    if target.field is not Field.LOCATION_LEVEL:
        return target.field.label
    return target.field.label % target.level + (" (outermost)" if target.level == 1 else "")
