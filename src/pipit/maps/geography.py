"""What the maps draw, from the data pack: each tier's regions and outlines, the region codes
as Scythebill's ``MapBoundaries`` lists them, region names, and which regions the total
ticks and lifers maps draw (no Qt).

One per data pack: the pack doesn't change while Pipit runs, so neither do these. The names
use the list's locations, so they're made per call from its ``PlaceNames``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pipit.maps import clip
from pipit.output.names import PlaceNames
from pipit.query.checklists import STATE_GROUP_CHECKLISTS
from pipit.special.ticks_map import MapTiers
from pipit_taxonomy.datapack.pack import DataPack, MapRegion
from pipit_taxonomy.maps import outlines
from pipit_taxonomy.maps.projection import WORLD

#: A region's name, given its code and Natural Earth's name for it.
RegionNames = Callable[[str, str], str]
#: Latitude and longitude boxes (``clip.LatLonBox``) by country code.
ClipBounds = Mapping[str, Sequence[clip.LatLonBox]]


@dataclass(frozen=True, slots=True)
class Piece:
    """A region as a map draws it: the region (``tier``, ``index``) whole, or only some of
    its country's states (``states``: indexes into the state tier), or only what's inside
    (or outside, when ``in_scope`` is false) latitude and longitude ``boxes``. A piece out of
    scope is drawn with no count and can't be chosen."""

    tier: str
    index: int
    code: str
    group: str
    states: tuple[int, ...] = ()
    boxes: tuple[clip.LatLonBox, ...] = ()
    in_scope: bool = True
    #: A state out of scope on the county map, in place of its counties
    collapsed: bool = False


def country_of(code: str) -> str:
    """A region code's country ("US-CA-037": "US")."""
    return code.split("-", 1)[0]


