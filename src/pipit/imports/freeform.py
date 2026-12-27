"""Handwritten location text in Scythebill CSV imports ("Lodge Trail, Sabah, Borneo"), turned
into places: Scythebill's ``FreeformLocationParser`` and ``FreeformLocationResolver`` (and
``SpeciesRanges.agreement``), in ``ui/.../imports``.

A row with location text but no region, country, state, county or city is "freeform". All
such rows are resolved together, after the file's other places, because the file itself is
the evidence: the countries it names elsewhere, the places it uses on nearby dates, the
species seen at each place (against the built-in checklists), and the same site written
elsewhere with more to it. Text that names no known place goes by its coordinates first, if
it has them.

Each entry (one location key) ends up either placed (a place in the list, created as
needed: user places inside a built-in one) or unplaced, with the name and suggested parent
Scythebill would show on its "resolve locations" screen.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from pipit.domain.locations import location_code
from pipit.domain.report import Location
from pipit.domain.values import LatLong
from pipit.imports.places import (
    Alias,
    ImportedLocation,
    LocationShortcuts,
    PlaceBuilder,
    Places,
    is_descendent,
    normalize_alias,
)
from pipit.imports.taxa import java_trim
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

# ------------------------------------------------------------------ the parser

#: Java's ``\s``: ASCII whitespace only.
_S = r"[ \t\n\x0b\f\r]"
_WHITESPACE = re.compile(_S + "+")
_SINGLE_LETTER = re.compile(r"[^\W\d_]\.?")
_NEAR_ALONE = re.compile(r"(nr\.?|near)", re.IGNORECASE)
_DIRECTION = (
    r"(?:north|south|east|west|north-?east|north-?west|south-?east|south-?west"
    r"|n|s|e|w|ne|nw|se|sw)"
)
_ANCHOR_PREFIXES = [
    re.compile(rf"^(?:nr\.|nr\b|near\b){_S}*", re.IGNORECASE),
    re.compile(rf"^(?:en route to|towards?|approaching|off|coastal){_S}+", re.IGNORECASE),
    re.compile(
        rf"^(?:[0-9]+(?:\.[0-9]+)?{_S}*(?:km|kms|miles|mi)\.?{_S}+)?{_DIRECTION}"
        rf"\.?{_S}+of{_S}+",
        re.IGNORECASE,
    ),
    re.compile(rf"^[0-9]+(?:\.[0-9]+)?{_S}*(?:km|kms|miles|mi)\.?{_S}+from{_S}+", re.IGNORECASE),
]
_BETWEEN = re.compile(rf"^between{_S}.+{_S}and{_S}.+", re.IGNORECASE)
_PERIOD_SEPARATOR = re.compile(rf"\.{_S}+(?=[^ \t\n\x0b\f\r])")


@dataclass(frozen=True, slots=True)
class Part:
    """One comma-separated part of the text: ``text`` as written (whitespace tidied), and
    ``anchor``, the place it's about ("West of Christmas Island" is about Christmas Island;
    empty for "Between X and Y")."""

    text: str
    anchor: str

    def normalized(self) -> str:
        return normalize_alias(self.text)


def parse(location: str) -> list[Part]:
    """``FreeformLocationParser.parse``: the parts, most specific first."""
    pieces = [java_trim(_WHITESPACE.sub(" ", piece)) for piece in location.split(",")]
    pieces = _attach_standalone_near(_join_single_letters(pieces))
    parts: list[Part] = []
    previous: str | None = None
    for piece in pieces:
        if not piece:
            continue
        normalized = normalize_alias(piece)
        if not normalized or normalized == previous:
            continue  # punctuation only, or a repeat of its neighbor ("Brazil, Brazil")
        parts.append(Part(piece, _anchor(piece)))
        previous = normalized
    return parts


def split_last_part_at_period(parts: list[Part]) -> list[Part] | None:
    """``splitLastPartAtPeriod``: "Some Site. Peru" as "Some Site" and "Peru"."""
    if not parts:
        return None
    last = parts[-1]
    found = list(_PERIOD_SEPARATOR.finditer(last.text))
    if not found or found[-1].start() <= 0:
        return None
    before = java_trim(last.text[: found[-1].start()])
    after = java_trim(last.text[found[-1].end() :])
    if not before or not after:
        return None
    return [*parts[:-1], Part(before, _anchor(before)), Part(after, _anchor(after))]


def _join_single_letters(pieces: list[str]) -> list[str]:
    joined: list[str] = []
    i = 0
    while i < len(pieces):
        end = i
        while end < len(pieces) and _SINGLE_LETTER.fullmatch(pieces[end]):
            end += 1
        if end - i >= 2:
            joined.append("".join(piece[0] for piece in pieces[i:end]))
            i = end
        else:
            joined.append(pieces[i])
            i += 1
    return joined


def _attach_standalone_near(pieces: list[str]) -> list[str]:
    attached: list[str] = []
    i = 0
    while i < len(pieces):
        piece = pieces[i]
        if _NEAR_ALONE.fullmatch(piece):
            if i + 1 < len(pieces) and pieces[i + 1]:
                attached.append(piece + " " + pieces[i + 1])
                i += 1
            i += 1  # a trailing "Nr" with nothing after it is dropped
            continue
        attached.append(piece)
        i += 1
    return attached


def _anchor(text: str) -> str:
    if _BETWEEN.fullmatch(text):
        return ""
    anchor = text
    stripped = True
    while stripped:
        stripped = False
        for prefix in _ANCHOR_PREFIXES:
            found = prefix.search(anchor)
            if found and found.end() < len(anchor):
                anchor = java_trim(anchor[found.end() :])
                stripped = True
    return anchor


# ------------------------------------------------------------------ species ranges


@dataclass(frozen=True, slots=True)
class Agreement:
    codes: tuple[str, ...]
    outliers: tuple[object, ...]


def agreement(
    codes_by_species: Mapping[Any, frozenset[str]],
    decided: set[Any],
    eligible: Callable[[str], bool],
    allowed_outliers: Callable[[int], int],
    minimum_species: int,
) -> Agreement | None:
    """``SpeciesRanges.agreement``: the checklists every species is on, else those all but a
    few are on; None with too few species, or too many left out."""
    with_evidence = {species: codes for species, codes in codes_by_species.items() if codes}
    species_count = len(with_evidence)
    if species_count == 0 or species_count < minimum_species:
        return None
    required: dict[str, None] | None = None
    for species, codes in with_evidence.items():
        if species in decided:
            mine = {code: None for code in codes if eligible(code)}
            required = mine if required is None else {c: None for c in required if c in mine}
    counts: dict[str, int] = {}
    undecided = 0
    for species, codes in with_evidence.items():
        if species in decided:
            continue
        undecided += 1
        for code in codes:
            if eligible(code) and (required is None or code in required):
                counts[code] = counts.get(code, 0) + 1
    if required is not None:
        for code in required:
            counts.setdefault(code, 0)
    if not counts:
        return None
    best = max(counts.values())
    decided_count = species_count - undecided
    missing = undecided - best
    if missing > 0 and (missing > allowed_outliers(species_count) or decided_count + best < 2):
        return None
    best_codes = tuple(code for code, count in counts.items() if count == best)
    outliers = tuple(
        species
        for species, codes in with_evidence.items()
        if species not in decided and not set(codes) & set(best_codes)
    )
    return Agreement(best_codes, outliers)


# ------------------------------------------------------------------ the resolver

#: The fewest species (with known ranges) that can contradict what the text says.
MINIMUM_SPECIES_TO_CONTRADICT = 5
#: The fewest species (with known ranges) that are evidence of where a place is.
MINIMUM_SPECIES_FOR_EVIDENCE = 3
#: The most species a place's species may leave out, however many there are.
MAXIMUM_OUTLIERS = 3
#: How many days before or after a date other rows are looked for on.
NEARBY_DAYS = 7
#: How many times more days one candidate needs than all the others together.
NEARBY_DATES_FACTOR = 5
#: How many times more rows one candidate's surroundings need than any other's.
MOST_USED_CONTEXT_FACTOR = 2
#: The shortest name a country typo is looked for in.
MIN_LENGTH_FOR_COUNTRY_TYPO = 5
#: Built-in places, by code, that used to be inside another one, so older files still name that
#: one around them ("Hugh Town, Isles of Scilly, Cornwall").
FORMER_PARENT_CODES = {"GB-ENG-IOS": "GB-ENG-CON"}

_CODE = re.compile(r"[A-Z](?:\.?[A-Z]){1,2}\.?")
_DIRECTION_ABBREVIATION = re.compile(rf"^([NSEW])\.?{_S}+([^ \t\n\x0b\f\r].*)$", re.IGNORECASE)
_DIRECTION_WORDS = {
    "n": ("north", "northern"),
    "s": ("south", "southern"),
    "e": ("east", "eastern"),
    "w": ("west", "western"),
}
_PERIOD_ABBREVIATION = re.compile(r"^([^\W\d_]{3,})\.$")
_COUNTY_SUFFIX = re.compile(r"^(.+) (?:county|co)$")
_BRACKETED = re.compile(r"\[(.*?)\]")
_DIGITS = re.compile(r"[0-9]+")
#: Words that make two otherwise similar names different places ("North Pond", "South Pond").
_DISTINGUISHING_WORDS = frozenset(
    {
        "north",
        "south",
        "east",
        "west",
        "northern",
        "southern",
        "eastern",
        "western",
        "upper",
        "lower",
        "great",
        "little",
        "greater",
        "lesser",
        "new",
        "old",
        "inner",
        "outer",
        "high",
        "low",
        "big",
        "small",
        "first",
        "second",
        "third",
    }
)
#: Scythebill's ``ALSO_WRITTEN_AS_FORMAT``.
ALSO_WRITTEN_AS = "Also written as: {}"


@dataclass(slots=True)
class Entry:
    """One location key's text and what its rows say: how many, their (full) dates, their
    species (each raised to species), and the first row's coordinates and description."""

    key: str
    text: str
    row_count: int = 0
    dates: Counter[date] = field(default_factory=Counter)
    species: dict[SightingTaxon, None] = field(default_factory=dict)
    latitude: str | None = None
    longitude: str | None = None
    description: str | None = None


