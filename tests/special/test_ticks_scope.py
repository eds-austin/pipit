"""What the ticks map covers for a query's locations (``TotalTicksMapPanel.mapCodesFor``), on
tests/fixtures/bsxm/ticks.bsxm, and the view fitted to it (``scopedEnvelope``)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.maps.geography import MapGeography
from pipit.query.checklists import Checklists
from pipit.query.engine import parse_query
from pipit.query.model import load_query_list
from pipit.special.lifers_map import MapCodes, ScopeCodes, multi_region_halves
from pipit.special.ticks_scope import has_county_map, ticks_scope
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit_taxonomy.maps.projection import WORLD

pytestmark = pytest.mark.scythebill
FIXTURES = Path(__file__).parents[1] / "fixtures"
ScopeOf = Callable[..., ScopeCodes | None]


@pytest.fixture(scope="module")
def geography(pack: Any) -> MapGeography:
    return MapGeography(pack)


@pytest.fixture(scope="module")
def scope_of(pack: Any, geography: MapGeography,
             tmp_path_factory: pytest.TempPathFactory) -> Iterator[ScopeOf]:  # fmt: skip
    """The scope of a query with a location row for each ID (None: a row without one)."""
    path = tmp_path_factory.mktemp("scope") / "ticks.pipit"
    import_bsxm(FIXTURES / "bsxm" / "ticks.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    database = ListDatabase.open(path)
    query_list = load_query_list(database.connection)
    checklists = Checklists(pack, database.connection, query_list)
    codes = MapCodes(geography.tiers(), multi_region_halves(checklists, predefined_locations(pack)))
    by_name = {(place.type, place.name): xml_id for xml_id, place in query_list.places.items()}

    def scope(*places: tuple[str, str] | str | None, operation: str = "ALL") -> ScopeCodes | None:
        ids = [by_name[place] if isinstance(place, tuple) else place for place in places]
        fields = [{"type": "LOCATION", "value": {"type": "IN", "id": xml_id},
                   "bool": operation} for xml_id in ids]  # fmt: skip
        return ticks_scope(parse_query({"fields": fields}, query_list), checklists, codes)

    yield scope
    database.close()


def test_a_query_without_locations_covers_the_world(scope_of: ScopeOf) -> None:
    assert scope_of() is None
    assert scope_of(None) is None


def test_a_location_covers_its_own_code(scope_of: ScopeOf) -> None:
    costa_rica = scope_of(("country", "Costa Rica"))
    assert costa_rica is not None and costa_rica.included == {"CR"}
    states = scope_of(("state", "California"), ("state", "Oregon"))
    assert states is not None and states.included == {"US-CA", "US-OR"}


def test_a_row_without_a_location_is_ignored(scope_of: ScopeOf) -> None:
    """Unlike the lifers map, where it's the whole world."""
    found = scope_of(("country", "Costa Rica"), None)
    assert found is not None and found.included == {"CR"}


def test_never_a_location_covers_it_too(scope_of: ScopeOf) -> None:
    """``QueryPanel.getLocations`` doesn't look at the row's "never"."""
    found = scope_of(("state", "Oregon"), operation="NEVER")
    assert found is not None and found.included == {"US-OR"}


def test_a_location_without_a_code_covers_the_world(scope_of: ScopeOf) -> None:
    """A park: Scythebill finds no codes for it, so its map isn't scoped."""
    assert scope_of(("park", "Parque Nacional Carara")) is None


def test_a_continent_covers_its_countries(scope_of: ScopeOf) -> None:
    found = scope_of(("region", "Europe"))
    assert found is not None
    assert {"FR", "ES", "GB-ENG", "RU-KGD"} <= found.included
    # Only Russia's European states: not the half's own code, which nothing is drawn as
    assert not {"RU", "RU-Europe", "RU-KHA", "CN"} & found.included


def test_the_western_palearctic_cuts_countries(scope_of: ScopeOf) -> None:
    found = scope_of("***wepale***")
    assert found is not None
    assert {"FR", "MA", "RU-KGD"} <= found.included
    assert set(found.clip) == {"MR", "ML", "NE", "TD", "SA", "KZ"}


def test_codes_without_a_region_are_drawn_as_another(scope_of: ScopeOf) -> None:
    aba = scope_of("***aba***")
    assert aba is not None
    assert "UM-71" not in aba.included and "US-HI" in aba.included  # Midway: Hawaii
    caribbean = scope_of(("country", "Caribbean Netherlands"))
    assert caribbean is not None and caribbean.included


def _span(geography: MapGeography, kind: str, scope: ScopeCodes | None) -> tuple[float, float]:
    """The longitudes the view fits, west to east (past 180 across the antimeridian)."""
    assert scope is not None
    box = geography.ticks_extent(kind, scope.included)
    assert box is not None
    return box[0] / WORLD * 360 - 180, box[2] / WORLD * 360 - 180


