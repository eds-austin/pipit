"""The country and state at a latitude and longitude: Scythebill's ``MapData.getISOCode`` over
the pack's Natural Earth layers, giving the same code or none.

Scythebill's geometry library is JTS. The two operations a lookup needs (is a point inside a
polygon, and how far is it from the outline) are ported here with JTS's own arithmetic, since
which of two neighbours is nearest can hang on a last decimal. Needs only the standard library.
"""

from __future__ import annotations

import math
import struct
import sys
from array import array
from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pipit_taxonomy.datapack.pack import DataPack, MapIsland

COUNTRY_LAYER = "ne_10m_admin_0_countries_swe"
STATE_LAYER = "ne_10m_admin_1_states_provinces_lakes"

#: ``MAX_SEARCH_DISTANCE``: degrees, about 200 nautical miles.
MAX_SEARCH_DISTANCE = 3.3

type Box = tuple[float, float, float, float]  # west, south, east, north
type _Nearest = tuple[float, int, float]  # distance, segment, fraction along it

#: ``isJanMayen`` and ``isAldabra``: islands Natural Earth doesn't tell from Norway and from
#: the Seychelles' other outer islands.
_BOXES: tuple[tuple[str, Box], ...] = (
    ("SJ", (-9.30, 70.80, -7.85, 71.20)),
    ("SC-98", (46.2, -9.50, 46.5, -9.20)),
)

#: Segments per block. Each block has its own box, so most of a long outline is skipped.
_BLOCK = 64
#: Skipping a box needs it to be farther than the nearest found by more than rounding could be.
_MARGIN = 1e-9
_MULTI_POLYGON = 6
_POLYGON = 3


