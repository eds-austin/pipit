"""Home areas, the local distance and hidden days saved byte for byte as Scythebill saves them
(tools/oracle/HomeAreasOracle.java), with the list's other preferences left as they are."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.values import java_float_to_string
from pipit.inference.settings import (
    HomeArea,
    YearMonth,
    local_distance,
    save_settings,
    set_hidden,
    shown_distance,
)
from pipit.storage.list_preferences import preferences_text

pytestmark = pytest.mark.scythebill
ORACLE = Path(__file__).parents[1] / "fixtures" / "oracle" / "home_areas"
CASES = json.loads((ORACLE / "cases.json").read_text(encoding="utf-8"))
RESULTS = json.loads((ORACLE / "results.json").read_text(encoding="utf-8"))


def _area(place: str, start: str, end: str | None) -> HomeArea:
    return HomeArea(place, YearMonth.parse(start), None if end is None else YearMonth.parse(end),
                    True)  # fmt: skip


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_saved_as_scythebill_saves(case: dict[str, Any]) -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE report_prefs (id INTEGER PRIMARY KEY, json TEXT)")
    connection.execute("INSERT INTO report_prefs VALUES (1, ?)", (case["preferences"],))
    areas = [_area(*area) for area in case["homeAreas"]] if "homeAreas" in case else None
    distance = next((local_distance(case[unit], miles=unit == "miles")
                     for unit in ("miles", "kilometers") if unit in case), None)  # fmt: skip
    if areas is not None or distance is not None:
        save_settings(connection, home_areas=areas, local_distance_km=distance)
    for change in ("hide", "show"):
        if change in case:
            days = [date.fromisoformat(day) for day in case[change]]
            set_hidden(connection, days, hidden=change == "hide")
    assert preferences_text(connection) == RESULTS["saved"][case["name"]]
    connection.close()


@pytest.mark.parametrize("row", RESULTS["distances"], ids=lambda row: f"{row[0]}-{row[1]}")
def test_distances_as_scythebill_keeps_and_shows_them(row: list[Any]) -> None:
    choice, miles, kept, in_miles, in_kilometers = row
    distance = local_distance(choice, miles=miles)
    assert java_float_to_string(distance) == kept
    assert shown_distance(distance, miles=True) == in_miles
    assert shown_distance(distance, miles=False) == in_kilometers
