"""The range map's regions (``pipit.special.range_map``): which countries are drawn as their
states, how each region reads its status, what the view fits and which pieces outline the
location. The statuses themselves are checked against Scythebill in
test_lifers_map_against_scythebill.py (its range cases)."""

from __future__ import annotations

from typing import Any

import pytest

from pipit.maps.geography import MapGeography
from pipit.special.lifers_map import LifersMap, MapCodes
from pipit.special.range_map import range_map, state_countries
from pipit_taxonomy.maps.projection import to_world
from pipit_taxonomy.taxa.model import TaxonType

pytestmark = pytest.mark.scythebill


@pytest.fixture(scope="module")
def geography(pack: Any) -> MapGeography:
    return MapGeography(pack)


@pytest.fixture(scope="module")
def codes(geography: MapGeography) -> MapCodes:
    states = [r.code for r in geography.regions("state") if r.parent == "RU"]
    half = len(states) // 2
    return MapCodes(geography.tiers(), {"RU-Europe": states[:half], "RU-Asia": states[half:]})


def _result(codes: MapCodes, **by_region: str) -> LifersMap:
    found = LifersMap(TaxonType.SPECIES, renderable=codes)
    for code, status in by_region.items():
        found.by_region[code.replace("_", "-")] = {"sp": status}
    return found


def _names(code: str, fallback: str) -> str:
    return fallback


def _status(found: Any, group: str) -> set[str | None]:
    return {r.status for r in found.regions if r.piece.group == group}


def test_states_where_the_checklists_have_them(geography: MapGeography, codes: MapCodes) -> None:
    """A state-checklist country is drawn as its states, unless the species' only entry
    there is the country itself; then it's whole, in that status."""
    result = _result(codes, US="ENDEMIC", US_HI="ENDEMIC", BR="RARITY", FR="NATIVE")
    assert {"US", "MX"} <= state_countries(result)
    assert "BR" not in state_countries(result)
    found = range_map(geography, result, codes, _names)
    groups = {r.piece.group for r in found.regions}
    assert "US-HI" in groups and "US" not in groups
    assert "BR" in groups and not any(g.startswith("BR-") for g in groups)
    assert _status(found, "US-HI") == {"ENDEMIC"}
    assert _status(found, "US-CA") == {None}
    assert _status(found, "BR") == {"RARITY"}
    assert _status(found, "FR") == {"NATIVE"}
    assert found.statuses == ["ENDEMIC", "NATIVE", "RARITY"]  # highest priority first


def test_groups_and_names(geography: MapGeography, codes: MapCodes) -> None:
    """Russia's states by half, the UK as its four countries, and states named with their
    country where Scythebill does."""
    found = range_map(geography, _result(codes, RU_Europe="NATIVE"), codes, _names)
    europe = [r for r in found.regions if r.piece.group == "RU-Europe"]
    assert europe and {r.name for r in europe} == {"European Russia"}
    assert {r.status for r in europe} == {"NATIVE"}
    assert _status(found, "RU-Asia") == {None}
    assert {r.piece.code for r in found.regions if r.piece.tier == "uk"} == {
        "GB-ENG", "GB-SCT", "GB-WLS", "GB-NIR"}  # fmt: skip
    by_code = {r.piece.code: r.name for r in found.regions}
    assert "," not in by_code["US-CA"]
    jalisco = next(code for code in by_code if code.startswith("MX-"))
    assert by_code[jalisco].endswith(", Mexico")


def test_fit(geography: MapGeography, codes: MapCodes) -> None:
    """The regions with a status, without Alaska and Hawaii unless they're all there is."""
    found = range_map(geography, _result(codes, US_HI="ENDEMIC", US_CA="NATIVE"), codes, _names)
    assert found.fit == ["US-CA"]
    found = range_map(geography, _result(codes, US_HI="ENDEMIC"), codes, _names)
    assert found.fit == ["US-HI"]
    assert range_map(geography, _result(codes), codes, _names).empty
    # A country's own checklist alongside its states' (a Florida rarity on the US list too)
    # doesn't fit the whole country (Scythebill e93dd6801): the country isn't drawn.
    found = range_map(geography, _result(codes, US="RARITY", US_FL="RARITY"), codes, _names)
    assert found.fit == ["US-FL"]


def test_marked(geography: MapGeography, codes: MapCodes) -> None:
    """The location's own region, else the nearest drawn one above it, else a country drawn
    as its states, whole."""
    result = _result(codes, US_CA="NATIVE")

    def marked(code: str | None) -> list[tuple[str, str]]:
        found = range_map(geography, result, codes, _names, code)
        return [(piece.tier, piece.code) for piece in found.marked]

    assert marked("US-CA") == [("state", "US-CA")]
    assert marked("US-CA-085") == [("state", "US-CA")]  # a county: its state
    assert marked("US") == [("country", "US")]  # drawn as states: the country's outline
    assert marked("FR-75") == [("country", "FR")]  # France is drawn whole
    assert marked("GB-ENG") == [("uk", "GB-ENG")]
    assert len(marked("RU-Europe")) > 1  # every state of the half, drawn as one shape
    assert marked(None) == [] and marked("XX-NOPE") == []


def test_the_view_fits_a_marked_country_drawn_as_its_states(geography: MapGeography,
                                                             codes: MapCodes) -> None:  # fmt: skip
    """The whole country, across the antimeridian if it spans it (the Aleutians), not the
    whole world (``maybeDateLineSafeEnvelope``)."""
    result = _result(codes, US_CA="NATIVE")
    world = to_world(180.0, 0)[0]
    california = range_map(geography, result, codes, _names, "US-CA").marked_extent
    assert california == geography.piece_extent(next(
        r.piece for r in range_map(geography, result, codes, _names).regions
        if r.piece.code == "US-CA"))  # fmt: skip
    us = range_map(geography, result, codes, _names, "US").marked_extent
    assert us is not None and us[2] - us[0] < world * 0.4  # Aleutians to Maine
    assert us[0] < california[0] + world < us[2]  # type: ignore[index]
    argentina = range_map(geography, result, codes, _names, "AR").marked_extent
    assert argentina is not None and argentina[2] - argentina[0] < world * 0.1
    assert range_map(geography, result, codes, _names).marked_extent is None
