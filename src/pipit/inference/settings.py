"""What the user has told trip inference: Scythebill's ``TripInferenceSettings`` and
``HomeArea``, and reading them from the list's preferences (``TripInferencePreferences``)."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, NamedTuple

from pipit.domain.values import float32

PREFERENCES_CLASS = "com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences"
DEFAULT_KILOMETERS = 200.0
DEFAULT_MILES = 125.0
_KILOMETERS_IN_A_MILE = float32(1.60934)


class YearMonth(NamedTuple):
    year: int
    month: int

    @staticmethod
    def of(day: date) -> YearMonth:
        return YearMonth(day.year, day.month)

    @staticmethod
    def parse(text: str) -> YearMonth:
        """``YearMonth.parse``: "2010-01"; raises ValueError."""
        found = re.fullmatch(r"([0-9]{4})-(0[1-9]|1[0-2])", text)
        if found is None:
            raise ValueError(f"not a month: {text!r}")
        return YearMonth(int(found[1]), int(found[2]))

    def plus(self, months: int) -> YearMonth:
        years, month = divmod(self.month - 1 + months, 12)
        return YearMonth(self.year + years, month + 1)

    def __str__(self) -> str:
        return f"{self.year:04}-{self.month:02}"


@dataclass(frozen=True, slots=True)
class HomeArea:
    """A place the user lived, or otherwise birded from regularly, over a span of months."""

    location_id: str
    start: YearMonth
    end: YearMonth | None  # the last month, or None if it's still home
    user_edited: bool  # added or changed by the user, so inference never changes it

    def __post_init__(self) -> None:
        if self.end is not None and self.end < self.start:
            raise ValueError(f"{self.end} is before {self.start}")

    def covers(self, month: YearMonth) -> bool:
        return self.start <= month and (self.end is None or month <= self.end)


@dataclass(frozen=True, slots=True)
class InferenceSettings:
    home_areas: tuple[HomeArea, ...] = ()  # the user's own
    day_trip_km: float = DEFAULT_KILOMETERS  # the local distance
    hidden_dates: frozenset[date] = frozenset()  # "not a trip"


def read_settings(preferences_json: str | None, *, miles: bool) -> InferenceSettings:
    """The list's settings (``TripInferencePreferences.settings``), skipping unreadable
    entries. Until the user picks a distance it's a round number in their units."""
    default = _kilometers(float32(DEFAULT_MILES * _KILOMETERS_IN_A_MILE)
                          if miles else DEFAULT_KILOMETERS)  # fmt: skip
    own = _own_preferences(preferences_json)
    distance = own.get("dayTripKilometers")
    is_number = isinstance(distance, int | float) and not isinstance(distance, bool)
    return InferenceSettings(
        tuple(area for item in _items(own, "homeAreas") if (area := _home_area(item)) is not None),
        _kilometers(float(distance)) if is_number and distance is not None else default,
        frozenset(day for item in _items(own, "hiddenDates") if (day := _day(item)) is not None),
    )


def _own_preferences(preferences_json: str | None) -> dict[str, Any]:
    if not preferences_json:
        return {}
    try:
        preferences = json.loads(preferences_json)
    except ValueError:
        return {}
    own = preferences.get(PREFERENCES_CLASS) if isinstance(preferences, dict) else None
    return own if isinstance(own, dict) else {}


def _items(own: dict[str, Any], key: str) -> list[Any]:
    items = own.get(key)
    return items if isinstance(items, list) else []


def _home_area(item: Any) -> HomeArea | None:
    if not isinstance(item, dict) or not isinstance(item.get("locationId"), str):
        return None
    start, end = item.get("start"), item.get("end")
    if not isinstance(start, str) or not isinstance(end, str | None):
        return None
    try:
        return HomeArea(item["locationId"], YearMonth.parse(start),
                        None if end is None else YearMonth.parse(end), True)  # fmt: skip
    except ValueError:
        return None


def _day(item: Any) -> date | None:
    """``LocalDate.parse``: only "2020-05-01" (Python also reads "20200501")."""
    if not isinstance(item, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", item):
        return None
    try:
        return date.fromisoformat(item)
    except ValueError:
        return None


def _kilometers(value: float) -> float:
    """``Distance.kilometers``: rounded at three digits, in float arithmetic."""
    scaled = float32(float32(float32(value) * 1000.0) + 0.5)
    return float32(math.floor(scaled) / 1000.0)
