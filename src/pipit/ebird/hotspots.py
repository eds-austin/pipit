"""eBird hotspots for a new location: which region to ask eBird about, the hotspots whose
names match the location's, and where the location belongs once one is chosen.

Ported from Scythebill ``ui/.../locationapi/ebird/EBirdGeocoder.java`` (``geocode``,
``EBirdHotspots.findByName``, ``normalizeName``, ``findPreferredParent``). Scythebill asks
through its own server; Pipit asks eBird directly with the user's key
(``EBirdApi.region_hotspots``), and only when they have turned eBird on.
"""

from __future__ import annotations

import csv
import io
import re
import time
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from pipit.domain.locations import PREDEFINED_PREFIX, PredefinedLocation, PredefinedLocations
from pipit.domain.locations import location_code as _location_code
from pipit.domain.report import Location

#: eBird's list for these is megabytes: Scythebill asks for a state or county instead.
TOO_MANY_HOTSPOTS = frozenset({"US"})
#: ``Locations.SCYTHEBILL_ONLY_LOCATION_CODES``: codes Scythebill made up, never sent to eBird.
SCYTHEBILL_ONLY_CODES = frozenset({"ES-CEUMEL", "CL-VS-Easter", "CL-VS-JuanFernandez",
                                   "AU-TAS-Macquarie", "ZA-WC-EdwardMarion",
                                   "YE-HD-SOC"})  # fmt: skip
#: ``Locations.SCYTHEBILL_ONLY_ISLAND_STATES``: those far-offshore islands eBird files inside a
#: mainland state, with that state's code (eBird lists their hotspots with the state's).
SCYTHEBILL_ONLY_ISLAND_STATES = {"AU-TAS-Macquarie": "AU-TAS", "CL-VS-JuanFernandez": "CL-VS",
                                 "CL-VS-Easter": "CL-VS", "YE-HD-SOC": "YE-HD",
                                 "ZA-WC-EdwardMarion": "ZA-WC"}  # fmt: skip
#: eBird asks that its hotspot lists be cached for an hour.
CACHE_SECONDS = 3600.0


def _strip_accents(text: str) -> str:
    """``StringUtils.stripAccents``: decomposed, combining marks dropped (and ``ł``)."""
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return stripped.replace("Ł", "L").replace("ł", "l")


_REMOVE = re.compile("[.'\u02bb]")  # ʻokina: CharMatcher.anyOf(".'\u02bb")  # noqa: RUF003
_SPACES = re.compile(r"[\s\-]+")


def normalize_name(name: str) -> str:
    """``normalizeName``: no accents, lower case, no periods or apostrophes, runs of spaces
    and hyphens as one space; "road", "mountain", "mount" and "saint" shortened."""
    normalized = _strip_accents(name).lower()
    normalized = _REMOVE.sub("", normalized)
    normalized = _SPACES.sub(" ", normalized).strip()
    for long, short in (("road", "rd"), ("mountain", "mt"), ("mount", "mt"), ("saint", "st")):
        normalized = normalized.replace(long, short)
    return normalized


def remove_parentheses(name: str) -> str:
    """``removeParentheses``: each "(...)" taken out (an unclosed one to the end)."""
    while (first := name.find("(")) >= 0:
        last = name.find(")", first)
        name = name[:first] if last < 0 else name[:first] + name[last + 1 :]
        name = name.strip()
    return name


def _is_space(character: str) -> bool:
    return character.isspace() or character == "-"


def _starts_with(normalized_name: str, normalized: str) -> bool:
    if not normalized_name.startswith(normalized):
        return False
    return len(normalized_name) == len(normalized) or _is_space(normalized_name[len(normalized)])


def _ends_with(normalized_name: str, normalized: str) -> bool:
    if not normalized_name.endswith(normalized):
        return False
    if len(normalized_name) == len(normalized):
        return True
    return _is_space(normalized_name[len(normalized_name) - len(normalized) - 1])


@dataclass(frozen=True, slots=True)
class Hotspot:
    """One row of eBird's hotspot list (``ref/hotspot/{region}?fmt=csv``)."""

    location_id: str  # "L123456"
    country: str  # "US"
    state: str  # "US-CA"
    county: str  # "US-CA-001", or "" where eBird has none
    latitude: str
    longitude: str
    name: str
    normalized: str = field(compare=False, default="")
    alternate: str = field(compare=False, default="")

    @staticmethod
    def from_row(row: list[str]) -> Hotspot:
        name = row[6]
        normalized = normalize_name(name)
        return Hotspot(row[0], row[1], row[2], row[3], row[4], row[5], name,
                       normalized, remove_parentheses(normalized))  # fmt: skip


