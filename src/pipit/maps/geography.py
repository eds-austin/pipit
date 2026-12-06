"""What the maps draw, from the data pack: each tier's regions and outlines, the region codes
as Scythebill's ``MapBoundaries`` lists them, region names, and which regions the total
ticks and lifers maps draw (no Qt).

One per data pack: the pack doesn't change while Pipit runs, so neither do these. The names
use the list's locations, so they're made per call from its ``PlaceNames``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pipit.datapack.pack import DataPack, MapRegion
from pipit.output.names import PlaceNames
from pipit.special.lifers_map import STATE_GROUP_CHECKLISTS
from pipit.special.ticks_map import MapTiers

#: A region's name, given its code and Natural Earth's name for it.
RegionNames = Callable[[str, str], str]


class MapGeography:
    def __init__(self, pack: DataPack) -> None:
        self._pack = pack
        self._cache: dict[Any, Any] = {}

    def _cached(self, key: Any, read: Callable[[], Any]) -> Any:
        if key not in self._cache:
            self._cache[key] = read()
        return self._cache[key]

    def regions(self, tier: str) -> list[MapRegion]:
        """The regions at ``tier`` ("country", "state", "uk" or "county"), in Scythebill's
        order; empty if the pack has no map."""
        found: list[MapRegion] = self._cached(("regions", tier),
                                              lambda: self._pack.map_regions(tier))  # fmt: skip
        return found

    def outlines(self, tier: str, level: int) -> list[bytes]:
        """Each of ``regions(tier)``'s outlines at ``level`` (``pipit.maps.outlines``)."""
        found: list[bytes] = self._cached(("outlines", tier, level),
                                          lambda: self._pack.map_outlines(tier, level))  # fmt: skip
        return found

    def has_map(self) -> bool:
        return bool(self.regions("country"))

    def tiers(self) -> MapTiers:
        def read() -> MapTiers:
            states: dict[str, list[str]] = {}
            for region in self.regions("state"):
                if region.parent is not None:
                    states.setdefault(region.parent, []).append(region.code)
            return MapTiers([r.code for r in self.regions("country")], states,
                            [r.code for r in self.regions("uk")],
                            [r.code for r in self.regions("county")])  # fmt: skip

        found: MapTiers = self._cached(("tiers",), read)
        return found

    def all_states(self) -> list[list[str]]:
        """Scythebill's ``all-states.csv``, header first."""
        found: list[list[str]] = self._cached(
            ("all-states",), lambda: self._pack.location_rows("all-states.csv")
        )
        return found

    def names(self, places: PlaceNames) -> RegionNames:
        """A region's name: the list's location with its code (Scythebill's display names),
        else the built-in location's, else Natural Earth's (``CountryBoundary.displayName``)."""
        by_code: dict[str, str] = {}
        for place in places.places.values():
            if place.code and place.code not in by_code:
                by_code[place.code] = places.name(place)
        built_in = {fields[0]: fields[1] or fields[2] for fields in self.all_states()[1:] if fields}

        def name(code: str, fallback: str) -> str:
            return by_code.get(code) or built_in.get(code) or fallback

        return name

    def ticks_drawn(self, kind: str) -> list[tuple[str, int]]:
        """What the total ticks map draws for ``kind`` (a total ticks kind), as (tier, index)
        in drawing order: Scythebill's ``worldwideBoundariesForTier``, then each country none
        of those cover, whole."""
        countries = self.regions("country")
        if kind in ("COUNTRY", "COUNTRY_OFFSHORE_SEPARATE"):
            return [("country", i) for i in range(len(countries))]
        by_parent: dict[str, list[int]] = {}
        for i, region in enumerate(self.regions("state")):
            if region.parent is not None:
                by_parent.setdefault(region.parent, []).append(i)
        found: list[tuple[str, int]] = []
        if kind == "STATE":
            for country in countries:
                if country.code == "GB":
                    found += [("uk", i) for i in range(len(self.regions("uk")))]
                else:
                    found += [("state", i) for i in by_parent.get(country.code, [])]
        else:
            found += [("state", i) for i in by_parent.get("GB", [])]
            found += [("county", i) for i in range(len(self.regions("county")))]
        covered = {self.regions(tier)[i].code.split("-", 1)[0] for tier, i in found
                   if "-" in self.regions(tier)[i].code}  # fmt: skip
        found += [("country", i) for i, c in enumerate(countries) if c.code not in covered]
        return found

    def lifers_drawn(self, country: str) -> list[tuple[str, int, str, str]]:
        """What the lifers map draws, as (tier, index, code, group): the world's countries
        (``country`` empty), or the states of the country drilled into
        (``statesForDrillDown``: the UK's four countries; Peninsular Malaysia's states as one
        region)."""
        if not country:
            return [("country", i, r.code, r.code) for i, r in enumerate(self.regions("country"))]
        if country == "GB":
            return [("uk", i, r.code, r.code) for i, r in enumerate(self.regions("uk"))]
        groups = {state: group for group, states in STATE_GROUP_CHECKLISTS.items()
                  for state in states}  # fmt: skip
        return [("state", i, r.code, groups.get(r.code, r.code))
                for i, r in enumerate(self.regions("state"))
                if r.parent == country]  # fmt: skip

    def outlines_of(self, drawn: list[tuple[str, int]], level: int) -> list[bytes]:
        """The outlines of ``drawn`` (tier, index), at ``level``, in its order."""
        return [self.outlines(tier, level)[index] for tier, index in drawn]
