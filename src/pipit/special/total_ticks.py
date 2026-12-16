"""Total ticks: each species counted once in every country (or state, or county) it was seen
in, summed.

Ported from Scythebill ``ui/.../panels/reports/TotalTicksProcessor.java``. Counting with
offshore regions as countries of their own (``COUNTRY_OFFSHORE_SEPARATE``) needs the map's
country codes: a region the map draws as a country counts as one.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pipit.domain.java_hash import hashmap_order, string_hash
from pipit.domain.locations import BUILT_IN_PREFIX, PREDEFINED_PREFIX
from pipit.query.engine import EngineContext, StoredQuery, run_query
from pipit.query.model import QSighting, QueryList
from pipit_taxonomy.taxa.model import TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxonType

#: (key, label) of the kinds of place counted.
TYPES = (("COUNTRY", "Country"),
         ("COUNTRY_OFFSHORE_SEPARATE", "Country (offshore regions separate)"),
         ("STATE", "State/Province"), ("COUNTY", "County"))  # fmt: skip
#: The kinds counted by country (on the map's country tier).
COUNTRY_KINDS = ("COUNTRY", "COUNTRY_OFFSHORE_SEPARATE")

_STATE_TO_COUNTRY = {"EC-W": "EC", "PM": "FR", "CO-SAP": "CO"}
_COUNTRY_TO_STATE = {"AU-TAS-Macquarie": "AU-TAS", "CL-VS-JuanFernandez": "CL-VS",
                     "CL-VS-Easter": "CL-VS", "YE-HD-SOC": "YE-HD",
                     "ZA-WC-EdwardMarion": "ZA-WC"}  # fmt: skip
_PSEUDO_COUNTRY_TO_COUNTRY = {
    "AX": "FI", "AC": "AU", "CS": "AU", "CC": "AU", "CX": "AU",
    "NF": "AU", "HM": "AU", "BV": "NO", "SJ": "NO", "UM": "US",
}  # fmt: skip


#: ``ArrayListMultimap.create()``'s map: a ``HashMap`` of the default capacity (the oracle
#: cases show its 16 buckets, not the 32 of ``newHashMapWithExpectedSize(12)``).
_HASHMAP_CAPACITY = 16


@dataclass(frozen=True, slots=True)
class Bucket:
    """A place species are counted in: one of the list's, or a built-in one known only by
    its code (Scythebill creates it when counting)."""

    key: str  # the place's code, or its ID when it has none
    xml_id: str | None
    coded: bool = True  # whether ``key`` is a code (only coded places are on the map)

    @property
    def java_id(self) -> str:
        """Its ID in Scythebill: a place it creates takes "_scyco_<code>" (``createId``)."""
        if self.xml_id is not None:
            return self.xml_id
        return f"{BUILT_IN_PREFIX}{PREDEFINED_PREFIX}{BUILT_IN_PREFIX}{self.key}"


def combined_country_code(code: str) -> str:
    """``combinedCountryCode``: a state's or pseudo-country's country (Galápagos: Ecuador,
    Åland: Finland)."""
    code = _STATE_TO_COUNTRY.get(code, code)
    country = code.split("-", 1)[0] if code.find("-") > 0 else code
    return _PSEUDO_COUNTRY_TO_COUNTRY.get(country, country)


class _Places:
    def __init__(self, query_list: QueryList) -> None:
        self.query_list = query_list
        self.by_code: dict[str, str] = {}
        for xml_id, place in query_list.places.items():
            if place.code is not None:
                self.by_code.setdefault(place.code, xml_id)

    def ancestor_of_type(self, xml_id: str, place_type: str) -> str | None:
        current: str | None = xml_id
        while current is not None:
            place = self.query_list.places.get(current)
            if place is None:
                return None
            if place.type == place_type:
                return current
            current = place.parent
        return None

    def code(self, xml_id: str) -> str | None:
        place = self.query_list.places.get(xml_id)
        return None if place is None else place.code

    def bucket(self, xml_id: str) -> Bucket:
        code = self.code(xml_id)
        return Bucket(code or xml_id, xml_id, coded=code is not None)

    def by_code_bucket(self, code: str) -> Bucket:
        xml_id = self.by_code.get(code)
        return Bucket(code, xml_id)


def _bucket(places: _Places, kind: str, xml_id: str,
            world_codes: frozenset[str] = frozenset()) -> Bucket | None:  # fmt: skip
    """``bucketLocation``, then for countries the combined country's place (with offshore
    regions separate, the place with the bucket's own code: ``world_codes`` are the codes the
    map draws as countries)."""
    if kind == "COUNTRY_OFFSHORE_SEPARATE":
        current: str | None = xml_id
        while current is not None:
            place = places.query_list.places.get(current)
            if place is None:
                break
            if place.code is not None and place.code in world_codes:
                return places.by_code_bucket(place.code)
            current = place.parent
        found, _ebird = _country_bucket(places, xml_id)
        if found is not None and found.coded and found.key in places.by_code:
            return places.by_code_bucket(found.key)
        return found
    if kind == "COUNTY":
        county = places.ancestor_of_type(xml_id, "county")
        return None if county is None else places.bucket(county)
    if kind == "STATE":
        state = places.ancestor_of_type(xml_id, "state")
        if state is not None:
            return places.bucket(state)
        country = places.ancestor_of_type(xml_id, "country")
        if country is None:
            return None
        country_code = places.code(country)
        state_code = _COUNTRY_TO_STATE.get(country_code or "")
        if state_code is not None:
            return places.by_code_bucket(state_code)
        if country_code is not None and country_code.find("-") > 0:
            return places.bucket(country)
        return None
    found, ebird_code = _country_bucket(places, xml_id)
    if found is not None and ebird_code is not None:
        # The country by its combined code (one United States, not one per region), if the
        # list has it.
        combined = combined_country_code(ebird_code)
        if combined in places.by_code:
            return places.by_code_bucket(combined)
    return found


def _country_bucket(places: _Places, xml_id: str) -> tuple[Bucket | None, str | None]:
    """``COUNTRY.bucketLocation``, and the bucket's eBird code as stored."""
    country = places.ancestor_of_type(xml_id, "country")
    found: Bucket | None = None
    ebird_code: str | None = None
    if country is not None:
        found = places.bucket(country)
        place = places.query_list.places[country]
        ebird_code = place.ebird_code
    else:
        state = places.ancestor_of_type(xml_id, "state")
        state_code = None if state is None else places.code(state)
        country_code = _STATE_TO_COUNTRY.get(state_code or "")
        if country_code is None:
            return None, None
        found = places.by_code_bucket(country_code)
        ebird_code = country_code
    return found, ebird_code


