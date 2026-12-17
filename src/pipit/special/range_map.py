"""A species' range map: each region coloured by the species' checklist status there, and the
location being checked outlined, to compare. Ported from Scythebill's ``SpeciesRangeResult``,
``SpeciesRangeMapPanel`` (as ``ChecklistStatusReportPanel`` shows it) and the ``CHECKLIST``
render tier of ``ChoroplethMapPanel`` (``checklistStateCountries``,
``worldwideBoundariesForTier``, ``statesForDrillDown``, ``RussianRegions``,
``StateGroupChecklists.statesForChecklistMap``, ``scopedEnvelope`` and ``paintHighlights``'
marked regions), with no Qt.

The regions are the finest the built-in checklists go: the states of the countries with state
checklists, Russia as its European and Asian halves, the UK as its four countries, and every
other country whole. A country with state checklists whose only entry for the species is the
country itself is drawn whole, in its status, so a rarity with no known state still shows.
The bucketing (``species_range``) is the lifers map's, so a promoted region such as Réunion
has its own status.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pipit.maps.clip import WorldBox
from pipit.maps.geography import MapGeography, Piece
from pipit.output.print_html import CHECKLIST_TEXT
from pipit.query.checklists import STATE_CHECKLIST_COUNTRIES, STATE_GROUP_CHECKLISTS, Checklists
from pipit.special.lifers_map import STATUS_PRIORITY, LifersMap, MapCodes
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType

#: ``SpeciesRangeMapPanel.DRILLDOWN_COUNTRIES``: Russia's checklists are split into Europe and
#: Asia, and a range can fall in only one half.
STATE_COUNTRIES = STATE_CHECKLIST_COUNTRIES | {"RU"}
#: ``STATE_NAMES_WITHOUT_COUNTRY``: whose states are named alone ("California"); the others'
#: with their country ("Kalimantan, Indonesia").
STATE_NAMES_WITHOUT_COUNTRY = frozenset({"US", "CA", "AU", "GB", "SH"})
#: ``EXCLUDED_FROM_ZOOM_FIT``: fitting them in stretches the view across the Pacific, so the
#: fit leaves them out unless they're all there is.
NOT_FITTED = frozenset({"US-AK", "US-HI"})
#: ``MINIMUM_FIT_SPAN_DEGREES``: the least longitude a fitted range spans, so an island's
#: range still shows its neighbours.
MIN_FIT_SPAN_DEGREES = 20.0
#: ``MAP_REGION_*``: the regions drawn for groups of states.
GROUP_NAMES = {"RU-Europe": "European Russia", "RU-Asia": "Asian Russia",
               "MY-PEN": "Peninsular Malaysia"}  # fmt: skip
#: A region's name, given its code and Natural Earth's name for it.
RegionNames = Callable[[str, str], str]


def status_text(status: str) -> str:
    """``Messages.getText(Checklist.Status)``: "Regular", "Endemic", "Not established"..."""
    return CHECKLIST_TEXT[status]


def has_range_map(checklists: Checklists, taxonomy: Taxonomy, taxon: Taxon) -> bool:
    """``TransposedChecklists.hasTransposedChecklistEntry``: ``taxon`` is a species that some
    checklist of ``taxonomy`` lists, with any status (the species info's "Range:" then links
    to its map)."""
    return (taxon.type is TaxonType.SPECIES and checklists.has_checklists(taxonomy)
            and bool(checklists.transposed(taxonomy).get(taxon.id)))  # fmt: skip


@dataclass(frozen=True, slots=True)
class RangeRegion:
    piece: Piece  # what's drawn; its group is the code its status is read from
    name: str
    status: str | None  # the species' status there, or None


@dataclass(frozen=True, slots=True)
class RangeMap:
    regions: list[RangeRegion]
    statuses: list[str]  # every status the species has somewhere, highest priority first
    fit: list[str]  # the groups the view fits
    marked: list[Piece]  # the outlined location, drawn as one shape (none: not on the map)
    marked_extent: WorldBox | None  # its bounding box, which the view fits too

    @property
    def empty(self) -> bool:
        """``isEmpty``: no checklist lists the species anywhere."""
        return not self.statuses


def state_countries(result: LifersMap) -> frozenset[str]:
    """``checklistStateCountries``: the countries drawn as their states, less any whose only
    entry is the bare country code (Indonesia's and Russia's halves are hyphenated, so a
    country with only those is still drawn as its states)."""
    codes = result.by_region
    return frozenset(country for country in STATE_COUNTRIES
                     if country not in codes
                     or any(code.startswith(country + "-") for code in codes))  # fmt: skip


def drawn(geography: MapGeography, as_states: frozenset[str],
          halves: dict[str, list[str]]) -> list[Piece]:  # fmt: skip
    """What the map draws, as pieces whose group is the code their status is read from: the
    states of ``as_states`` (the UK's four countries; Russia's states grouped by half;
    Peninsular Malaysia's as one group), each other country whole. A state that's also drawn
    as a country is left to the country."""
    countries = geography.regions("country")
    promoted = {region.code for region in countries}
    states: dict[str, list[int]] = {}
    for i, region in enumerate(geography.regions("state")):
        if region.parent is not None and region.code not in promoted:
            states.setdefault(region.parent, []).append(i)
    groups = {state: group for group, members in STATE_GROUP_CHECKLISTS.items()
              for state in members}  # fmt: skip
    for half, members in halves.items():
        if half.startswith("RU-"):
            groups.update(dict.fromkeys(members, half))
    found: list[Piece] = []
    for i, country in enumerate(countries):
        code = country.code
        if code not in as_states:
            found.append(Piece("country", i, code, code))
        elif code == "GB":
            found += [Piece("uk", j, r.code, r.code) for j, r in enumerate(geography.regions("uk"))]
        else:
            for j in states.get(code, []):
                state = geography.regions("state")[j].code
                found.append(Piece("state", j, state, groups.get(state, state)))
    return found


def range_map(geography: MapGeography, result: LifersMap, codes: MapCodes, names: RegionNames,
              marked_code: str | None = None) -> RangeMap:  # fmt: skip
    """The map of ``result`` (``species_range``), with ``marked_code``'s region outlined."""
    pieces = drawn(geography, state_countries(result), codes.halves)
    country_names = {r.code: names(r.code, r.name) for r in geography.regions("country")}
    regions: list[RangeRegion] = []
    for piece in pieces:
        region = geography.regions(piece.tier)[piece.index]
        name = GROUP_NAMES.get(piece.group) or names(piece.code, region.name)
        country = piece.code.split("-", 1)[0]
        if (
            piece.tier == "state"
            and country not in STATE_NAMES_WITHOUT_COUNTRY
            and (piece.group not in GROUP_NAMES)
        ):
            name = f"{name}, {country_names.get(country, country)}"
        statuses = result.for_country(piece.group)
        status = next(iter(statuses.values()), None)
        regions.append(RangeRegion(piece, name, status))
    with_status = {r.piece.group for r in regions if r.status is not None}
    fit = sorted(with_status - NOT_FITTED) or sorted(with_status)
    found = {status for taxa in result.by_region.values() for status in taxa.values()}
    outlined = marked(geography, pieces, marked_code)
    return RangeMap(regions, sorted(found, key=lambda s: -STATUS_PRIORITY[s]), fit, outlined,
                    geography.pieces_extent(outlined))  # fmt: skip


def marked(geography: MapGeography, pieces: list[Piece], code: str | None) -> list[Piece]:
    """The pieces that outline ``code``: those drawn as it (or as a group named for it); else
    the nearest region above it that's drawn (a county's state, a state's country); else a
    country drawn as its states, whole."""
    if not code:
        return []
    candidate = code
    while True:
        found = [p for p in pieces if candidate in (p.code, p.group)]
        if found:
            return found
        if "-" not in candidate:
            break
        candidate = candidate.rsplit("-", 1)[0]
    for i, country in enumerate(geography.regions("country")):
        if country.code == candidate:
            return [Piece("country", i, candidate, candidate)]
    return []