@dataclass(frozen=True, slots=True)
class Resolved:
    location: Location


@dataclass(frozen=True, slots=True)
class Unresolved:
    """``TbdLocation``: the entry's key, the name to ask about, the text as written, where
    to suggest putting it, and its coordinates."""

    key: str
    name: str
    original_text: str
    preferred_parent: Location | None
    lat_long: LatLong | None = None


class _Match:
    """A built-in location a part may stand for (``inside_name``: for an "inside" alias, the
    user place inside it; ``region_default``: the default of a region alias)."""

    __slots__ = ("inside_name", "inside_type", "location", "region_default")

    def __init__(
        self,
        location: Location,
        inside_name: str | None = None,
        inside_type: str | None = None,
        region_default: bool = False,
    ) -> None:
        self.location = location
        self.inside_name = inside_name
        self.inside_type = inside_type
        self.region_default = region_default

    def _key(self) -> tuple[int, str | None, str | None, bool]:
        return (id(self.location), self.inside_name, self.inside_type, self.region_default)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Match) and self._key() == other._key()

    def __hash__(self) -> int:
        return hash(self._key())


def _distinct(matches: Iterable[_Match]) -> list[_Match]:
    return list(dict.fromkeys(matches))


class _Placement:
    """Where an entry's text led: a fixed parent and the user places inside it."""

    def __init__(self, entry: Entry) -> None:
        self.entry = entry
        self.fixed: _Match | None = None
        self.candidates: list[_Match] = []
        #: User place names inside the fixed parent, outermost first.
        self.sites: list[str] = []
        self.contradicted = False
        self.preferred_parent: Location | None = None


