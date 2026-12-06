"""The year comparison's species detail: when in the year a species was seen, over all the
years and in each year, so a migrant's arrival and departure stand out. Ported from
Scythebill's ``ui/.../panels/reports/YearComparisonSpeciesDetail.java`` (``SeasonRow``,
``tickDay``, the record-date ticks and the texts; the drawing is QML's).

Days are counted in a non-leap year, with 29 February folded into the 28th, so the rows of
different years line up. A month with few sightings shows a dot on each day seen; a busier
month (``BARS_THRESHOLD`` sightings or more) shows a bar for each quarter of the month (days
1-7, 8-14, 15-21, and 22 to the end), as sightings per week, so the longer last quarter isn't
taller just for being longer.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date

from pipit.domain.partial_date import PartialDate
from pipit.special.year_comparison import (
    Half,
    SpeciesResult,
    YearComparison,
    YearResult,
    date_without_year,
)

BINS_PER_MONTH = 4
#: A month with at least this many sightings shows bars rather than dots.
BARS_THRESHOLD = 4
#: The (non-leap) year every row is counted in.
REFERENCE_YEAR = 2001


def _day_of_year(month: int, day: int) -> int:
    return date(REFERENCE_YEAR, month, day).timetuple().tm_yday


def bin_start_day(month: int, quarter: int) -> int:
    """``binStartDay``: the first day of the (non-leap) year in a quarter of a month (0-based
    month)."""
    return _day_of_year(month + 1, quarter * 7 + 1)


def bin_end_day(month: int, quarter: int) -> int:
    """``binEndDay``: the last day of the (non-leap) year in a quarter of a month."""
    length = calendar.monthrange(REFERENCE_YEAR, month + 1)[1]
    last = length if quarter == BINS_PER_MONTH - 1 else quarter * 7 + 7
    return _day_of_year(month + 1, last)


@dataclass
class SeasonRow:
    """``SeasonRow``: sightings counted by month and by quarter of a month, and the days seen."""

    month_counts: list[int] = field(default_factory=lambda: [0] * 12)
    bin_counts: list[int] = field(default_factory=lambda: [0] * (12 * BINS_PER_MONTH))
    days: set[int] = field(default_factory=set)

    def add(self, year: int, day_of_year: int) -> None:
        """A sighting on a day of the year (1-366) in ``year``."""
        when = date.fromordinal(date(year, 1, 1).toordinal() + day_of_year - 1)
        month = when.month - 1
        day = min(when.day, calendar.monthrange(REFERENCE_YEAR, when.month)[1])
        self.month_counts[month] += 1
        self.bin_counts[month * BINS_PER_MONTH + min((day - 1) // 7, BINS_PER_MONTH - 1)] += 1
        self.days.add(_day_of_year(when.month, day))

    def shows_bars(self, month: int) -> bool:
        return self.month_counts[month] >= BARS_THRESHOLD

    def sightings_per_week(self, month: int, quarter: int) -> float:
        days = bin_end_day(month, quarter) - bin_start_day(month, quarter) + 1
        return self.bin_counts[month * BINS_PER_MONTH + quarter] * 7.0 / days

    @property
    def largest_bar(self) -> float:
        """The tallest bar the row shows, in sightings per week (0: it shows none)."""
        return max([0.0] + [self.sightings_per_week(month, quarter)
                            for month in range(12) if self.shows_bars(month)
                            for quarter in range(BINS_PER_MONTH)])  # fmt: skip

    def days_seen(self, month: int) -> list[int]:
        """The days of the (non-leap) year in ``month`` with a sighting."""
        first, last = bin_start_day(month, 0), bin_end_day(month, BINS_PER_MONTH - 1)
        return sorted(day for day in self.days if first <= day <= last)

    def months(self) -> list[dict[str, list[float] | list[int]]]:
        """Per month: its bars (sightings per week, by quarter) or its dots (days)."""
        return [{"bars": [self.sightings_per_week(month, q) for q in range(BINS_PER_MONTH)]}
                if self.shows_bars(month) else {"dots": self.days_seen(month)}
                for month in range(12)]  # fmt: skip


def tick_day(when: PartialDate, *, at_end: bool) -> int:
    """``tickDay``: the day of the (non-leap) year a record date's tick goes on. With no day
    it spans its month: the 1st as an earliest date, the last as a latest one; 29 February
    goes on the 28th."""
    month = when.month
    assert month is not None
    length = calendar.monthrange(REFERENCE_YEAR, month)[1]
    day = (length if at_end else 1) if when.day is None else min(when.day, length)
    return _day_of_year(month, day)


_HALF_NAMES = {Half.H1: "Jan\u2013Jun", Half.H2: "Jul\u2013Dec"}


def half_label(half: Half) -> str:
    """``halfLabel``: January to June, or July to December, as "Jan" en dash "Jun"."""
    return _HALF_NAMES[half]


def sightings_text(sightings: int) -> str:
    """``YearComparisonGrid.sightingsText``."""
    return "1 sighting" if sightings == 1 else f"{sightings:,} sightings"


def year_tooltip(year: int, result: YearResult) -> str:
    """``YearComparisonGrid.yearTooltip``: "2024: 12 sightings, 28 Apr" en dash "30 Sep"."""
    sightings = sightings_text(result.frequency)
    if result.earliest is None or result.latest is None:
        return f"{year}: {sightings}"
    earliest, latest = date_without_year(result.earliest), date_without_year(result.latest)
    dates = earliest if earliest == latest else f"{earliest}\u2013{latest}"
    return f"{year}: {sightings}, {dates}"


def _with_year(when: PartialDate) -> str:
    return f"{date_without_year(when)} ({when.year})"


@dataclass(frozen=True)
class Tick:
    """A record date on the all-years row: its day, its label, and what pointing says."""

    day: int
    label: str
    tooltip: str


def record_ticks(species: SpeciesResult) -> list[Tick]:
    """``addTicks`` for each half: its earliest and latest dates, or one tick when they're
    the same date."""
    ticks = []
    for half in (Half.H1, Half.H2):
        total = species.total(half)
        earliest, latest = total.earliest, total.latest
        if earliest is None or latest is None:
            continue
        name = half_label(half)
        first = f"Earliest in {name}: {_with_year(earliest)}"
        last = f"Latest in {name}: {_with_year(latest)}"
        start = Tick(tick_day(earliest, at_end=False), date_without_year(earliest), first)
        if earliest == latest:
            ticks.append(Tick(start.day, start.label, f"{first}\n{last}"))
        else:
            ticks.append(start)
            ticks.append(Tick(tick_day(latest, at_end=True), date_without_year(latest), last))
    return ticks


@dataclass(frozen=True)
class SpeciesSeason:
    """``setSpecies``: what the detail pane shows for one species."""

    name: str
    summary: str
    all_years: SeasonRow
    #: (year, row, tooltip), newest first
    years: list[tuple[int, SeasonRow, str]]
    ticks: list[Tick]


def species_season(species: SpeciesResult, comparison: YearComparison, name: str) -> SpeciesSeason:
    all_years = SeasonRow()
    years = []
    for year in range(comparison.last_year, comparison.first_year - 1, -1):
        row = SeasonRow()
        for day in species.days.get(year, []):
            row.add(year, day)
            all_years.add(year, day)
        result = species.year(Half.WHOLE_YEAR, year)
        years.append((year, row, "" if result is None else year_tooltip(year, result)))
    summary = (f"{species.years_present:,} of {len(comparison.years):,} years · "
               f"{sightings_text(species.total_sightings)}")  # fmt: skip
    return SpeciesSeason(name, summary, all_years, years, record_ticks(species))
