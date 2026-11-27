"""Region outlines as the data pack stores them for drawing: projected to the Mercator world
(see ``projection``), simplified for a zoom level, and packed as float32.

An outline is: polygon count, then per polygon its ring count, then per ring its point count
and the points (x, y), all little-endian; counts are uint32. The first ring of a polygon is its
outside, the others its holes.
"""

from __future__ import annotations

import math
import struct
import sys
from array import array
from collections.abc import Iterable, Sequence

#: The zoom levels outlines are simplified for, and the tolerance: ``SIMPLIFY_TOLERANCE_PIXELS``
#: (0.35 screen pixels) at that zoom, in world units. A view uses the finest level at or below
#: its zoom, rounded up.
LEVELS = (1, 3, 5, 7)
TOLERANCE_PIXELS = 0.35

Polygon = list[array[float]]  # rings; each a flat array('f') x0, y0, x1, y1, ...


def tolerance(level: int) -> float:
    return TOLERANCE_PIXELS / 2.0**level


def level_for(zoom: float) -> int:
    """The level a view at ``zoom`` draws with."""
    wanted = math.ceil(zoom) if zoom > 0 else 0
    return max((level for level in LEVELS if level <= wanted), default=LEVELS[0])


def encode(polygons: Sequence[Sequence[Iterable[float]]]) -> bytes:
    """Each ring is flat: x0, y0, x1, y1, ..."""
    parts = [struct.pack("<I", len(polygons))]
    for rings in polygons:
        parts.append(struct.pack("<I", len(rings)))
        for ring in rings:
            points = array("f", ring)
            parts.append(struct.pack("<I", len(points) // 2))
            if sys.byteorder != "little":
                points.byteswap()
            parts.append(points.tobytes())
    return b"".join(parts)


def decode(blob: bytes) -> list[Polygon]:
    offset = 0

    def count() -> int:
        nonlocal offset
        (value,) = struct.unpack_from("<I", blob, offset)
        offset += 4
        return int(value)

    polygons = []
    for _ in range(count()):
        rings = []
        for _ in range(count()):
            points = count()
            ring: array[float] = array("f")
            ring.frombytes(blob[offset : offset + points * 8])
            if sys.byteorder != "little":
                ring.byteswap()
            offset += points * 8
            rings.append(ring)
        polygons.append(rings)
    if offset != len(blob):
        raise ValueError("trailing bytes after the last polygon")
    return polygons
