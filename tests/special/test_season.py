"""The species detail's season rows (``YearComparisonSpeciesDetail.SeasonRow``) at the
edges the fixtures barely reach; the rows, ticks and texts are checked against Scythebill in
test_years_against_scythebill.py."""

from __future__ import annotations

from datetime import date

import pytest

from pipit.domain.partial_date import PartialDate
from pipit.special.season import (
    BARS_THRESHOLD,
    SeasonRow,
    bin_end_day,
    bin_start_day,
    tick_day,
)


def _day(year: int, month: int, day: int) -> int:
    return date(year, month, day).timetuple().tm_yday


def test_quarters_of_a_month() -> None:
    assert [bin_start_day(0, q) for q in range(4)] == [1, 8, 15, 22]
    assert [bin_end_day(0, q) for q in range(4)] == [7, 14, 21, 31]
    assert (bin_start_day(1, 3), bin_end_day(1, 3)) == (53, 59)  # 22-28 Feb, 7 days
    assert (bin_start_day(11, 3), bin_end_day(11, 3)) == (356, 365)


def test_february_29th_folds_into_the_28th() -> None:
    row = SeasonRow()
    row.add(2024, _day(2024, 2, 29))
    row.add(2023, _day(2023, 2, 28))
    assert row.days_seen(1) == [59]
    assert row.bin_counts[1 * 4 + 3] == 2
    # Later in a leap year lines up with other years
    row.add(2024, _day(2024, 3, 1))
    assert row.days_seen(2) == [60]


def test_a_busy_month_shows_bars_per_week() -> None:
    row = SeasonRow()
    for day in (1, 2, 3):
        row.add(2023, day)
    assert not row.shows_bars(0)
    assert row.months()[0] == {"dots": [1, 2, 3]}
    assert row.largest_bar == 0
    row.add(2023, 31)  # the last quarter: 22-31 Jan, 10 days
    assert BARS_THRESHOLD == 4 and row.shows_bars(0)
    assert row.months()[0] == {"bars": [3.0, 0.0, 0.0, pytest.approx(0.7)]}
    assert row.largest_bar == 3.0


def test_tick_days() -> None:
    assert tick_day(PartialDate.of(2020, 2, 29), at_end=False) == 59
    assert tick_day(PartialDate.of(2020, 4), at_end=False) == 91
    assert tick_day(PartialDate.of(2020, 4), at_end=True) == 120
    assert tick_day(PartialDate.of(2020, 4, 10), at_end=True) == 100