KINDS = ("COUNTRY", "COUNTRY_OFFSHORE_SEPARATE", "STATE", "COUNTY")


@pytest.mark.parametrize("kind", KINDS)
def test_a_country_is_fitted(geography: MapGeography, scope_of: ScopeOf, kind: str) -> None:
    west, east = _span(geography, kind, scope_of(("country", "Costa Rica")))
    assert -88 < west < east < -82  # with Cocos Island


@pytest.mark.parametrize("kind", KINDS)
def test_a_country_without_states_is_fitted(geography: MapGeography, kind: str) -> None:
    box = geography.ticks_extent(kind, frozenset({"FO"}))
    faroes = next(r for r in geography.regions("country") if r.code == "FO")
    assert box == pytest.approx(faroes.extent)


@pytest.mark.parametrize("kind", ["COUNTRY", "COUNTRY_OFFSHORE_SEPARATE", "STATE"])
def test_states_fit_their_whole_country(geography: MapGeography, scope_of: ScopeOf,
                                        kind: str) -> None:  # fmt: skip
    """``scopedEnvelope``: the US from the Aleutians, west of the antimeridian, to Maine."""
    west, east = _span(geography, kind, scope_of(("state", "California")))
    assert 170 < west < 180 and 290 < east < 295


def test_counties_fit_their_states(geography: MapGeography, scope_of: ScopeOf) -> None:
    west, east = _span(geography, "COUNTY", scope_of(("state", "California")))
    assert -125 < west < -124 and -115 < east < -114
    # A whole country has no states to fit, so it's fitted itself
    whole = ScopeCodes(frozenset({"US"}), frozenset())
    west, east = _span(geography, "COUNTY", whole)
    assert 170 < west < 180 and 290 < east < 295


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("place", [("region", "Europe"), "***wepale***"])
def test_europe_is_fitted_the_short_way_round(geography: MapGeography, scope_of: ScopeOf,
                                              place: Any, kind: str) -> None:  # fmt: skip
    """From Clipperton (France's, off Mexico) east to the end of Russia, past the
    antimeridian, and not all the way round the world; by county, only to the end of its
    European states."""
    west, east = _span(geography, kind, scope_of(place))
    assert -110 < west < -109 and (68 < east < 70 if kind == "COUNTY" else 189 < east < 192)


def test_a_scope_the_map_does_not_draw_fits_nothing(geography: MapGeography) -> None:
    assert geography.ticks_extent("COUNTRY", frozenset({"XX-ATL"})) is None


@pytest.mark.parametrize("place", [("country", "United Kingdom"), ("region", "Europe"),
                                   "***wepale***"])  # fmt: skip
def test_the_whole_uk_is_drawn_whole(geography: MapGeography, scope_of: ScopeOf,
                                     place: Any) -> None:  # fmt: skip
    """Its checklists are its four countries', but its states on the map are counties."""
    found = scope_of(place)
    assert found is not None
    pieces = [p for p in geography.scoped_pieces(found.included, found.clip) if p.code == "GB"]
    assert [(p.in_scope, p.states) for p in pieces] == [(True, ())]


def test_one_of_the_uks_countries_is_its_counties(geography: MapGeography,
                                                  scope_of: ScopeOf) -> None:  # fmt: skip
    found = scope_of(("country", "England"))
    assert found is not None
    inside, outside = (p for p in geography.scoped_pieces(found.included, {}) if p.code == "GB")
    names = [{geography.regions("state")[j].code[:6] for j in p.states} for p in (inside, outside)]
    assert names == [{"GB-ENG"}, {"GB-SCT", "GB-WLS", "GB-NIR"}]


@pytest.mark.parametrize("code", ["PT-20", "ES-CN", "BQ-BO"])
def test_counties_fit_a_region_drawn_as_a_country(geography: MapGeography, code: str) -> None:
    """The Azores, the Canary Islands and Bonaire: not Portugal, Spain or Saba."""
    region = next(r for r in geography.regions("country") if r.code == code)
    assert geography.ticks_extent("COUNTY", frozenset({code})) == pytest.approx(region.extent)


def _drawn(geography: MapGeography, kind: str,
           scope: ScopeCodes | None) -> tuple[set[str], set[str], set[str]]:  # fmt: skip
    """The regions drawn in scope, those out of it, and the states drawn as one outline."""
    assert scope is not None
    pieces = geography.scoped_ticks_drawn(kind, scope.included)
    whole = {p.code for p in pieces if p.collapsed}
    assert all(not p.in_scope for p in pieces if p.collapsed)
    return ({p.code for p in pieces if p.in_scope},
            {p.code for p in pieces if not p.in_scope} - whole, whole)  # fmt: skip


def _countries(codes: set[str]) -> set[str]:
    return {code.split("-", 1)[0] for code in codes}


