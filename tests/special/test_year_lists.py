"""Year lists (``YearListRaceChart``): each year's step line, the chart's scale, the line
under the pointer and its tooltip. The first-seen days themselves are checked against
Scythebill in test_years_against_scythebill.py."""

from __future__ import annotations

from datetime import date

import pytest

from pipit.special.year_lists import YearLine, YearLists, nice_step

TODAY = date(2024, 3, 15)  # day 75 of a leap year


@pytest.mark.parametrize(
    ("raw", "step"),
    [(0.0, 1), (0.5, 1), (1, 1), (1.5, 2), (3, 5), (7, 10), (12, 20), (75, 100), (250, 500)],
)
def test_nice_step(raw: float, step: int) -> None:
    assert nice_step(raw) == step


def test_a_past_years_line_runs_to_its_end() -> None:
    line = YearLine(2023, (1, 32, 32))
    assert line.points(TODAY) == [
        (0.0, 0),
        (0.0, 0), (0.0, 1),
        (31 / 364, 1), (31 / 364, 2),
        (31 / 364, 2), (31 / 364, 3),
        (1.0, 3),
    ]  # fmt: skip
    assert line.last_day(TODAY) == 365


def test_the_current_years_line_stops_at_today() -> None:
    line = YearLine(2024, (10, 20))
    assert line.length == 366
    assert line.last_day(TODAY) == 75
    assert line.points(TODAY)[-1] == (74 / 365, 2)
    # Never before its last first sighting (a date ahead of the clock)
    assert YearLine(2024, (10, 200)).last_day(TODAY) == 200


def test_scale_rounds_the_most_species_up_to_a_step() -> None:
    lists = YearLists.of(2020, [[1] * 290, [5] * 120, []])
    assert lists.maximum == 290
    assert lists.scale == (300, 100)  # step: nice_step(72.5)
    assert YearLists.of(2020, [[], []]).scale == (1, 1)


def test_counts_at_and_past_a_lines_end() -> None:
    lists = YearLists.of(2023, [[1, 100, 200], [10, 20]])
    middle = (100.5 - 1) / 364  # midway through day 100 of 2023
    assert lists.counts_at(middle, TODAY) == [2, -1]  # 2024 stops at day 75
    assert lists.counts_at(0.0, TODAY) == [1, 0]


def test_tooltip() -> None:
    lists = YearLists.of(2023, [[1, 100, 200], [10, 20]])
    assert lists.tooltip(2023, (100 - 1) / 364, TODAY) == "2023: 3 species (2 by 10 Apr)"
    # Pointing past today's end of the line: today
    assert lists.tooltip(2024, 0.9, TODAY) == "2024: 2 species (2 by 15 Mar)"
    assert lists.tooltip(2030, 0.5, TODAY) == ""
