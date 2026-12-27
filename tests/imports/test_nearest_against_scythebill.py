"""The nearest places to an unplaced location, and their distances, equal those recorded from
Scythebill's ``ClosestLocations`` (``tools/oracle/NearestOracle.java``)."""

from __future__ import annotations

from pathlib import Path

from pipit.domain.locations import PredefinedLocations
from pipit.domain.report import Location, ReportSet
from pipit.domain.values import LatLong
from pipit.imports.freeform import Unresolved
from pipit.imports.places import LocationShortcuts, PlaceBuilder, Places
from pipit.imports.unplaced import UnplacedLocations, distance_text

RECORDED = Path(__file__).parents[1] / "fixtures" / "oracle" / "nearest" / "nearest.tsv"


def test_the_nearest_places_are_scythebills() -> None:
    places, centers = [], []
    for line in RECORDED.read_text(encoding="utf-8").splitlines():
        name, latitude, longitude, *found = line.split("\t")
        lat_long = LatLong.parse(latitude, longitude)
        if name == "center":
            centers.append((lat_long, list(zip(found[::2], found[1::2], strict=True))))
        else:
            places.append(Location(name.lower(), name, None, lat_long=lat_long))
    tree = Places(ReportSet("clements", roots=places), PredefinedLocations({}, {}), {})
    builder = PlaceBuilder(tree, LocationShortcuts(tree, []), {}, lambda *_: None)
    assert len(centers) == 9
    for lat_long, expected in centers:
        pages = UnplacedLocations(builder, [Unresolved("key", "", "", None, lat_long)])
        assert [(place.name, distance_text(pages.distance_km(place) or 0.0))
                for place in pages.nearest()] == expected  # fmt: skip
