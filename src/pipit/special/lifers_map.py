"""The lifers map: species (or families) you could still add, by country and state, from the
built-in checklists. Ported from Scythebill ``ui/.../panels/reports/LifersMapComputation.java``
(``computeInternal``, ``forSingleTaxon``, ``bucketTaxon``, ``resolveScopeCodes``,
``resolveRenderableRegionCodes`` and ``LifersMapResult``), with ``MultiRegionCountryStates`` and
``StateGroupChecklists``.

A species is a potential lifer when the query hasn't recorded it (countably, at the map's
level), it isn't undescribed (unless the preferences count those), the query's family and IUCN
rows accept it, and a built-in checklist gives it an allowed status. Each checklist code it's
on is bucketed under the map region it's drawn as.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from pipit.domain.locations import PredefinedLocations
from pipit.query.checklists import (
    AGGREGATE_CHECKLIST_MEMBERS,
    MULTI_REGION_COUNTRIES,
    STATE_GROUP_CHECKLISTS,
    STATUS_ORDER,
    Checklists,
)
from pipit.query.engine import CountingPreferences, EngineContext, StoredQuery, run_query
from pipit.query.fields_place_time import LocationValue
from pipit.special.family import TaxonPredicate
from pipit.special.ticks_map import MapTiers
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType, parent_of_type
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxonType

#: ``Checklist.STATUS_PRIORITY``: when one taxon has two statuses, the higher wins.
STATUS_PRIORITY = {"EXTINCT": 0, "ESCAPED": 1, "RARITY_FROM_INTRODUCED": 2,
                   "PROVISIONALLY_INTRODUCED": 3,
                   "INTRODUCED": 4, "RARITY": 5, "NATIVE": 6, "ENDEMIC": 7}  # fmt: skip
#: ``LifersMapResult.DETACHED_STATES``: a state whose checklist isn't part of its country's.
DETACHED_STATES = {"US": ("US-HI",)}
#: ``NOT_NESTED_UNDER_HYPHEN_PREFIX``: Bonaire looks like a part of "BQ", but isn't.
_NOT_NESTED = frozenset({"BQ-BO"})
#: ``SyntheticLocation.excludedChecklistCodes``: the ABA region without Hawaii.
EXCLUDED_CODES = {"***abawh***": frozenset({"US-HI"})}
#: ``SyntheticLocationExtensions.mapBoundaryClipBounds``: the countries the Western
#: Palearctic's edge cuts across by latitude or longitude, and the boxes (min latitude, max
#: latitude, min longitude, max longitude) of their part in it.
WESTERN_PALEARCTIC_CLIP_BOUNDS: dict[str, tuple[tuple[float, float, float, float], ...]] = {
    "MR": ((20.0, 90.0, -180.0, 180.0),),  # Mauritania
    "ML": ((20.0, 90.0, -180.0, 180.0),),  # Mali
    "NE": ((20.0, 90.0, -180.0, 180.0),),  # Niger
    "TD": ((20.0, 90.0, -180.0, 180.0), (18.0, 20.0, 16.0, 20.0)),  # Chad
    "SA": ((27.0, 90.0, -180.0, 180.0),),  # Saudi Arabia
    "KZ": ((-90.0, 90.0, -180.0, 51.0),),  # Kazakhstan
}
CLIP_BOUNDS = {"***wepale***": WESTERN_PALEARCTIC_CLIP_BOUNDS}


def combine(first: str, second: str) -> str:
    """``Checklist.combine``."""
    return first if STATUS_PRIORITY[first] >= STATUS_PRIORITY[second] else second


def allowed_statuses(preferences: CountingPreferences, hide_rarities: bool,
                     endemics_only: bool) -> tuple[str, ...]:  # fmt: skip
    """``allowedStatuses``, in ``Checklist.Status`` order."""
    if endemics_only:
        return ("ENDEMIC",)
    allowed = {"ENDEMIC", "NATIVE"}
    if preferences.count_introduced:
        allowed.add("INTRODUCED")
    # ``isProvisionalCountable``: provisional species count when introduced ones do
    if preferences.count_introduced and preferences.count_provisional:
        allowed.add("PROVISIONALLY_INTRODUCED")
    if not hide_rarities:
        allowed.add("RARITY")
        if preferences.count_introduced:
            allowed.add("RARITY_FROM_INTRODUCED")
    return tuple(status for status in STATUS_ORDER if status in allowed)


@dataclass(frozen=True, slots=True)
class ScopeCodes:
    """``ScopeCodes``: the checklist codes of the query's places, and codes left out."""

    included: frozenset[str]
    excluded: frozenset[str]
    #: ``clipBounds``: countries drawn only in part, by latitude and longitude boxes
    clip: dict[str, tuple[tuple[float, float, float, float], ...]] = field(default_factory=dict)

    def contains(self, code: str) -> bool:
        """``inScope``: the code itself, or its country's code."""
        if code in self.excluded:
            return False
        if code in self.included:
            return True
        if code in _NOT_NESTED:
            return False
        hyphen = code.find("-")
        return hyphen > 0 and code[:hyphen] in self.included


