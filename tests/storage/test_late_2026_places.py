"""eBird's late-2026 places: Scythebill's own tests of its three upgrades, case for case
(``EBirdLate2026StatesTest``, ``EBird2026UkAndIrelandCountiesTest``), every rename, and which
data packs can do them. Whole lists are compared with Scythebill's in
``tests/upgrade/test_places_upgrade.py``."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pipit.bsxm.reader import read_bsxm
from pipit.bsxm.upgrades import STORED_LIST_UPGRADERS
from pipit.domain.locations import PredefinedLocations, names_equal, predefined_locations
from pipit.storage import place_upgrades
from pipit.storage.database import ListDatabase
from pipit.storage.late_2026_places import (
    COUNTY_RENAMES,
    STATE_RENAMES,
    country_names_2026,
    ebird_late_2026_states,
    uk_and_ireland_counties,
)
from pipit.storage.repository import save_report

NEW_LIST = Path(__file__).parents[1] / "fixtures" / "bsxm" / "new_list.scythebill.bsxm"
BASE = "clements2026"


class AnyTaxon:
    def __contains__(self, _item: object) -> bool:
        return True


class Places:
    """A new list's places, by row."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def by_code(self, code: str) -> int | None:
        found = self.connection.execute(
            "SELECT id FROM locations WHERE ebird_code = ?", (code,)
        ).fetchone()
        return None if found is None else int(found[0])

    def add(
        self, parent: int | None, name: str, kind: str = "town", code: str | None = None
    ) -> int:
        assert parent is not None
        order = self.connection.execute(
            "SELECT count(*) FROM locations WHERE parent_id = ?", (parent,)
        ).fetchone()[0]
        xml_id = f"_scyco_{code}" if code else name.lower()
        cursor = self.connection.execute(
            "INSERT INTO locations(xml_id, parent_id, ord, type, name, ebird_code) "
            "VALUES (?, ?, ?, ?, ?, ?)", (xml_id, parent, order, kind, name, code))  # fmt: skip
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def add_sighting(self, row: int) -> None:
        self.connection.execute(
            "INSERT INTO sightings(ord, uuid, kind, taxon_id, location_xml_id) "
            "SELECT 0, lower(hex(randomblob(16))), 'single', 'spAnaspla', xml_id "
            "FROM locations WHERE id = ?", (row,))  # fmt: skip

    def sighting_place(self) -> int:
        ((row,),) = self.connection.execute(
            "SELECT l.id FROM sightings s JOIN locations l ON l.xml_id = s.location_xml_id"
        )
        return int(row)

    def get(self, row: int) -> tuple[str, str | None, str | None, int]:
        """Name, eBird code, type, parent."""
        found: tuple[str, str | None, str | None, int] = self.connection.execute(
            "SELECT name, ebird_code, type, parent_id FROM locations WHERE id = ?", (row,)
        ).fetchone()
        return found

    def is_built_in(self, row: int) -> bool:
        ((xml_id,),) = self.connection.execute("SELECT xml_id FROM locations WHERE id = ?", (row,))
        return str(xml_id).startswith("_")


@pytest.fixture
def places(tmp_path: Path) -> Iterator[Places]:
    database = ListDatabase.create(tmp_path / "list.pipit")
    with database.bulk("new") as connection:
        save_report(connection, read_bsxm(NEW_LIST.read_bytes(), BASE, AnyTaxon()).report)
    yield Places(database.connection)
    database.close()


@pytest.fixture(scope="module")
def predefined(pack: Any) -> PredefinedLocations:
    return predefined_locations(pack)


# ------------------------------------------------------------------ EBirdLate2026StatesTest


@pytest.mark.scythebill
def test_phatthaya_becomes_a_city_in_chon_buri(places: Places, predefined: Any) -> None:
    old = places.add(places.by_code("TH"), "Phatthaya", "state", "TH-S")
    places.add_sighting(old)
    child = places.add(old, "Jomtien Beach")
    assert ebird_late_2026_states(places.connection, predefined)
    assert places.by_code("TH-S") is None
    chon_buri = places.by_code("TH-20")
    assert chon_buri is not None
    phatthaya = places.sighting_place()
    assert places.get(phatthaya) == ("Phatthaya", None, "city", chon_buri)
    assert not places.is_built_in(phatthaya)
    assert places.get(child)[3] == phatthaya


