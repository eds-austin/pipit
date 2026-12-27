"""Cutting outlines (``pipit_taxonomy.maps.outlines``) to rectangles and joining them, for
drawing only the part of a country a query's scope covers
(``ChoroplethMapPanel.partialCountryGeometry`` and ``clippedCountryGeometry``).

Scythebill unions and subtracts shapes with JTS. The app has no geometry library, so here:
- a country partly in scope by its states is drawn as its states' outlines joined, those in
  scope as one region and the rest as another (their shared borders still drawn, as
  Scythebill draws them when its union fails);
- a country cut by latitude and longitude boxes is clipped to the boxes for the part in scope
  and to the boxes' complement for the rest, each ring by Sutherland-Hodgman. The pieces are
  filled even-odd, as all outlines are, so a hole clipped on its own still cuts its polygon.
"""

from __future__ import annotations

import itertools
import struct
from array import array
from collections.abc import Iterable, Sequence

from pipit_taxonomy.maps import outlines
from pipit_taxonomy.maps.projection import MAX_LATITUDE, WORLD, to_world

#: (min latitude, max latitude, min longitude, max longitude), as ``LatLonBounds``.
LatLonBox = tuple[float, float, float, float]
#: (min x, min y, max x, max y) in the Mercator world.
WorldBox = tuple[float, float, float, float]


def join(blobs: Iterable[bytes]) -> bytes:
    """Several outlines as one: their polygons, in order."""
    count = 0
    bodies = []
    for blob in blobs:
        (polygons,) = struct.unpack_from("<I", blob, 0)
        count += polygons
        bodies.append(blob[4:])
    return struct.pack("<I", count) + b"".join(bodies)


def world_box(box: LatLonBox) -> WorldBox:
    """A latitude/longitude box in the Mercator world (latitudes past the map's held to it)."""
    min_lat, max_lat, min_lon, max_lon = box
    left, bottom = to_world(min_lon, max(min_lat, -MAX_LATITUDE))
    right, top = to_world(max_lon, min(max_lat, MAX_LATITUDE))
    return left, min(top, bottom), right, max(top, bottom)


def complement(boxes: Sequence[LatLonBox]) -> list[LatLonBox]:
    """The rest of the world, as boxes: the grid the boxes' edges make, its cells not in any
    box, joined along each band of latitude."""
    lats = sorted({-90.0, 90.0, *(b[0] for b in boxes), *(b[1] for b in boxes)})
    lons = sorted({-180.0, 180.0, *(b[2] for b in boxes), *(b[3] for b in boxes)})
    found: list[LatLonBox] = []
    for low, high in itertools.pairwise(lats):
        run: list[float] | None = None
        for west, east in itertools.pairwise(lons):
            mid_lat, mid_lon = (low + high) / 2, (west + east) / 2
            covered = any(b[0] <= mid_lat <= b[1] and b[2] <= mid_lon <= b[3] for b in boxes)
            if covered:
                if run is not None:
                    found.append((low, high, run[0], run[1]))
                    run = None
            elif run is None:
                run = [west, east]
            else:
                run[1] = east
        if run is not None:
            found.append((low, high, run[0], run[1]))
    return found


def _clip_ring(ring: array[float], box: WorldBox) -> array[float]:
    """Sutherland-Hodgman: the ring (flat x, y pairs) cut to the box."""
    left, top, right, bottom = box
    points = list(zip(ring[0::2], ring[1::2], strict=True))
    # (axis, bound, whether inside is above the bound)
    for axis, bound, above in ((0, left, True), (0, right, False), (1, top, True),
                               (1, bottom, False)):  # fmt: skip
        if not points:
            break
        kept: list[tuple[float, float]] = []
        previous = points[-1]
        was_inside = (previous[axis] >= bound) if above else (previous[axis] <= bound)
        for point in points:
            inside = (point[axis] >= bound) if above else (point[axis] <= bound)
            if inside != was_inside:
                kept.append(_crossing(previous, point, axis, bound))
            if inside:
                kept.append(point)
            previous, was_inside = point, inside
        points = kept
    return array("f", [value for point in points for value in point])


def _crossing(a: tuple[float, float], b: tuple[float, float], axis: int,
              bound: float) -> tuple[float, float]:  # fmt: skip
    """Where the segment from ``a`` to ``b`` crosses ``bound`` on ``axis`` (0: x, 1: y)."""
    t = (bound - a[axis]) / (b[axis] - a[axis])
    other = 1 - axis
    value = a[other] + (b[other] - a[other]) * t
    return (bound, value) if axis == 0 else (value, bound)


def clip(blob: bytes, boxes: Sequence[LatLonBox]) -> bytes:
    """The outline cut to the boxes (which don't overlap): each polygon, once per box."""
    polygons = outlines.decode(blob)
    found: list[list[array[float]]] = []
    for box in map(world_box, boxes):
        for rings in polygons:
            cut = [clipped for ring in rings if len(clipped := _clip_ring(ring, box)) >= 6]
            if cut:
                found.append(cut)
    return outlines.encode(found)


def extent(blob: bytes) -> WorldBox | None:
    """The outline's bounding box, or None when it's empty."""
    xs: list[float] = []
    ys: list[float] = []
    for rings in outlines.decode(blob):
        for ring in rings:
            xs.extend(ring[0::2])
            ys.extend(ring[1::2])
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def wrapped_extent(blobs: Iterable[bytes]) -> WorldBox | None:
    """The outlines' bounding box, read across the antimeridian when they're on both sides of
    it (``maybeDateLineSafeEnvelope``): wider than half the world, each point in the western
    half counts a world further east, so the box's max x can be past ``WORLD``. None when
    they're empty."""
    xs: list[float] = []
    ys: list[float] = []
    for blob in blobs:
        for rings in outlines.decode(blob):
            for ring in rings:
                xs.extend(ring[0::2])
                ys.extend(ring[1::2])
    if not xs:
        return None
    if max(xs) - min(xs) > WORLD / 2:
        xs = [x + WORLD if x < WORLD / 2 else x for x in xs]
    return min(xs), min(ys), max(xs), max(ys)


def union_extent(boxes: Iterable[WorldBox]) -> WorldBox | None:
    """The narrowest box around all of ``boxes``, the short way round the world
    (``dateLineAwareUnion``): it starts after the widest gap between them, so its max x can be
    past ``WORLD``. None for no boxes."""
    found = list(boxes)
    if not found:
        return None
    top, bottom = min(b[1] for b in found), max(b[3] for b in found)
    if any(b[2] - b[0] >= WORLD for b in found):
        return 0.0, top, WORLD, bottom
    merged: list[list[float]] = []
    for start, end in sorted((b[0] % WORLD, b[0] % WORLD + b[2] - b[0]) for b in found):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    # The gap before each span, the first one's from the last span's end a world back
    gaps = [span[0] - (merged[i - 1][1] - (0 if i else WORLD)) for i, span in enumerate(merged)]
    widest = max(gaps)
    if widest <= 0:
        return 0.0, top, WORLD, bottom
    at = gaps.index(widest)
    end = merged[at - 1][1] + (WORLD if at else 0)
    return merged[at][0], top, end, bottom