class MapCodes:
    """What the map can draw, from its regions (``MapBoundaries``) and the list's places
    (``MultiRegionCountryStates``)."""

    def __init__(self, tiers: MapTiers, halves: dict[str, list[str]]) -> None:
        self.tiers = tiers
        self.halves = halves  # "ID-Asia" -> its states' codes
        self._renderable: dict[str, frozenset[str]] = {}

    def renderable(self, prefix: str) -> frozenset[str]:
        """``renderableCodesForCountryPrefix``: a country's states, the UK's four countries,
        groups of states with one checklist, and map countries under the country's code (the
        Canary Islands, the Azores)."""
        if prefix not in self._renderable:
            codes = set(self.tiers.states.get(prefix, []))
            if prefix == "GB":
                codes.update(self.tiers.uk)
            codes.update(group for group in STATE_GROUP_CHECKLISTS
                         if group.startswith(prefix + "-"))  # fmt: skip
            codes.update(code for code in self.tiers.countries if code.startswith(prefix + "-"))
            self._renderable[prefix] = frozenset(codes)
        return self._renderable[prefix]

    def resolve(self, code: str) -> list[str]:
        """``resolveRenderableRegionCodes``: the map regions a checklist code is drawn as."""
        if code == "BQ":
            return ["BQ", "SX"]  # Sint Maarten shares the Caribbean Netherlands' checklist
        if code == "UM-71":
            return ["US-HI"]  # Midway has no shape of its own
        hyphen = code.find("-")
        if hyphen < 0:
            return [code]
        known = self.renderable(code[:hyphen])
        half = [state for state in self.halves.get(code, ()) if state in known]
        if half:
            return half
        return [code if code in known else code[:hyphen]]

    def with_uk_counties(self, included: frozenset[str]) -> frozenset[str]:
        """A scope's codes for drawing the UK: its checklists are for its four countries
        ("GB-ENG"), but its states on the map are counties ("GB-ENG-LND"), so each of the four
        covers its counties too. Scythebill doesn't match them up (``partialCountryGeometry``),
        and draws nearly all of the UK as out of scope."""
        fours = tuple(f"{code}-" for code in included.intersection(self.tiers.uk))
        return included.union(county for county in self.tiers.states.get("GB", ())
                              if county.startswith(fours))  # fmt: skip

    def is_redundant_half(self, code: str, codes: Iterable[str]) -> bool:
        """``isRedundantMultiRegionAggregate``: the taxon also has a code for one of the
        half's states, so the half isn't spread over all of them."""
        states = set(self.halves.get(code, ()))
        return any(other in states for other in codes)


def multi_region_halves(checklists: Checklists,
                        predefined: PredefinedLocations) -> dict[str, list[str]]:  # fmt: skip
    """``MultiRegionCountryStates``: for Russia's and Indonesia's halves ("RU-Europe"), the
    codes of the built-in states Scythebill puts below that country in that region."""
    found: dict[str, list[str]] = {}
    for place in checklists.places():
        if place.code not in MULTI_REGION_COUNTRIES or place.type != "country":
            continue
        region = checklists.ancestor(place.parent, "region")
        if region is None:
            continue
        ancestor = checklists.first_built_in_name(place.parent)
        states = [state.code for state in predefined.country_children(place.name, ancestor)]
        if states:
            half = found.setdefault(f"{place.code}-{region.name}", [])
            half.extend(code for code in states if code not in half)
    return found


