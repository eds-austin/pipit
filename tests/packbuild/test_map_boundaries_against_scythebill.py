"""The map regions in the data pack are Scythebill's MapBoundaries (tools/oracle/MapOracle.java):
every country, each country's states, the UK's constituent countries and each US state's
counties, with the same codes, names, parents and order, and the same shapes (area, extent and
number of polygons)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.scythebill
shapely = pytest.importorskip("shapely")
EXPECTED = Path(__file__).parents[1] / "fixtures" / "oracle" / "maps" / "boundaries.json.gz"


@pytest.fixture(scope="module")
def expected() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(gzip.decompress(EXPECTED.read_bytes()))
    return found


def _rows(regions: list[Any]) -> list[list[Any]]:
    rows = []
    for region in regions:
        geometry = shapely.from_wkb(region.geometry)
        rows.append([region.code, region.name, region.parent, geometry.area, *geometry.bounds,
                     len(shapely.get_parts(geometry))])  # fmt: skip
    return rows


def _same(found: list[list[Any]], expected: list[list[Any]]) -> None:
    assert [row[:3] for row in found] == [row[:3] for row in expected]
    for mine, theirs in zip(found, expected, strict=True):
        assert mine[3] == pytest.approx(theirs[3], rel=1e-6, abs=1e-9), mine[0]
        assert mine[4:8] == pytest.approx(theirs[4:8], abs=1e-6), mine[0]
        assert mine[8] == theirs[8], mine[0]


def test_countries(pack: Any, expected: dict[str, Any]) -> None:
    _same(_rows(pack.map_regions("country")), expected["countries"])


def test_states(pack: Any, expected: dict[str, Any]) -> None:
    found: dict[str, list[Any]] = {}
    for region in pack.map_regions("state"):
        found.setdefault(region.parent, []).append(region)
    assert list(found) == list(expected["states"])
    for country, states in expected["states"].items():
        _same(_rows(found[country]), states)


def test_uk_and_counties(pack: Any, expected: dict[str, Any]) -> None:
    _same(_rows(pack.map_regions("uk")), expected["uk"])
    counties = [row for rows in expected["counties"].values() for row in rows]
    _same(_rows(pack.map_regions("county")), counties)