@pytest.mark.scythebill
@pytest.mark.parametrize("code", ["DK-81", "DK-82", "DK-83", "DK-84", "DK-85"])
def test_former_danish_regions_lose_their_code(places: Places, predefined: Any, code: str) -> None:
    denmark = places.by_code("DK")
    old = places.add(denmark, "Region Midtjylland", "state", code)
    places.add_sighting(old)
    child = places.add(old, "Aarhus")
    assert ebird_late_2026_states(places.connection, predefined)
    assert places.by_code(code) is None
    region = places.sighting_place()
    assert places.get(region) == ("Region Midtjylland", None, "state", denmark)
    assert not places.is_built_in(region)
    assert places.get(child)[3] == region


@pytest.mark.scythebill
def test_no_old_codes_means_no_change(places: Places, predefined: Any) -> None:
    assert not country_names_2026(places.connection, predefined)
    assert not ebird_late_2026_states(places.connection, predefined)
    assert not uk_and_ireland_counties(places.connection, predefined)


# ------------------------------------------------------------------ renames

RENAMES = [
    ("ES", "ES-IB", "Illes Baleares", "Illes Balears"),
    ("ES", "ES-VC", "Valenciana, Comunidad", "Comunitat Valenciana"),
    ("PL", "PL-DS", "Dolnoslaskie", "Dolnośląskie"),
    ("PL", "PL-LD", "Lódzkie", "Łódzkie"),
    ("PL", "PL-MA", "Malopolskie", "Małopolskie"),
    ("PL", "PL-SK", "Swietokrzyskie", "Świętokrzyskie"),
    ("PL", "PL-SL", "Slaskie", "Śląskie"),
    ("PL", "PL-WN", "Warminsko-mazurskie", "Warmińsko-mazurskie"),
    ("VE", "VE-X", "Vargas", "La Guaira"),
    ("GB-ENG", "GB-ENG-CHS", "Cheshire", "Cheshire and Wirral"),
    ("GB-ENG", "GB-ENG-ERY", "East Riding of Yorkshire", "East Yorkshire"),
    ("GB-ENG", "GB-ENG-LAN", "Lancashire", "Lancashire and North Merseyside"),
    ("GB-ENG", "GB-ENG-MAN", "Manchester", "Greater Manchester"),
    ("GB-NIR", "GB-NIR-DRY", "Derry", "Derry/Londonderry"),
    ("GB-NIR", "GB-NIR-OMH", "Omagh", "Tyrone"),
]


@pytest.mark.scythebill
@pytest.mark.parametrize(("parent", "code", "old", "new"), RENAMES)
def test_renamed_place_keeps_its_code(places: Places, predefined: Any, parent: str, code: str,
                                      old: str, new: str) -> None:  # fmt: skip
    row = places.add(places.by_code(parent), old, "state", code)
    upgrade = uk_and_ireland_counties if code.startswith("GB") else country_names_2026
    assert upgrade(places.connection, predefined)
    assert places.by_code(code) == row
    assert places.get(row)[0] == new
    # And it's the name the pack has now
    country = {"ES": "Spain", "PL": "Poland", "VE": "Venezuela", "GB-ENG": "England",
               "GB-NIR": "Northern Ireland"}[parent]  # fmt: skip
    above = "United Kingdom" if code.startswith("GB") else None
    assert {p.code: p.name for p in predefined.country_children(country, above)}[code] == new


def test_every_rename_is_tested() -> None:
    assert {code: new for _, code, _, new in RENAMES} == STATE_RENAMES | COUNTY_RENAMES


# ------------------------------------------------------------ EBird2026UkAndIrelandCountiesTest


@pytest.mark.scythebill
@pytest.mark.parametrize(
    ("state", "province", "name", "old", "new"),
    [
        ("IE-C", "Connaught", "Galway", "IE-C-G", "IE-C-GY"),
        ("IE-L", "Leinster", "Dublin", "IE-L-D", "IE-L-DN"),
        ("IE-M", "Munster", "Cork", "IE-M-CO", "IE-M-CK"),
        ("IE-M", "Munster", "Tipperary", "IE-M-TA", "IE-M-TY"),
    ],
)
def test_irish_county_gets_its_new_code(places: Places, predefined: Any, state: str,
                                        province: str, name: str, old: str,
                                        new: str) -> None:  # fmt: skip
    parent = places.add(places.by_code("IE"), province, "state", state)
    county = places.add(parent, name, "county", old)
    places.add_sighting(county)
    child = places.add(county, "Clifden")
    assert uk_and_ireland_counties(places.connection, predefined)
    assert places.by_code(old) is None
    found = places.by_code(new)
    assert found is not None
    assert places.get(found) == (name, new, "county", parent)
    assert places.sighting_place() == found
    assert places.get(child)[3] == found


