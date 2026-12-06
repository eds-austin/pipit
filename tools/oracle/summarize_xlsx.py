"""Reduce spreadsheets to their content, to compare Scythebill's with Pipit's: each sheet's
name, every non-empty cell (value, bold, italic, number format), merged ranges and column
widths. Cells' fonts other than bold and italic, row heights and the file's own structure
(POI's or openpyxl's) are left out. Bold may be the cell's font or all of a rich text's runs.

    python -I tools/oracle/summarize_xlsx.py cases.jsonl dir > sheets.jsonl
    python -I tools/oracle/summarize_xlsx.py --styles cases.jsonl dir .xlsx .split.xlsx > ...

writes, for each case, its row count and the SHA-256 of its canonical snapshot (``snapshot``).
With ``--styles`` (the year comparison's sheets), the snapshot also has each cell's fill,
borders, rotation and alignment, styled empty cells included, and the frozen panes; the
suffixes name the files of each case (default ``.xlsx``). The widths of columns sized to fit
(``bestFit``: POI measures text with Java's fonts) are then left out of the hash and listed
on their own, as ``fitted``, to be compared within a tolerance.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock


def _value(value: object) -> tuple[str, bool | None]:
    """The cell's text, and whether a rich text is bold throughout (None: not rich text)."""
    if isinstance(value, CellRichText):
        runs = [run for run in value if (run.text if isinstance(run, TextBlock) else run)]
        bold = bool(runs) and all(isinstance(run, TextBlock) and bool(run.font.b)
                                  for run in runs)  # fmt: skip
        return str(value), bold
    if isinstance(value, datetime):
        return f"date:{value.date().isoformat()}" if value.time() == datetime.min.time() \
            else f"datetime:{value.isoformat()}", None  # fmt: skip
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # POI writes 2.0, openpyxl 2: the same number
    if isinstance(value, (int, float)):
        return f"number:{value!r}", None
    return str(value), None


def _color(color: Any) -> str:
    if color is None:
        return ""
    if color.type == "indexed":
        return f"indexed:{color.indexed}"
    if color.type == "rgb":
        return f"rgb:{color.rgb}"
    return f"{color.type}:{color.value}"


def _styles(cell: Any) -> list[str]:
    """A cell's fill, borders, rotation and alignment, as far as they differ from the default."""
    found = []
    fill = cell.fill
    if fill is not None and fill.fill_type:
        found.append(f"fill:{fill.fill_type}:{_color(fill.fgColor)}")
    for side in ("left", "right", "top", "bottom"):
        edge = getattr(cell.border, side)
        style = None if edge is None else edge.style
        if style:
            found.append(f"border-{side}:{style}")
    if cell.alignment.textRotation:
        found.append(f"rotation:{cell.alignment.textRotation}")
    if cell.alignment.horizontal and cell.alignment.horizontal != "general":
        found.append(f"align:{cell.alignment.horizontal}")
    return found


def snapshot(data: bytes, styles: bool = False) -> dict[str, Any]:
    workbook = load_workbook(io.BytesIO(data), rich_text=True)
    sheets = []
    for sheet in workbook.worksheets:
        cells = []
        for row in sheet.iter_rows():
            for cell in row:
                styled = _styles(cell) if styles else []
                if (cell.value is None or cell.value == "") and not styled:
                    continue
                text, rich_bold = _value("" if cell.value is None else cell.value)
                bold = bool(cell.font.b) or bool(rich_bold)
                number_format = cell.number_format if cell.number_format != "General" else ""
                entry = [cell.coordinate, text, bold, bool(cell.font.i), number_format]
                cells.append(entry + styled if styles else entry)
        widths = {
            letter: [round(dimension.width, 6), bool(dimension.bestFit)]
            for letter, dimension in sorted(sheet.column_dimensions.items())
            if dimension.customWidth
        }  # fmt: skip
        found = {"title": sheet.title, "cells": cells,
                 "merged": sorted(str(r) for r in sheet.merged_cells.ranges),
                 "widths": widths}  # fmt: skip
        if styles:
            found["freeze"] = sheet.freeze_panes or ""
        sheets.append(found)
    return {"sheets": sheets}


def fitted_widths(content: dict[str, Any]) -> list[dict[str, float]]:
    """Take the widths of columns sized to fit out of ``content``: per sheet, by letter."""
    found = []
    for sheet in content["sheets"]:
        widths = sheet["widths"]
        found.append({letter: widths.pop(letter)[0]
                      for letter in [k for k, (_w, best) in widths.items() if best]})  # fmt: skip
    return found


def summary(name: str, data: bytes, styles: bool = False) -> dict[str, Any]:
    content = snapshot(data, styles)
    fitted = fitted_widths(content) if styles else None
    canonical = json.dumps(content, sort_keys=True, ensure_ascii=False).encode()
    rows = max((int("".join(c for c in cell[0] if c.isdigit()))
                for sheet in content["sheets"] for cell in sheet["cells"]), default=0)  # fmt: skip
    found = {"name": name, "rows": rows, "sha256": hashlib.sha256(canonical).hexdigest()}
    if fitted is not None:
        found["fitted"] = fitted
    return found


def main() -> None:
    args = sys.argv[1:]
    styles = args[:1] == ["--styles"]
    if styles:
        args = args[1:]
    cases = [json.loads(line) for line in Path(args[0]).read_text().split("\n") if line]
    directory = Path(args[1])
    suffixes = args[2:] or [".xlsx"]
    for case in cases:
        for suffix in suffixes:
            name = case["name"] + suffix.removesuffix(".xlsx")
            data = (directory / f"{name}.xlsx").read_bytes()
            print(json.dumps(summary(name, data, styles)))


if __name__ == "__main__":
    main()
