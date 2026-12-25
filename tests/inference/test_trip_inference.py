"""Scythebill's TripInferenceTest, on made-up places: home areas, local days, and how trips are
split and named. (Saving an inferred trip comes with the Trips screen.)"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import FrozenInstanceError
from datetime import date, time, timedelta

import pytest

from pipit.domain.partial_date import parse_partial_date
from pipit.domain.report import Location, Trip
from pipit.domain.values import LatLong
from pipit.inference.home_areas import effective_home_areas, infer_home_areas
from pipit.inference.places import Outline
from pipit.inference.settings import HomeArea, InferenceSettings, YearMonth
from pipit.inference.sighting_days import DatedSighting, SightingDays
from pipit.inference.trips import InferredTimeline, hidden_trips, infer_trips

LOCAL_DISTANCE_KM = 200.0
#: Two outlines as the data pack has them: San Francisco County (with the Farallones) and
#: Imperial County, California.
OUTLINES = {
    "US-CA-075": Outline((-123.01, 37.70, -122.36, 37.83), (-122.44, 37.76)),
    "US-CA-025": Outline((-116.11, 32.62, -114.46, 33.43), (-115.37, 33.03)),
}


class World:
    """A small list: places, dated sightings and saved trips."""

    def __init__(self) -> None:
        self.roots: list[Location] = []
        self.sightings: list[DatedSighting] = []
        self.trips: list[Trip] = []
        america = self.place(None, "North America", "region")
        eurasia = self.place(None, "Eurasia", "region")
        europe = self.place(eurasia, "Europe", "region")
        asia = self.place(eurasia, "Asia", "region")
        australasia = self.place(None, "Australasia", "region")
        states = self.place(america, "Testing States", "country")
        self.california = self.place(states, "California", "state")
        self.san_francisco = self.county("San Francisco", 37.76, -122.45)
        self.san_mateo = self.county("San Mateo", 37.50, -122.30)
        self.monterey = self.county("Monterey", 36.60, -121.90)
        self.los_angeles = self.county("Los Angeles", 34.05, -118.25)
        self.ventura = self.county("Ventura", 34.28, -119.23)
        self.tuolumne = self.county("Tuolumne", 37.85, -119.90)
        washington = self.place(states, "Washington", "state")
        self.seattle = self.place(washington, "King", "county", (47.61, -122.33))
        self.paris = self.state(europe, "France", "Paris", 48.86, 2.35)
        self.brussels = self.state(europe, "Belgium", "Brussels", 50.85, 4.35)
        indian_ocean = self.place(None, "Indian Ocean", "region")
        self.mahe = self.state(indian_ocean, "Seychelles", "Mahé", -4.68, 55.49)
        self.auckland = self.state(australasia, "New Zealand", "Auckland", -36.85, 174.76)
        self.noumea = self.state(australasia, "New Caledonia", "Nouméa", -22.27, 166.44)
        self.paro = self.state(asia, "Bhutan", "Paro", 27.43, 89.41)
        self.darjeeling = self.state(asia, "India", "Darjeeling", 27.04, 88.26)
        self.malaysia = self.place(asia, "Testing Malaysia", "country")
        sabah = self.place(self.malaysia, "Sabah", "state")
        self.kinabalu = self.place(sabah, "Kinabalu Park", "park", (6.08, 116.56))
        africa = self.place(None, "Africa", "region")
        cameroon = self.place(africa, "Testing Cameroon", "country")
        self.nyasoso = self.place(cameroon, "Nyasoso", "town", (4.83, 9.68))
        pacific = self.place(None, "Pacific Ocean", "region")
        fiji = self.place(pacific, "Testing Fiji", "country")
        self.viti = self.place(fiji, "Viti", "state", (-16.8, 179.8))
        self.taveuni = self.place(fiji, "Taveuni", "state", (-16.9, -179.9))

    def place(self, parent: Location | None, name: str, kind: str,
              at: tuple[float, float] | None = None,
              code: str | None = None) -> Location:  # fmt: skip
        found = Location(id=name, name=name, type=kind, parent=parent, ebird_code=code,
                         lat_long=None if at is None else LatLong.of(*at))  # fmt: skip
        (self.roots if parent is None else parent.children).append(found)
        return found

    def county(self, name: str, latitude: float, longitude: float) -> Location:
        return self.place(self.california, name, "county", (latitude, longitude))

    def state(self, region: Location, country: str, name: str, latitude: float,
              longitude: float) -> Location:  # fmt: skip
        parent = self.place(region, f"Testing {country}", "country")
        return self.place(parent, name, "state", (latitude, longitude))

    def see(self, place: Location, day: str, at: time | None = None) -> None:
        self.sightings.append(DatedSighting(place.id, parse_partial_date(day), at, None))

    def two_visits(self, place: Location, day: str) -> None:
        self.see(place, day)
        self.see(place, day, time(9))

    def days(self, place: Location, first: str, count: int) -> None:
        for i in range(count):
            self.see(place, (date.fromisoformat(first) + timedelta(days=i)).isoformat())

    def each_month(self, place: Location, first: int, last: int) -> None:
        """Four days in every month of the years ``first`` to ``last``."""
        for year in range(first, last + 1):
            for month in range(1, 13):
                for day in (1, 8, 15, 22):
                    self.see(place, f"{year}-{month:02}-{day:02}")

    def sighting_days(self) -> SightingDays:
        return SightingDays.collect(self.roots, self.sightings, self.trips, OUTLINES.get)

    def infer(self, homes: Iterable[HomeArea] | None = None, km: float = LOCAL_DISTANCE_KM,
              hidden: Iterable[str] = ()) -> InferredTimeline:  # fmt: skip
        areas = (self.san_francisco_home(),) if homes is None else tuple(homes)
        settings = InferenceSettings(areas, km, frozenset(map(date.fromisoformat, hidden)))
        return infer_trips(self.sighting_days(), settings, lambda place: place.name)

    def san_francisco_home(self) -> HomeArea:
        return HomeArea(self.san_francisco.id, YearMonth(1990, 1), None, True)


@pytest.fixture
def world() -> World:
    return World()


def _names(timeline: InferredTimeline) -> list[str]:
    return [trip.name for trip in timeline.trips]


def _texts(days: Iterable[date]) -> list[str]:
    return [day.isoformat() for day in days]


# ------------------------------------------------------------ home areas


def test_home_and_a_move(world: World) -> None:
    world.each_month(world.san_francisco, 2010, 2012)
    world.each_month(world.seattle, 2013, 2015)
    old, new = infer_home_areas(world.sighting_days())
    assert (old.location_id, old.start) == ("San Francisco", YearMonth(2010, 1))
    assert (new.location_id, new.end) == ("King", None)
    assert YearMonth(2013, 1) <= new.start <= YearMonth(2013, 6)
    assert old.end == new.start.plus(-1)


def test_a_long_trip_is_not_a_move(world: World) -> None:
    world.each_month(world.san_francisco, 2010, 2012)
    world.days(world.kinabalu, "2011-06-01", 20)
    (home,) = infer_home_areas(world.sighting_days())
    assert home.location_id == "San Francisco"


def test_a_place_containing_home_does_not_replace_it(world: World) -> None:
    world.each_month(world.san_francisco, 2010, 2010)
    for month in range(1, 13):  # split between counties: only California holds a majority
        places = (world.san_francisco, world.san_mateo, world.monterey, world.tuolumne)
        for day, place in enumerate(places, start=1):
            world.see(place, f"2011-{month:02}-{day:02}")
    (home,) = infer_home_areas(world.sighting_days())
    assert (home.location_id, home.end) == ("San Francisco", None)


def test_suggestions_never_overlap_the_users_areas(world: World) -> None:
    world.each_month(world.san_francisco, 2010, 2012)
    world.each_month(world.seattle, 2013, 2015)
    own = HomeArea("San Mateo", YearMonth(2010, 1), YearMonth(2012, 12), True)
    first, *others = effective_home_areas(world.sighting_days(), (own,))
    assert first == own
    assert "King" in [area.location_id for area in others]
    assert all(area.start > YearMonth(2012, 12) for area in others)


def test_suggestions_fill_the_months_before_the_users_area(world: World) -> None:
    world.each_month(world.san_francisco, 2010, 2015)
    own = HomeArea("King", YearMonth(2014, 1), None, True)
    assert effective_home_areas(world.sighting_days(), (own,)) == (
        own, HomeArea("San Francisco", YearMonth(2010, 1), YearMonth(2013, 12), False),
    )  # fmt: skip


def test_the_users_current_area_stops_suggestions(world: World) -> None:
    world.each_month(world.seattle, 2013, 2015)
    own = HomeArea("San Francisco", YearMonth(2010, 1), None, True)
    assert effective_home_areas(world.sighting_days(), (own,)) == (own,)


# ------------------------------------------------------------ local days


def test_within_the_distance_is_local_and_farther_is_a_trip(world: World) -> None:
    world.see(world.san_francisco, "2020-01-01")
    world.see(world.monterey, "2020-02-01")
    world.two_visits(world.los_angeles, "2020-03-01")
    timeline = world.infer()
    assert _texts(timeline.local_days) == ["2020-01-01", "2020-02-01"]
    assert _names(timeline) == ["Los Angeles"]


def test_the_distance_can_be_changed(world: World) -> None:
    world.see(world.san_francisco, "2020-01-01")
    world.two_visits(world.monterey, "2020-02-01")
    assert _names(world.infer(km=50)) == ["Monterey"]


def test_a_place_containing_home_says_nothing(world: World) -> None:
    world.see(world.california, "2020-01-01")
    world.see(world.california, "2020-01-02")
    world.see(world.tuolumne, "2020-01-02")
    timeline = world.infer()
    assert _texts(timeline.local_days) == ["2020-01-01"]
    assert _names(timeline) == ["Tuolumne"]


def test_a_position_borrowed_from_around_home_is_away(world: World) -> None:
    world.see(world.san_francisco, "2020-01-01")
    somewhere = world.place(world.california, "Somewhere", "county")
    world.two_visits(world.place(somewhere, "Some Lake", "park"), "2020-02-01")
    timeline = world.infer(km=300)
    assert _texts(timeline.local_days) == ["2020-01-01"]
    assert len(timeline.trips) == 1


def test_a_position_borrowed_from_around_home_is_local_if_all_of_that_place_is(
    world: World,
) -> None:
    county = world.place(world.california, "SF County", "county", code="US-CA-075")
    city = world.place(county, "SF City", "city", (37.76, -122.45))
    world.see(city, "2020-01-01")
    world.see(world.place(county, "Offshore", "park"), "2020-02-01")
    timeline = world.infer([HomeArea(city.id, YearMonth(1990, 1), None, True)])
    assert _texts(timeline.local_days) == ["2020-01-01", "2020-02-01"]
    assert timeline.trips == ()


def test_a_built_in_place_is_where_the_map_has_it(world: World) -> None:
    world.see(world.san_francisco, "2020-01-01")
    imperial = world.place(world.california, "Imperial", "county", code="US-CA-025")
    world.see(world.place(imperial, "Salton Sea", "park"), "2020-02-01")
    timeline = world.infer(km=300)
    assert _texts(timeline.local_days) == ["2020-01-01"]
    assert _texts(timeline.lone_visit_days) == ["2020-02-01"]


def test_hidden_days_are_local(world: World) -> None:
    world.see(world.paris, "2020-06-05")
    timeline = world.infer(hidden=["2020-06-05"])
    assert timeline.trips == () and _texts(timeline.local_days) == ["2020-06-05"]


def test_hidden_trips_are_those_showing_their_days_would_bring_back(world: World) -> None:
    world.days(world.los_angeles, "2015-03-01", 3)
    world.days(world.paris, "2015-06-01", 2)
    world.see(world.san_francisco, "2015-08-01")
    # A trip hidden whole, one hidden only on its last day, and a hidden day that's local anyway.
    hidden = ["2015-03-01", "2015-03-02", "2015-03-03", "2015-06-02", "2015-08-01"]
    settings = InferenceSettings((world.san_francisco_home(),), LOCAL_DISTANCE_KM,
                                 frozenset(map(date.fromisoformat, hidden)))  # fmt: skip
    found = hidden_trips(world.sighting_days(), settings, lambda place: place.name)
    assert [(each.trip.name, [str(day) for day in each.days]) for each in found] == [
        ("Paris, Testing France", ["2015-06-02"]),
        ("Los Angeles", ["2015-03-01", "2015-03-02", "2015-03-03"]),
    ]
    assert hidden_trips(world.sighting_days(), InferenceSettings(), lambda place: place.name) == ()


def test_home_across_the_180th_meridian(world: World) -> None:
    for i in range(10):
        world.days((world.viti, world.taveuni)[i % 2], f"2020-01-{1 + 3 * i:02}", 1)
    timeline = world.infer([HomeArea("Viti", YearMonth(2019, 1), None, True)])
    assert timeline.trips == () and len(timeline.local_days) == 10


# ------------------------------------------------------------ splitting


def test_a_former_home_country_is_abroad_later(world: World) -> None:
    world.days(world.paris, "2020-05-01", 3)
    world.days(world.brussels, "2020-05-04", 3)
    timeline = world.infer([HomeArea("Paris", YearMonth(2000, 1), YearMonth(2005, 12), True),
                            HomeArea("San Francisco", YearMonth(2006, 1), None, True)])  # fmt: skip
    assert _names(timeline) == ["Testing Belgium and Testing France"]


def test_another_region_is_another_trip(world: World) -> None:
    world.two_visits(world.paris, "2008-02-23")
    world.days(world.mahe, "2008-02-24", 8)
    assert _names(world.infer()) == ["Mahé, Testing Seychelles", "Paris, Testing France"]


def test_countries_in_one_region_are_one_trip(world: World) -> None:
    world.days(world.auckland, "2002-11-23", 12)
    world.days(world.noumea, "2002-12-05", 10)
    assert _names(world.infer()) == ["Testing New Zealand and Testing New Caledonia"]


def test_quiet_days_and_a_jump_split_in_the_home_country(world: World) -> None:
    world.days(world.ventura, "2026-06-13", 2)
    world.days(world.tuolumne, "2026-06-23", 4)
    assert _names(world.infer()) == ["Tuolumne", "Ventura"]


def test_a_drive_without_quiet_days_is_one_trip(world: World) -> None:
    world.days(world.ventura, "2026-06-13", 2)
    world.days(world.tuolumne, "2026-06-15", 4)
    assert len(world.infer().trips) == 1


def test_a_long_jump_splits_in_the_home_country(world: World) -> None:
    world.days(world.ventura, "2026-06-13", 2)
    world.days(world.seattle, "2026-06-15", 2)  # some 1,500 km away
    assert _names(world.infer()) == ["Washington", "Ventura"]


def test_a_long_gap_splits(world: World) -> None:
    world.days(world.kinabalu, "2020-01-01", 3)
    world.days(world.kinabalu, "2020-01-19", 3)
    assert len(world.infer().trips) == 2


def test_a_local_day_splits(world: World) -> None:
    world.days(world.kinabalu, "2020-01-01", 3)
    world.see(world.san_francisco, "2020-01-05")
    world.days(world.kinabalu, "2020-01-07", 3)
    assert len(world.infer().trips) == 2


def test_a_sighting_near_home_on_a_day_away_is_ignored(world: World) -> None:
    world.days(world.nyasoso, "2005-04-16", 15)
    world.see(world.san_francisco, "2005-04-24")
    (trip,) = world.infer().trips
    assert trip.name == "Testing Cameroon" and len(trip.days) == 15


# ------------------------------------------------------------ naming


def test_one_state_abroad_is_named_with_its_country(world: World) -> None:
    world.days(world.kinabalu, "1998-05-08", 9)
    assert _names(world.infer()) == ["Sabah, Testing Malaysia"]


def test_a_border_day_does_not_change_the_name(world: World) -> None:
    world.days(world.paro, "2004-04-13", 21)
    world.days(world.darjeeling, "2004-05-04", 1)
    assert _names(world.infer()) == ["Paro, Testing Bhutan"]


def test_two_countries(world: World) -> None:
    world.days(world.paro, "2004-04-13", 10)
    world.days(world.darjeeling, "2004-04-23", 10)
    assert _names(world.infer()) == ["Testing Bhutan and Testing India"]


def test_another_state_in_the_home_country(world: World) -> None:
    world.days(world.seattle, "2020-06-01", 3)
    assert _names(world.infer()) == ["Washington"]


def test_the_home_state_uses_counties(world: World) -> None:
    world.days(world.tuolumne, "2023-06-14", 5)
    assert _names(world.infer()) == ["Tuolumne"]


# ------------------------------------------------------------ trips


def test_a_saved_trips_days_are_never_inferred(world: World) -> None:
    world.days(world.kinabalu, "1998-05-08", 9)
    world.two_visits(world.paris, "2008-02-23")
    world.trips.append(Trip("borneo", parse_partial_date("1998-05-08"),
                            parse_partial_date("1998-05-16"), world.malaysia.id))  # fmt: skip
    timeline = world.infer()
    assert _names(timeline) == ["Paris, Testing France"] and timeline.local_days == ()


def test_an_inferred_trips_dates_place_and_id(world: World) -> None:
    world.days(world.kinabalu, "1998-05-08", 9)
    (trip,) = world.infer().trips
    assert (trip.start, trip.end) == (date(1998, 5, 8), date(1998, 5, 16))
    assert (trip.id, trip.location_id) == ("~inferred-1998-05-08", "Kinabalu Park")


def test_an_inferred_trip_cannot_be_changed(world: World) -> None:
    world.days(world.kinabalu, "1998-05-08", 9)
    (trip,) = world.infer().trips
    with pytest.raises(FrozenInstanceError):
        trip.name = "Borneo"  # type: ignore[misc]


def test_a_day_away_with_one_visit_is_a_lone_visit(world: World) -> None:
    world.see(world.san_francisco, "2020-01-01")
    world.see(world.los_angeles, "2020-03-01")
    world.see(world.los_angeles, "2020-03-01")  # the same visit: same place and (no) time
    timeline = world.infer()
    assert timeline.trips == ()
    assert _texts(timeline.lone_visit_days) == ["2020-03-01"]
    assert _texts(timeline.local_days) == ["2020-01-01"]


def test_two_visits_away_on_one_day_are_a_trip(world: World) -> None:
    world.two_visits(world.los_angeles, "2020-03-01")
    timeline = world.infer()
    assert _names(timeline) == ["Los Angeles"] and timeline.lone_visit_days == ()


def test_only_whole_dates_count(world: World) -> None:
    world.see(world.kinabalu, "2020-03")
    world.see(world.kinabalu, "2020")
    timeline = world.infer()
    assert (timeline.trips, timeline.local_days, timeline.lone_visit_days) == ((), (), ())
