"""What the user has told trip inference: Scythebill's ``TripInferenceSettings`` and
``HomeArea``, read from the list's preferences and saved there (``TripInferencePreferences``)."""

from __future__ import annotations

import math
import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, NamedTuple

from pipit.domain import gson
from pipit.domain.values import (
    KILOMETERS_IN_A_MILE,
    float32,
    java_float_to_string,
    round_three_digits,
)
from pipit.storage.list_preferences import parse_preferences, preferences_text, set_preference

PREFERENCES_CLASS = "com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences"
DEFAULT_KILOMETERS = 200.0
DEFAULT_MILES = 125.0
MILES_IN_A_KILOMETER = float32(0.621371)  # Distance's own, not quite 1 / 1.60934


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


@dataclass(frozen=True, slots=True)
class _Stored:
    """``TripInferencePreferences`` as Gson reads it, unreadable entries and all."""

    areas: tuple[dict[str, str | None] | None, ...] = ()
    kilometers: float | None = None
    hidden: tuple[str | None, ...] = ()


def local_distance(distance: float, *, miles: bool) -> float:
    """A distance in the user's units, in kilometers (``Distance.inMiles`` or
    ``inKilometers``, then ``kilometers``)."""
    return round_three_digits(float32(distance * KILOMETERS_IN_A_MILE) if miles else distance)


def shown_distance(kilometers: float, *, miles: bool) -> int:
    """A distance as a whole number in the user's units (``HomeAreasStrip.update``)."""
    shown = round_three_digits(float32(kilometers * MILES_IN_A_KILOMETER)) if miles else kilometers
    return math.floor(shown + 0.5)


def read_settings(preferences_json: str | None, *, miles: bool) -> InferenceSettings:
    """What the list's preferences say (``TripInferencePreferences.settings``), skipping
    unreadable entries. As in Scythebill, one of the wrong type resets everything. Until the
    user picks a distance it's a round number in their units."""
    stored = _stored(preferences_json)
    areas = [_home_area(item) for item in stored.areas]
    hidden = [_day(item) for item in stored.hidden]
    return InferenceSettings(
        tuple(area for area in areas if area is not None),
        local_distance(DEFAULT_MILES if miles else DEFAULT_KILOMETERS, miles=miles)
        if stored.kilometers is None
        else round_three_digits(stored.kilometers),
        frozenset(day for day in hidden if day is not None),
    )


def save_settings(
    connection: sqlite3.Connection,
    *,
    home_areas: Sequence[HomeArea] | None = None,
    local_distance_km: float | None = None,
) -> None:
    """Replace the user's home areas (``setHomeAreas``), the local distance
    (``setDayTripDistance``) or both, in the list's preferences. What isn't given stays as
    stored, even entries that can't be read."""
    stored = _stored(preferences_text(connection))
    areas = stored.areas
    if home_areas is not None:
        areas = tuple({"locationId": area.location_id, "start": str(area.start),
                       "end": None if area.end is None else str(area.end)}
                      for area in home_areas)  # fmt: skip
    kilometers = stored.kilometers if local_distance_km is None else local_distance_km
    _save(connection, _Stored(areas, kilometers, stored.hidden))


def set_hidden(connection: sqlite3.Connection, days: Iterable[date], *, hidden: bool) -> None:
    """Hide the days ("not a trip"), or show them again (``setHidden``), in the list's
    preferences. A day hidden again moves to the end."""
    stored = _stored(preferences_text(connection))
    dates = list(stored.hidden)
    for day in days:
        text = day.isoformat()
        if text in dates:
            dates.remove(text)
        if hidden:
            dates.append(text)
    _save(connection, _Stored(stored.areas, stored.kilometers, tuple(dates)))


def _save(connection: sqlite3.Connection, stored: _Stored) -> None:
    set_preference(connection, PREFERENCES_CLASS, {
        "homeAreas": list(stored.areas),
        "dayTripKilometers": None if stored.kilometers is None
                             else gson.Number(java_float_to_string(stored.kilometers)),
        "hiddenDates": list(stored.hidden),
    })  # fmt: skip


def _stored(preferences_json: str | None) -> _Stored:
    own = parse_preferences(preferences_json).get(PREFERENCES_CLASS)
    if not isinstance(own, dict):
        return _Stored()
    try:
        return _Stored(
            tuple(_stored_area(item) for item in _items(own, "homeAreas")),
            _distance(_text(own.get("dayTripKilometers"))),
            tuple(_text(item) for item in _items(own, "hiddenDates")),
        )
    except _WrongTypeError:
        return _Stored()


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
    if value is None:
        return None
    return str(value).lower() if isinstance(value, bool) else str(value)


def _stored_area(item: Any) -> dict[str, str | None] | None:
    if item is None:
        return None
    if not isinstance(item, dict):
        raise _WrongTypeError(item)
    return {key: _text(item.get(key)) for key in ("locationId", "start", "end")}


def _home_area(item: dict[str, str | None] | None) -> HomeArea | None:
    if item is None:
        return None
    place, start, end = item["locationId"], item["start"], item["end"]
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
    """The kilometers as a float32; None if there are none that make sense."""
    if text is None:
        return None
    try:
        kilometers = float32(float(text))
        round_three_digits(kilometers)
    except (ValueError, OverflowError):  # not a number, or too large for one
        return None
    return kilometers