@dataclass(frozen=True, slots=True)
class _SiteMatch:
    placement: _Placement
    index: int


@dataclass(frozen=True, slots=True)
class _Evidence:
    location: Location
    site: _SiteMatch | None = None
    from_other_days: bool = False


#: A species' checklist codes (any status but extinct); empty for no evidence.
RangeLookup = Callable[[SightingTaxon], frozenset[str]]


class FreeformLocationResolver:
    """``FreeformLocationResolver`` on the import's places."""

    def __init__(
        self,
        builder: PlaceBuilder,
        ranges: RangeLookup,
        checklist_code: Callable[[Location], str | None],
    ) -> None:
        self._builder = builder
        self._places: Places = builder.places
        self._shortcuts: LocationShortcuts = builder.shortcuts
        self._aliases: dict[str, Alias] = builder.aliases
        self._range_lookup = ranges
        self._checklist_code = checklist_code
        self._by_name: dict[str, dict[int, Location]] = {}
        self._by_code: dict[str, dict[int, Location]] = {}
        self._country_and_state_names: dict[str, None] = {}
        self._preexisting: set[str] = set()
        self._range_cache: dict[SightingTaxon, frozenset[str]] = {}
        self._checklist_locations: dict[str, Location | None] = {}
        for root in self._places.roots:
            self._index(root)

    # -------------------------------------------------------------- resolve

    def resolve(self, entries: Sequence[Entry]) -> dict[str, Resolved | Unresolved]:
        placements = [self._place(entry) for entry in entries]
        self._check_against_species(placements)

        file_countries = {
            code
            for p in placements
            if p.fixed is not None
            if (code := country_code(p.fixed.location)) is not None
        }
        for placement in placements:
            if placement.fixed is None and len(placement.candidates) > 1:
                inside = [
                    m for m in placement.candidates if country_code(m.location) in file_countries
                ]
                if len(inside) == 1:
                    placement.fixed = inside[0]
        while _settle_by_nearby_dates(placements) or _settle_by_most_used_context(placements):
            pass
        self._check_against_species(placements)

        self._place_from_evidence(placements)
        for placement in placements:
            if placement.fixed is not None:
                self._descend_into_built_in_children(placement)

        final_sites: dict[_Placement, list[str]] = {}
        notes: dict[_Placement, list[list[str]]] = {}
        _merge_sites(placements, final_sites, notes)

        resolutions: dict[str, Resolved | Unresolved] = {}
        for placement in placements:
            if placement.fixed is None:
                resolutions[placement.entry.key] = self._unresolved(placement)
            else:
                resolutions[placement.entry.key] = Resolved(
                    self._create(placement, final_sites[placement], notes[placement])
                )
        return resolutions

    def built_in_places(self, text: str) -> list[Location]:
        """``builtInPlaces``: the built-in places a short text names by itself, like a
        spreadsheet column headed "Essex", "S Africa" or "UAE": one if it's clear, several if
        it could be any of them, none if the text isn't wholly one built-in place (several
        parts, "West of ...", or a user place inside one). Adds no places."""
        parts = parse(text)
        if len(parts) != 1:
            return []
        part = parts[0]
        if normalize_alias(part.anchor) != normalize_alias(part.text):
            return []
        candidates = self._candidates_for(part, innermost=False, outermost=True)
        if any(match.inside_name is not None for match in candidates):
            return []
        chosen = _choose(candidates)
        if chosen is not None:
            return [chosen.location]
        return list({id(match.location): match.location for match in candidates}.values())

    def _place(self, entry: Entry) -> _Placement:
        placement = _Placement(entry)
        parts = parse(entry.text)
        if not parts:
            return placement
        if not self._place_parts(placement, parts):
            split = split_last_part_at_period(parts)
            if split is None or not self._place_parts(placement, split):
                self._place_by_lat_long(placement, parts)
        return placement

    def _place_by_lat_long(self, placement: _Placement, parts: list[Part]) -> None:
        """``placeByLatLong``: with no part recognized, all of them go inside the country or
        state at the coordinates."""
        location = self._builder.place_at(_lat_long(placement.entry))
        if location is not None:
            placement.fixed = _Match(location)
            placement.sites.extend(part.text for part in reversed(parts))

    def _place_parts(self, placement: _Placement, parts: list[Part]) -> bool:
        matches = [
            self._candidates_for(part, i == 0, i == len(parts) - 1) for i, part in enumerate(parts)
        ]
        for i, part in enumerate(parts):
            agreeing = [
                candidate
                for candidate in matches[i]
                if _agrees_with_later_parts(candidate, matches[i + 1 :])
            ]
            if not agreeing:
                continue
            # A part matched through a wrapper ("West of Christmas Island") is a site of its own.
            if normalize_alias(part.anchor) != normalize_alias(part.text):
                placement.sites.append(part.text)
            for j in range(i - 1, -1, -1):
                placement.sites.append(parts[j].text)
            chosen = _choose(agreeing)
            if chosen is not None:
                placement.fixed = chosen
            else:
                placement.candidates = agreeing
            return True
        return False

    # -------------------------------------------------------------- candidates

    def _candidates_for(self, part: Part, innermost: bool, outermost: bool) -> list[_Match]:
        anchor = part.anchor
        if not anchor:
            return []
        normalized = normalize_alias(anchor)
        if not normalized:
            return []

        matches = self._by_name_matches(normalized, innermost)
        matches.extend(self._by_alias(anchor))
        if matches:
            return self._dedupe_countries(matches)

        if _CODE.fullmatch(anchor):
            code = anchor.replace(".", "")
            matches.extend(_Match(location) for location in self._by_code.get(code, {}).values())
            matches.extend(self._by_alias(code))
            if matches:
                return self._dedupe_countries(matches)

        direction = _DIRECTION_ABBREVIATION.match(anchor)
        if direction:
            rest = normalize_alias(direction.group(2))
            for word in _DIRECTION_WORDS[direction.group(1).lower()]:
                matches.extend(self._by_name_matches(f"{word} {rest}", innermost))
            if matches:
                return matches

        county = _COUNTY_SUFFIX.match(normalized)
        if not innermost and county:
            matches.extend(
                _Match(location)
                for location in self._by_name.get(county.group(1), {}).values()
                if location.type == "county"
            )
            if matches:
                return matches

        abbreviation = _PERIOD_ABBREVIATION.match(anchor)
        if abbreviation:
            prefix = normalize_alias(abbreviation.group(1))
            for name in self._country_and_state_names:
                if name.startswith(prefix):
                    matches.extend(self._by_name_matches(name, True))
            if matches:
                return self._dedupe_countries(matches)

        if outermost:
            country = self._shortcuts.country_inexact(anchor, None, None)
            if country is not None:
                return [_Match(country)]
            # One edit, counting swapped letters ("Tiawan"), which that counts as two.
            if len(normalized) >= MIN_LENGTH_FOR_COUNTRY_TYPO:
                typos: dict[int, Location] = {}
                for name, locations in self._by_name.items():
                    for location in locations.values():
                        if location.type == "country" and edit_distance(normalized, name) == 1:
                            typos.setdefault(id(location), location)
                if len(typos) == 1:
                    return self._dedupe_countries([_Match(next(iter(typos.values())))])
        return []

    def _by_name_matches(self, normalized: str, innermost: bool) -> list[_Match]:
        matches = [
            _Match(location)
            for location in self._by_name.get(normalized, {}).values()
            if not innermost or _is_country_or_state(location)
        ]
        return self._dedupe_countries(matches)

    def _by_alias(self, text: str) -> list[_Match]:
        if not text:
            return []
        alias = self._aliases.get(normalize_alias(text))
        if alias is None:
            return []
        matches: list[_Match] = []
        if alias.kind == "code":
            location = self._builder.for_code(alias.codes[0])
            if location is not None:
                matches.append(_Match(location))
        elif alias.kind == "inside":
            parent = self._builder.for_code(alias.codes[0])
            if parent is not None:
                matches.append(_Match(parent, alias.name, alias.type))
        else:
            for code in alias.codes:
                location = self._builder.for_code(code)
                if location is not None:
                    matches.append(_Match(location, None, None, code == alias.name))
        return matches

    def _dedupe_countries(self, matches: list[_Match]) -> list[_Match]:
        """A country listed in several regions (Indonesia) is one candidate: the one
        ``LocationShortcuts`` prefers."""
        deduped: list[_Match] = []
        codes: set[str] = set()
        for found in matches:
            match = found
            location = match.location
            code = location.ebird_code
            if (
                location.type == "country"
                and match.inside_name is None
                and code is not None
                and "-" not in code
            ):
                if code in codes:
                    continue
                codes.add(code)
                preferred = self._shortcuts.country_from_code_with_child(code, None)
                if preferred is not None:
                    match = _Match(preferred)
            deduped.append(match)
        return deduped

    # -------------------------------------------------------------- species

    def _ranges(self, entry: Entry) -> dict[SightingTaxon, frozenset[str]]:
        found: dict[SightingTaxon, frozenset[str]] = {}
        for species in entry.species:
            if species not in self._range_cache:
                self._range_cache[species] = self._range_lookup(species)
            if self._range_cache[species]:
                found[species] = self._range_cache[species]
        return found

    def _checklist_location(self, code: str) -> Location | None:
        if code not in self._checklist_locations:
            self._checklist_locations[code] = self._find_checklist_location(code)
        return self._checklist_locations[code]

    def _find_checklist_location(self, code: str) -> Location | None:
        """``Checklists.getLocation`` (every built-in place is already in ``Places``)."""
        country = code[:2]
        if country in ("RU", "ID", "XX"):
            has_region = len(code) > 5
        elif code in ("US", "BQ"):
            has_region = True
        else:
            has_region = False
            if code == "TR":
                for location in self._places.codes("TR"):
                    if location.parent is not None and location.parent.name == "Asia":
                        return location
            elif code in ("CW", "BQ-BO"):
                for location in self._places.codes("BQ"):
                    if self._checklist_code(location) is None:
                        for child in location.children:
                            if location_code(child) == code:
                                return child
        if not has_region:
            found = self._places.codes(code)
            return found[0] if found else None
        for location in self._places.codes(country):
            if self._checklist_code(location) == code:
                return location
        return None

    def _fits(self, code: str, place: Location) -> bool:
        checklist = self._checklist_location(code)
        return checklist is not None and (
            is_descendent(place, checklist) or is_descendent(checklist, place)
        )

    def _check_against_species(self, placements: list[_Placement]) -> None:
        for placement in placements:
            if placement.fixed is None:
                continue
            place = placement.fixed.location
            if country_code(place) is None:
                continue  # regions and oceans: too broad to contradict
            ranges = self._ranges(placement.entry).values()
            missing = sum(1 for codes in ranges if not any(self._fits(c, place) for c in codes))
            if len(ranges) >= MINIMUM_SPECIES_TO_CONTRADICT and missing > allowed_outliers(
                len(ranges)
            ):
                placement.contradicted = True
                placement.preferred_parent = place
                placement.candidates = []
                placement.fixed = None

    def _any_species_fits(self, entry: Entry, place: Location) -> bool:
        ranges = self._ranges(entry).values()
        return not ranges or any(any(self._fits(c, place) for c in codes) for codes in ranges)

    # -------------------------------------------------------------- evidence

    def _place_from_evidence(self, placements: list[_Placement]) -> None:
        for placement in placements:
            if (
                placement.fixed is None
                and not placement.candidates
                and not placement.contradicted
                and not placement.sites
            ):
                # Nothing matched, so every part is a site.
                placement.sites.extend(part.text for part in reversed(parse(placement.entry.text)))
        suggestions: dict[_Placement, _Evidence] = {}
        placed_any = True
        while placed_any:
            settled_by_date: dict[date, list[_Placement]] = {}
            sites_by_name: dict[str, list[_SiteMatch]] = {}
            file_countries: set[str] = set()
            for placement in placements:
                if placement.fixed is None:
                    continue
                for day in placement.entry.dates:
                    settled_by_date.setdefault(day, []).append(placement)
                for i, site in enumerate(placement.sites):
                    sites_by_name.setdefault(normalize_alias(site), []).append(
                        _SiteMatch(placement, i)
                    )
                country = country_code(placement.fixed.location)
                if country is not None:
                    file_countries.add(country)

            placed: dict[_Placement, _Evidence] = {}
            suggestions.clear()
            for placement in placements:
                if (
                    placement.fixed is not None
                    or placement.candidates
                    or placement.contradicted
                    or not placement.sites
                ):
                    continue
                evidence = [
                    kind
                    for kind in (
                        _nearby_days_evidence(placement, settled_by_date),
                        self._species_evidence(placement, file_countries),
                        _same_name_evidence(placement, sites_by_name),
                    )
                    if kind is not None
                ]
                if len({country_code(kind.location) for kind in evidence}) != 1:
                    continue
                if len(evidence) == 1:
                    suggestions[placement] = evidence[0]
                else:
                    placed[placement] = _combined(evidence)
            for placement, found in placed.items():
                _place_at(placement, found)
            placed_any = bool(placed)
        for placement, suggestion in suggestions.items():
            if suggestion.site is not None:
                assert suggestion.site.placement.fixed is not None
                suggested = suggestion.site.placement.fixed.location
            else:
                suggested = suggestion.location
            if suggestion.from_other_days:
                # Places days away may be elsewhere in the country.
                suggested = _country_of(suggested)
            # Too weak to stand against the species.
            if self._any_species_fits(placement.entry, suggested):
                placement.preferred_parent = suggested

    def _species_evidence(
        self, placement: _Placement, file_countries: set[str]
    ) -> _Evidence | None:
        def eligible(code: str) -> bool:
            location = self._checklist_location(code)
            return location is not None and country_code(location) in file_countries

        found = agreement(
            self._ranges(placement.entry),
            set(),
            eligible,
            allowed_outliers,
            MINIMUM_SPECIES_FOR_EVIDENCE,
        )
        if found is None:
            return None
        candidates: dict[int, Location] = {}
        for code in found.codes:
            location = self._checklist_location(code)
            if location is not None:
                candidates.setdefault(id(location), location)
        countries = {id(_country_of(c)): _country_of(c) for c in candidates.values()}
        if len(countries) != 1:
            return None
        country = next(iter(countries.values()))
        parts = [c for c in candidates.values() if c is not country]
        return _Evidence(parts[0] if len(parts) == 1 else country)

    # -------------------------------------------------------------- creating places

    def _descend_into_built_in_children(self, placement: _Placement) -> None:
        """ "San Diego, California" is San Diego County."""
        while placement.sites:
            assert placement.fixed is not None
            if placement.fixed.inside_name is not None:
                return
            parent = placement.fixed.location
            site = placement.sites[0]
            child = parent.child_named(site)
            if child is None or not self._places.is_built_in(child):
                child = self._places.built_in_child(parent, site)
            if child is None:
                return
            placement.fixed = _Match(child)
            placement.sites.pop(0)

    def _create(
        self, placement: _Placement, sites: list[str], site_notes: list[list[str]]
    ) -> Location:
        fixed = placement.fixed
        assert fixed is not None
        places = self._places
        current = fixed.location
        places.ensure_added(current)
        if fixed.inside_name is not None:
            current = self._child_named(current, fixed.inside_name, fixed.inside_type)
        for i, site in enumerate(sites):
            child = current.child_named(site)
            if child is None:
                child = self._preexisting_descendant_named(current, site)
            if child is None:
                child = places.new_location(site, None, current)
                description: list[str] = []
                if i == len(sites) - 1:
                    child.lat_long = _lat_long(placement.entry)
                    if placement.entry.description:
                        description.append(placement.entry.description)
                if site_notes[i]:
                    description.append(ALSO_WRITTEN_AS.format(", ".join(site_notes[i])))
                if description:
                    child.description = "\n".join(description)
                places.ensure_added(child)
            current = child
        return current

    def _child_named(self, parent: Location, name: str, location_type: str | None) -> Location:
        child = parent.child_named(name)
        if child is None:
            child = self._places.new_location(name, location_type, parent)
            self._places.ensure_added(child)
        return child

    def _preexisting_descendant_named(self, location: Location, name: str) -> Location | None:
        """The user's only place (from before the import) with the name somewhere inside."""
        normalized = normalize_alias(name)
        found: list[Location] = []

        def collect(parent: Location) -> None:
            for child in parent.children:
                if child.id in self._preexisting and normalize_alias(child.name) == normalized:
                    found.append(child)
                collect(child)

        collect(location)
        return found[0] if len(found) == 1 else None

    def _unresolved(self, placement: _Placement) -> Unresolved:
        entry = placement.entry
        name = ", ".join(reversed(placement.sites)) if placement.sites else entry.text
        parent = placement.preferred_parent
        if parent is None and placement.candidates:
            common = _common_ancestor_of(m.location for m in placement.candidates)
            if common is not None and common.type != "region":
                parent = common
        return Unresolved(entry.key, name, entry.text, parent, _lat_long(entry))

    # -------------------------------------------------------------- the index

    def _index(self, location: Location) -> None:
        built_in = self._places.is_built_in(location)
        if not built_in and location.id:
            self._preexisting.add(location.id)
        if built_in:
            for name in self._name_variants(location):
                self._by_name.setdefault(name, {}).setdefault(id(location), location)
                if _is_country_or_state(location):
                    self._country_and_state_names[name] = None
            code = location_code(location)
            if code is not None and _is_country_or_state(location):
                segments = code.split("-")
                if len(segments) == 1:
                    self._by_code.setdefault(code, {}).setdefault(id(location), location)
                elif len(segments) == 2 and segments[1]:
                    self._by_code.setdefault(segments[1], {}).setdefault(id(location), location)
        for child in location.children:
            self._index(child)

    def _name_variants(self, location: Location) -> dict[str, None]:
        """Its names, and for "Cuzco [Cusco]" or "Madrid, Comunidad de" each on its own."""
        variants: dict[str, None] = {}
        for name in dict.fromkeys((location.name, self._places.display_name(location))):
            variants[normalize_alias(name)] = None
            for bracketed in _BRACKETED.finditer(name):
                variants[normalize_alias(bracketed.group(1))] = None
            without = _BRACKETED.sub("", name)
            variants[normalize_alias(without)] = None
            comma = without.find(",")
            if comma > 0:
                variants[normalize_alias(without[:comma])] = None
        variants.pop("", None)
        return variants