@pytest.mark.parametrize(
    ("place", "inside", "outside"),
    [
        (("country", "Costa Rica"), {"CR"}, {"US", "PA", "FO"}),
        (("state", "California"), {"US"}, {"CA", "MX", "PR"}),
        (("region", "Europe"), {"FR", "RU", "GB"}, {"US", "CN", "MA"}),
        ("***wepale***", {"FR", "RU", "GB", "MA", "FO"}, {"US", "CN", "KZ", "SA"}),
    ],
)
def test_states_in_scope_are_their_countries(
    geography: MapGeography, scope_of: ScopeOf, place: Any, inside: set[str], outside: set[str]
) -> None:
    """``statusFor``: by state, every state of a country in the query, and no other's.
    The countries the Western Palearctic cuts (Kazakhstan) aren't among its codes."""
    found, out, whole = _drawn(geography, "STATE", scope_of(place))
    assert inside <= _countries(found) and outside <= _countries(out)
    assert not _countries(found) & _countries(out) and not whole


def test_one_state_in_the_query_has_its_countrys_other_states(
    geography: MapGeography, scope_of: ScopeOf
) -> None:
    found, _out, _whole = _drawn(geography, "STATE", scope_of(("state", "California")))
    assert {"US-CA", "US-TX", "US-HI"} <= found and len(found) == 51


def test_a_country_without_states_is_in_scope_by_state(geography: MapGeography) -> None:
    faroes = ScopeCodes(frozenset({"FO"}), frozenset())
    found, out, _whole = _drawn(geography, "STATE", faroes)
    assert found == {"FO"} and "DK" in out


def test_counties_of_a_state_in_scope(geography: MapGeography, scope_of: ScopeOf) -> None:
    """The other states are drawn as one outline each, in place of their counties."""
    found, out, whole = _drawn(geography, "COUNTY", scope_of(("state", "California")))
    assert len(found) == 58 and all(code.startswith("US-CA-") for code in found)
    assert len(whole) == 50 and {"US-TX", "US-AK", "US-DC"} <= whole
    assert _countries(out) >= {"GB", "CA", "PR"} and "US" not in _countries(out)


def test_counties_of_one_of_the_uks_countries(geography: MapGeography, scope_of: ScopeOf) -> None:
    found, _out, whole = _drawn(geography, "COUNTY", scope_of(("country", "England")))
    # "GB-ENG" itself is Halton, which the map's data has no code of its own for
    assert len(found) > 40 and all(code.startswith("GB-ENG") for code in found)
    assert whole == {"GB-SCT", "GB-WLS", "GB-NIR"}


@pytest.mark.parametrize("place", [("country", "United Kingdom"), ("region", "Europe"),
                                   "***wepale***"])  # fmt: skip
def test_counties_of_the_whole_uk(geography: MapGeography, scope_of: ScopeOf, place: Any) -> None:
    found, out, whole = _drawn(geography, "COUNTY", scope_of(place))
    assert sum(code.startswith("GB-") for code in found) == 106
    assert not whole and "US-CA-037" in out and "JP" in out


def test_counties_of_a_whole_country_and_part_of_another(geography: MapGeography) -> None:
    """All the US's counties, though only one of the UK's countries is in the query.
    Scythebill draws every US state as one outline there."""
    both = ScopeCodes(frozenset({"US", "GB-ENG", "GB-ENG-KEN"}), frozenset())
    found, _out, whole = _drawn(geography, "COUNTY", both)
    assert {"US-CA-037", "US-TX-201", "GB-ENG-KEN"} <= found
    assert whole == {"GB-SCT", "GB-WLS", "GB-NIR"}


@pytest.mark.parametrize("kind", ["STATE", "COUNTY"])
def test_countries_in_scope_are_outlined(geography: MapGeography, scope_of: ScopeOf,
                                         kind: str) -> None:  # fmt: skip
    """``scopedCountryOutlineCodes``."""

    def outlined(scope: ScopeCodes | None) -> set[str]:
        assert scope is not None
        return {p.code for p in geography.scope_countries(kind, scope.included)}

    assert outlined(scope_of(("state", "California"))) == {"US"}
    assert outlined(scope_of(("country", "England"))) == {"GB"}
    europe = outlined(scope_of(("region", "Europe")))
    assert {"FR", "GB", "RU"} <= europe and not {"US", "CN"} & europe


@pytest.mark.parametrize(
    ("included", "drawn"),
    [
        ({"US-CA"}, True),
        ({"GB-ENG", "FR"}, True),
        ({"US"}, True),
        ({"CR"}, False),
        ({"FO"}, False),
        ({"PR", "GU"}, False),
    ],
)
def test_only_the_us_and_uk_have_a_county_map(included: set[str], drawn: bool) -> None:
    """``isUsOrGb``; Puerto Rico and Guam are countries of their own."""
    assert has_county_map(frozenset(included)) is drawn
