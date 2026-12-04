"""What entry needs to know about an open list: its places (and built-in places not yet in
it), the checklist for a place, and which species are already on the life list."""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from pipit.bsxm.writer import checklist_entries
from pipit.datapack.pack import DataPack
from pipit.domain.locations import (
    PredefinedLocation,
    PredefinedLocations,
    is_built_in,
    location_code,
)
from pipit.domain.report import Location
from pipit.ebird.hotspots import Placement, innermost
from pipit.entry.session import LocationChoice, LocationKind
from pipit.search.indexer import Indexer, bits_of
from pipit.storage.repository import load_locations
from pipit.taxa.mapped import MappedTaxonomy
from pipit.taxa.model import Taxon, Taxonomy, TaxonType
from pipit.taxa.sighting_taxon import SightingTaxon, SightingTaxonType


def location_label(location: Location) -> str:
    """ "Point Reyes · Marin, California, United States" (up to three ancestors)."""
    ancestors: list[str] = []
    parent = location.parent
    while parent is not None and len(ancestors) < 3:
        if parent.type != "region":
            ancestors.append(parent.name)
        parent = parent.parent
    return location.name + (f" · {', '.join(ancestors)}" if ancestors else "")


@dataclass(frozen=True, slots=True)
class _Place:
    choice: LocationChoice
    location: Location | None  # existing ones
    uses: int


#: An extended taxon's checklist status suffix -> the status as the pack stores it.
_SUFFIX_STATUS = {"": "", "E": "endemic", "I": "introduced", "EX": "extinct", "R": "rarity",
                  "RI": "rarity-from-introduced", "P": "provisional", "ES": "escaped"}  # fmt: skip


