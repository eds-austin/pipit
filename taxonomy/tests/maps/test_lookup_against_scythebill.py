"""Coordinates are looked up as Scythebill does (tools/oracle/LookupOracle.java:
``MapData.getISOCode``): the same code, or none, at every recorded point (what they cover:
tools/oracle/make_lookup_points.py)."""

from __future__ import annotations

import gzip
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from pipit_taxonomy.maps.lookup import CodeLookup

pytestmark = pytest.mark.scythebill
# In the repository's oracle corpus, shared with Pipit's tests (tools/oracle/run.sh).
EXPECTED = Path(__file__).parents[3] / "tests" / "fixtures" / "oracle" / "maps" / "lookup.tsv.gz"


def _recorded() -> list[tuple[float, float, str, str | None]]:
    lines = gzip.decompress(EXPECTED.read_bytes()).decode().splitlines()
    rows = [line.split("\t") for line in lines]
    return [(float(row[0]), float(row[1]), row[2], row[3] or None) for row in rows]


def test_every_recorded_point_has_scythebills_code(pack: Any) -> None:
    lookup = CodeLookup(pack)
    points = _recorded()
    kinds = Counter(what for _latitude, _longitude, what, _code in points)
    assert set(kinds) == {"test", "state", "country", "edge", "sea", "lake", "island", "world"}
    different = [
        (latitude, longitude, what, expected, found)
        for latitude, longitude, what, expected in points
        if (found := lookup.code_at(latitude, longitude)) != expected
    ]
    assert different == []


@pytest.mark.parametrize(
    ("latitude", "longitude", "code"),
    [
        (37.7749, -122.4194, "US-CA"),
        (51.5074, -0.1278, "GB-ENG-LND"),  # renamed, and in three parts
        (55.6761, 12.5683, "DK"),  # Natural Earth's states aren't eBird's
        (43.5, -87.2, "US-WI"),  # Lake Michigan belongs to the states around it
        (28.272, -16.642, "ES-CN"),  # promoted
        (70.94, -8.7, "SJ"),  # Jan Mayen
        (-9.4, 46.35, "SC-98"),  # Aldabra
        (-27.18, -109.43, "CL-VS-Easter"),
        (-28.6, -109.43, "CL-VS-Easter"),  # at sea, nearest Easter Island
        (5.0, -140.0, None),  # the open Pacific
    ],
)
def test_the_kinds_of_place(pack: Any, latitude: float, longitude: float, code: str | None) -> None:
    assert CodeLookup(pack).code_at(latitude, longitude) == code