def query_locations(query: StoredQuery) -> list[str | None]:
    """``QueryPanel.getLocations``: every location row's place, once each, whatever the row
    does with it ("never" too); None for a row without one."""
    return list(dict.fromkeys(value.location_id for value, _operation in query.fields
                              if isinstance(value, LocationValue)))  # fmt: skip


def location_codes(xml_id: str, checklists: Checklists) -> list[str]:
    """A location's checklist codes: a synthetic region's union, the location's own, or else
    those of the countries in it."""
    if checklists.is_synthetic_id(xml_id):
        return checklists.synthetic_union(xml_id)
    place = checklists.place(xml_id)
    if place is None:
        return []
    return checklists.checklist_codes(place) or checklists.gather_country_codes(xml_id)


def scope_codes(query: StoredQuery, checklists: Checklists, codes: MapCodes) -> ScopeCodes | None:
    """``resolveScopeCodes`` over ``QueryPanel.getLocations``: every location row's place (a
    row without one, or no rows, is the whole world: None)."""
    places = query_locations(query)
    if not places or None in places:
        return None
    included: set[str] = set()
    excluded: set[str] = set()
    clip: dict[str, tuple[tuple[float, float, float, float], ...]] = {}
    for xml_id in places:
        assert xml_id is not None
        included.update(location_codes(xml_id, checklists))
        excluded.update(EXCLUDED_CODES.get(xml_id, ()))
        clip.update(CLIP_BOUNDS.get(xml_id, {}))
    expanded = set(included)
    for code in included:
        expanded.update(codes.halves.get(code, ()))
    return ScopeCodes(frozenset(expanded), frozenset(excluded), clip)


@dataclass(slots=True)
class LifersMap:
    """``LifersMapResult``: each region's potential lifers (taxon ID -> status)."""

    taxon_type: TaxonType
    by_region: dict[str, dict[str, str]] = field(default_factory=dict)
    renderable: MapCodes | None = None
    _countries: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def total(self) -> int:
        """``totalDistinctTaxa``."""
        found: set[str] = set()
        for taxa in self.by_region.values():
            found.update(taxa)
        return len(found)

    def for_region(self, code: str) -> dict[str, str]:
        """``statusForRegion``: the taxa bucketed under exactly this code."""
        return self.by_region.get(code, {})

    def for_country(self, code: str) -> dict[str, str]:
        """``statusForCountry``: the code's own taxa, with those of Hawaii (for the US), of a
        country's member checklists (the UK's four, St Helena's three) and of Russia's and
        Indonesia's halves. Other states' checklists stay apart."""
        if code not in self._countries:
            union = dict(self.for_region(code))
            for other in (*DETACHED_STATES.get(code, ()),
                          *AGGREGATE_CHECKLIST_MEMBERS.get(code, ())):  # fmt: skip
                _merge(union, self.for_region(other))
            if code in MULTI_REGION_COUNTRIES and self.renderable is not None:
                known = self.renderable.renderable(code)
                for region, taxa in self.by_region.items():
                    if region.startswith(code + "-") and region not in known:
                        _merge(union, taxa)
            self._countries[code] = union
        return self._countries[code]

    def count(self, code: str) -> int:
        """``countFor``: what the map shows for a region."""
        return len(self.for_country(code))


def _merge(union: dict[str, str], other: dict[str, str]) -> None:
    for taxon_id, status in other.items():
        union[taxon_id] = combine(union[taxon_id], status) if taxon_id in union else status


