"""The timeline's chart: its span and zoom, the life list's axis, the years or days as bars on
their own scale (a skyline when days are narrower than a few pixels), the time axis's labels,
and what pointing at a day says. Ported from Scythebill's
``ui/.../panels/reports/TimelineChart.java``; the drawing is QML's.

Days are ``date.toordinal()`` numbers. The chart spans whole years, from 1 January of the
first lifer's year to 31 December of the latest sighting's, so the year bars at the ends
aren't cut off. Dragging across it zooms to that span (at least ``MINIMUM_ZOOM_DAYS``).
"""

from __future__ import annotations

import calendar
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

from pipit.special.timeline import Lifer, Period, Timeline

MINIMUM_ZOOM_DAYS = 14
#: Below this width of a day, in pixels, the day bars are drawn as a skyline.
SKYLINE_DAY_WIDTH = 3.0
DAYS_PER_YEAR = 365.25
DAYS_PER_MONTH = DAYS_PER_YEAR / 12
#: How many of the latest lifers pointing names.
LATEST_LIFERS = 3
#: The bars use the lower part of the plot.
BAR_SHARE = 0.45


def nice_step(raw: float) -> int:
    """``niceStep``: 1, 2 or 5 times a power of ten, at least ``raw``."""
    power = 10 ** math.floor(math.log10(max(1.0, raw)))
    multiple = raw / power
    nice = 1 if multiple <= 1 else 2 if multiple <= 2 else 5 if multiple <= 5 else 10
    return int(max(1, nice * power))


@dataclass(frozen=True, slots=True)
class Span:
    """A span of days, both ends inclusive."""

    start: int
    end: int

    @property
    def days(self) -> int:
        return self.end - self.start + 1

    def overlaps(self, period: Period) -> bool:
        return (period.last_day.toordinal() >= self.start
                and period.first_day.toordinal() <= self.end)  # fmt: skip


def full_span(found: Timeline | None, today: date) -> Span:
    """``setData``: whole years, from the first lifer's to the latest sighting's; this year
    with nothing dated."""
    first = None if found is None else found.first_day
    last = None if found is None else found.latest_day
    if first is None or last is None:
        start = date(today.year, 1, 1).toordinal()
        return Span(start, start + 364)
    return Span(date(first.year, 1, 1).toordinal(), date(last.year, 12, 31).toordinal())


def zoom(full: Span, start: int, end: int) -> Span:
    """``zoomTo``: at least ``MINIMUM_ZOOM_DAYS`` around the middle, inside the full span."""
    start, end = min(start, end), max(start, end)
    if end - start + 1 < MINIMUM_ZOOM_DAYS:
        middle = (start + end) // 2
        start = middle - MINIMUM_ZOOM_DAYS // 2
        end = start + MINIMUM_ZOOM_DAYS - 1
    return Span(max(full.start, start), min(full.end, end))


@dataclass(frozen=True, slots=True)
class Axis:
    """A vertical scale: its bottom and top values and the step between gridlines."""

    low: int
    high: int
    step: int