def state_of(code: str) -> str:
    """A region code's state ("US-CA-037": "US-CA"; "GB-ENG-KEN": "GB-ENG")."""
    return "-".join(code.split("-")[:2])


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
        """Each of ``regions(tier)``'s outlines at ``level`` (``pipit_taxonomy.maps.outlines``)."""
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

    def scope_countries(self, kind: str, included: frozenset[str]) -> list[Piece]:
        """The countries a scope's region codes are in, whole, for the state and county maps
        (``scopedCountryOutlineCodes``). By county, a region drawn as a country (the Azores) is
        itself and not its country, as the view fits it (``ticks_extent``)."""
        countries = self.regions("country")
        own = {region.code for region in countries} if kind == "COUNTY" else set()
        codes = {code if code in own else country_of(code) for code in included}
        return [Piece("country", i, region.code, region.code)
                for i, region in enumerate(countries) if region.code in codes]  # fmt: skip

    def scoped_ticks_drawn(self, kind: str, included: frozenset[str]) -> list[Piece]:
        """What the total ticks map draws by state or county for a scope's region codes
        (``rebuildRegionCache`` and ``statusFor``): the regions of ``ticks_drawn``, those of
        countries outside the scope out of it. By county, a state outside the scope of a
        country in it is drawn as one outline.

        Scythebill, with a whole country and part of another in scope (the US and England),
        draws all the whole one's states as one outline each; here it keeps its counties."""
        countries = {piece.code for piece in self.scope_countries(kind, included)}
        states = {state_of(code) for code in included}
        index_of = {(tier, region.code): i for tier in ("state", "uk")
                 for i, region in enumerate(self.regions(tier))}  # fmt: skip
        found: dict[tuple[str, int], Piece] = {}
        for tier, index in self.ticks_drawn(kind):
            code = self.regions(tier)[index].code
            country, state = country_of(code), state_of(code)
            in_scope = code in countries or country in countries
            piece = Piece(tier, index, code, code, in_scope=in_scope)
            if (kind == "COUNTY" and tier != "country" and in_scope
                    and country not in included and state not in states):  # fmt: skip
                parent = "uk" if country == "GB" else "state"
                piece = Piece(parent, index_of[parent, state], state, state, in_scope=False,
                              collapsed=True)  # fmt: skip
            found.setdefault((piece.tier, piece.index), piece)
        return list(found.values())

    def ticks_extent(self, kind: str, included: frozenset[str]) -> clip.WorldBox | None:
        """What the total ticks map's view fits for ``kind`` and a scope's region codes
        (``scopedEnvelope``); None if the map draws none of them.

        - By country, and by state: each country in scope or with a state in scope, whole.
        - By county: each state in scope. A country in scope as a whole is fitted itself:
          Scythebill leaves the view where it was."""
        if kind == "COUNTY":
            pieces = self._states_or_countries(included)
        else:
            # "BQ-BO" (Bonaire) isn't part of "BQ" on the country map (``hasRegionCodeFor``)
            parts = included if kind == "STATE" else included - {"BQ-BO"}
            countries = {code.split("-", 1)[0] for code in parts}
            if kind != "STATE":
                countries |= included  # regions drawn as countries (the Azores)
            pieces = [Piece("country", i, region.code, region.code)
                      for i, region in enumerate(self.regions("country"))
                      if region.code in countries]  # fmt: skip
        boxes = (self.pieces_extent([piece]) for piece in pieces)
        return clip.union_extent(box for box in boxes if box is not None)

    def _states_or_countries(self, included: frozenset[str]) -> list[Piece]:
        """The state each code is or is in (one of the UK's four for a UK county), whole, or
        else the region drawn as a country (the Azores), or its country."""
        indexes = {(tier, region.code): i for tier in ("country", "state", "uk")
                   for i, region in enumerate(self.regions(tier))}  # fmt: skip
        found = {}
        for code in included:
            country, state = country_of(code), state_of(code)
            for area in (("uk" if country == "GB" else "state", state), ("country", code),
                         ("country", country)):  # fmt: skip
                if area in indexes:
                    found[area] = indexes[area]
                    break
        return [Piece(tier, i, code, code) for (tier, code), i in sorted(found.items())]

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

    def scoped_pieces(self, included: frozenset[str], bounds: ClipBounds) -> list[Piece]:
        """The world map's countries for a query scope: a country partly in scope by its
        states is split into the states in scope and the rest (``partialCountryGeometry``),
        else one cut by the scope's boxes is split along them (``clippedCountryGeometry``),
        else it's whole. Promoted regions (a state that's also drawn as a country, such as
        Réunion) are left out of their country's states."""
        countries = self.regions("country")
        promoted = {region.code for region in countries}
        states: dict[str, list[int]] = {}
        for i, region in enumerate(self.regions("state")):
            if region.parent is not None and region.code not in promoted:
                states.setdefault(region.parent, []).append(i)
        found: list[Piece] = []
        for i, country in enumerate(countries):
            code = country.code
            inside = [j for j in states.get(code, []) if self.regions("state")[j].code in included]
            outside = [j for j in states.get(code, []) if j not in inside]
            if code not in included and inside and outside:
                found.append(Piece("country", i, code, code, states=tuple(inside)))
                found.append(Piece("country", i, code, code, states=tuple(outside),
                                   in_scope=False))  # fmt: skip
            elif boxes := tuple(bounds.get(code, ())):
                found.append(Piece("country", i, code, code, boxes=boxes))
                found.append(Piece("country", i, code, code, boxes=tuple(clip.complement(boxes)),
                                   in_scope=False))  # fmt: skip
            else:
                found.append(Piece("country", i, code, code))
        return found

    def piece_extent(self, piece: Piece) -> tuple[float, float, float, float]:
        """A piece's bounding box: its states', or its region's cut to its boxes'."""
        if piece.states:
            boxes = [self.regions("state")[j].extent for j in piece.states]
        else:
            boxes = [self.regions(piece.tier)[piece.index].extent]
        min_x, min_y = min(b[0] for b in boxes), min(b[1] for b in boxes)
        max_x, max_y = max(b[2] for b in boxes), max(b[3] for b in boxes)
        if piece.boxes:
            cut = [clip.world_box(box) for box in piece.boxes]
            min_x = max(min_x, min(b[0] for b in cut))
            min_y = max(min_y, min(b[1] for b in cut))
            max_x = min(max_x, max(b[2] for b in cut))
            max_y = min(max_y, max(b[3] for b in cut))
        return min_x, min_y, max_x, max_y

    def pieces_extent(self, pieces: Sequence[Piece]) -> clip.WorldBox | None:
        """The bounding box of the pieces drawn as one shape, read across the antimeridian
        when they span it (``maybeDateLineSafeEnvelope``: the US with the Aleutians runs from
        them east to Maine, not round the world); None for no pieces."""
        if not pieces:
            return None
        boxes = [self.piece_extent(piece) for piece in pieces]
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes),
               max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip
        if box[2] - box[0] <= WORLD / 2:
            return box
        wrapped = clip.wrapped_extent(self.piece_outlines(pieces, outlines.LEVELS[0]))
        return box if wrapped is None else (wrapped[0], box[1], wrapped[2], box[3])

    def piece_outlines(self, pieces: Sequence[Piece], level: int) -> list[bytes]:
        """The pieces' outlines at ``level``, in order."""
        found = []
        for piece in pieces:
            if piece.states:
                state_outlines = self.outlines("state", level)
                found.append(clip.join(state_outlines[j] for j in piece.states))
            elif piece.boxes:
                found.append(clip.clip(self.outlines(piece.tier, level)[piece.index], piece.boxes))
            else:
                found.append(self.outlines(piece.tier, level)[piece.index])
        return found
