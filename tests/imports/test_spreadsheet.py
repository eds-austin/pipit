"""Reading any spreadsheet and matching its columns: Scythebill's own test cases
(``SpreadsheetTableTest``, ``ColumnMappingTest``, ``ColumnGuesserTest``), except those about
new locations, and Pipit's own for the column page. Guessing locations seen is in
``test_location_headers.py``. Whole imports are
compared with Scythebill's in ``test_my_data_against_scythebill.py`` (the ``sheet_*`` cases)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

from pipit.imports.column_guesser import Guess, GuessKind, guess_columns
from pipit.imports.column_page import ColumnPage, column_letter, target_label
from pipit.imports.columns import ColumnMapping, Field, NewLocation, Target
from pipit.imports.formats import detect
from pipit.imports.sheet_text import is_date_format, number_text
from pipit.imports.spreadsheet import (
    BLANK,
    SheetCell,
    SpreadsheetError,
    SpreadsheetTable,
    read_table,
    separator_of,
    sheet_names,
)

IMPORTS = Path(__file__).parents[1] / "fixtures" / "imports"


def csv_table(tmp_path: Path, text: str, encoding: str = "utf-8") -> SpreadsheetTable:
    path = tmp_path / "list.csv"
    path.write_bytes(text.encode(encoding))
    return read_table(path)


def texts(row: list[SheetCell]) -> list[str]:
    return [cell.text for cell in row]


def cells(*values: str) -> list[SheetCell]:
    return [SheetCell(value) for value in values]


def mapping(**fields: Target) -> ColumnMapping:
    """``c0=Target(...)``: by column."""
    return ColumnMapping({int(name[1:]): target for name, target in fields.items()})


COMMON, DATE, END = Target(Field.COMMON), Target(Field.DATE), Target(Field.END_DATE)


# ------------------------------------------------------------------ SpreadsheetTableTest


@pytest.mark.parametrize("name", ["sheet.xlsx", "sheet.xls"])
def test_reads_workbooks(name: str) -> None:
    table = read_table(IMPORTS / name)
    # The title lines are dropped
    assert table.header[:5] == ["Obs. Date", "Time", "Bird", "Latin", "How many"]
    assert len(table.rows) == 7
    first, second = table.rows[0], table.rows[2]
    assert first[0].moment == datetime(2024, 4, 13)
    assert first[1].moment is not None
    assert first[1].moment.strftime("%H:%M") == "07:15"
    assert first[2] == SheetCell("Mallard")
    assert second[13] == BLANK  # a short row is filled out
    assert table.rows[-1][4].text == "20"  # a formula's value, not the formula


@pytest.mark.parametrize("name", ["sheet.xlsx", "sheet.xls"])
def test_lists_only_sheets_with_content(name: str) -> None:
    assert sheet_names(IMPORTS / name) == ["Sightings", "Life list"]
    life = read_table(IMPORTS / name, "Life list")
    assert life.header == ["No.", "Genus", "Species", "Place"]
    assert len(life.rows) == 3


def test_blank_rows_in_a_workbook_are_skipped(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for row in (["  "], ["Date", "Bird"], ["2024-01-03", " Blue Jay "], [], ["", "Wren", "x"]):
        sheet.append(row)
    book.save(tmp_path / "list.xlsx")
    table = read_table(tmp_path / "list.xlsx")
    assert table.header == ["Date", "Bird", ""]
    assert [texts(row) for row in table.rows] == [["2024-01-03", "Blue Jay", ""], ["", "Wren", "x"]]


def test_csv_has_no_sheets(tmp_path: Path) -> None:
    (tmp_path / "list.csv").write_text("a,b\n1,2\n")
    assert sheet_names(tmp_path / "list.csv") == []


def test_reads_semicolons(tmp_path: Path) -> None:
    table = csv_table(tmp_path, "Date;Bird;How many\n2024-01-03;Blue Jay;2\n\n"
                                '2024-01-04;"Wren; Carolina";1\n')  # fmt: skip
    assert table.header == ["Date", "Bird", "How many"]
    assert len(table.rows) == 2
    assert table.rows[1][1].text == "Wren; Carolina"


def test_reads_tabs(tmp_path: Path) -> None:
    table = csv_table(tmp_path, "Date\tBird\n2024-01-03\tBlue Jay, eastern\n")
    assert table.header == ["Date", "Bird"]
    assert table.rows[0][1].text == "Blue Jay, eastern"


def test_skips_title_lines_above_the_header(tmp_path: Path) -> None:
    table = csv_table(tmp_path, ",,T Jones - World List,\nPrinted 2026\n"
                                "Genus,Species,English Name,Date\nStruthio,camelus,Ostrich,\n"
                                "Struthio,molybdophanes,,\n")  # fmt: skip
    assert table.header == ["Genus", "Species", "English Name", "Date"]
    assert len(table.rows) == 2
    assert table.rows[0][2].text == "Ostrich"


def test_sparse_rows_below_the_header_dont_move_it(tmp_path: Path) -> None:
    table = csv_table(tmp_path, "Bird,Date,Place\nBlue Jay\nWren\n")
    assert table.header == ["Bird", "Date", "Place"]
    assert len(table.rows) == 2


def test_byte_order_mark_and_ragged_rows(tmp_path: Path) -> None:
    table = csv_table(
        tmp_path, "Date,Bird\n2024-01-03,Blue Jay,extra\n2024-01-04\n", encoding="utf-8-sig"
    )
    assert table.header == ["Date", "Bird", ""]
    assert table.rows[0][2].text == "extra"
    assert table.rows[1][1:] == [BLANK, BLANK]


@pytest.mark.parametrize("encoding", ["windows-1252", "utf-16", "utf-8"])
def test_character_sets(tmp_path: Path, encoding: str) -> None:
    text = "Fecha,Lugar\n2024-01-03,Ñandú en la península de Valdés\n"
    table = csv_table(tmp_path, text, encoding)
    assert table.rows[0][1].text == "Ñandú en la península de Valdés"


def test_separator_of() -> None:
    assert separator_of("\n\na,b;c\n") == ","
    assert separator_of("a;b;c,d") == ";"
    assert separator_of("a\tb\tc") == "\t"
    assert separator_of("abc") == ","


def test_what_cant_be_read_says_so(tmp_path: Path) -> None:
    for name, data, message in (
        ("empty.csv", b"\n", "empty.csv is empty"),
        ("header.csv", b"Bird,Date\n", "header.csv has no rows below its header"),
        ("broken.xlsx", b"PK\x03\x04 not a workbook", "broken.xlsx could not be read"),
        ("broken.xls", b"not a workbook", "broken.xls could not be read"),
    ):
        (tmp_path / name).write_bytes(data)
        with pytest.raises(SpreadsheetError, match=message):
            read_table(tmp_path / name)


def test_a_workbook_is_read_by_what_it_is_not_its_name(tmp_path: Path) -> None:
    (tmp_path / "list.xls").write_bytes((IMPORTS / "sheet.xlsx").read_bytes())
    assert read_table(tmp_path / "list.xls") == read_table(IMPORTS / "sheet.xlsx")


def test_number_text_beyond_the_recorded_formats() -> None:
    """The rest is compared with Scythebill (the ``sheet_formats`` cases)."""
    assert number_text(45294, 0, 'dddd", "mmmm d", "yyyy') == "Wednesday, January 3, 2024"
    assert number_text(1.5, 0, "# ?/?") == "1.5"  # a fraction is shown as General
    assert is_date_format(0, "[$-409]d-mmm-yy;@")
    assert not is_date_format(0, "[Red]0.00")


# ------------------------------------------------------------------ ColumnMappingTest


def test_location_levels_are_numbered_without_gaps() -> None:
    found = mapping(c0=Target(Field.LOCATION_LEVEL, 3), c1=COMMON,
                    c2=Target(Field.LOCATION_LEVEL, 1))  # fmt: skip
    header = found.rewrite_header(["Site", "Bird", "Area"])
    assert header == ["Location 2", "Common", "Location 1", "Date"]


def test_columns_not_imported_keep_their_header_unless_it_would_be_read() -> None:
    header = ["Obs Date", "Bird", "Weather", "date", "Heard Only", "Location 4", "Trip notes"]
    assert mapping(c0=DATE, c1=COMMON).rewrite_header(header) == [
        "Date", "Common", "Weather", "", "", "", ""]  # fmt: skip


def test_date_cells_are_written_for_their_field() -> None:
    cell = SheetCell("1/3/24 7:45", datetime(2024, 1, 3, 7, 45))
    found = mapping(c0=DATE, c1=Target(Field.START_TIME), c2=Target(Field.DESCRIPTION), c3=END)
    # The end date is the date, so this is a visit, not a trip
    assert found.format_row([cell] * 4) == [
        "2024-01-03", "07:45", "1/3/24 7:45", "2024-01-03", "", ""]  # fmt: skip


def test_a_row_with_an_end_date_is_a_trip() -> None:
    found = mapping(c0=COMMON, c1=DATE, c2=END)
    assert found.rewrite_header(["Bird", "From", "To"]) == [
        "Common", "Date", "", "Trip start date", "Trip end date"]  # fmt: skip
    assert found.format_row(cells("Blue Jay", "2024-01-03", "")) == [
        "Blue Jay", "2024-01-03", "", "", ""]  # fmt: skip
    assert found.format_row(cells("Blue Jay", "2024-01-03", "2024-01-09")) == [
        "Blue Jay", "", "2024-01-09", "2024-01-03", "2024-01-09"]  # fmt: skip
    assert found.format_row(cells("Blue Jay", "", "2024-01-09")) == [
        "Blue Jay", "2024-01-09", "2024-01-09", "", ""]  # fmt: skip


def test_an_end_date_without_a_date_column() -> None:
    found = mapping(c0=COMMON, c1=END)
    assert found.rewrite_header(["Bird", "Until"]) == [
        "Common", "", "Date", "Trip start date", "Trip end date"]  # fmt: skip
    assert found.format_row(cells("Blue Jay", "2024-01-09")) == [
        "Blue Jay", "2024-01-09", "2024-01-09", "", ""]  # fmt: skip


def test_text_dates_are_left_for_the_importer() -> None:
    assert mapping(c0=DATE).format_row(cells("03/01/2024")) == ["03/01/2024"]


def test_check_marks_are_true_only_for_yes_no_fields() -> None:
    found = mapping(c0=Target(Field.HEARD_ONLY), c1=Target(Field.PHOTOGRAPHED),
                    c2=Target(Field.NUMBER))  # fmt: skip
    assert found.format_row(cells("x", "✓", "X")) == ["TRUE", "TRUE", "X", ""]
    assert found.format_row(cells("", "no", "")) == ["", "no", "", ""]


def test_required_fields() -> None:
    date_only = mapping(c0=DATE)
    assert not date_only.has_species()
    assert date_only.with_target(1, Target(Field.SCIENTIFIC)).has_species()
    assert date_only.with_target(1, COMMON).with_target(0, None).has_species()  # no date needed
    genus_only = date_only.with_target(1, Target(Field.GENUS))
    assert not genus_only.has_species()
    assert genus_only.with_target(2, Target(Field.SPECIES)).has_species()


def test_an_empty_date_column_is_added_without_a_date() -> None:
    found = mapping(c0=COMMON)
    assert found.rewrite_header(["Bird", "Notes"]) == ["Common", "Notes", "Date"]
    assert found.format_row(cells("Blue Jay", "loud")) == ["Blue Jay", "loud", ""]


def test_duplicate_columns() -> None:
    level = Field.LOCATION_LEVEL
    found = mapping(c0=COMMON, c1=Target(level, 1), c2=COMMON, c3=Target(level, 2),
                    c4=Target(level, 1))  # fmt: skip
    assert found.duplicates() == {0, 1, 2, 4}


def test_locations_seen_are_ticks_with_no_header() -> None:
    essex, spain = (Target(Field.LOCATION_SEEN, location_id=name) for name in ("essex", "spain"))
    found = mapping(c0=COMMON, c1=essex, c2=spain)
    assert found.rewrite_header(["Bird", "Essex", "Spain"]) == ["Common", "", "", "Date"]
    assert found.format_row(cells("Blue Jay", "1", "0")) == ["Blue Jay", "TRUE", "", ""]
    assert found.locations_seen() == {1: "essex", 2: "spain"}
    assert found.duplicates() == set()  # two locations aren't the same field twice
    assert found.with_target(2, essex).duplicates() == {1, 2}


def test_new_locations_are_ticks_too() -> None:
    yard = NewLocation("My Yard", "spain")
    found = mapping(c0=COMMON, c1=Target(Field.LOCATION_SEEN, new_location=yard))
    assert found.format_row(cells("Blue Jay", "x")) == ["Blue Jay", "TRUE", ""]
    assert found.locations_seen() == {}
    assert found.new_locations_seen() == {1: yard}


def test_a_target_is_one_location_or_a_new_one() -> None:
    yard = NewLocation("My Yard", "spain")
    with pytest.raises(ValueError, match="not both"):
        Target(Field.LOCATION_SEEN, location_id="essex", new_location=yard)
    with pytest.raises(ValueError, match="only locations seen"):
        Target(Field.COMMON, new_location=yard)


@pytest.mark.parametrize(("text", "ticked"), [
    *[(text, True) for text in ("1", "x", "X", "Y", "y", "✓", "✔")],
    *[(text, False) for text in ("", "0", "N", "2", "yes", "TRUE", "seen in May")],
])  # fmt: skip
def test_what_a_tick_is(text: str, ticked: bool) -> None:
    found = mapping(c0=Target(Field.LOCATION_SEEN, location_id="essex"))
    assert found.format_row(cells(text)) == ["TRUE" if ticked else "", ""]


# ------------------------------------------------------------------ ColumnGuesserTest


def guess(headers: list[str], *rows: list[str]) -> Guess:
    return guess_columns(SpreadsheetTable(headers, [cells(*row) for row in rows]))


def fields(found: Guess, count: int) -> list[Field | None]:
    targets = [found.mapping.targets.get(column) for column in range(count)]
    return [None if target is None else target.field for target in targets]


def test_scythebills_names_are_exact() -> None:
    found = guess(["Common", "Date", "Heard  Only", "Location 2", "location", "STATE"],
                  ["Blue Jay", "2024-01-03", "Y", "Lake", "Somewhere", "NC"])  # fmt: skip
    assert fields(found, 6) == [Field.COMMON, Field.DATE, Field.HEARD_ONLY,
                                Field.LOCATION_LEVEL, Field.LOCATION, Field.STATE]  # fmt: skip
    assert found.mapping.targets[3].level == 2
    assert {found.kind_of(column) for column in range(6)} == {GuessKind.EXACT}


def test_other_names_are_guessed() -> None:
    found = guess(
        ["Obs. Date", "Bird", "Latin", "How many", "Place", "Comments", "Weather"],
        ["03/01/2024", "Blue Jay", "Cyanocitta cristata", "2", "Backyard", "pair", "sunny"],
    )
    assert fields(found, 7) == [Field.DATE, Field.COMMON, Field.SCIENTIFIC, Field.NUMBER,
                                Field.LOCATION, Field.DESCRIPTION, None]  # fmt: skip
    assert found.kind_of(0) is GuessKind.GUESSED
    assert found.kind_of(6) is GuessKind.NONE


def test_taxonomy_and_numbering_columns_are_not_needed() -> None:
    found = guess(
        ["Family", "Family Name", "No.", "#", "Tick No.", "English Name", "Place first seen"],
        ["1", "Struthionidae", "1", "1", "703", "Ostrich", "Kruger"],
    )
    assert fields(found, 7) == [None] * 5 + [Field.COMMON, None]
    assert {found.kind_of(column) for column in range(5)} == {GuessKind.NOT_NEEDED}
    assert found.kind_of(6) is GuessKind.NONE


def test_german_and_spanish_names_ignoring_accents() -> None:
    found = guess(["Datum", "Anzahl", "País", "Nombre científico"],
                  ["03.01.2024", "2", "Perú", "Rhea americana"])  # fmt: skip
    assert fields(found, 4) == [Field.DATE, Field.NUMBER, Field.COUNTRY, Field.SCIENTIFIC]


def test_species_is_the_epithet_only_beside_a_genus() -> None:
    with_genus = guess(["Genus", "Species"], ["Cyanocitta", "cristata"])
    assert fields(with_genus, 2) == [Field.GENUS, Field.SPECIES]
    assert with_genus.kind_of(1) is GuessKind.EXACT
    names = guess(["Species"], ["Blue Jay"])
    assert fields(names, 1) == [Field.COMMON]
    assert names.kind_of(0) is GuessKind.GUESSED
    assert fields(guess(["Species"], ["Cyanocitta cristata"]), 1) == [Field.SCIENTIFIC]


def test_check_mark_columns_get_short_headers() -> None:
    found = guess(["H", "Ph", "Imm", "M", "Photos", "P"],
                  ["x", "", "X", "✓", "x", "Lake"], ["", "x", "", "", "", "Pond"])  # fmt: skip
    # "Photos" of check marks is Photographed, and as Scythebill's own name it wins over "Ph";
    # "P" with text in it isn't a yes/no column
    assert fields(found, 6) == [Field.HEARD_ONLY, None, Field.IMMATURE, Field.MALE,
                                Field.PHOTOGRAPHED, None]  # fmt: skip


def test_short_headers_of_text_columns_are_not_guessed() -> None:
    assert guess(["H", "M"], ["high", "2"]).mapping.targets == {}


def test_contents_guess_dates_and_scientific_names() -> None:
    row = [
        SheetCell("1/3/24", datetime(2024, 1, 3)),
        SheetCell("Cyanocitta cristata"),
        SheetCell("7:45", datetime(1899, 12, 31, 7, 45)),
        SheetCell("Turdus migratorius"),
    ]
    found = guess_columns(SpreadsheetTable(["When", "What", "Time", "Spp"], [row]))
    # "Time" is a start time by its header, not a date by its contents; and only one column
    # can be the scientific name
    assert fields(found, 4) == [Field.DATE, Field.SCIENTIFIC, Field.START_TIME, None]


def test_exact_names_win_over_earlier_guesses() -> None:
    found = guess(["Bird", "Common", "Obs date", "Obs date 2"],
                  ["Blue Jay", "Blue Jay", "2024-01-03", "2024-01-04"])  # fmt: skip
    assert fields(found, 4) == [None, Field.COMMON, Field.DATE, None]


# ------------------------------------------------------------------ the column page


def test_the_page_puts_matched_columns_first() -> None:
    page = ColumnPage(IMPORTS / "sheet.xlsx")
    assert [column.section for column in page.columns] == (
        ["matched"] * 13 + ["notRecognized", "notNeeded"])  # fmt: skip
    first, weather = page.columns[0], page.columns[13]
    assert (first.letter, first.header) == ("A", "Obs. Date")
    assert (weather.letter, weather.header, weather.examples) == (
        "M", "Weather", ["sunny", "sunny", "rain"])  # fmt: skip
    assert page.problem == ""


def test_a_field_chosen_twice_or_no_species_is_a_problem() -> None:
    page = ColumnPage(IMPORTS / "sheet.csv")
    page.choose(12, COMMON)
    assert page.problem == "duplicates"
    page.choose(12, None)
    page.choose(2, None)
    page.choose(3, None)
    assert page.problem == "species"
    page.choose(2, COMMON)
    assert page.problem == ""


def test_another_sheet_is_guessed_afresh() -> None:
    page = ColumnPage(IMPORTS / "sheet.xls")
    page.choose(12, Target(Field.VISIT_COMMENTS))
    page.choose_sheet("Life list")
    assert page.sheet == "Life list"
    labels = [target_label(page.mapping.targets.get(column.index)) for column in page.columns]
    assert labels == ["Genus", "Species (second word)", "Location (as written)", "Don't import"]
    with pytest.raises(SpreadsheetError, match="Empty is empty"):
        page.choose_sheet("Empty")
    assert page.sheet == "Life list"


def test_every_column_has_its_choice(tmp_path: Path) -> None:
    """A header can name a deeper location level than the page offers for its width."""
    (tmp_path / "list.csv").write_text("Bird,Location 7,,\nMallard,Pond,,\n")
    page = ColumnPage(tmp_path / "list.csv")
    assert page.mapping.targets[1] in page.choices
    assert len(page.columns) == 2  # nothing at all in the others


def test_column_letters() -> None:
    assert [column_letter(i) for i in (0, 25, 26, 701, 702)] == ["A", "Z", "AA", "ZZ", "AAA"]


# ------------------------------------------------------------------ which files


@pytest.mark.parametrize(("text", "expected"), [
    ("Obs Date,Bird\n2024-01-03,Mallard\n", "spreadsheet"),
    ("Common;Date\nMallard;2024-01-03\n", "spreadsheet"),
    ("My list\nCommon,Date\nMallard,2024-01-03\n", "spreadsheet"),
    ("Common,Date\nMallard,2024-01-03\n", "scythebillCsv"),
    # A date where the Record Format has it, under a header
    ("a,b,c,d,e,f,g,h,Seen,j,k,l\n1,2,3,4,5,6,7,8,01/03/2024,,,\n", "spreadsheet"),
    # Record Format files with a bad date, or none, in the first row
    ("Mallard,,,1,,Pond,,,2024-13-45,,CA,US\nMallard,,,1,,Pond,,,01/03/2024,,CA,US\n",
     "ebirdRecord"),
    ("Mallard,,,1,,Pond,,,,,CA,US\nMallard,,,1,,Pond,,,01/03/2024,,CA,US\n", "ebirdRecord"),
])  # fmt: skip
def test_what_a_csv_is(tmp_path: Path, text: str, expected: str) -> None:
    (tmp_path / "list.csv").write_text(text)
    assert detect(tmp_path / "list.csv") == expected