class ListContext:
    def __init__(self, connection: sqlite3.Connection, pack: DataPack,
                 predefined: PredefinedLocations) -> None:  # fmt: skip
        self._pack = pack
        self._predefined = predefined
        self._regions = {
            taxonomy_id: set(pack.checklist_regions(taxonomy_id))
            for (taxonomy_id,) in pack.connection.execute("SELECT id FROM taxonomies")
        }
        self._checklists: dict[tuple[str, str], dict[str, str]] = {}
        self._extended: dict[str, dict[str, dict[str, str]]] = {}
        self.reload(connection)

    def reload(self, connection: sqlite3.Connection) -> None:
        """Re-read the list (after saving): places, uses and recorded taxa."""
        self.roots = load_locations(connection)
        self.locations: dict[str, Location] = {}
        stack = list(self.roots)
        while stack:
            location = stack.pop()
            self.locations[location.id] = location
            stack.extend(location.children)
        uses = Counter(
            dict(connection.execute(
                "SELECT location_xml_id, count(*) FROM sightings GROUP BY location_xml_id"
            ).fetchall())
        )  # fmt: skip
        codes = {location_code(location) for location in self.locations.values()}
        places: list[_Place] = []
        for location in self.locations.values():
            if location.restored:
                continue
            choice = LocationChoice(LocationKind.EXISTING, location.name,
                                    location_label(location), xml_id=location.id)  # fmt: skip
            places.append(_Place(choice, location, uses.get(location.id, 0)))
            if is_built_in(location):
                for predefined in self._predefined.children(location):
                    if predefined.code in codes:
                        continue
                    label = location_label(Location("", predefined.name, None, parent=location))
                    choice = LocationChoice(
                        LocationKind.PREDEFINED, predefined.name, label,
                        parent_xml_id=location.id, type=predefined.type, code=predefined.code,
                    )  # fmt: skip
                    places.append(_Place(choice, None, -1))
        places.sort(key=lambda place: (-place.uses, place.choice.label.lower()))
        self._places = places
        self._names = {place.choice.name.casefold() for place in places}
        indexer = Indexer()
        for place in places:
            indexer.add(place.choice.name)
        self._place_index = indexer.freeze()
        # (taxonomy, taxon) -> who saw it ("" for a sighting without observers)
        self._recorded: dict[tuple[str, str], set[str]] = {}
        for taxonomy_id, taxon_id, user_id in connection.execute(
            "SELECT DISTINCT s.taxonomy_id, s.taxon_id, coalesce(u.user_xml_id, '') "
            "FROM sightings AS s LEFT JOIN sighting_users AS u ON u.sighting_id = s.id "
            "WHERE s.taxon_id IS NOT NULL"
        ):
            self._recorded.setdefault((taxonomy_id, taxon_id), set()).add(user_id)
        self._seen: dict[tuple[str, frozenset[str]], frozenset[str]] = {}
        self._extended = {}

    # ------------------------------------------------------------ places

    def find_places(self, query: str, limit: int = 12) -> list[LocationChoice]:
        """Places whose names match (word prefixes), most-used first, built-in places after
        the list's own."""
        if not query.strip():
            return [place.choice for place in self._places[:limit] if place.uses > 0]
        hits = sorted(bits_of(self._place_index.find(query)))
        return [self._places[i].choice for i in hits[:limit]]

    def has_place_named(self, name: str) -> bool:
        """Whether a place (the list's own or built-in) has exactly this name, case aside."""
        return name.strip().casefold() in self._names

    def location(self, xml_id: str) -> Location | None:
        return self.locations.get(xml_id)

    @property
    def predefined(self) -> PredefinedLocations:
        return self._predefined

    def by_code(self, code: str) -> Location | None:
        """The list's location with this eBird code (``LocationSet.getLocationByCode``)."""
        return next((loc for loc in self.locations.values() if location_code(loc) == code), None)

    def placement_of(self, choice: LocationChoice) -> Placement | None:
        """Where a new location (``LocationKind.NEW``) goes, as a ``Placement``."""
        if choice.kind is not LocationKind.NEW:
            return None
        created: list[PredefinedLocation] = []
        inside = choice.inside
        parent_xml_id = choice.parent_xml_id
        while inside is not None:  # built-in locations to create first, outermost last
            if inside.kind is not LocationKind.PREDEFINED or inside.code is None:
                return None
            created.append(PredefinedLocation(inside.name, inside.code, inside.type or "state"))
            parent_xml_id = inside.parent_xml_id
            inside = inside.inside
        parent = None if parent_xml_id is None else self.locations.get(parent_xml_id)
        return None if parent is None else Placement(parent, tuple(reversed(created)))

    def new_choice(
        self,
        placement: Placement,
        name: str,
        *,
        latitude: str | None = None,
        longitude: str | None = None,
        hotspot: str | None = None,
    ) -> LocationChoice:
        """A new location called ``name`` placed by ``placement``."""
        inside: LocationChoice | None = None
        container = placement.parent
        for created in placement.create:
            label = location_label(Location("", created.name, None, parent=container))
            inside = LocationChoice(
                LocationKind.PREDEFINED, created.name, label, parent_xml_id=placement.parent.id,
                type=created.type, code=created.code, inside=inside,
            )  # fmt: skip
            container = Location("", created.name, created.type, parent=container)
        label = location_label(Location("", name, None, parent=innermost(placement))) + " (new)"
        return LocationChoice(
            LocationKind.NEW, name, label, parent_xml_id=placement.parent.id, latitude=latitude,
            longitude=longitude, hotspot=hotspot, inside=inside,
        )  # fmt: skip

    # ------------------------------------------------------------ checklists

    def checklist_for(
        self, choice: LocationChoice | None, taxonomy_id: str, extended: Taxonomy | None = None
    ) -> dict[str, str] | None:
        """The built-in checklist of the nearest enclosing region that has one. With
        ``extended`` (one of the list's own taxonomies), its checklists, from each taxon's
        codes (``ExtendedTaxonomyChecklists``)."""
        if choice is None:
            return None
        codes: list[str] = []
        for built_in in (choice, choice.inside):
            if built_in is not None and built_in.kind is LocationKind.PREDEFINED and built_in.code:
                codes.append(built_in.code)
        start = self.locations.get(choice.xml_id or choice.parent_xml_id or "")
        while start is not None:
            code = location_code(start)
            if code:
                codes.append(code)
            start = start.parent
        if extended is not None:
            by_code = self._extended_checklists(extended)
            return next((by_code[code] for code in codes if code in by_code), None)
        regions = self._regions.get(taxonomy_id, set())
        for code in codes:
            if code in regions:
                key = (taxonomy_id, code)
                if key not in self._checklists:
                    self._checklists[key] = {
                        row.taxon_id: row.status for row in self._pack.checklist(taxonomy_id, code)
                    }
                return self._checklists[key]
        return None

    def _extended_checklists(self, taxonomy: Taxonomy) -> dict[str, dict[str, str]]:
        found = self._extended.get(taxonomy.id)
        if found is None:
            found = {}
            for taxon in taxonomy.walk():
                for code, suffix in checklist_entries(taxon).items():
                    found.setdefault(code, {})[taxon.id] = _SUFFIX_STATUS[suffix]
            self._extended[taxonomy.id] = found
        return found

    # ------------------------------------------------------------ life list

    def seen_species(self, display: Taxonomy, observers: Iterable[str] = ()) -> frozenset[str]:
        """Species of ``display`` with at least one sighting (any status). With
        ``observers`` (Who), only sightings at least one of them saw count, as Scythebill's
        species list scans them (``SightingPredicates.includesAnyOfUsers``)."""
        who = frozenset(observers)
        key = (display.id, who)
        if key in self._seen:
            return self._seen[key]
        species: set[str] = set()
        # the birds' (base) sightings, or those of the list's own taxonomy ``display`` is
        wanted = (
            None
            if display.id in self._regions or isinstance(display, MappedTaxonomy)
            else display.id
        )
        for (taxonomy_id, taxon_id), seen_by in self._recorded.items():
            if taxonomy_id != wanted or (who and who.isdisjoint(seen_by)):
                continue
            for taxon in _resolve(display, taxon_id):
                current: Taxon | None = taxon
                while current is not None and current.type is not TaxonType.SPECIES:
                    current = current.parent
                if current is not None:
                    species.add(current.id)
        self._seen[key] = frozenset(species)
        return self._seen[key]


def _resolve(display: Taxonomy, base_id: str) -> list[Taxon]:
    if isinstance(display, MappedTaxonomy):
        resolved = display.resolve_into(SightingTaxon.single(base_id))
        if resolved is None or resolved.type is not SightingTaxonType.SINGLE:
            return []
        return [resolved.taxon]
    taxon = display.get(base_id)
    return [taxon] if taxon is not None else []