def life_list_axis(found: Timeline, view: Span, divisions: int) -> Axis:
    """The life list's scale for the view, in round steps (about one gridline per
    ``divisions``: Scythebill's 40 pixels)."""
    lowest = found.life_list_on(date.fromordinal(view.start - 1))
    highest = found.life_list_on(date.fromordinal(view.end))
    divisions = max(2, divisions)
    step = nice_step(max(divisions, highest - lowest) / divisions)
    low = (lowest // step) * step
    high = max(low + step, ((highest + step - 1) // step) * step)
    return Axis(low, high, step)


def life_list_steps(found: Timeline, view: Span) -> list[tuple[int, int]]:
    """The life list as a step line through the view: (day, life list at its end) where it
    changes, from just before the view to the end of the data (or the view)."""
    if not found.lifers or found.latest_day is None:
        return []
    steps = [(view.start, found.life_list_on(date.fromordinal(view.start - 1)))]
    for number, lifer in enumerate(found.lifers, 1):
        day = lifer.day.toordinal()
        if view.start <= day <= view.end:
            if steps[-1][0] == day:
                steps[-1] = (day, number)
            else:
                steps.append((day, number))
    end = min(view.end, found.latest_day.toordinal()) + 1
    if end > steps[-1][0]:
        steps.append((end, steps[-1][1]))
    return steps


def bar_axis(periods: Sequence[Period], view: Span, divisions: int) -> Axis | None:
    """``barScale``: from zero up to a round number just above the biggest period in view
    (None with no periods)."""
    if not periods:
        return None
    biggest = max([1] + [period.count for period in periods if view.overlaps(period)])
    step = nice_step(biggest / max(1, divisions))
    return Axis(0, max(step, ((biggest + step - 1) // step) * step), step)


def is_skyline(periods: Sequence[Period], pixels_per_day: float) -> bool:
    return bool(periods) and periods[0].is_day and pixels_per_day < SKYLINE_DAY_WIDTH


def skyline(periods: Sequence[Period], view: Span, columns: int) -> list[tuple[int, Period]]:
    """``paintSkyline``: for each pixel column of the plot, the biggest day in it."""
    per_day = max(1, columns) / view.days
    biggest: dict[int, Period] = {}
    for period in periods:
        day = period.first_day.toordinal()
        if not view.start <= day <= view.end:
            continue
        column = math.floor((day - view.start) * per_day)
        if not 0 <= column <= columns:
            continue
        if column not in biggest or period.count > biggest[column].count:
            biggest[column] = period
    return sorted(biggest.items(), key=lambda item: item[0])


def biggest_between(periods: Sequence[Period], first: int, last: int) -> Period | None:
    """The biggest year or day overlapping the days ``first`` to ``last`` (the first of
    equals)."""
    last = max(first, last)
    best = None
    for period in periods:
        if (period.last_day.toordinal() >= first and period.first_day.toordinal() <= last
                and (best is None or period.count > best.count)):  # fmt: skip
            best = period
    return best


class TickUnit(Enum):
    DAY = "DAY"
    MONTH = "MONTH"
    YEAR = "YEAR"


@dataclass(frozen=True, slots=True)
class TickSpacing:
    unit: TickUnit
    step: int

    @property
    def approximate_days(self) -> float:
        if self.unit is TickUnit.DAY:
            return self.step
        if self.unit is TickUnit.MONTH:
            return self.step * DAYS_PER_MONTH
        return self.step * DAYS_PER_YEAR


TICK_SPACINGS = (
    *(TickSpacing(TickUnit.DAY, step) for step in (1, 2, 7, 14)),
    *(TickSpacing(TickUnit.MONTH, step) for step in (1, 2, 3, 6)),
    *(TickSpacing(TickUnit.YEAR, step) for step in (1, 2, 5, 10, 20, 50)),
)
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def tick_label(unit: TickUnit, when: date) -> str:
    """ "28 Dec", "Dec 2000" or "2000"."""
    if unit is TickUnit.DAY:
        return f"{when.day} {_MONTHS[when.month - 1]}"
    if unit is TickUnit.MONTH:
        return f"{_MONTHS[when.month - 1]} {when.year}"
    return str(when.year)


#: The date whose labels are measured to choose a spacing (``paintAxisLabels``).
SAMPLE_DAY = date(2000, 12, 28)


def tick_spacing(pixels_per_day: float, label_widths: dict[TickUnit, float],
                 gap: float) -> TickSpacing:  # fmt: skip
    """The finest spacing whose labels (as wide as ``label_widths``, for ``SAMPLE_DAY``)
    don't run together."""
    for spacing in TICK_SPACINGS:
        if spacing.approximate_days * pixels_per_day >= label_widths[spacing.unit] + gap:
            return spacing
    return TICK_SPACINGS[-1]


def ticks(spacing: TickSpacing, first: date, last: date) -> list[date]:
    """The labeled days between ``first`` and ``last``: 1 January of every step'th year, the
    first of every step'th month (counting from January), or days of the month (every day;
    odd days but the 31st; the 1st, 8th, 15th and 22nd; or the 1st and 15th)."""
    found: list[date] = []
    if spacing.unit is TickUnit.YEAR:
        year = first.year + (-first.year) % spacing.step
        found = [date(y, 1, 1) for y in range(year, last.year + 1, spacing.step)]
    elif spacing.unit is TickUnit.MONTH:
        year, month = first.year, first.month
        if first.day != 1:
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        while date(year, month, 1) <= last:
            if (month - 1) % spacing.step == 0:
                found.append(date(year, month, 1))
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    else:
        found = [day for ordinal in range(first.toordinal(), last.toordinal() + 1)
                 if _labeled_day(spacing.step, (day := date.fromordinal(ordinal)).day)]  # fmt: skip
    return found


def _labeled_day(step: int, day: int) -> bool:
    if step == 1:
        return True
    if step == 2:
        return day % 2 == 1 and day < 31
    if step == 7:
        return day in (1, 8, 15, 22)
    return day in (1, 15)


def tick_center(spacing: TickSpacing, when: date) -> float:
    """Where a label sits, as a (fractional) day: under the middle of its year, like the
    year bars, or at its day."""
    if spacing.unit is TickUnit.YEAR:
        return when.toordinal() + (366 if calendar.isleap(when.year) else 365) / 2
    return float(when.toordinal())


def latest_lifers(found: Timeline, day: date, limit: int = LATEST_LIFERS) -> list[Lifer]:
    """``latestLifers``: the last ``limit`` lifers by the end of ``day``, newest first."""
    end = found.life_list_on(day)
    return list(reversed(found.lifers[max(0, end - limit) : end]))
