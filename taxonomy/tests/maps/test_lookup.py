"""Looking up coordinates on made-up shapes, without a data pack: the rules around borders,
holes, lakes, the sea and islands. Scythebill's own answers: test_lookup_against_scythebill.py."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from typing import Any

import pytest

from pipit_taxonomy.datapack.pack import MapIsland
from pipit_taxonomy.maps.lookup import COUNTRY_LAYER, CodeLookup

type Points = list[tuple[float, float]]


def _box(west: float, south: float, east: float, north: float) -> Points:
    return [(west, south), (west, north), (east, north), (east, south), (west, south)]


def _wkb(*polygons: list[Points], order: str = ">") -> bytes:
    """A MultiPolygon: each polygon its outside, then its holes."""
    mark = b"\x00" if order == ">" else b"\x01"
    out = mark + struct.pack(order + "II", 6, len(polygons))
    for rings in polygons:
        out += mark + struct.pack(order + "II", 3, len(rings))
        for ring in rings:
            out += struct.pack(order + "I", len(ring))
            out += b"".join(struct.pack(order + "dd", *point) for point in ring)
    return out


#: A country in two far corners: there's nothing to find outside every country's bounds.
FAR_CORNERS: tuple[dict[str, str | None], bytes, None] = (
    {"ISO_A2": "ZZ", "ISO_A2_EH": "ZZ"},
    _wkb([_box(-90, -90, -89, -89)], [_box(89, 89, 90, 90)]),
    None,
)


class FakePack:
    """Two countries side by side: AA (0-10 east), with states, a lake in the first and an
    island far off the second; BB (10-20 east), whose states aren't eBird's."""

    def __init__(self) -> None:
        self.reads = 0

    def iter_map_features(self, layer: str) -> Iterator[tuple[dict[str, str | None], bytes, Any]]:
        self.reads += 1
        if layer == COUNTRY_LAYER:
            island = _box(30, 0, 31, 1)
            yield {"ISO_A2": "AA", "ISO_A2_EH": "AA"}, _wkb([_box(0, 0, 10, 10)], [island]), None
            yield {"ISO_A2": "-99", "ISO_A2_EH": "BB"}, _wkb([_box(10, 0, 20, 10)]), None
            yield {"ISO_A2": "-99", "ISO_A2_EH": "-99"}, _wkb([_box(0, 20, 5, 25)]), None
            yield FAR_CORNERS
            return
        lake = _box(2, 2, 3, 3)
        yield (self._state("AA-1", "One"), _wkb([_box(0, 0, 5, 10), lake], order="<"),
               _wkb([lake]))  # fmt: skip
        yield self._state("AA-2", "Two"), _wkb([_box(5, 0, 10, 10)], [_box(30, 0, 31, 1)]), None
        yield self._state("BB-X01~", "Three", "BB"), _wkb([_box(10, 0, 20, 5)]), None
        yield self._state("BB-9", "Nine", "BB"), _wkb([_box(10, 5, 20, 10)]), None
        yield self._state("-99-X1~", "None", "-99"), _wkb([_box(0, 20, 5, 25)]), None

    @staticmethod
    def _state(code: str, name: str, country: str = "AA") -> dict[str, str | None]:
        return {"iso_3166_2": code, "iso_a2": country, "name": name}

    def map_codes(self, kind: str) -> dict[str, str]:
        return {
            "promotion": {"BB-9": "NN"},
            "name": {},
            "rename": {"AA-1": "AA-ONE"},
            "iso_a2": {},
            "with_states": {"AA": "AA"},
        }[kind]

    def map_islands(self) -> list[MapIsland]:
        return [MapIsland("AA-2-Isle", "AA-2", (29.9, -0.1, 31.1, 1.1))]


@pytest.mark.parametrize(
    ("longitude", "latitude", "code"),
    [
        (1, 1, "AA-ONE"),
        (7, 1, "AA-2"),
        (2.5, 2.5, "AA-ONE"),  # the lake, cut out of the state
        (15, 2, "BB"),  # not one with eBird's states
        (15, 7, "NN"),  # promoted all the same
        (2, 22, None),  # no country
        (0.0, 5, "AA-ONE"),  # on the outline: nearest, at no distance
        (5.0, 5, "AA-ONE"),  # on a border: the first in the layer
        (-3.2, 5, "AA-ONE"),  # offshore
        (-3.4, 5, None),  # too far
        (30.5, 0.5, "AA-2-Isle"),
        (30.5, 3.5, "AA-2-Isle"),  # the sea nearest the island
        (7, -2, "AA-2"),  # the sea nearest its state's mainland
        (float("nan"), 5, None),
    ],
)
def test_code_at(longitude: float, latitude: float, code: str | None) -> None:
    assert CodeLookup(FakePack()).code_at(latitude, longitude) == code  # type: ignore[arg-type]


def test_shapes_load_once_at_the_first_lookup() -> None:
    pack = FakePack()
    lookup = CodeLookup(pack)  # type: ignore[arg-type]
    assert pack.reads == 0
    lookup.code_at(1, 1)
    lookup.code_at(1, 7)
    assert pack.reads == 2  # each layer once


def test_a_long_outline_is_searched_whole() -> None:
    """More segments than a block holds, with the point nearest the last of them."""
    comb: Points = [(0, 0)]
    for i in range(200):
        comb += [(i / 100, 1), (i / 100 + 0.005, 0.5)]
    comb += [(2, 0), (0, 0)]

    class Comb(FakePack):
        def iter_map_features(self, layer: str) -> Iterator[tuple[Any, bytes, Any]]:
            if layer == COUNTRY_LAYER:
                yield {"ISO_A2": "AA", "ISO_A2_EH": "AA"}, _wkb([comb]), None
                yield FAR_CORNERS
            else:
                yield self._state("AA-1", "One"), _wkb([comb]), None

    lookup = CodeLookup(Comb())  # type: ignore[arg-type]
    assert lookup.code_at(0.25, 1.0) == "AA-ONE"
    assert lookup.code_at(0.0, 5.2) == "AA-ONE"
    assert lookup.code_at(0.0, 5.4) is None
