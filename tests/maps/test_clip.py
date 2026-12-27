"""Cutting outlines to latitude and longitude boxes, and joining them (no Qt)."""

from __future__ import annotations

from pipit.maps import clip
from pipit_taxonomy.maps import outlines
from pipit_taxonomy.maps.projection import to_lon_lat, to_world


def _square(west: float, south: float, east: float, north: float) -> bytes:
    corners = [(west, south), (east, south), (east, north), (west, north)]
    return outlines.encode([[[v for lon, lat in corners for v in to_world(lon, lat)]]])


def _lon_lats(blob: bytes) -> list[list[tuple[float, float]]]:
    return [[to_lon_lat(x, y) for x, y in zip(ring[0::2], ring[1::2], strict=True)]
            for rings in outlines.decode(blob) for ring in rings]  # fmt: skip


def test_the_complement_covers_the_rest_of_the_world_in_bands() -> None:
    assert clip.complement([(20.0, 90.0, -180.0, 180.0)]) == [(-90.0, 20.0, -180.0, 180.0)]
    assert clip.complement([(-90.0, 90.0, -180.0, 51.0)]) == [(-90.0, 90.0, 51.0, 180.0)]
    chad = [(20.0, 90.0, -180.0, 180.0), (18.0, 20.0, 16.0, 20.0)]
    assert clip.complement(chad) == [(-90.0, 18.0, -180.0, 180.0), (18.0, 20.0, -180.0, 16.0),
                                     (18.0, 20.0, 20.0, 180.0)]  # fmt: skip


def test_an_outline_is_cut_to_a_box_and_its_complement() -> None:
    kazakhstan = _square(46.0, 40.0, 87.0, 55.0)
    boxes = [(-90.0, 90.0, -180.0, 51.0)]
    (inside,) = _lon_lats(clip.clip(kazakhstan, boxes))
    assert max(lon for lon, _ in inside) < 51.001 and min(lon for lon, _ in inside) > 45.999
    (outside,) = _lon_lats(clip.clip(kazakhstan, clip.complement(boxes)))
    assert min(lon for lon, _ in outside) > 50.999 and max(lon for lon, _ in outside) < 87.001
    assert clip.clip(kazakhstan, [(-90.0, 0.0, -180.0, 180.0)]) == outlines.encode([])
    extent = clip.extent(clip.clip(kazakhstan, boxes))
    assert extent is not None and extent[2] < to_world(51.001, 0)[0]


def test_join_keeps_every_polygon_in_order() -> None:
    first, second = _square(0, 0, 1, 1), _square(5, 5, 6, 6)
    joined = outlines.decode(clip.join([first, second]))
    assert joined == outlines.decode(first) + outlines.decode(second)


def test_an_extent_across_the_antimeridian_is_its_narrow_span() -> None:
    aleutians, alaska = _square(172.0, 51.0, 179.9, 53.0), _square(-179.9, 51.0, -141.0, 70.0)
    world = to_world(180.0, 0)[0]
    (min_x, _, max_x, _) = clip.wrapped_extent([aleutians, alaska]) or (0, 0, 0, 0)
    assert min_x == clip.extent(aleutians)[0]  # type: ignore[index]
    assert max_x == clip.extent(alaska)[2] + world  # type: ignore[index]  # past the seam
    france = _square(-5.0, 42.0, 8.0, 51.0)
    assert clip.wrapped_extent([france]) == clip.extent(france)
    assert clip.wrapped_extent([]) is None


def test_a_union_goes_the_short_way_round() -> None:
    """Fiji and Samoa, either side of the antimeridian; and boxes on one side of it."""
    assert clip.union_extent([(250.0, 10.0, 255.0, 20.0), (3.0, 5.0, 6.0, 8.0)]) == (
        250.0, 5.0, 262.0, 20.0)  # fmt: skip
    assert clip.union_extent([(10.0, 1.0, 20.0, 2.0), (60.0, 1.0, 70.0, 3.0)]) == (
        10.0, 1.0, 70.0, 3.0)  # fmt: skip
    # One already past the antimeridian, overlapping one that starts the world
    assert clip.union_extent([(240.0, 1.0, 262.0, 2.0), (4.0, 1.0, 30.0, 2.0)]) == (
        240.0, 1.0, 286.0, 2.0)  # fmt: skip
    assert clip.union_extent([(0.0, 1.0, 256.0, 2.0)]) == (0.0, 1.0, 256.0, 2.0)
    assert clip.union_extent([]) is None
