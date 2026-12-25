"""The home areas dialog's rows, with the rules of Scythebill's ``HomeAreasDialog``.

One row per home area, newest first: the user's own, and the suggestions. A suggestion that
hasn't been changed isn't saved, as it would come back anyway, and for the same reason one
can't be removed. A new row with nothing filled in is left out.
"""

from __future__ import annotations

import re
from collections.abc import Container, Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from pipit.inference.settings import HomeArea, YearMonth

FIRST_YEAR = 1900
PRESENT = "present"  # an end month typed as this, or left empty: still home

PLACE_MISSING = "Choose a place for this home area"
PLACE_UNKNOWN = "Choose a place from the list: type part of its name, then Enter"
MONTH_UNREADABLE = "Type a month as 2010-01"
END_UNREADABLE = "Type a month as 2010-01, or leave it empty if it's still home"
ENDS_BEFORE_START = "It ends before it starts"


@dataclass(frozen=True, slots=True)
class Problem:
    row: int
    field: str  # "place", "start" or "end"
    text: str


@dataclass(slots=True)
class AreaRow:
    original: HomeArea | None  # as the dialog opened; None for a new one
    location_id: str | None
    start: str
    end: str = ""
    typed: str = ""  # text in the place's field that isn't a chosen place

    @staticmethod
    def of(area: HomeArea) -> AreaRow:
        return AreaRow(area, area.location_id, str(area.start),
                       "" if area.end is None else str(area.end))  # fmt: skip

    @staticmethod
    def new(today: date) -> AreaRow:
        return AreaRow(None, None, str(YearMonth.of(today)))

    @property
    def removable(self) -> bool:
        return self.original is None or self.original.user_edited

    def is_suggested(self, today: date) -> bool:
        """Whether this is a suggestion, still as it was made."""
        return (
            self.original is not None
            and not self.original.user_edited
            and self.location_id == self.original.location_id
            and self._month(self.start, today) == self.original.start
            and self._end(today) == (True, self.original.end)
        )

    def is_blank(self) -> bool:
        return self.original is None and self.location_id is None and not self.typed.strip()

    def problem(self, today: date) -> tuple[str, str] | None:
        """The field that keeps this from being a home area, and why."""
        if self.location_id is None:
            return "place", PLACE_UNKNOWN if self.typed.strip() else PLACE_MISSING
        start = self._month(self.start, today)
        if start is None:
            return "start", MONTH_UNREADABLE + self._years(self.start, today)
        readable, end = self._end(today)
        if not readable:
            return "end", END_UNREADABLE + self._years(self.end, today)
        if end is not None and end < start:
            return "end", ENDS_BEFORE_START
        return None

    def area(self, today: date) -> HomeArea:
        """The home area as edited; ValueError if there's a problem."""
        start = self._month(self.start, today)
        readable, end = self._end(today)
        if self.location_id is None or start is None or not readable:
            raise ValueError("not a home area yet")
        return HomeArea(self.location_id, start, end, True)

    def stepped(self, field: str, months: int, today: date) -> str:
        """The ``field``'s month moved by ``months``, as text; unchanged where there's nothing
        to move to. Past the current month, an end is "" (present), and back from there it's
        the current month."""
        text, now = (self.start if field == "start" else self.end), YearMonth.of(today)
        if field == "end" and self._end(today) == (True, None):
            return str(now) if months < 0 else ""
        month = self._month(text, today)
        if month is None:
            return text
        moved = month.plus(months)
        if months > 0 and moved > now:
            return "" if field == "end" else text
        return text if moved.year < FIRST_YEAR and months < 0 else str(moved)

    def _end(self, today: date) -> tuple[bool, YearMonth | None]:
        """Whether the end can be read, and its month (None: still home)."""
        if self.end.strip().casefold() in ("", PRESENT):
            return True, None
        month = self._month(self.end, today)
        return month is not None, month

    def _month(self, text: str, today: date) -> YearMonth | None:
        """The month typed: "2010-01", or "2010-1". Its year is from 1900 to this one, or one
        the area already had."""
        found = re.fullmatch(r"([0-9]{4})-([0-9]{1,2})", text.strip())
        if found is None or not 1 <= int(found[2]) <= 12:
            return None
        month = YearMonth(int(found[1]), int(found[2]))
        return month if self._allowed(month.year, today) else None

    def _allowed(self, year: int, today: date) -> bool:
        if FIRST_YEAR <= year <= today.year:
            return True
        had = self.original
        return had is not None and year in (had.start.year, None if had.end is None
                                            else had.end.year)  # fmt: skip

    def _years(self, text: str, today: date) -> str:
        """What to add when it's the year that's wrong."""
        found = re.fullmatch(r"([0-9]{4})-(0?[1-9]|1[0-2])", text.strip())
        if found is None or self._allowed(int(found[1]), today):
            return ""
        return f", from {FIRST_YEAR} to {today.year}"


def area_rows(areas: Iterable[HomeArea], known: Container[str], today: date) -> list[AreaRow]:
    """The rows for ``areas``, newest first, without places the list no longer has. With none,
    an empty row to fill in."""
    newest_first = sorted(areas, key=lambda area: area.start, reverse=True)
    rows = [AreaRow.of(area) for area in newest_first if area.location_id in known]
    return rows or [AreaRow.new(today)]


def first_problem(rows: Sequence[AreaRow], today: date) -> Problem | None:
    for index, row in enumerate(rows):
        problem = None if row.is_blank() else row.problem(today)
        if problem is not None:
            return Problem(index, *problem)
    return None


def areas_to_save(rows: Iterable[AreaRow], today: date) -> list[HomeArea]:
    """The user's home areas: every row but unchanged suggestions and empty new ones.
    ValueError if ``first_problem`` finds one."""
    return [row.area(today) for row in rows if not row.is_blank() and not row.is_suggested(today)]
