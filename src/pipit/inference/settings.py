"""What the user has told trip inference: Scythebill's ``TripInferenceSettings`` and
``HomeArea``, and reading them from the list's preferences (``TripInferencePreferences``)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, NamedTuple

from pipit.domain.values import KILOMETERS_IN_A_MILE, float32, round_three_digits

PREFERENCES_CLASS = "com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences"
DEFAULT_KILOMETERS = 200.0
DEFAULT_MILES = 125.0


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
    local_distance_km: float = DEFAULT_KILOMETERS  # the local distance
    hidden_dates: frozenset[date] = frozenset()  # "not a trip"


class _WrongTypeError(ValueError):
    """Gson would reject the whole object."""


def read_settings(preferences_json: str | None, *, miles: bool) -> InferenceSettings:
    """What the list's preferences say (``TripInferencePreferences.settings``), skipping
    unreadable entries. As in Scythebill, one of the wrong type resets everything. Until the
    user picks a distance it's a round number in their units."""
    default = round_three_digits(float32(DEFAULT_MILES * KILOMETERS_IN_A_MILE)
                                 if miles else DEFAULT_KILOMETERS)  # fmt: skip
    own = _own_preferences(preferences_json)
    try:
        areas = [_home_area(item) for item in _items(own, "homeAreas")]
        hidden = [_day(_text(item)) for item in _items(own, "hiddenDates")]
        distance = _distance(_text(own.get("dayTripKilometers")))
    except _WrongTypeError:
        return InferenceSettings(local_distance_km=default)
    return InferenceSettings(
        tuple(area for area in areas if area is not None),
        default if distance is None else distance,
        frozenset(day for day in hidden if day is not None),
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
    if items is None:
        return []
    if not isinstance(items, list):
        raise _WrongTypeError(key)
    return items


def _text(value: Any) -> str | None:
    """A JSON value as Gson reads it into a string: numbers and booleans too."""
    if isinstance(value, dict | list):
        raise _WrongTypeError(value)
    if value is None or isinstance(value, str):
        return value
    return str(value).lower() if isinstance(value, bool) else str(value)


def _home_area(item: Any) -> HomeArea | None:
    if item is None:
        return None
    if not isinstance(item, dict):
        raise _WrongTypeError(item)
    place, start, end = (_text(item.get(key)) for key in ("locationId", "start", "end"))
    if place is None or start is None:
        return None
    try:
        return HomeArea(place, YearMonth.parse(start),
                        None if end is None else YearMonth.parse(end), True)  # fmt: skip
    except ValueError:
        return None


def _day(text: str | None) -> date | None:
    """``LocalDate.parse``: only "2020-05-01" (Python also reads "20200501")."""
    if text is None or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _distance(text: str | None) -> float | None:
    """The kilometers as ``Distance`` rounds them; None if there are none that make sense."""
    try:
        return None if text is None else round_three_digits(float32(float(text)))
    except (ValueError, OverflowError):  # not a number, or too large for one
        return None
