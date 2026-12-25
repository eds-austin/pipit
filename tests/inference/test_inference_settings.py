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
    assert read_settings(None, miles=True).local_distance_km == pytest.approx(201.1675, abs=0.001)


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


@pytest.mark.parametrize("distance", ["1e36", "1e400", "NaN", "1" + "0" * 400, "[]", '"far"'])
def test_an_impossible_distance_is_the_default(distance: str) -> None:
    text = _preferences(dayTripKilometers=0, hiddenDates=[]).replace(": 0", f": {distance}")
    assert distance in text
    assert read_settings(text, miles=False).local_distance_km == 200.0


@pytest.mark.parametrize("wrong", [{"homeAreas": ["sf"]}, {"hiddenDates": [{}]},
                                   {"homeAreas": [{"locationId": [], "start": "2010-01"}]},
                                   {"homeAreas": "sf"}])  # fmt: skip
def test_an_entry_of_the_wrong_type_resets_everything(wrong: dict[str, object]) -> None:
    """Gson rejects the whole object, so Scythebill uses its defaults."""
    own = {"dayTripKilometers": 80, "hiddenDates": ["2020-01-01"],
           "homeAreas": [{"locationId": "sf", "start": "2010-01"}]}  # fmt: skip
    assert read_settings(_preferences(**own), miles=False).local_distance_km == 80.0
    assert read_settings(_preferences(**(own | wrong)), miles=False) == InferenceSettings()


def test_numbers_and_text_stand_in_for_each_other() -> None:
    """As Gson reads them."""
    text = _preferences(dayTripKilometers="80", homeAreas=[{"locationId": 5, "start": "2010-01"}])
    found = read_settings(text, miles=False)
    assert (found.local_distance_km, found.home_areas[0].location_id) == (80.0, "5")


def test_months_count_across_years() -> None:
    assert YearMonth(2020, 11).plus(3) == YearMonth(2021, 2)
    assert YearMonth(2020, 1).plus(-1) == YearMonth(2019, 12)
    assert str(YearMonth(2020, 1)) == "2020-01"
