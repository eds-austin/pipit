"""Trips worked out from the sightings: days away from home, grouped (Scythebill's
``TripInference``).

A day is local if each of its places is inside a home area of that month, or within the local
distance of where the user goes inside it. A place containing the home ("California") says
nothing either way. Other days are away. Days away running on from each other are one trip until:

- a local day, or one that's hidden or on a saved trip;
- more than 14 days with no sightings;
- abroad, a move to another region (Europe to the Indian Ocean);
- in a home country, a jump of more than 500 km, or more than 3 quiet days and then a jump
  beyond the local distance.

A trip needs at least two visits. Days away with only one are lone visits.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from enum import Enum

from pipit.domain.partial_date import PartialDate
from pipit.domain.report import Location
from pipit.inference.home_areas import effective_home_areas
from pipit.inference.places import CoordinateAverage, Point, Positions, ancestor_of_type, is_in
from pipit.inference.settings import HomeArea, InferenceSettings, YearMonth
from pipit.inference.sighting_days import SightingDays
from pipit.inference.trip_names import NameOf, trip_name
from pipit.query.fields_place_time import km_distance
from pipit.query.model import QTrip
from pipit.storage.visit_trips import common_ancestor

MAXIMUM_GAP_DAYS = 14
QUIET_DAYS = 3
MAXIMUM_JUMP_KM = 500.0
ID_PREFIX = "~inferred-"  # no saved trip's ID contains it


@dataclass(frozen=True, slots=True)
class InferredTrip:
    """A trip that isn't stored. Nothing in the list may refer to it."""

    name: str  # the place, without dates
    days: tuple[date, ...]  # with sightings, oldest first
    location_id: str | None  # the narrowest place holding all its sightings away from home

    @property
    def id(self) -> str:
        return f"{ID_PREFIX}{self.days[0].isoformat()}"

    @property
    def start(self) -> date:
        return self.days[0]

    @property
    def end(self) -> date:
        return self.days[-1]

    def as_trip(self) -> QTrip:
        """It as queries and trip reports see a saved trip."""
        first, last = (PartialDate.of(day.year, day.month, day.day)
                       for day in (self.start, self.end))  # fmt: skip
        return QTrip(self.id, first, last, self.location_id, self.name)


@dataclass(frozen=True, slots=True)
class InferredTimeline:
    trips: tuple[InferredTrip, ...]  # newest first, without saved trips
    local_days: tuple[date, ...]  # with hidden days; neither saved trips' nor lone visits'
    lone_visit_days: tuple[date, ...]
    home_areas: tuple[HomeArea, ...]  # those used: the user's, then the suggested ones


@dataclass(frozen=True, slots=True)
class HiddenTrip:
    """A trip that showing its hidden days again would bring back."""

    trip: InferredTrip  # as it would be, with any days that aren't hidden
    days: tuple[date, ...]  # the hidden ones


class _Region(Enum):
    HOME_COUNTRY = "home country"
    NONE = "no region"


@dataclass(frozen=True, slots=True)
class _ActiveArea:
    area: HomeArea
    place: Location
    center: Point | None  # where the user goes inside it


@dataclass(frozen=True, slots=True)
class _AwayDay:
    day: date
    locations: tuple[Location, ...]
    region: Location | _Region
    point: Point | None
    home_states: frozenset[Location]


def infer_trips(
    days: SightingDays, settings: InferenceSettings, name_of: NameOf
) -> InferredTimeline:
    """The list's inferred trips, local days and home areas. ``name_of``: a place's display
    name."""
    home_areas = effective_home_areas(days, settings.home_areas)
    areas = [_ActiveArea(area, place, _center(days, area, place)) for area in home_areas
             if (place := days.places.get(area.location_id)) is not None]  # fmt: skip
    local: list[date] = []
    groups: list[list[_AwayDay]] = []
    joins = False  # whether the next day away can join the last trip
    for day, locations in days.by_day.items():
        if day in days.saved_trip_days:
            joins = False
            continue
        active = [area for area in areas if area.area.covers(YearMonth.of(day))]
        away = _away_locations(days.positions, locations, active, settings.local_distance_km)
        if not away or day in settings.hidden_dates:
            local.append(day)
            joins = False
            continue
        found = _AwayDay(day, away, _region_of(away, _around(active, "country")),
                         _middle(days.positions, away), _around(active, "state"))  # fmt: skip
        if joins and not _starts_new_trip(groups[-1], found, settings.local_distance_km):
            groups[-1].append(found)
        else:
            groups.append([found])
        joins = True

    trips: list[InferredTrip] = []
    lone: list[date] = []
    for group in groups:
        if sum(days.visit_counts.get(away_day.day, 0) for away_day in group) < 2:
            lone += [away_day.day for away_day in group]
        else:
            trips.append(_inferred_trip(group, name_of))
    return InferredTimeline(tuple(reversed(trips)), tuple(local), tuple(lone), home_areas)


