"""eBird hotspots for a new location (``pipit.ebird.hotspots``, ported from Scythebill's
``EBirdGeocoder``): eBird's CSV, name matching, the region asked about, where a chosen
hotspot puts the location, the hour-long cache, and the request itself."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.report import Location
from pipit.ebird.api import EBirdApi
from pipit.ebird.hotspots import (
    CACHE_SECONDS,
    Hotspot,
    HotspotCache,
    Placement,
    county_name,
    find_by_name,
    lookup_region,
    normalize_name,
    parse_hotspots,
    place_for,
    remove_parentheses,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "ebird"
CSV = (FIXTURES / "hotspots.csv").read_bytes()


def _expected() -> list[tuple[str, str, list[str]]]:
    """tools/oracle/HotspotNames.java's output: Scythebill's own normalizeName and
    findByName for each name in hotspot-names.txt over hotspots.csv."""
    rows = []
    for line in (FIXTURES / "hotspot-names.scythebill.tsv").read_text("utf-8").splitlines():
        name, normalized, ids = line.split("\t")
        rows.append((name, normalized, ids.split(",") if ids else []))
    return rows


@pytest.mark.parametrize(("name", "normalized", "ids"), _expected())
def test_name_matching_follows_scythebill(name: str, normalized: str, ids: list[str]) -> None:
    assert normalize_name(name) == normalized
    assert [h.location_id for h in find_by_name(parse_hotspots(CSV), name)] == ids


def test_parse_hotspots() -> None:
    hotspots = parse_hotspots(CSV + b"short,row\n")
    assert len(hotspots) == 13  # the short row is skipped
    assert hotspots[0] == Hotspot("L123", "US", "US-CA", "US-CA-001", "37.8", "-122.26",
                                  "Lake Merritt--Pergola")  # fmt: skip
    assert hotspots[7].name == "Mont Saint-Hilaire (Centre de la Nature, Gault)"  # quoted
    assert remove_parentheses("a (b) c (d") == "a  c"
    assert find_by_name(hotspots, " . ") == []


@pytest.fixture(scope="module")
def tree() -> dict[str, Location]:
    """A list's built-in United States > California > Alameda, the UK, and a custom
    location inside California."""
    us = Location("_ct_US", "United States", "country", ebird_code="US")
    ca = Location("_st_US-CA", "California", "state", parent=us, ebird_code="CA")
    alameda = Location("_scyco_US-CA-001", "Alameda", "county", parent=ca,
                       ebird_code="US-CA-001")  # fmt: skip
    bay = Location("bayare", "Bay Area", None, parent=ca)
    uk = Location("_ct_GB", "United Kingdom", "country", ebird_code="GB")
    return {"us": us, "ca": ca, "alameda": alameda, "bay": bay, "uk": uk}


def _by_code(tree: dict[str, Location]) -> Any:
    from pipit.domain.locations import location_code

    return lambda code: next((loc for loc in tree.values() if location_code(loc) == code), None)


def test_lookup_region(tree: dict[str, Location]) -> None:
    assert lookup_region(Placement(tree["alameda"])) == "US-CA-001"
    assert lookup_region(Placement(tree["ca"])) == "US-CA"  # a US state's bare code
    assert lookup_region(Placement(tree["bay"])) == "US-CA"  # from the nearest coded parent
    assert lookup_region(Placement(tree["us"])) is None  # too many hotspots: pick a state
    assert lookup_region(Placement(tree["uk"])) == "GB"
    assert lookup_region(Placement(Location("x", "Mine", None))) is None
    # Scythebill's own codes: a far-offshore island asks for its state's, others for nothing
    macquarie = Location("_ct_AU-TAS-Macquarie", "Macquarie Island", "country",
                         ebird_code="AU-TAS-Macquarie")  # fmt: skip
    assert lookup_region(Placement(macquarie)) == "AU-TAS"
    ceuta = Location("_ct_ES-CEUMEL", "Ceuta and Melilla", "country", ebird_code="ES-CEUMEL")
    assert lookup_region(Placement(ceuta)) is None


@pytest.mark.scythebill
def test_place_for(pack: Any, tree: dict[str, Location]) -> None:
    predefined = predefined_locations(pack)
    by_code = _by_code(tree)
    alameda = Hotspot("L1", "US", "US-CA", "US-CA-001", "37.8", "-122.2", "Lake Merritt")
    marin = Hotspot("L2", "US", "US-CA", "US-CA-041", "38.0", "-122.7", "Point Reyes")
    # Inside California: into the county, already in the list or to be made.
    assert place_for(Placement(tree["ca"]), alameda, predefined, by_code) == Placement(
        tree["alameda"]
    )
    placed = place_for(Placement(tree["ca"]), marin, predefined, by_code)
    assert placed.parent is tree["ca"] and [p.code for p in placed.create] == ["US-CA-041"]
    assert placed.innermost_code == "US-CA-041"
    # Already in a county, or inside the user's own location: it stays.
    assert place_for(Placement(tree["alameda"]), marin, predefined, by_code) == Placement(
        tree["alameda"]
    )
    assert place_for(Placement(tree["bay"]), alameda, predefined, by_code) == Placement(tree["bay"])
    # The US has no built-in states to add (they're always in the list): it stays.
    assert place_for(Placement(tree["us"]), alameda, predefined, by_code) == Placement(tree["us"])
    # A hotspot over a border (Scythebill dd2353677) never moves the parent: it only narrows.
    washoe = Hotspot("L4", "US", "US-NV", "US-NV-031", "39.5", "-119.8", "Lake Tahoe")
    assert place_for(Placement(tree["ca"]), washoe, predefined, by_code) == Placement(tree["ca"])
    assert place_for(Placement(tree["alameda"]), washoe, predefined, by_code) == Placement(
        tree["alameda"]
    )
    # The UK: England, then its county, neither in the list yet.
    kent = Hotspot("L3", "GB", "GB-ENG", "GB-ENG-KEN", "51.3", "0.9", "Oare Marshes")
    placed = place_for(Placement(tree["uk"]), kent, predefined, by_code)
    assert [(p.name, p.code) for p in placed.create] == [
        ("England", "GB-ENG"), ("Kent", "GB-ENG-KEN")
    ]  # fmt: skip
    assert county_name(kent, predefined, by_code) == ""  # England isn't in the list
    assert county_name(marin, predefined, by_code) == "Marin"
    assert county_name(alameda, predefined, by_code) == "Alameda"


def test_cache_keeps_a_region_for_an_hour() -> None:
    now = [0.0]
    cache = HotspotCache(clock=lambda: now[0])
    assert cache.get("US-CA") is None
    cache.put("US-CA", [])
    now[0] = CACHE_SECONDS
    assert cache.get("US-CA") == []
    now[0] = CACHE_SECONDS + 1
    assert cache.get("US-CA") is None


def test_region_hotspots_request() -> None:
    asked: list[tuple[str, dict[str, str]]] = []

    def transport(url: str, headers: dict[str, str]) -> bytes:
        asked.append((url, headers))
        return CSV

    api = EBirdApi("secret", transport=transport)
    assert parse_hotspots(api.region_hotspots("US-CA-001"))[0].location_id == "L123"
    assert asked == [("https://api.ebird.org/v2/ref/hotspot/US-CA-001?fmt=csv",
                      {"X-eBirdApiToken": "secret"})]  # fmt: skip


def test_species_list_request() -> None:
    from pipit.ebird.api import EBirdApiError

    asked: list[str] = []

    def transport(url: str, headers: dict[str, str]) -> bytes:
        asked.append(url)
        assert headers == {"X-eBirdApiToken": "secret"}
        return b'["cangoo", "mallar3"]' if url.endswith("L123") else b'{"errors": []}'

    api = EBirdApi("secret", transport=transport)
    assert api.species_list("L123") == ["cangoo", "mallar3"]
    assert asked == ["https://api.ebird.org/v2/product/spplist/L123"]
    with pytest.raises(EBirdApiError, match="no species list"):
        api.species_list("US-XX")
