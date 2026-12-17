"""The year comparison's suggested places (Scythebill's ``PatchSuggestions``): the visits to
each place and the suggestions must be Scythebill's (tools/oracle/PrintOracle.java's patches
mode) on 14 lists; the busy county and state branch, which none of them reaches, is checked
on made-up places."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.query.model import QPlace, load_query_list
from pipit.special.patch_suggestions import MINIMUM_VISITS, count_visits, suggest
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm

FIXTURES = Path(__file__).parents[1] / "fixtures"
PATCHES = FIXTURES / "oracle" / "patches"
LISTS = sorted(path.stem for path in PATCHES.glob("*.json"))


@pytest.mark.scythebill
@pytest.mark.parametrize("name", LISTS)
def test_suggestions_match_scythebill(pack: Any, tmp_path: Path, name: str) -> None:
    expected = json.loads((PATCHES / f"{name}.json").read_text())
    result = import_bsxm(FIXTURES / "bsxm" / f"{name}.bsxm", tmp_path / "list.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        query_list = load_query_list(database.connection)
    visits = count_visits(query_list.sightings, query_list.places)
    assert visits == expected["visits"]
    assert suggest(visits, query_list.places) == expected["suggestions"]


def _place(xml_id: str, kind: str | None, parent: str | None, built_in: bool) -> QPlace:
    return QPlace(xml_id, xml_id, kind, None, parent, built_in, None, None)


PLACES = {place.xml_id: place for place in (
    _place("world", None, None, True),
    _place("us", "country", "world", True),
    _place("ca", "state", "us", True),
    _place("alameda", "county", "ca", True),
    _place("marin", "county", "ca", True),
    _place("lake", None, "alameda", False),
    _place("park", None, "alameda", False),
    _place("point", None, "marin", False),
    _place("or", "state", "us", True),
    _place("bend", None, "or", False),
)}  # fmt: skip


def test_a_busy_site_with_its_built_in_places() -> None:
    assert suggest({"lake": MINIMUM_VISITS + 1, "park": 5}, PLACES) == ["lake", "alameda", "ca"]


def test_no_busy_site_a_busy_county() -> None:
    """Each visit counts toward every built-in place containing it."""
    visits = {"lake": 20, "park": 11, "point": 25}
    assert suggest(visits, PLACES) == ["alameda", "ca", "us"]


def test_no_busy_county_a_busy_state() -> None:
    visits = {"lake": 15, "point": 16, "bend": 10}  # Alameda 15, Marin 16: California 31
    assert suggest(visits, PLACES) == ["ca", "us"]


def test_otherwise_the_busiest_country() -> None:
    assert suggest({"bend": 3}, PLACES) == ["us"]
    assert suggest({}, PLACES) == []


def test_ties_go_to_the_first_in_the_lists_order() -> None:
    assert suggest({"park": MINIMUM_VISITS + 1, "lake": MINIMUM_VISITS + 1}, PLACES)[0] == "lake"