# ------------------------------------------------------------------ settling candidates


def _agrees_with_later_parts(candidate: _Match, later_matches: list[list[_Match]]) -> bool:
    for later in later_matches:
        if not later:
            continue
        if not any(
            is_descendent(match.location, candidate.location)
            or _was_inside(candidate.location, match.location)
            if match.inside_name is None
            else match == candidate
            for match in later
        ):
            return False
    return True


def _was_inside(place: Location, area: Location) -> bool:
    """``wasInside``: whether ``place``, or a place containing it, used to be in ``area``."""
    if area.ebird_code is None:
        return False
    current: Location | None = place
    while current is not None:
        code = current.ebird_code
        if code is not None and FORMER_PARENT_CODES.get(code) == area.ebird_code:
            return True
        current = current.parent
    return False


def _settle_by_nearby_dates(placements: list[_Placement]) -> bool:
    settled_by_date: dict[date, list[_Placement]] = {}
    for placement in placements:
        if placement.fixed is not None:
            for day in placement.entry.dates:
                settled_by_date.setdefault(day, []).append(placement)
    settled: dict[_Placement, _Match] = {}
    for placement in placements:
        if placement.fixed is not None or len(placement.candidates) <= 1:
            continue
        candidates = _distinct(placement.candidates)
        supporting: dict[_Match, int] = {}
        for day in placement.entry.dates:
            supported = _supported_on_nearest_days(candidates, day, settled_by_date)
            if supported is not None:
                supporting[supported] = supporting.get(supported, 0) + 1
        best: _Match | None = None
        best_days = 0
        for match, days in supporting.items():
            if days > best_days:
                best, best_days = match, days
        other_days = sum(supporting.values()) - best_days
        if best is not None and best_days >= NEARBY_DATES_FACTOR * other_days:
            settled[placement] = best
    # Settled together, so this round's decisions don't depend on the order of entries.
    for placement, match in settled.items():
        placement.fixed = match
    return bool(settled)


