"""What the maps draw, from the built data pack (no Qt)."""

from __future__ import annotations

from typing import Any

import pytest

from pipit.maps.geography import MapGeography
from pipit.output.names import PlaceNames
from pipit.query.model import QPlace

pytestmark = pytest.mark.scythebill


@pytest.fixture(scope="module")
def geography(pack: Any) -> MapGeography:
    return MapGeography(pack)


def _codes(geography: MapGeography, drawn: list[tuple[str, int]]) -> list[str]:
    return [geography.regions(tier)[index].code for tier, index in drawn]


def test_tiers_list_each_tier_in_the_packs_order(geography: MapGeography) -> None:
    tiers = geography.tiers()
    assert list(tiers.countries) == [r.code for r in geography.regions("country")]
    assert tiers.states_for_tier("GB") == ["GB-ENG", "GB-SCT", "GB-WLS", "GB-NIR"]
    assert "US-WA" in tiers.states["US"]
    assert geography.tiers() is tiers  # read once
    assert geography.has_map()


def test_the_ticks_map_draws_each_kind(geography: MapGeography) -> None:
    countries = _codes(geography, geography.ticks_drawn("COUNTRY"))
    assert countries == [r.code for r in geography.regions("country")]
    states = _codes(geography, geography.ticks_drawn("STATE"))
    assert {"GB-ENG", "GB-SCT", "GB-WLS", "GB-NIR"} <= set(states)  # the UK as four
    assert "GB" not in states and "US" not in states and "US-WA" in states
    assert "FO" in states  # no states: drawn whole
    counties = _codes(geography, geography.ticks_drawn("COUNTY"))
    assert "US-WA-073" in counties and "GB-NIR" in counties and "JP" in counties
    assert "US" not in counties


def test_the_lifers_map_draws_the_world_or_one_country(geography: MapGeography) -> None:
    world = geography.lifers_drawn("")
    assert [code for _, _, code, _ in world] == [r.code for r in geography.regions("country")]
    uk = geography.lifers_drawn("GB")
    assert [(tier, code) for tier, _, code, _ in uk] == [
        ("uk", "GB-ENG"), ("uk", "GB-SCT"), ("uk", "GB-WLS"), ("uk", "GB-NIR")
    ]  # fmt: skip
    groups = {code: group for _, _, code, group in geography.lifers_drawn("MY")}
    assert groups["MY-01"] == groups["MY-16"] == "MY-PEN"  # Peninsular Malaysia as one
    assert groups["MY-12"] == "MY-12"


def test_outlines_follow_what_is_drawn(geography: MapGeography) -> None:
    drawn = geography.ticks_drawn("STATE")[:3]
    assert geography.outlines_of(drawn, 1) == [
        geography.outlines(tier, 1)[index] for tier, index in drawn
    ]


def test_names_prefer_the_lists_then_built_in_then_natural_earth(
    geography: MapGeography,
) -> None:
    france = QPlace("L1", "La France", "country", "FR", None, True, None, None)
    names = geography.names(PlaceNames({"L1": france}))
    assert names("FR", "France (Natural Earth)") == "La France"
    assert names("DE", "Germany (Natural Earth)") == "Germany"
    assert names("CA-BC", "BC (Natural Earth)") == "British Columbia"
    assert names("ZZ", "Nowhere") == "Nowhere"