def _within(box: Box, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _overlap(a: Box, b: Box) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _box_distance(box: Box, x: float, y: float) -> float:
    return math.hypot(max(box[0] - x, 0.0, x - box[2]), max(box[1] - y, 0.0, y - box[3]))


def _around(boxes: list[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def _side(ax: float, ay: float, bx: float, by: float, x: float, y: float) -> int:  # noqa: PLR0917
    """``Orientation.index``: 1 if the point is left of a to b, -1 if right, 0 if on the line."""
    left = (ax - x) * (by - y)
    right = (ay - y) * (bx - x)
    found = left - right
    if abs(found) <= 1e-15 * (abs(left) + abs(right)):
        fx, fy = Fraction(x), Fraction(y)
        exact = ((Fraction(ax) - fx) * (Fraction(by) - fy)
                 - (Fraction(ay) - fy) * (Fraction(bx) - fx))  # fmt: skip
        return (exact > 0) - (exact < 0)
    return 1 if found > 0 else -1


class _Ring:
    __slots__ = ("_blocks", "box", "xs", "ys")

    def __init__(self, xs: array[float], ys: array[float]) -> None:
        self.xs = xs
        self.ys = ys
        self.box: Box = (min(xs), min(ys), max(xs), max(ys))
        self._blocks: list[tuple[Box, int, int]] | None = None

    def blocks(self) -> list[tuple[Box, int, int]]:
        """Each block's box, and its first segment and the one after its last."""
        if self._blocks is None:
            segments = len(self.xs) - 1
            if segments <= _BLOCK:
                self._blocks = [(self.box, 0, segments)]
            else:
                self._blocks = []
                for start in range(0, segments, _BLOCK):
                    end = min(start + _BLOCK, segments)
                    xs, ys = self.xs[start : end + 1], self.ys[start : end + 1]
                    self._blocks.append(((min(xs), min(ys), max(xs), max(ys)), start, end))
        return self._blocks

    def crossings(self, x: float, y: float) -> int | None:
        """``RayCrossingCounter``: how many segments a ray going east crosses, or None if the
        point is on the ring."""
        xs, ys = self.xs, self.ys
        count = 0
        for box, start, end in self.blocks():
            if box[1] > y or box[3] < y or box[2] < x:
                continue
            for i in range(start, end):
                ay, by = ys[i], ys[i + 1]
                if (ay > y and by > y) or (ay < y and by < y):
                    continue
                ax, bx = xs[i], xs[i + 1]
                if ax < x and bx < x:
                    continue
                if bx == x and by == y:
                    return None
                if ay == y and by == y:
                    if min(ax, bx) <= x <= max(ax, bx):
                        return None
                    continue
                if (ay > y) != (by > y):
                    side = _side(ax, ay, bx, by, x, y)
                    if side == 0:
                        return None
                    if (side if by >= ay else -side) > 0:
                        count += 1
        return count

    def nearest(self, x: float, y: float, best: _Nearest | None) -> _Nearest | None:
        """``LocationIndexOfPoint``: the distance, index and fraction along it of the first
        nearest segment, if one is nearer than ``best``."""
        xs, ys = self.xs, self.ys
        limit = math.inf if best is None else best[0]
        for box, start, end in self.blocks():
            if _box_distance(box, x, y) > limit + _MARGIN:
                continue
            for i in range(start, end):
                distance = _to_segment(x, y, xs[i], ys[i], xs[i + 1], ys[i + 1])
                if distance < limit:
                    limit = distance
                    best = (distance, i, _fraction(x, y, xs[i], ys[i], xs[i + 1], ys[i + 1]))
        return best

    def at(self, i: int, fraction: float) -> tuple[float, float]:
        """``LinearLocation.getCoordinate``"""
        ax, ay, bx, by = self.xs[i], self.ys[i], self.xs[i + 1], self.ys[i + 1]
        if fraction <= 0.0:
            return ax, ay
        if fraction >= 1.0:
            return bx, by
        return (bx - ax) * fraction + ax, (by - ay) * fraction + ay


def _to_segment(x: float, y: float, ax: float, ay: float, bx: float, by: float) -> float:  # noqa: PLR0917
    """``Distance.pointToSegment``"""
    if ax == bx and ay == by:
        return math.hypot(x - ax, y - ay)
    squared = (bx - ax) * (bx - ax) + (by - ay) * (by - ay)
    along = ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / squared
    if along <= 0.0:
        return math.hypot(x - ax, y - ay)
    if along >= 1.0:
        return math.hypot(x - bx, y - by)
    return abs(((ay - y) * (bx - ax) - (ax - x) * (by - ay)) / squared) * math.sqrt(squared)


def _fraction(x: float, y: float, ax: float, ay: float, bx: float, by: float) -> float:  # noqa: PLR0917
    """``LineSegment.segmentFraction``"""
    if x == ax and y == ay:
        return 0.0
    dx, dy = bx - ax, by - ay
    squared = dx * dx + dy * dy
    if (x == bx and y == by) or squared <= 0.0:
        return 1.0
    return min(max(((x - ax) * dx + (y - ay) * dy) / squared, 0.0), 1.0)


class _Polygon:
    """An outside ring, then its holes."""

    __slots__ = ("box", "rings")

    def __init__(self, rings: list[_Ring]) -> None:
        self.rings = rings
        self.box = rings[0].box

    def contains(self, x: float, y: float) -> bool:
        """Strictly inside: not on the outline."""
        if not _within(self.box, x, y):
            return False
        for i, ring in enumerate(self.rings):
            if not _within(ring.box, x, y):
                continue
            crossings = ring.crossings(x, y)
            if crossings is None or (crossings % 2 == 1) != (i == 0):
                return False
        return True

    def distance(self, x: float, y: float) -> float:
        if self.contains(x, y):
            return 0.0
        best: _Nearest | None = None
        for ring in self.rings:
            best = ring.nearest(x, y, best)
        return math.inf if best is None else best[0]


@dataclass(slots=True)
class _Feature:
    attributes: dict[str, str | None]
    polygons: list[_Polygon]
    box: Box

    def contains(self, x: float, y: float) -> bool:
        return any(polygon.contains(x, y) for polygon in self.polygons)

    def outline_distance(self, x: float, y: float) -> float:
        """From the point to the nearest one on the outline (``LocationIndexedLine``'s project,
        then ``extractPoint``)."""
        best: _Nearest | None = None
        on: _Ring | None = None
        for polygon in self.polygons:
            for ring in polygon.rings:
                if best is not None and _box_distance(ring.box, x, y) > best[0] + _MARGIN:
                    continue
                found = ring.nearest(x, y, best)
                if found is not best:
                    best, on = found, ring
        if best is None or on is None:
            return math.inf
        nearest_x, nearest_y = on.at(best[1], best[2])
        return math.hypot(nearest_x - x, nearest_y - y)


def _read_polygons(wkb: bytes) -> list[_Polygon]:
    """A WKB MultiPolygon's polygons."""
    offset = 0

    def header(expected: int) -> tuple[str, int]:
        nonlocal offset
        order = "<" if wkb[offset] == 1 else ">"
        kind, count = struct.unpack_from(order + "II", wkb, offset + 1)
        if kind != expected:
            raise ValueError(f"geometry type {kind}, not {expected}")
        offset += 9
        return order, count

    polygons = []
    for _ in range(header(_MULTI_POLYGON)[1]):
        order, ring_count = header(_POLYGON)
        swap = (order == "<") != (sys.byteorder == "little")
        rings = []
        for _ in range(ring_count):
            size = struct.unpack_from(order + "I", wkb, offset)[0] * 16
            offset += 4
            points = array("d")
            points.frombytes(wkb[offset : offset + size])
            offset += size
            if swap:
                points.byteswap()
            rings.append(_Ring(points[0::2], points[1::2]))
        if rings:
            polygons.append(_Polygon(rings))
    return polygons


def _feature(attributes: dict[str, str | None], wkb: bytes) -> _Feature | None:
    polygons = _read_polygons(wkb)
    if not polygons:
        return None
    return _Feature(attributes, polygons, _around([polygon.box for polygon in polygons]))


def _containing(features: list[_Feature], x: float, y: float) -> _Feature | None:
    """``MapLayer.findContaining``: the first, in stored order."""
    return next((f for f in features if _within(f.box, x, y) and f.contains(x, y)), None)


def _nearest(features: list[_Feature], x: float, y: float) -> _Feature | None:
    """``findNearestFeatureWithinDistance``"""
    search = (x - MAX_SEARCH_DISTANCE, y - MAX_SEARCH_DISTANCE,
              x + MAX_SEARCH_DISTANCE, y + MAX_SEARCH_DISTANCE)  # fmt: skip
    found = None
    limit = MAX_SEARCH_DISTANCE + 1.0e-6
    for feature in features:
        if not _overlap(feature.box, search) or _box_distance(feature.box, x, y) > limit + _MARGIN:
            continue
        distance = feature.outline_distance(x, y)
        if distance < limit:
            limit = distance
            found = feature
    return found


class CodeLookup:
    """Finds eBird codes by coordinates in one pack. The shapes load at the first lookup, from
    the pack's own connection, so use it on the pack's thread."""

    def __init__(self, pack: DataPack) -> None:
        self._pack = pack
        self._loaded = False
        self._countries: list[_Feature] = []
        self._states: list[_Feature] = []
        #: Lakes cut out of the drawn states, which still belong to them.
        self._water: list[_Feature] = []
        self._bounds: Box = (0.0, 0.0, 0.0, 0.0)
        self._promotions: dict[str, str] = {}
        self._name_overrides: dict[str, str] = {}
        self._renames: dict[str, str] = {}
        self._iso_a2_overrides: dict[str, str] = {}
        self._with_states: frozenset[str] = frozenset()
        self._islands: list[MapIsland] = []

    def code_at(self, latitude: float, longitude: float) -> str | None:
        """The eBird code of the country ("DK") or state ("US-CA", "GB-ENG-KEN") there, or of
        the nearest within 3.3 degrees; None in the open sea and in places with no country."""
        if not (math.isfinite(latitude) and math.isfinite(longitude)):
            return None
        self._load()
        code = self._find(longitude, latitude)
        # Small islands with no ISO code have a placeholder ("NZ-X03~"): only the country counts.
        if code is not None and code.endswith("~") and "-" in code:
            return code[: code.index("-")] or None
        return code

    def _load(self) -> None:
        if self._loaded:
            return
        pack = self._pack
        for attributes, geometry, _water in pack.iter_map_features(COUNTRY_LAYER):
            feature = _feature(attributes, geometry)
            if feature is not None:
                self._countries.append(feature)
        for attributes, geometry, water in pack.iter_map_features(STATE_LAYER):
            feature = _feature(attributes, geometry)
            if feature is not None:
                self._states.append(feature)
            lake = _feature(attributes, water) if water is not None else None
            if lake is not None:
                self._water.append(lake)
        self._bounds = _around([feature.box for feature in self._countries])
        self._promotions = pack.map_codes("promotion")
        self._name_overrides = pack.map_codes("name")
        self._renames = pack.map_codes("rename")
        self._iso_a2_overrides = pack.map_codes("iso_a2")
        self._with_states = frozenset(pack.map_codes("with_states"))
        self._islands = pack.map_islands()
        self._loaded = True

    def _find(self, x: float, y: float) -> str | None:
        """``getEBirdCodeInternal``"""
        for code, box in _BOXES:
            if _within(box, x, y):
                return code
        for island in self._islands:
            if _within(island.bounds, x, y):
                return island.code
        state = _containing(self._states, x, y) or _containing(self._water, x, y)
        if state is None:
            state = _nearest(self._states, x, y)
            if state is not None:
                nearest_island = self._nearest_island(state, x, y)
                if nearest_island is not None:
                    return nearest_island
        state_code = None if state is None else state.attributes["iso_3166_2"]
        if state_code is not None and state_code in self._promotions:
            return self._promotions[state_code]
        if not _within(self._bounds, x, y):
            return None
        country = _containing(self._countries, x, y) or _nearest(self._countries, x, y)
        if country is None:
            return None
        country_code = self._country_code(country)
        if state is None or state_code is None:
            return country_code
        if country_code is None:
            # The UK's bases in Cyprus: no country of their own, but eBird has their districts.
            return self._renames.get(state_code)
        if country_code not in self._with_states:
            return country_code
        named = f"{state.attributes['iso_a2']}|{state.attributes['name']}"
        return self._name_overrides.get(named) or self._renames.get(state_code, state_code)

    def _country_code(self, country: _Feature) -> str | None:
        """``resolveCountryLevelCode``"""
        iso_a2 = country.attributes["ISO_A2"] or ""
        override = self._iso_a2_overrides.get(iso_a2)
        if override is not None:
            return override
        code = country.attributes["ISO_A2_EH"]
        if code is None:
            code = iso_a2
        return None if code == "-99" else code

    def _nearest_island(self, state: _Feature, x: float, y: float) -> str | None:
        """``nearestFarOffshoreIsland``: at sea, when the nearest part of the nearest state is
        an island eBird has apart from it (Easter Island, of Valparaíso)."""
        islands = [i for i in self._islands if i.parent == state.attributes["iso_3166_2"]]
        if not islands:
            return None
        part = min(state.polygons, key=lambda polygon: polygon.distance(x, y))
        return next((i.code for i in islands if _overlap(part.box, i.bounds)), None)
