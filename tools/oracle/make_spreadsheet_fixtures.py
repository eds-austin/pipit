"""Write the made-up spreadsheets the spreadsheet import is tested on:

- ``sheet.csv``, ``sheet.xlsx`` and ``sheet.xls``: the same sightings under two title lines,
  with headers of its own, places as handwritten text and in columns, check marks, an unknown
  name and columns sightings don't need. The workbooks have date and time cells, a formula,
  an empty sheet and a second one, "Life list", with a genus and species and no dates.
- ``sheet_trips.csv``: semicolons, German headers, dates from and to, and Windows-1252 text.
- ``sheet_formats.xlsx`` and ``sheet_formats.xls``: numbers and dates in many formats, whose
  text is compared with what Scythebill reads.

openpyxl writes the workbooks and LibreOffice saves them again, so they're a spreadsheet
program's own files, with their formulas' values. Those files differ from run to run (they
hold the time), so ``run.sh`` doesn't write them:

    .venv/bin/python -I tools/oracle/make_spreadsheet_fixtures.py tests/fixtures/imports
"""

from __future__ import annotations

import csv
import subprocess
import sys
import tempfile
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from openpyxl import Workbook

TITLES = [["", "T Jones - World List"], ["Printed 2026"]]
HEADER = ["Obs. Date", "Time", "Bird", "Latin", "How many", "Place", "Country", "Province",
          "H", "Photos", "Comments", "Family", "Weather", "Lat", "Long"]  # fmt: skip
MARSH = ("Madrona Marsh", "United States", "California")
LODGE = ("Lodge Trail, Sabah, Borneo", "", "")
ROWS: list[list[Any]] = [
    [date(2024, 4, 13), time(7, 15), "Mallard", "Anas platyrhynchos", 4, *MARSH,
     "", "x", "Pair with young", "Anatidae", "sunny", 33.825, -118.341],
    [date(2024, 4, 13), time(7, 15), "Black Phoebe", "Sayornis nigricans", 1, *MARSH,
     "x", "", "", "Tyrannidae", "sunny", 33.825, -118.341],
    [date(2026, 9, 5), None, "Great Egret", "Ardea alba", 2, *LODGE,
     "", "", "", "Ardeidae", "rain", None, None],
    [date(2026, 9, 6), None, "Gray Heron", "", "", *LODGE,
     "X", "", 'Said "kraak"; far off', "Ardeidae", "", None, None],
    [None, None, "Rock Pigeon", "Columba livia", 12, "", "Spain", "",
     "", "", "", "Columbidae", "", None, None],
    [date(2024, 4, 14), time(18, 5), "Pinkish Warbler", "Setophaga rosea", 1, *MARSH,
     "", "", "", "Parulidae", "", 33.825, -118.341],
]  # fmt: skip
TOTALS: list[Any] = ["", "", "", "", 20]
LIFE = [["No.", "Genus", "Species", "Place"], [1, "Anas", "platyrhynchos", "Hyde Park, London"],
        [2, "Ardea", "cinerea", ""], [3, "Columba", "livia", "Madrid, Spain"]]  # fmt: skip
TRIPS = """\
Vogel;Datum;Enddatum;Ort;Land;Anzahl;Bemerkungen
Mallard;2023-05-01;2023-05-09;Doñana;Spain;3;Über dem See
Great Egret;2023-05-02;;Doñana;Spain;1;Größere Gruppe später
Rock Pigeon;;2023-05-03;Doñana;Spain;;
Gray Heron;2023-05-04;2023-05-04;Doñana;Spain;2;
"""
FORMATS: list[tuple[Any, str]] = [
    (4, "General"), (33.825, "General"), (-118.3410001, "General"), (0.1, "General"),
    (1 / 3, "General"), (12345678901.5, "General"), (1250000000000, "General"),
    (0.00000000001234, "General"), (0, "General"), (2.5, "0"), (3.14159, "0.00"),
    (1234567.891, "#,##0"), (1234567.891, "#,##0.00"), (0.5, "#.##"), (7, "000"),
    (0.456, "0%"), (0.4567, "0.0%"), (-3, "0"), (-1234.5, "#,##0.00_);(#,##0.00)"),
    (12, '0 "birds"'), (12, "@"), (12345.678, "0.00E+00"),
    (date(2024, 1, 3), "mm-dd-yy"), (date(2024, 1, 3), "yyyy-mm-dd"),
    (date(2024, 1, 3), "dd/mm/yyyy"), (date(2024, 1, 3), "d mmm yy"),
    (date(2024, 1, 3), "dd.mm.yyyy"),
    (datetime(2024, 1, 3, 7, 45), "m/d/yy h:mm"),
    (datetime(2024, 1, 3, 19, 5), "m/d/yyyy h:mm AM/PM"),
    (time(7, 45), "h:mm"), (time(19, 5, 9), "h:mm:ss AM/PM"), (time(19, 5, 9), "hh:mm:ss"),
    (1.5, "[h]:mm"), (time(0, 5, 9), "mm:ss"), (True, "General"), ("  padded ", "General"),
    ("=1+2", "General"), ("=1/0", "General"), ("=DATE(2024,1,3)", "yyyy-mm-dd"),
]  # fmt: skip


def _fill(sheet: Any, rows: list[list[Any]]) -> None:
    for row in rows:
        sheet.append([None if value == "" else value for value in row])


def _save(book: Workbook, target: Path) -> None:
    """Saved as .xlsx and .xls by LibreOffice (with its own profile, whatever else is open)."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / f"{target.name}.xlsx"
        book.save(source)
        for kind in ("xlsx", "xls"):
            subprocess.run(["soffice", f"-env:UserInstallation=file://{folder}/profile",
                            "--headless", "--convert-to", kind, "--outdir", f"{folder}/out",
                            str(source)], check=True, capture_output=True)  # fmt: skip
            made = Path(folder) / "out" / f"{target.name}.{kind}"
            target.with_name(made.name).write_bytes(made.read_bytes())


def main() -> None:
    target = Path(sys.argv[1])
    with (target / "sheet.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerows([*TITLES, HEADER])
        for row in [*ROWS, TOTALS]:
            writer.writerow([value.strftime("%H:%M") if isinstance(value, time) else value
                             for value in row])  # fmt: skip
    (target / "sheet_trips.csv").write_text(TRIPS, encoding="windows-1252")

    book = Workbook()
    sheet: Any = book.active
    sheet.title = "Sightings"
    _fill(sheet, [*TITLES, HEADER, *ROWS])
    first, last = len(TITLES) + 2, len(TITLES) + 1 + len(ROWS)
    _fill(sheet, [["", "", "", "", f"=SUM(E{first}:E{last})"]])
    for row in sheet.iter_rows(min_row=first, max_row=last):
        row[0].number_format, row[1].number_format = "mm-dd-yy", "h:mm"
    book.create_sheet("Empty")
    _fill(book.create_sheet("Life list"), LIFE)
    _save(book, target / "sheet")

    book = Workbook()
    sheet = book.active
    _fill(sheet, [["Bird", "Value", "Format"]])
    for value, shown in FORMATS:
        sheet.append(["Mallard", value, shown])
        sheet.cell(sheet.max_row, 2).number_format = shown
    _save(book, target / "sheet_formats")


if __name__ == "__main__":
    main()
