"""What the user has told trip inference, read from the list's preferences as Scythebill's
TripInferencePreferences keeps it."""

from __future__ import annotations

import json
from datetime import date

import pytest

from pipit.inference.settings import HomeArea, InferenceSettings, YearMonth, read_settings


def _preferences(**own: object) -> str:
    return json.dumps(
        {"com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences": own, "other": {}}
    )


def test_the_users_areas_distance_and_hidden_days() -> None:
    text = _preferences(
        homeAreas=[{"locationId": "sf", "start": "2010-01", "end": "2013-12"},
                   {"locationId": "king", "start": "2014-01"}],
        dayTripKilometers=80.4672, hiddenDates=["2020-05-01"],
    )  # fmt: skip
    assert read_settings(text, miles=False) == InferenceSettings(
        (HomeArea("sf", YearMonth(2010, 1), YearMonth(2013, 12), True),
         HomeArea("king", YearMonth(2014, 1), None, True)),
        pytest.approx(80.467, abs=1e-5), frozenset({date(2020, 5, 1)}),
    )  # fmt: skip


@pytest.mark.parametrize("text", [None, "", "not json", "[]", "{}", _preferences()])
def test_nothing_chosen(text: str | None) -> None:
    assert read_settings(text, miles=False) == InferenceSettings((), 200.0, frozenset())


def test_the_default_distance_is_round_in_miles() -> None:
    # 125 miles, in Scythebill's float arithmetic
    assert read_settings(None, miles=True).day_trip_km == pytest.approx(201.1675, abs=0.001)


def test_unreadable_entries_are_skipped() -> None:
    text = _preferences(
        homeAreas=[{"locationId": "sf", "start": "2010"}, {"start": "2010-01"},
                   {"locationId": "sf", "start": "2010-05", "end": "2010-01"},
                   {"locationId": "sf", "start": "2010-13"}, None,
                   {"locationId": "king", "start": "2014-01"}],
        hiddenDates=["2020-02-30", "20200501", "2020-05-02"],
    )  # fmt: skip
    found = read_settings(text, miles=False)
    assert [area.location_id for area in found.home_areas] == ["king"]
    assert found.hidden_dates == {date(2020, 5, 2)}


def test_months_count_across_years() -> None:
    assert YearMonth(2020, 11).plus(3) == YearMonth(2021, 2)
    assert YearMonth(2020, 1).plus(-1) == YearMonth(2019, 12)
    assert str(YearMonth(2020, 1)) == "2020-01"
