"""Map outlines as the data pack stores them, the Mercator projection, and the map's count
colors."""

from __future__ import annotations

import pytest

from pipit_taxonomy.maps import outlines
from pipit_taxonomy.maps.projection import MAX_LATITUDE, WORLD, to_lon_lat, to_world


def test_outlines_round_trip() -> None:
    square = [0.0, 0.0, 4.0, 0.0, 4.0, 4.0, 0.0, 4.0]
    hole = [1.0, 1.0, 2.0, 1.0, 2.0, 2.0]
    island = [10.5, 10.25, 11.0, 10.0, 11.0, 11.0]
    blob = outlines.encode([[square, hole], [island]])
    polygons = outlines.decode(blob)
    assert [[list(ring) for ring in rings] for rings in polygons] == [[square, hole], [island]]
    assert outlines.decode(outlines.encode([])) == []
    with pytest.raises(ValueError, match="trailing"):
        outlines.decode(blob + b"\0")


def test_levels() -> None:
    # The finest level at or below the zoom (rounded up); never coarser than the first
    assert outlines.level_for(0.4) == 1
    assert outlines.level_for(2.1) == 3
    assert outlines.level_for(4.0) == 3
    assert outlines.level_for(9.5) == 7
    assert outlines.tolerance(1) == pytest.approx(0.175)


def test_projection() -> None:
    assert to_world(0.0, 0.0) == pytest.approx((WORLD / 2, WORLD / 2))
    assert to_world(-180.0, 0.0)[0] == pytest.approx(0.0)
    # North is up (smaller y), and the shown latitudes fill a square world
    assert to_world(0.0, 45.0)[1] < WORLD / 2
    assert to_world(0.0, MAX_LATITUDE)[1] == pytest.approx(0.0, abs=1e-6)
    for lon, lat in ((-122.3, 47.6), (151.2, -33.9), (-84.1, 9.9)):
        assert to_lon_lat(*to_world(lon, lat)) == pytest.approx((lon, lat))
