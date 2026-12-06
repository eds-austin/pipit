"""Year lists: for each year of a year comparison, the number of species seen so far by each
day of the year, as a step line from January to December. Ported from Scythebill's
``ui/.../panels/reports/YearListRaceChart.java`` (its geometry, hit testing and tooltip; the
drawing is QML's).

A line's x is the day of the year as a fraction of the year (day 1 at 0, the last day at
1); the current year's line stops at today. Its y is a count, under a top rounded up to a
"nice" step (``TimelineChart.niceStep``), with gridlines at each step.
"""

from __future__ import annotations

import calendar
import math
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date

from pipit.domain.partial_date import PartialDate
from pipit.special.year_comparison import date_without_year


def nice_step(raw: float) -> int:
    """``TimelineChart.niceStep``: 1, 2 or 5 times a power of ten, at least ``raw``."""
    power = 10 ** math.floor(math.log10(max(1.0, raw)))
    multiple = raw / power
    nice = 1 if multiple <= 1 else 2 if multiple <= 2 else 5 if multiple <= 5 else 10
    return int(max(1, nice * power))


def year_length(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


@dataclass(frozen=True)
class YearLine:
    """One year's line: the days its species were first seen that year (sorted)."""

    year: int
    days: tuple[int, ...]

    @property
    def length(self) -> int:
        return year_length(self.year)

    @property
    def count(self) -> int:
        return len(self.days)

    def last_day(self, today: date) -> int:
        """``lastDay``: the year's last day, or today in the current year (never before
        its last first sighting)."""
        last = today.timetuple().tm_yday if self.year == today.year else self.length
        return max(last, self.days[-1] if self.days else 1)

    def count_by(self, day: float) -> int:
        """``countBy``: species seen by a (fractional) day of the year."""
        return bisect_right(self.days, day)

    def fraction(self, day: float) -> float:
        """``xFor``, as a fraction of the plot's width."""
        return (day - 1) / (self.length - 1)

    def day_at(self, fraction: float) -> float:
        """``dayAt``: the (fractional) day of the year at a fraction of the plot's width."""
        return 1 + fraction * (self.length - 1)

    def points(self, today: date) -> list[tuple[float, int]]:
        """``path``: the step line's corners, as (fraction of the year, count)."""
        found = [(0.0, 0)]
        for count, day in enumerate(self.days):
            x = self.fraction(day)
            found.append((x, count))
            found.append((x, count + 1))
        found.append((self.fraction(self.last_day(today)), self.count))
        return found


@dataclass(frozen=True)
class YearLists:
    """The chart: a line per year, from ``first_year``."""

    first_year: int
    lines: tuple[YearLine, ...]

    @classmethod
    def of(cls, first_year: int, first_seen_days: list[list[int]]) -> YearLists:
        lines = tuple(YearLine(first_year + i, tuple(days))
                      for i, days in enumerate(first_seen_days))  # fmt: skip
        return cls(first_year, lines)

    @property
    def maximum(self) -> int:
        return max([1] + [line.count for line in self.lines])

    @property
    def scale(self) -> tuple[int, int]:
        """The plot's top and its gridlines' step."""
        step = nice_step(self.maximum / 4.0)
        return step * math.ceil(self.maximum / step), step

    def line(self, year: int) -> YearLine | None:
        index = year - self.first_year
        return self.lines[index] if 0 <= index < len(self.lines) else None

    def counts_at(self, fraction: float, today: date) -> list[int]:
        """For hit testing (``yearAt``): each year's count at a fraction of the width, or -1
        past the end of its line."""
        found = []
        for line in self.lines:
            day = line.day_at(fraction)
            found.append(-1 if day > line.last_day(today) else line.count_by(day))
        return found

    def tooltip(self, year: int, fraction: float, today: date) -> str:
        """``getToolTipText``: "2024: 312 species (120 by 15 Mar)"."""
        line = self.line(year)
        if line is None:
            return ""
        # The day pointed at, which can't be past the end of the line
        day = min(math.floor(line.day_at(fraction) + 0.5), line.last_day(today))  # Math.round
        when = date.fromordinal(date(year, 1, 1).toordinal() + max(1, day) - 1)
        by = date_without_year(PartialDate.of(when.year, when.month, when.day))
        return f"{year}: {line.count:,} species ({line.count_by(day):,} by {by})"