def lifers_map(context: EngineContext, checklists: Checklists, query: StoredQuery,
               eligible: TaxonPredicate, codes: MapCodes, *, hide_rarities: bool = True,
               endemics_only: bool = False,
               preferences: CountingPreferences | None = None) -> LifersMap:  # fmt: skip
    """``computeInternal``. ``context``'s depth is the map's level: species, or families.
    ``eligible``: the query's family and IUCN rows (``family.eligibility``)."""
    preferences = preferences or CountingPreferences()
    taxonomy = context.taxonomy
    level = context.depth
    # getCountablePredicate(taxonomy, skipSightingStatus=false, USE_PREFERENCE): the
    # preferences' rule, whatever the query's status and heard-only rows say
    countable = preferences.countable(StoredQuery(()), context.undescribed())
    results = run_query(query, context, preferences, include_families=False, only_countable=True,
                        countable=countable)  # fmt: skip
    recorded = {resolved.taxon.id for resolved in results.taxa
                if resolved.type is SightingTaxonType.SINGLE}  # fmt: skip
    transposed = checklists.transposed(taxonomy)
    statuses = allowed_statuses(preferences, hide_rarities, endemics_only)
    scope = scope_codes(query, checklists, codes)
    found = LifersMap(level, renderable=codes)
    for taxon in taxonomy.walk():
        if taxon.type is not TaxonType.SPECIES:
            continue
        bucket_id = taxon.id if level is TaxonType.SPECIES else parent_of_type(taxon, level).id
        if bucket_id in recorded:
            continue
        if not preferences.count_undescribed and taxon.status == "UN":
            continue
        if not eligible(taxon):
            continue
        by_status = transposed.get(taxon.id)
        if by_status:
            _bucket(
                by_status, bucket_id, statuses, scope=scope, codes=codes, by_region=found.by_region
            )
    return found


def species_range(checklists: Checklists, taxonomy: Taxonomy, taxon_id: str,
                  codes: MapCodes) -> LifersMap:  # fmt: skip
    """``forSingleTaxon``: one species' checklist codes, bucketed as the lifers map buckets
    them, with no scope and every status. Each region has the species or nothing, so its
    ``for_country`` is the species' status there. Endemism is judged by country: a country
    endemic is endemic in every state where it's native. Empty when the taxonomy has no
    checklists (a list's own taxonomy without them)."""
    found = LifersMap(TaxonType.SPECIES, renderable=codes)
    if checklists.has_checklists(taxonomy):
        by_status = checklists.transposed(taxonomy).get(taxon_id)
        if by_status:
            _bucket(by_status, taxon_id, STATUS_ORDER, scope=None, codes=codes,
                    by_region=found.by_region, country_endemics_in_states=True)  # fmt: skip
    return found


def _bucket(by_status: dict[str, list[str]], bucket_id: str, statuses: Sequence[str], *,
            scope: ScopeCodes | None, codes: MapCodes, by_region: dict[str, dict[str, str]],
            country_endemics_in_states: bool = False) -> None:  # fmt: skip
    """``bucketTaxon``. ``country_endemics_in_states``: a state code where the taxon is native
    becomes endemic when the taxon is endemic to the state's country (the range map)."""
    code_status: dict[str, str] = {}
    for status in statuses:
        for code in by_status.get(status, ()):
            known = code_status.get(code)
            code_status[code] = status if known is None else combine(known, status)
    if country_endemics_in_states:
        # only state codes change, and only from native, so the country codes read are stable
        for code, status in code_status.items():
            country, hyphen, _rest = code.partition("-")
            if status == "NATIVE" and hyphen and code_status.get(country) == "ENDEMIC":
                code_status[code] = "ENDEMIC"
    taxon_codes = list(code_status)
    for code in taxon_codes:
        if scope is not None and not scope.contains(code):
            continue
        status = code_status[code]
        if code in codes.halves:
            # Indonesia's and Russia's only country-wide checklists: kept under their own code
            # (the country's total reads them), and spread over their states unless the taxon
            # has a code for one of those states already
            _put(by_region, code, bucket_id, status)
            if codes.is_redundant_half(code, taxon_codes):
                continue
        for region in codes.resolve(code):
            _put(by_region, region, bucket_id, status)


def _put(by_region: dict[str, dict[str, str]], region: str, taxon_id: str, status: str) -> None:
    taxa = by_region.setdefault(region, {})
    taxa[taxon_id] = combine(taxa[taxon_id], status) if taxon_id in taxa else status
