"""Where places are, as trip inference sees them (the coordinates half of Scythebill's
``SightingDays``, and its ``CoordinateAverage``)."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pipit.domain.locations import location_code
from pipit.domain.report import Location
from pipit.domain.values import LatLong
from pipit.query.fields_place_time import km_distance

if TYPE_CHECKING:
    from pipit_taxonomy.datapack.pack import DataPack

Point = tuple[float, float]  # latitude, longitude, in degrees


@dataclass(frozen=True, slots=True)
class Outline:
    """What inference needs of a built-in place's outline on the map."""

    bounds: tuple[float, float, float, float]  # west, south, east, north
    inside: tuple[float, float]  # longitude, latitude


#: The outline for an eBird code ("US", "US-CA", "US-CA-025"), if the map has it.
OutlineOf = Callable[[str], Outline | None]


def pack_outlines(pack: DataPack) -> OutlineOf:
    """The data pack's outlines, found as ``SightingDays.boundaryGeometry`` finds them: one
    part is a country, two a state of that country, three a US county."""
    outlines: dict[str, Outline] = {}
    for parts, tier in ((1, "country"), (2, "state"), (3, "county")):
        for region in pack.map_regions(tier):
            split = region.code.split("-")
            if len(split) == parts and (parts == 1 or region.parent == "-".join(split[:-1])):
                outlines.setdefault(region.code, Outline(region.bounds, region.inside))
    return outlines.get


def and_around(location: Location) -> Iterator[Location]:
    """The place itself, then each one around it, nearest first."""
    current: Location | None = location
    while current is not None:
        yield current
        current = current.parent


def ancestor_of_type(location: Location, kind: str) -> Location | None:
    """The place itself, or the nearest one around it, of ``kind``."""
    return next((place for place in and_around(location) if place.type == kind), None)


def is_in(location: Location, place: Location) -> bool:
    """``Location.isIn``: whether it's ``place`` or inside it."""
    return any(around is place for around in and_around(location))


def as_stored(latitude: float, longitude: float) -> Point:
    """A position as ``LatLongCoordinates`` keeps it: at seven decimals."""
    return _point(LatLong.of(latitude, longitude))


def _point(position: LatLong) -> Point:
    return float(position.latitude), float(position.longitude)


class CoordinateAverage:
    """The average of positions on the globe, so places on both sides of the 180° meridian
    average to a point between them."""

    def __init__(self) -> None:
        self._x = self._y = self._z = 0.0
        self._count = 0

    def add(self, point: Point) -> None:
        latitude, longitude = math.radians(point[0]), math.radians(point[1])
        self._x += math.cos(latitude) * math.cos(longitude)
        self._y += math.cos(latitude) * math.sin(longitude)
        self._z += math.sin(latitude)
        self._count += 1

    def average(self) -> Point | None:
        if self._count == 0:
            return None
        horizontal = math.hypot(self._x, self._y)
        latitude = math.degrees(math.atan2(self._z, horizontal))
        longitude = 0.0 if horizontal == 0 else math.degrees(math.atan2(self._y, self._x))
        return as_stored(latitude, longitude)


class Positions:
    """Where each place is. A place without coordinates takes the average of its children's,
    else a point inside its outline, else the position of the nearest place around it."""

    def __init__(self, outline_of: OutlineOf) -> None:
        self._outline_of = outline_of
        self._averages: dict[Location, Point | None] = {}
        self._own: dict[Location, Point | None] = {}

    def positioned_place(self, location: Location) -> Location | None:
        """The place whose position stands for ``location``'s: itself or one around it."""
        return next((place for place in and_around(location)
                     if self._own_position(place) is not None), None)  # fmt: skip

    def of(self, location: Location) -> Point | None:
        positioned = self.positioned_place(location)
        return None if positioned is None else self._own_position(positioned)

    def farthest_km(self, place: Location, start: Point) -> float | None:
        """How far ``place``'s outline reaches from ``start`` at most (to a corner of its
        extent), or None if the map doesn't have it."""
        outline = self._outline(place)
        if outline is None:
            return None
        west, south, east, north = outline.bounds
        return max(km_distance(start, as_stored(latitude, longitude))
                   for latitude in (south, north) for longitude in (west, east))  # fmt: skip

    def _outline(self, place: Location) -> Outline | None:
        code = location_code(place)
        return None if code is None else self._outline_of(code)

    def _own_position(self, location: Location) -> Point | None:
        if location not in self._own:
            found = self._own_or_childrens(location)
            if found is None:
                outline = self._outline(location)
                if outline is not None:
                    longitude, latitude = outline.inside
                    found = as_stored(latitude, longitude)
            self._own[location] = found
        return self._own[location]

    def _own_or_childrens(self, location: Location) -> Point | None:
        if location not in self._averages:
            if location.lat_long is not None:
                found: Point | None = _point(location.lat_long)
            else:
                average = CoordinateAverage()
                for child in location.children:
                    position = self._own_or_childrens(child)
                    if position is not None:
                        average.add(position)
                found = average.average()
            self._averages[location] = found
        return self._averages[location]
