"""Home areas, inferred trips and local days exactly as Scythebill's (tools/oracle/
InferenceOracle.java) on tests/fixtures/bsxm/inference.bsxm, for each case of settings."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.domain.values import float32
from pipit.inference.places import pack_outlines
from pipit.inference.settings import read_settings
from pipit.inference.sighting_days import SightingDays
from pipit.inference.trips import infer_trips
from pipit.output.names import location_display_name
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm

pytestmark = pytest.mark.scythebill
FIXTURES = Path(__file__).parents[1] / "fixtures"
INFERENCE = FIXTURES / "oracle" / "inference"
CASES = json.loads((INFERENCE / "cases.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def expected() -> dict[str, Any]:
    recorded = (INFERENCE / "results.json.gz").read_bytes()
    found: dict[str, Any] = json.loads(gzip.decompress(recorded))
    return found


@pytest.fixture(scope="module")
def days(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> SightingDays:
    path = tmp_path_factory.mktemp("inference") / "t.pipit"
    result = import_bsxm(FIXTURES / "bsxm" / "inference.bsxm", path, pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        return SightingDays.from_database(database.connection, pack_outlines(pack))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_same_as_scythebill(case: dict[str, Any], expected: dict[str, Any], days: SightingDays,
                            pack: Any) -> None:  # fmt: skip
    theirs = expected[case["name"]]
    settings = read_settings(case["preferences"], miles=case["miles"])
    assert settings.local_distance_km == float32(theirs["kilometers"])
    bundle = pack.location_display_names()
    found = infer_trips(days, settings, lambda place: location_display_name(place, bundle))
    assert [[area.location_id, str(area.start), None if area.end is None else str(area.end),
             area.user_edited] for area in found.home_areas] == theirs["homeAreas"]  # fmt: skip
    assert [[trip.id, trip.name, trip.location_id, [str(day) for day in trip.days]]
            for trip in found.trips] == theirs["trips"]  # fmt: skip
    assert [str(day) for day in found.local_days] == theirs["localDays"]
    assert [str(day) for day in found.lone_visit_days] == theirs["loneVisitDays"]
