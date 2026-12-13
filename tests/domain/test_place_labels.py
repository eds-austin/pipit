"""Place labels: a place's name and up to three places it is in, regions left out."""

from __future__ import annotations

from pipit.domain.place_labels import PlaceLabel, location_label, place_label
from pipit.domain.report import Location


def _tree() -> Location:
    """Point Reyes in Marin, California, the United States, North America (a region)."""
    region = Location("_r", "North America", "region")
    country = Location("_US", "United States", "country", parent=region)
    state = Location("_US-CA", "California", "state", parent=country)
    county = Location("_US-CA-041", "Marin", "county", parent=state)
    return Location("loc1", "Point Reyes", None, parent=county)


def test_a_place_at_the_top_is_its_name() -> None:
    label = place_label("North America", [])
    assert label == PlaceLabel("North America")
    assert (label.where, label.text) == ("", "North America")


def test_regions_are_left_out() -> None:
    country = _tree().parent.parent.parent  # type: ignore[union-attr]
    assert location_label(country) == PlaceLabel("United States")
    state = _tree().parent.parent  # type: ignore[union-attr]
    assert location_label(state).text == "California · United States"


def test_at_most_three_places_it_is_in() -> None:
    inner = Location("loc2", "Visitor Center", None, parent=_tree())
    label = location_label(inner)
    assert label.path == ("Point Reyes", "Marin", "California")
    assert label.text == "Visitor Center · Point Reyes, Marin, California"


def test_name_and_path_apart() -> None:
    label = location_label(_tree())
    assert label.name == "Point Reyes"
    assert label.where == "Marin, California, United States"
    assert label.text == "Point Reyes · Marin, California, United States"


def test_a_region_between_places_is_skipped_not_counted() -> None:
    label = place_label("Pond", [("Park", None), ("Somewhere", "region"), ("Town", "city"),
                                 ("County", "county"), ("State", "state")])  # fmt: skip
    assert label.path == ("Park", "Town", "County")


def test_a_place_being_added_inside_one_has_its_whole_label_as_path() -> None:
    """As the Enter screen labels a new place: the parent's name and its own path."""
    label = location_label(_tree()).inside("Lighthouse")
    assert label.text == "Lighthouse · Point Reyes, Marin, California, United States"