def parse_hotspots(body: bytes) -> list[Hotspot]:
    """eBird's CSV hotspot list (no header); short rows are skipped."""
    text = body.decode("utf-8-sig")
    return [Hotspot.from_row(row) for row in csv.reader(io.StringIO(text)) if len(row) >= 7]


def find_by_name(hotspots: Iterable[Hotspot], name: str) -> list[Hotspot]:
    """``findByName``: a hotspot whose whole name (or its name without parentheses) is the
    name alone; otherwise every hotspot whose name starts or ends with it as whole words."""
    normalized = normalize_name(name)
    if not normalized:
        return []
    found: list[Hotspot] = []
    for hotspot in hotspots:
        if normalized in (hotspot.normalized, hotspot.alternate):
            return [hotspot]
        if (
            _starts_with(hotspot.normalized, normalized)
            or _ends_with(hotspot.normalized, normalized)
            or _starts_with(hotspot.alternate, normalized)
            or _ends_with(hotspot.alternate, normalized)
        ):
            found.append(hotspot)
    return found


# ------------------------------------------------------------------ where it goes


@dataclass(frozen=True, slots=True)
class Placement:
    """Where a new location goes: inside ``parent`` (in the list), after creating the
    built-in locations in ``create`` below it, each inside the one before."""

    parent: Location
    create: tuple[PredefinedLocation, ...] = ()

    @property
    def innermost_code(self) -> str | None:
        """The eBird code of what the location ends up directly inside."""
        if self.create:
            return self.create[-1].code
        return _location_code(self.parent)


def _pending(parent: Location, created: PredefinedLocation) -> Location:
    """A built-in location not yet in the list, as Scythebill's ``create`` would make it."""
    return Location(f"_{PREDEFINED_PREFIX}_{created.code}", created.name, created.type,
                    parent=parent, ebird_code=created.code)  # fmt: skip


def innermost(placement: Placement) -> Location:
    """What the new location goes directly inside (built-in ones still to create made up)."""
    location = placement.parent
    for created in placement.create:
        location = _pending(location, created)
    return location


def lookup_region(placement: Placement) -> str | None:
    """``geocode``'s region: the code of the nearest location (from the new one's parent
    up) that has one, a far-offshore island's being its state's. None when there's none, it's
    a whole country eBird lists too many hotspots for (the US), or a code eBird doesn't
    have."""
    location: Location | None = innermost(placement)
    while location is not None:
        code = _location_code(location)
        if code is not None:
            code = SCYTHEBILL_ONLY_ISLAND_STATES.get(code, code)
            return None if code in TOO_MANY_HOTSPOTS or code in SCYTHEBILL_ONLY_CODES else code
        location = location.parent
    return None


def place_for(
    placement: Placement,
    hotspot: Hotspot,
    predefined: PredefinedLocations,
    by_code: Callable[[str], Location | None],
) -> Placement:
    """``findPreferredParent``: a new location inside a country goes into the hotspot's state,
    and one inside anything but a county into the hotspot's county, when those are
    built-in locations there (``by_code`` finds one already in the list). A location inside
    one of the user's own locations stays put, as does one inside a location without a code."""
    current = innermost(placement)
    if _location_code(current) is None:
        return placement

    def child(code: str) -> None:
        nonlocal placement, current
        match = next((p for p in predefined.children(current) if p.code == code), None)
        if match is None:
            return
        existing = by_code(code)
        if existing is not None:  # ``create`` returns one already in the list
            placement = Placement(existing)
            current = existing
        else:
            placement = Placement(placement.parent, (*placement.create, match))
            current = _pending(current, match)

    if current.type == "country" and hotspot.state:
        child(hotspot.state)
    if current.type != "county" and hotspot.county:
        child(hotspot.county)
    return placement


# ------------------------------------------------------------------ cache


class HotspotCache:
    """Each region's hotspots, kept for an hour (``resultCache``); failures aren't kept."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._entries: dict[str, tuple[float, list[Hotspot]]] = {}

    def get(self, region: str) -> list[Hotspot] | None:
        entry = self._entries.get(region)
        if entry is None or self._clock() - entry[0] > CACHE_SECONDS:
            return None
        return entry[1]

    def put(self, region: str, hotspots: list[Hotspot]) -> None:
        self._entries[region] = (self._clock(), hotspots)


def county_name(
    hotspot: Hotspot, predefined: PredefinedLocations, by_code: Callable[[str], Location | None]
) -> str:
    """The name of the hotspot's county ("Alameda"), or "" if it has none Pipit knows."""
    if not hotspot.county:
        return ""
    found = by_code(hotspot.county)
    if found is not None:
        return found.name
    state = by_code(hotspot.state)
    if state is None:
        return ""
    return next((p.name for p in predefined.children(state) if p.code == hotspot.county), "")