def hidden_trips(
    days: SightingDays, settings: InferenceSettings, name_of: NameOf
) -> tuple[HiddenTrip, ...]:
    """The trips the hidden days would be on if none were hidden, newest first. A hidden day
    that would be local anyway, or is on a saved trip, is on none."""
    hidden = settings.hidden_dates
    if not hidden:
        return ()
    shown = infer_trips(days, replace(settings, hidden_dates=frozenset()), name_of)
    return tuple(
        HiddenTrip(trip, tuple(day for day in trip.days if day in hidden))
        for trip in shown.trips if not hidden.isdisjoint(trip.days)
    )  # fmt: skip


def _center(days: SightingDays, area: HomeArea, place: Location) -> Point | None:
    """The average position of the user's places inside ``place`` while it's home, counting
    each once per day; its own position if there are none."""
    average = CoordinateAverage()
    for day, locations in days.by_day.items():
        if not area.covers(YearMonth.of(day)):
            continue
        for location in locations:
            if is_in(location, place) and (point := days.positions.of(location)) is not None:
                average.add(point)
    return average.average() or days.positions.of(place)


def _away_locations(
    positions: Positions, locations: tuple[Location, ...], active: Sequence[_ActiveArea],
    local_distance_km: float,
) -> tuple[Location, ...]:  # fmt: skip
    """The day's places that aren't near home; none if the day is local."""
    return tuple(
        location for location in locations
        if not any(is_in(area.place, location) for area in active)
        and not any(_is_near(positions, location, area, local_distance_km) for area in active)
    )  # fmt: skip


def _is_near(
    positions: Positions, location: Location, area: _ActiveArea, local_distance_km: float
) -> bool:
    if is_in(location, area.place):
        return True
    positioned = positions.positioned_place(location)
    if positioned is None or area.center is None:
        return False
    if positioned is not location and is_in(area.place, positioned):
        # A position borrowed from a place containing the home ("somewhere in California")
        # can't say it's near, unless all of that place is.
        farthest = positions.farthest_km(positioned, area.center)
        return farthest is not None and farthest <= local_distance_km
    point = positions.of(location)
    return point is not None and km_distance(point, area.center) <= local_distance_km


def _around(active: Sequence[_ActiveArea], kind: str) -> frozenset[Location]:
    """The countries, or states, of the home areas."""
    found = (ancestor_of_type(area.place, kind) for area in active)
    return frozenset(place for place in found if place is not None)


def _region_of(
    locations: Sequence[Location], home_countries: frozenset[Location]
) -> Location | _Region:
    """Where most of the day's places are: the home country, or a region abroad. The first
    seen wins a tie."""
    counts: Counter[Location | _Region] = Counter()
    for location in locations:
        if ancestor_of_type(location, "country") in home_countries:
            counts[_Region.HOME_COUNTRY] += 1
        else:
            counts[ancestor_of_type(location, "region") or _Region.NONE] += 1
    return max(counts, key=lambda region: counts[region])


def _middle(positions: Positions, locations: Sequence[Location]) -> Point | None:
    average = CoordinateAverage()
    for location in locations:
        point = positions.of(location)
        if point is not None:
            average.add(point)
    return average.average()


def _starts_new_trip(trip: Sequence[_AwayDay], day: _AwayDay, local_distance_km: float) -> bool:
    gap = (day.day - trip[-1].day).days
    if gap > MAXIMUM_GAP_DAYS or day.region is not trip[-1].region:
        return True
    last = next((earlier.point for earlier in reversed(trip) if earlier.point is not None), None)
    if day.region is not _Region.HOME_COUNTRY or day.point is None or last is None:
        return False
    jump = km_distance(day.point, last)
    return jump > MAXIMUM_JUMP_KM or (gap > QUIET_DAYS and jump > local_distance_km)


def _inferred_trip(group: Sequence[_AwayDay], name_of: NameOf) -> InferredTrip:
    away = {day.day: day.locations for day in group}
    locations = [location for day in group for location in day.locations]
    common: Location | None = locations[0]
    for location in locations[1:]:
        common = common_ancestor(common, location)
    region = group[0].region
    name = trip_name(
        away, home_states=group[0].home_states if region is _Region.HOME_COUNTRY else None,
        region=region if isinstance(region, Location) else None, common_place=common,
        name_of=name_of,
    )  # fmt: skip
    return InferredTrip(name, tuple(away), None if common is None else common.id)