def _nearest_days(day: date) -> Iterable[list[date]]:
    yield [day]
    for offset in range(1, NEARBY_DAYS + 1):
        yield [day - timedelta(days=offset), day + timedelta(days=offset)]


def _supported_on_nearest_days(
    candidates: list[_Match], day: date, settled_by_date: dict[date, list[_Placement]]
) -> _Match | None:
    for days in _nearest_days(day):
        rows: dict[_Placement, int] = {}
        for nearby in days:
            for placement in settled_by_date.get(nearby, []):
                rows[placement] = rows.get(placement, 0) + placement.entry.dates[nearby]
        if rows:
            return _most_rows_in(candidates, rows)
    return None


def _most_rows_in(
    candidates: list[_Match], rows_by_placement: dict[_Placement, int]
) -> _Match | None:
    remaining = candidates
    for level in range(3):
        best_rows = 0
        best: list[_Match] = []
        for candidate in remaining:
            if level == 0:
                area = _country_of(candidate.location)
            elif level == 1:
                area = _state_of(candidate.location)
            else:
                area = candidate.location
            rows = 0
            for placement, count in rows_by_placement.items():
                assert placement.fixed is not None
                if is_descendent(area, placement.fixed.location):
                    rows += count
            if rows > best_rows:
                best_rows = rows
                best = [candidate]
            elif rows > 0 and rows == best_rows:
                best.append(candidate)
        if not best:
            return None
        if len(best) == 1:
            return best[0]
        remaining = best
    return None


