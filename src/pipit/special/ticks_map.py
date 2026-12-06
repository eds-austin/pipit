"""Total ticks on the map: Scythebill's ``TotalTicksMapComputation``. Each map region (by
eBird code) has species counted in it, a real zero, or no data at all; on the country map,
regions counted as part of another country (the Galápagos as Ecuador, Svalbard as Norway) are
drawn as one group with it."""

from __future__ import annotations

from collections.abc import Container, Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum

from pipit.special.total_ticks import COUNTRY_KINDS, Ticks, combined_country_code


class RegionStatus(Enum):
    """``RegionStatus``."""

    HAS_COUNT = "HAS_COUNT"
    ZERO = "ZERO"
    NO_DATA = "NO_DATA"


@dataclass(frozen=True, slots=True)
class MapTiers:
    """The map regions' codes, as ``MapBoundaries`` lists them: countries; each country's
    states; the UK's four countries; US counties."""

    countries: Sequence[str]
    states: dict[str, list[str]]  # by country code
    uk: Sequence[str]
    counties: Sequence[str]

    def states_for_tier(self, country: str) -> list[str]:
        """``statesForTier``: the UK's states are its four countries, not its counties."""
        return list(self.uk) if country == "GB" else self.states.get(country, [])


@dataclass(slots=True)
class TicksMap:
    """``TotalTicksMapResult``."""

    species_by_code: dict[str, set[str]] = field(default_factory=dict)
    seeded: frozenset[str] = frozenset()
    groups: dict[str, str] = field(default_factory=dict)

    def group_code(self, code: str) -> str:
        return self.groups.get(code, code)

    def status(self, code: str) -> RegionStatus:
        group = self.group_code(code)
        if self.species_by_code.get(group):
            return RegionStatus.HAS_COUNT
        if code in self.seeded or group in self.seeded:
            return RegionStatus.ZERO
        return RegionStatus.NO_DATA

    def count(self, code: str) -> int:
        return len(self.species_by_code.get(self.group_code(code), ()))

    @property
    def total_species(self) -> int:
        """Distinct species over every region of the tier."""
        return len(set().union(*self.species_by_code.values())) if self.species_by_code else 0


def seed_codes(kind: str, tiers: MapTiers) -> frozenset[str]:
    """``seedCodesForTier``: every code drawn at ``kind``'s tier, so it's a zero rather than no
    data. At the state tier, a country without states (the Faroe Islands) is drawn whole."""
    if kind in COUNTRY_KINDS:
        return frozenset(tiers.countries)
    if kind == "STATE":
        found: set[str] = set()
        for country in tiers.countries:
            states = tiers.states_for_tier(country)
            if not states:
                found.add(country)
            found.update(states)
        return frozenset(found)
    return frozenset([*tiers.states.get("GB", []), *tiers.counties])


def country_group_codes(countries: Iterable[str], all_states: Iterable[Sequence[str]],
                        list_codes: Container[str]) -> dict[str, str]:  # fmt: skip
    """``combinedCountryGroupCodes``: each map country counted under another country's code.
    A built-in state drawn as a country (Curaçao, a state of the Caribbean Netherlands) counts
    as its country, when the list has that country (Scythebill can't make the state
    otherwise); anything else as ``combinedCountryCode`` says. ``all_states``: the rows of
    all-states.csv, header first; ``list_codes``: the codes of the list's places."""
    rows = list(all_states)[1:]
    country_codes = {fields[2]: fields[0] for fields in rows if fields and fields[3] == "Country"}
    state_countries = {fields[0]: country_codes.get(fields[2]) for fields in rows
                       if fields and fields[3] != "Country"}  # fmt: skip
    groups = {}
    for code in countries:
        country = state_countries.get(code)
        if country is None or code in list_codes or country not in list_codes:
            country = code
        group = combined_country_code(country)
        if group != code:
            groups[code] = group
    return groups


def ticks_map(ticks: Ticks, kind: str, tiers: MapTiers, all_states: Iterable[Sequence[str]],
              list_codes: Container[str]) -> TicksMap:  # fmt: skip
    """``computeInternal``: the species of ``ticks`` (``total_ticks`` for ``kind``) by each
    place's code (places without one aren't on the map)."""
    found = TicksMap()
    for species, places in ticks.species.items():
        for place in places:
            if place.coded:
                found.species_by_code.setdefault(place.key, set()).add(species)
    found.seeded = seed_codes(kind, tiers)
    if kind == "COUNTRY":
        found.groups = country_group_codes(tiers.countries, all_states, list_codes)
    return found
