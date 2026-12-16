"""Scythebill's ``MercatorProjection``: the world is 256 units wide at zoom 0 (doubling with each
zoom level), x growing east from longitude -180 and y growing south."""

from __future__ import annotations

import math

WORLD = 256.0
#: The latitudes the map shows (a square world): ``ChoroplethMapPanel.MAX_LATITUDE``.
MAX_LATITUDE = 85.05112878
_PER_DEGREE = WORLD / 360.0
_PER_RADIAN = WORLD / (2.0 * math.pi)


def to_world(longitude: float, latitude: float) -> tuple[float, float]:
    """``latLongToPoint`` (longitude may be past ±180)."""
    sin_y = min(max(math.sin(math.radians(latitude)), -0.9999), 0.9999)
    x = WORLD / 2 + longitude * _PER_DEGREE
    y = WORLD / 2 + 0.5 * math.log((1 + sin_y) / (1 - sin_y)) * -_PER_RADIAN
    return x, y


def to_lon_lat(x: float, y: float) -> tuple[float, float]:
    """``pointToLatLong``, without wrapping the longitude."""
    longitude = (x - WORLD / 2) / _PER_DEGREE
    latitude = math.degrees(2 * math.atan(math.exp((y - WORLD / 2) / -_PER_RADIAN)) - math.pi / 2)
    return longitude, latitude