def _settle_by_most_used_context(placements: list[_Placement]) -> bool:
    settled_any = False
    rows_inside: dict[int, int] = {}
    for placement in placements:
        if placement.fixed is not None:
            location = placement.fixed.location.parent
            while location is not None:
                rows_inside[id(location)] = (
                    rows_inside.get(id(location), 0) + placement.entry.row_count
                )
                location = location.parent
    for placement in placements:
        if placement.fixed is None and len(placement.candidates) > 1:
            placement.fixed = _most_used_context(placement.candidates, rows_inside)
            settled_any |= placement.fixed is not None
    return settled_any


def _most_used_context(candidates: list[_Match], rows_inside: dict[int, int]) -> _Match | None:
    """The candidate whose surroundings the rest of the file uses far more than any other's:
    "Kent" is the English county in a file full of places in English counties."""
    best: _Match | None = None
    best_rows = second_rows = 0
    for candidate in _distinct(candidates):
        location = candidate.location
        context = (
            location
            if candidate.inside_name is not None or location.type == "country"
            else location.parent
        )
        rows = 0 if context is None else rows_inside.get(id(context), 0)
        if rows > best_rows:
            second_rows = best_rows
            best_rows = rows
            best = candidate
        elif rows > second_rows:
            second_rows = rows
    if best_rows > 0 and best_rows >= MOST_USED_CONTEXT_FACTOR * second_rows:
        return best
    return None


