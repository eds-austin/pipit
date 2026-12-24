"""The map regions are Scythebill's MapBoundaries (tools/oracle/MapOracle.java): every country,
each country's states, the UK's constituent countries and each US state's counties, with the
same codes, names, parents and order, and the same shapes (area, extent and number of
polygons). The data pack has them in the same order, with their outlines."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.scythebill
shapely = pytest.importorskip("shapely")
# In the repository's oracle corpus, shared with Pipit's tests (tools/oracle/run.sh).
EXPECTED = (
    Path(__file__).parents[3] / "tests" / "fixtures" / "oracle" / "maps" / "boundaries.json.gz"
)


@pytest.fixture(scope="module")
def boundaries(scythebill: Path) -> Any:
    from pipit_taxonomy.packbuild.build import boundaries_for
    from pipit_taxonomy.packbuild.sources import ScythebillSources

    return boundaries_for(ScythebillSources(scythebill))


@pytest.fixture(scope="module")
def expected() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(gzip.decompress(EXPECTED.read_bytes()))
    return found


def _rows(regions: list[Any]) -> list[list[Any]]:
    rows = []
    for region in regions:
        geometry = region.geometry
        rows.append([region.code, region.name, region.parent, geometry.area, *geometry.bounds,
                     len(shapely.get_parts(geometry))])  # fmt: skip
    return rows


def _same(found: list[list[Any]], expected: list[list[Any]]) -> None:
    assert [row[:3] for row in found] == [row[:3] for row in expected]
    for mine, theirs in zip(found, expected, strict=True):
        assert mine[3] == pytest.approx(theirs[3], rel=1e-6, abs=1e-9), mine[0]
        assert mine[4:8] == pytest.approx(theirs[4:8], abs=1e-6), mine[0]
        assert mine[8] == theirs[8], mine[0]


def test_countries(boundaries: Any, expected: dict[str, Any]) -> None:
    _same(_rows(boundaries.countries), expected["countries"])


def test_states(boundaries: Any, expected: dict[str, Any]) -> None:
    found = {country.code: boundaries.states[country.code] for country in boundaries.countries
             if boundaries.states.get(country.code)}  # fmt: skip
    assert list(found) == list(expected["states"])
    for country, states in expected["states"].items():
        _same(_rows(found[country]), states)


def test_no_states_where_natural_earth_has_other_ones(boundaries: Any, pack: Any) -> None:
    """MapBoundariesTest.countriesWithUnmappedStatesHaveNoStateBoundaries: Denmark."""
    assert "DK" in {country.code for country in boundaries.countries}
    assert "DK" not in boundaries.states
    assert not [r.code for r in pack.map_regions("state") if r.code.startswith("DK")]


@pytest.mark.parametrize(
    ("latitude", "longitude", "code"),
    [
        (52.4862, -1.8904, "GB-ENG-SAW"),  # Birmingham
        (53.4084, -2.9916, "GB-ENG-LAN"),  # Liverpool, north of the Mersey
        (53.3934, -3.0148, "GB-ENG-CHS"),  # Birkenhead, on the Wirral
        (54.9783, -1.6178, "GB-ENG-NBL"),  # Newcastle upon Tyne, north of the Tyne
        (54.9069, -1.3838, "GB-ENG-DUR"),  # Sunderland, south of the Tyne
        (53.2707, -9.0568, "IE-C-GY"),  # Galway
    ],
)
def test_new_uk_and_irish_counties(boundaries: Any, latitude: float, longitude: float,
                                   code: str) -> None:  # fmt: skip
    """MapDataTest's places in the counties eBird changed."""
    point = shapely.Point(longitude, latitude)
    states = boundaries.states[code[:2]]
    assert [state.code for state in states if state.geometry.contains(point)] == [code]


def test_uk_and_counties(boundaries: Any, expected: dict[str, Any]) -> None:
    _same(_rows(boundaries.uk), expected["uk"])
    counties = [row for rows in expected["counties"].values() for row in rows]
    _same(_rows([c for regions in boundaries.counties.values() for c in regions]), counties)


def test_the_pack_has_where_each_place_is(pack: Any, expected: dict[str, Any]) -> None:
    """The point inside each place, and its extent in degrees, as trip inference uses them."""
    tiers = {
        "country": expected["countries"],
        "state": [row for rows in expected["states"].values() for row in rows],
        "uk": expected["uk"],
        "county": [row for rows in expected["counties"].values() for row in rows],
    }
    for tier, rows in tiers.items():
        regions = pack.map_regions(tier)
        assert len(regions) == len(rows)
        for region, row in zip(regions, rows, strict=True):
            assert region.bounds == pytest.approx(row[4:8], abs=1e-6), region.code
            assert region.inside == pytest.approx(row[9:11], abs=1e-6), region.code


def test_the_pack_has_them_with_outlines(pack: Any, expected: dict[str, Any]) -> None:
    from pipit_taxonomy.maps import outlines

    countries = pack.map_regions("country")
    assert [r.code for r in countries] == [row[0] for row in expected["countries"]]
    states = [row[0] for rows in expected["states"].values() for row in rows]
    assert [r.code for r in pack.map_regions("state")] == states
    assert [r.code for r in pack.map_regions("uk")] == [row[0] for row in expected["uk"]]
    for level in outlines.LEVELS:
        drawn = [outlines.decode(blob) for blob in pack.map_outlines("country", level)]
        assert len(drawn) == len(countries)
    # Canada at the finest level: inside its extent, and with its many islands
    canada = next(i for i, r in enumerate(countries) if r.code == "CA")
    polygons = outlines.decode(pack.map_outlines("country", outlines.LEVELS[-1])[canada])
    min_x, min_y, max_x, max_y = countries[canada].extent
    for ring in (rings[0] for rings in polygons):
        assert min_x - 1e-3 <= min(ring[0::2]) and max(ring[0::2]) <= max_x + 1e-3
        assert min_y - 1e-3 <= min(ring[1::2]) and max(ring[1::2]) <= max_y + 1e-3
    assert len(polygons) > 100