@pytest.mark.scythebill
@pytest.mark.parametrize(
    ("country", "name", "code"),
    [
        ("GB-ENG", "Tyne and Wear", "GB-ENG-GAT"),
        ("GB-ENG", "Halton", "GB-ENG-HAL"),
        ("GB-ENG", "Merseyside", "GB-ENG-KWL"),
        ("GB-ENG", "Stockton-on-Tees", "GB-ENG-STT"),
        ("GB-NIR", "Belfast", "GB-NIR-BFS"),
        ("GB-NIR", "Newry and Mourne", "GB-NIR-NYM"),
    ],
)
def test_removed_county_loses_its_code(places: Places, predefined: Any, country: str, name: str,
                                       code: str) -> None:  # fmt: skip
    parent = places.by_code(country)
    old = places.add(parent, name, "county", code)
    places.add_sighting(old)
    child = places.add(old, "Seaforth")
    assert uk_and_ireland_counties(places.connection, predefined)
    assert places.by_code(code) is None
    county = places.sighting_place()
    assert places.get(county) == (name, None, "county", parent)
    assert not places.is_built_in(county)
    assert places.get(child)[3] == county


@pytest.mark.scythebill
def test_isles_of_scilly_in_cornwall_becomes_the_county(places: Places, predefined: Any) -> None:
    england = places.by_code("GB-ENG")
    cornwall = places.add(england, "Cornwall", "county", "GB-ENG-CON")
    scilly = places.add(cornwall, "Scilly")
    places.add_sighting(scilly)
    child = places.add(scilly, "St Agnes")
    assert uk_and_ireland_counties(places.connection, predefined)
    county = places.by_code("GB-ENG-IOS")
    assert county is not None
    assert places.get(county) == ("Isles of Scilly", "GB-ENG-IOS", "county", england)
    assert places.sighting_place() == county
    assert places.get(child)[3] == county
    assert not places.connection.execute(
        "SELECT 1 FROM locations WHERE parent_id = ?", (cornwall,)
    ).fetchall()


@pytest.mark.scythebill
def test_nested_scilly_with_other_wording(places: Places, predefined: Any) -> None:
    cornwall = places.add(places.by_code("GB-ENG"), "Cornwall", "county", "GB-ENG-CON")
    islands = places.add(cornwall, "Islands")
    scilly = places.add(islands, "The Scilly Islands (Cornwall)")
    places.add_sighting(scilly)
    st_agnes = places.add(islands, "St Agnes")
    assert uk_and_ireland_counties(places.connection, predefined)
    assert places.sighting_place() == places.by_code("GB-ENG-IOS")
    assert places.get(st_agnes)[3] == islands
    assert places.get(islands)[3] == cornwall


@pytest.mark.scythebill
def test_other_places_in_cornwall_are_left_alone(places: Places, predefined: Any) -> None:
    cornwall = places.add(places.by_code("GB-ENG"), "Cornwall", "county", "GB-ENG-CON")
    places.add(cornwall, "Scilly ferry terminal")
    assert not uk_and_ireland_counties(places.connection, predefined)
    assert places.by_code("GB-ENG-IOS") is None


# ------------------------------------------------------------------ names, packs


@pytest.mark.scythebill
def test_strokes_match_plain_letters(predefined: PredefinedLocations) -> None:
    """PredefinedLocationsTest.findBuiltInChild's Polish cases."""
    poland = predefined.country_children("Poland", "Europe")

    def find(name: str) -> str | None:
        return next((place.code for place in poland if names_equal(name, place.name)), None)

    assert find("Lodzkie") == "PL-LD"
    assert find("malopolskie") == "PL-MA"
    assert find("Nowhere") is None


def test_every_stored_list_upgrade_is_done_somewhere() -> None:
    assert set(place_upgrades._UPGRADES) == STORED_LIST_UPGRADERS


@pytest.mark.scythebill
def test_a_pack_without_the_new_places_cannot_do_them(predefined: PredefinedLocations) -> None:
    late = {"CountryNames2026", "EBirdLate2026States", "EBird2026UkAndIrelandCounties"}
    assert place_upgrades.unavailable_upgrades(predefined) == frozenset()
    assert place_upgrades.unavailable_upgrades(None) == late
    assert place_upgrades.unavailable_upgrades(PredefinedLocations({}, {})) == late