def _choose(candidates: list[_Match]) -> _Match | None:
    """Picks among agreeing candidates, or None if it can't yet."""
    distinct = _distinct(candidates)
    if len(distinct) == 1:
        return distinct[0]
    # One contains all the others (a country, and a same-named state inside it).
    for match in distinct:
        if match.inside_name is None and all(
            other.inside_name is None and is_descendent(match.location, other.location)
            for other in distinct
        ):
            return match
    # A state or country over counties of the same name in the same country.
    countries_and_states = [
        m for m in distinct if m.inside_name is None and _is_country_or_state(m.location)
    ]
    countries = {country_code(m.location) or "" for m in distinct}
    if len(countries_and_states) == 1 and len(countries) == 1:
        return countries_and_states[0]
    # A country over counties of the same name anywhere; but not over a same-named state.
    if len(countries_and_states) == 1 and countries_and_states[0].location.type == "country":
        return countries_and_states[0]
    region_defaults = [m for m in distinct if m.region_default]
    if len(region_defaults) == 1:
        return region_defaults[0]
    return None


# ------------------------------------------------------------------ evidence


def _nearby_days_evidence(
    placement: _Placement, settled_by_date: dict[date, list[_Placement]]
) -> _Evidence | None:
    nearby: dict[int, Location] = {}
    from_other_days = False
    for day in placement.entry.dates:
        for offset, days in enumerate(_nearest_days(day)):
            found = False
            for nearby_day in days:
                for other in settled_by_date.get(nearby_day, []):
                    assert other.fixed is not None
                    nearby.setdefault(id(other.fixed.location), other.fixed.location)
                    found = True
            if found:
                from_other_days |= offset > 0
                break
    if not nearby:
        return None
    common = _common_ancestor_of(nearby.values())
    if common is None or country_code(common) is None:
        return None
    return _Evidence(common, None, from_other_days)


def _same_name_evidence(
    placement: _Placement, sites_by_name: dict[str, list[_SiteMatch]]
) -> _Evidence | None:
    outermost = placement.sites[0]
    matches = sites_by_name.get(normalize_alias(outermost))
    if matches is None:
        parts = parse(outermost)
        if len(parts) == 1 and parts[0].anchor:
            matches = sites_by_name.get(normalize_alias(parts[0].anchor))
    if matches is None:
        return None
    paths: set[tuple[str | None, ...]] = set()
    parents: dict[int, Location] = {}
    for match in matches:
        fixed = match.placement.fixed
        assert fixed is not None
        parents.setdefault(id(fixed.location), fixed.location)
        paths.add(
            (
                location_code(fixed.location),
                *(normalize_alias(s) for s in match.placement.sites[: match.index + 1]),
            )
        )
    common = _common_ancestor_of(parents.values())
    if common is None or country_code(common) is None:
        return None
    return _Evidence(common, matches[0] if len(paths) == 1 else None)


def _combined(evidence: list[_Evidence]) -> _Evidence:
    for kind in evidence:
        if kind.site is not None:
            return kind
    deepest = evidence[0].location
    for kind in evidence:
        if is_descendent(deepest, kind.location):
            deepest = kind.location
        elif not is_descendent(kind.location, deepest):
            common = _common_ancestor_of(kind.location for kind in evidence)
            if common is None:
                # One country under two regions (Indonesia): Scythebill fails here.
                common = _country_of(evidence[0].location)
            return _Evidence(common)
    return _Evidence(deepest)


def _place_at(placement: _Placement, evidence: _Evidence) -> None:
    site = evidence.site
    if site is None:
        placement.fixed = _Match(evidence.location)
        return
    sites = list(site.placement.sites[: site.index])
    outermost = placement.sites[0]
    site_name = site.placement.sites[site.index]
    if normalize_alias(outermost) == normalize_alias(site_name):
        # The same site: what's inside it in this text goes inside it.
        sites.append(site_name)
        sites.extend(placement.sites[1:])
    else:
        # Near the site ("Near Some Loch"): beside it.
        sites.extend(placement.sites)
    placement.fixed = site.placement.fixed
    placement.sites = sites


# ------------------------------------------------------------------ merging site names


def _merge_sites(
    placements: list[_Placement],
    final_sites: dict[_Placement, list[str]],
    notes: dict[_Placement, list[list[str]]],
) -> None:
    """Within one fixed parent, near-identical names become one, and each name goes at the
    end of the longest path written for it, if the others are shorter versions of it."""
    by_fixed: dict[_Match, list[_Placement]] = {}
    for placement in placements:
        if placement.fixed is not None:
            by_fixed.setdefault(placement.fixed, []).append(placement)
    for group in by_fixed.values():
        names = _SiteNames(group)
        for placement in group:
            path = names.final_path(placement)
            final_sites[placement] = [names.display_name(name) for name in path]
            notes[placement] = [names.other_spellings(name) for name in path]