@dataclass(slots=True)
class Ticks:
    """``computeTotalTicks``'s multimap: each species (by ID, in the order first counted) with
    the places it was seen in, and the places in the order first counted."""

    species: dict[str, dict[Bucket, None]] = field(default_factory=dict)
    places: dict[Bucket, None] = field(default_factory=dict)
    #: Each sighting counted, with its species and place (for the species browser)
    sightings: list[tuple[QSighting, str, Bucket]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(len(places) for places in self.species.values())

    def by_place(self) -> list[tuple[Bucket, list[str]]]:
        """``TotalTicksPanel.showQueryResults``: each place with its species, most species
        first. Scythebill inverts the multimap into an ``ArrayListMultimap`` (a ``HashMap`` of
        location IDs, in places' first-counted order) and sorts it stably, so ties keep that
        map's order."""
        found: dict[Bucket, list[str]] = {place: [] for place in self.places}
        for species, places in self.species.items():
            for place in places:
                found[place].append(species)
        keys = list(found)
        ordered = hashmap_order(keys, [string_hash(b.java_id) for b in keys], _HASHMAP_CAPACITY)
        ordered.sort(key=lambda place: -len(found[place]))
        return [(place, found[place]) for place in ordered]


def total_ticks(context: EngineContext, query: StoredQuery, kind: str,
                world_codes: frozenset[str] = frozenset()) -> Ticks:  # fmt: skip
    """``computeTotalTicks`` for ``kind`` (a key of ``TYPES``). ``context`` is at species
    depth; ``world_codes``, for ``COUNTRY_OFFSHORE_SEPARATE``, the codes the map draws as
    countries."""
    results = run_query(query, context, include_families=False, only_countable=True)
    places = _Places(context.query_list)
    resolver = context.resolve
    found = Ticks()
    buckets: dict[str, Bucket | None] = {}
    for sighting in results.all_sightings():
        if sighting.location_xml_id is None:
            continue
        if sighting.location_xml_id not in buckets:
            buckets[sighting.location_xml_id] = _bucket(
                places, kind, sighting.location_xml_id, world_codes
            )
        bucket = buckets[sighting.location_xml_id]
        if bucket is None:
            continue
        resolved = resolver.sighting(sighting)
        if resolved is None:
            continue
        species = resolved.parent_of_at_least_type(TaxonType.SPECIES)
        if species.type in (SightingTaxonType.SP, SightingTaxonType.HYBRID):
            continue
        found.species.setdefault(species.ids[0], {})[bucket] = None
        found.places[bucket] = None
        found.sightings.append((sighting, species.ids[0], bucket))
    return found