class _SiteNames:
    def __init__(self, group: list[_Placement]) -> None:
        self.written: dict[_Placement, list[str]] = {}
        self.merged_into: dict[str, str] = {}
        self.spellings: dict[str, dict[str, int]] = {}
        self.paths: dict[str, list[str]] = {}
        for placement in group:
            normalized_sites = []
            for site in placement.sites:
                normalized = normalize_alias(site)
                normalized_sites.append(normalized)
                spellings = self.spellings.setdefault(normalized, {})
                spellings[site] = spellings.get(site, 0) + placement.entry.row_count
            self.written[placement] = normalized_sites
        self._merge_similar_names()
        for name in dict.fromkeys(self.merged_into.values()):
            path = longest_agreeing_path(self._ancestor_paths(name))
            if path is not None:
                self.paths[name] = path

    def final_path(self, placement: _Placement) -> list[str]:
        path = self._merged(self.written[placement])
        if not path:
            return path
        agreed = self.paths.get(path[-1])
        if agreed is None:
            return path
        return [*agreed, path[-1]]

    def other_spellings(self, name: str) -> list[str]:
        display = normalize_alias(self.display_name(name))
        return sorted(
            self._most_used_spelling(key)
            for key, into in self.merged_into.items()
            if into == name and key != display
        )

    def display_name(self, name: str) -> str:
        best: str | None = None
        best_count = -1
        for key, into in self.merged_into.items():
            if into != name:
                continue
            for spelling, count in self.spellings[key].items():
                if count > best_count or (
                    count == best_count and best is not None and spelling < best
                ):
                    best, best_count = spelling, count
        assert best is not None
        return best

    def _most_used_spelling(self, normalized: str) -> str:
        spellings = self.spellings[normalized]
        return min(spellings, key=lambda spelling: (-spellings[spelling], spelling))

    def _rows(self, normalized: str) -> int:
        return sum(self.spellings[normalized].values())

    def _merge_similar_names(self) -> None:
        by_rows = sorted(self.spellings, key=lambda name: (-self._rows(name), name))
        for name in by_rows:
            self.merged_into[name] = name
        for i, name in enumerate(by_rows):
            if self.merged_into[name] != name:
                continue
            for other in by_rows[i + 1 :]:
                if self.merged_into[other] != other or not similar(name, other):
                    continue
                self.merged_into[other] = name
                if longest_agreeing_path(self._ancestor_paths(name)) is None:
                    self.merged_into[other] = other  # written in different places

    def _ancestor_paths(self, name: str) -> list[list[str]]:
        found = []
        for sites in self.written.values():
            path = self._merged(sites)
            for i, merged in enumerate(path):
                if merged == name:
                    found.append(path[:i])
        return found

    def _merged(self, names: list[str]) -> list[str]:
        return [self.merged_into.get(name, name) for name in names]


def longest_agreeing_path(paths: Iterable[list[str]]) -> list[str] | None:
    """The longest path, if every other is a shorter version of it; else None."""
    paths = list(paths)
    longest: list[str] = []
    for path in paths:
        if len(path) > len(longest):
            longest = path
    for path in paths:
        if not _is_subsequence(path, longest):
            return None
    return longest


def _is_subsequence(shorter: list[str], longer: list[str]) -> bool:
    j = 0
    for name in shorter:
        while j < len(longer) and longer[j] != name:
            j += 1
        if j == len(longer):
            return False
        j += 1
    return True


def similar(first: str, second: str) -> bool:
    """Near-identical normalized names: at most one edit apart from 8 characters, two from
    12, and not differing in a word or number that makes them different places."""
    shorter = min(len(first), len(second))
    allowed = 2 if shorter >= 12 else 1 if shorter >= 8 else 0
    if allowed == 0 or abs(len(first) - len(second)) > allowed:
        return False
    if edit_distance(first, second) > allowed:
        return False
    if (set(first.split(" ")) ^ set(second.split(" "))) & _DISTINGUISHING_WORDS:
        return False
    return _DIGITS.findall(first) == _DIGITS.findall(second)


def edit_distance(first: str, second: str) -> int:
    """Insertions, deletions, substitutions and adjacent swaps."""
    rows = len(first) + 1
    columns = len(second) + 1
    distance = [[0] * columns for _ in range(rows)]
    for i in range(rows):
        distance[i][0] = i
    for j in range(columns):
        distance[0][j] = j
    for i in range(1, rows):
        for j in range(1, columns):
            cost = 0 if first[i - 1] == second[j - 1] else 1
            best = min(
                distance[i - 1][j] + 1, distance[i][j - 1] + 1, distance[i - 1][j - 1] + cost
            )
            if i > 1 and j > 1 and first[i - 1] == second[j - 2] and first[i - 2] == second[j - 1]:
                best = min(best, distance[i - 2][j - 2] + 1)
            distance[i][j] = best
    return distance[-1][-1]


def allowed_outliers(species_count: int) -> int:
    return min(max(1, species_count // 5), MAXIMUM_OUTLIERS)


# ------------------------------------------------------------------ places


def _country_of(location: Location) -> Location:
    """The outermost country containing a place, or the place if there's none."""
    country = location
    current: Location | None = location
    while current is not None:
        if current.type == "country":
            country = current
        current = current.parent
    return country


def _state_of(location: Location) -> Location:
    current: Location | None = location
    while current is not None:
        if current.type == "state":
            return current
        current = current.parent
    return location


def country_code(location: Location) -> str | None:
    """The code of the outermost country containing a place, or None."""
    code = None
    current: Location | None = location
    while current is not None:
        if current.type == "country":
            code = location_code(current)
        current = current.parent
    return code


def _is_country_or_state(location: Location) -> bool:
    return location.type in ("country", "state")


def _same_location(first: Location, second: Location) -> bool:
    if first is second:
        return True
    first_code = location_code(first)
    return first_code is not None and first_code == location_code(second)


def _path(location: Location) -> list[Location]:
    path = []
    current: Location | None = location
    while current is not None:
        path.append(current)
        current = current.parent
    return path[::-1]


def _common_ancestor(first: Location | None, second: Location | None) -> Location | None:
    """``Locations.getCommonAncestor`` (places with the same code are the same)."""
    if first is None or second is None:
        return None
    if _same_location(first, second):
        return first
    common = None
    for first_entry, second_entry in zip(_path(first), _path(second), strict=False):
        if not _same_location(first_entry, second_entry):
            break
        common = first_entry
    return common


def _common_ancestor_of(locations: Iterable[Location]) -> Location | None:
    root: Location | None = None
    for location in locations:
        root = location if root is None else _common_ancestor(root, location)
        if root is None:
            break
    return root


def _lat_long(entry: Entry) -> LatLong | None:
    return ImportedLocation(latitude=entry.latitude, longitude=entry.longitude).lat_long()
