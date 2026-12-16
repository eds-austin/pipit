"""Checklist status report: the sightings at locations with a checklist whose species has
the status asked about there (not on the checklist, a rarity, endemic, ...), location by
location, and the species on the checklist the bird was perhaps really.

Ported from Scythebill's ``ChecklistStatusProblems``, ``ChecklistStatusChoice`` and
``ChecklistAlternatives`` (``ui/.../panels/reports``, c4a8d8b62).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from pipit.query.checklists import Checklist, Checklists
from pipit.query.engine import Resolver
from pipit.query.model import QSighting, QueryList
from pipit.query.results import taxonomy_index
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType
from pipit_taxonomy.taxa.sighting_taxon import Resolved, SightingTaxon, SightingTaxonType

#: ``ChecklistStatusChoice``, in Scythebill's order, with its label.
CHOICES = (
    ("NOT_FOUND", "Not on the checklist"),
    ("RARITY", "Rarity"),
    ("ENDEMIC", "Endemic"),
    ("ESCAPED", "Escaped"),
    ("EXTINCT", "Extinct"),
    ("INTRODUCED", "Introduced"),
    ("PROVISIONALLY_INTRODUCED", "Provisionally introduced"),
)
#: Sighting statuses the report leaves out.
_SKIPPED = frozenset({"notEstablished", "idUncertain", "domestic", "notAccepted"})
_SINGLE = (SightingTaxonType.SINGLE, SightingTaxonType.SINGLE_WITH_SECONDARY_SUBSPECIES)
#: How many alternatives the report lists (``MAXIMUM_ALTERNATIVES``).
MAXIMUM_ALTERNATIVES = 5


def matches(choice: str, status: str | None) -> bool:
    """``ChecklistStatusChoice.matches``: whether a species with ``status`` on a checklist
    (None: not on it) is one the choice looks for."""
    if choice == "NOT_FOUND":
        return status is None
    if choice == "RARITY":
        return status in ("RARITY", "RARITY_FROM_INTRODUCED")
    return status == choice


def suggests_misidentification(choice: str) -> bool:
    """``suggestsMisidentification``: sightings with this status are likely misidentified,
    so the report suggests related species on the checklist."""
    return choice in ("NOT_FOUND", "RARITY", "EXTINCT", "ESCAPED")


# ------------------------------------------------------------------ the problems


@dataclass(frozen=True, slots=True)
class Problems:
    """``ChecklistStatusProblems``: the locations with matching sightings, parents before
    what they contain, and at each its matching sightings (in the list's order) and their
    species (in the order first met)."""

    locations: list[str]
    sightings: dict[str, list[QSighting]]
    species: dict[str, list[Taxon]]

    def species_count(self, location: str) -> int:
        return len(self.species.get(location, ()))


def problems(query_list: QueryList, checklists: Checklists, taxonomy: Taxonomy, choice: str,
             resolver: Resolver | None = None, *,
             extended: str | None = None) -> Problems:  # fmt: skip
    """``ChecklistStatusProblems.compute``: every location with a checklist of its own
    (built-in or the list's, not one merged from others), with the sightings inside it whose
    species (a subspecies or group counts as its species; a sp. or hybrid of several never
    matches) has the chosen status there. A sighting counts under each such location it lies
    in (a state and its country). ``extended``: the list's own taxonomy reported on
    (``taxonomy`` is it), or None for the birds; only its sightings count."""
    resolve = resolver or Resolver(taxonomy, extended)
    with_checklist: dict[str, list[str]] = {}  # location -> it and its parents with checklists

    def checklist_places(xml_id: str) -> list[str]:
        if xml_id not in with_checklist:
            parent = query_list.parent.get(xml_id)
            above = [] if parent is None else checklist_places(parent)
            has = checklists.checklist(taxonomy, xml_id) is not None
            with_checklist[xml_id] = [xml_id, *above] if has else above
        return with_checklist[xml_id]

    by_location: dict[str, list[QSighting]] = {}
    for sighting in query_list.sightings:
        if not _is_candidate(sighting, resolve):
            continue
        assert sighting.location_xml_id is not None
        for location in checklist_places(sighting.location_xml_id):
            by_location.setdefault(location, []).append(sighting)
    found: dict[str, list[QSighting]] = {}
    species: dict[str, dict[str, Taxon]] = {}
    for location, sightings in by_location.items():
        checklist = checklists.checklist(taxonomy, location)
        if checklist is None or checklists.is_synthetic(location):
            continue
        matched: dict[SightingTaxon, Taxon | None] = {}
        for sighting in sightings:
            if sighting.taxon not in matched:
                matched[sighting.taxon] = _matching_species(sighting.taxon, resolve, taxonomy,
                                                            checklist, choice)  # fmt: skip
            taxon = matched[sighting.taxon]
            if taxon is not None:
                found.setdefault(location, []).append(sighting)
                species.setdefault(location, {}).setdefault(taxon.id, taxon)
    return Problems([location for location in _tree_order(query_list) if location in found],
                    found, {key: list(taxa.values()) for key, taxa in species.items()})  # fmt: skip


def matcher(query_list: QueryList, taxonomy: Taxonomy, location: str, checklist: Checklist,
            choice: str, *, resolver: Resolver | None = None,
            extended: str | None = None) -> Callable[[QSighting], bool]:  # fmt: skip
    """``ChecklistStatusProblems.matcher``: whether a sighting within ``location`` has a
    species with the chosen status on ``checklist`` (that location's). It tests each
    sighting afresh, so an edited sighting still matches unless the edit fixed it."""
    resolve = resolver or Resolver(taxonomy, extended)
    by_taxon: dict[SightingTaxon, bool] = {}

    def within(xml_id: str | None) -> bool:
        while xml_id is not None and xml_id != location:
            xml_id = query_list.parent.get(xml_id)
        return xml_id is not None

    def test(sighting: QSighting) -> bool:
        if not _is_candidate(sighting, resolve) or not within(sighting.location_xml_id):
            return False
        taxon = sighting.taxon
        if taxon not in by_taxon:
            by_taxon[taxon] = _matching_species(taxon, resolve, taxonomy, checklist,
                                                choice) is not None  # fmt: skip
        return by_taxon[taxon]

    return test


def _is_candidate(sighting: QSighting, resolve: Resolver) -> bool:
    """``isCandidate``: a sighting of the taxonomy reported on, with a location, and not an
    escapee, an uncertain or an unaccepted record."""
    return (resolve.compatible(sighting) and sighting.location_xml_id is not None
            and sighting.status not in _SKIPPED)  # fmt: skip


def _matching_species(taxon: SightingTaxon, resolve: Resolver, taxonomy: Taxonomy,
                      checklist: Checklist, choice: str) -> Taxon | None:  # fmt: skip
    """``matchingSpecies``: the species ``taxon`` is, if it has the chosen status on
    ``checklist``."""
    resolved = _as_single_species(taxon, resolve, taxonomy)
    if resolved is None or not matches(choice, checklist.status(resolved.sighting_taxon)):
        return None
    return resolved.taxon


def species_of(taxon: SightingTaxon, resolve: Resolver, taxonomy: Taxonomy) -> Taxon | None:
    """The one species a sighting's taxon is (a subspecies or group counts as its species),
    or None for a sp. or hybrid of several."""
    resolved = _as_single_species(taxon, resolve, taxonomy)
    return None if resolved is None else resolved.taxon


def _as_single_species(taxon: SightingTaxon, resolve: Resolver,
                       taxonomy: Taxonomy) -> Resolved | None:  # fmt: skip
    resolved = _as_species(resolve(taxon), taxonomy)
    return resolved if resolved is not None and resolved.type in _SINGLE else None


# ------------------------------------------------------------------ the old report's list


@dataclass(frozen=True, slots=True)
class StatusPlace:
    xml_id: str
    custom: bool  # the list's own checklist, not a built-in one
    species: list[Taxon]  # taxonomic order


def checklist_status(query_list: QueryList, checklists: Checklists, taxonomy: Taxonomy,
                     choice: str, resolver: Resolver | None = None, *,
                     extended: str | None = None) -> list[StatusPlace]:  # fmt: skip
    """Each location ``problems`` lists, whether its checklist is the list's own, and its
    species in taxonomic order (what the report showed before Scythebill c4a8d8b62)."""
    found = problems(query_list, checklists, taxonomy, choice, resolver, extended=extended)
    index = taxonomy_index(taxonomy)
    places = []
    for location in found.locations:
        checklist = checklists.checklist(taxonomy, location)
        assert checklist is not None
        places.append(
            StatusPlace(
                location,
                not checklist.built_in,
                sorted(found.species[location], key=lambda t: index[t.id]),
            )
        )
    return places


# ------------------------------------------------------------------ alternatives


@dataclass(frozen=True, slots=True)
class Alternative:
    """A species of the checklist the bird was perhaps really, and its status there."""

    species: Taxon
    status: str


#: ``rank``: natives first, then introduced species, then rarities; never the rest.
_STATUS_RANK = {"NATIVE": 0, "ENDEMIC": 0, "INTRODUCED": 1, "PROVISIONALLY_INTRODUCED": 1,
                "RARITY": 2, "RARITY_FROM_INTRODUCED": 2}  # fmt: skip
_WORDS = re.compile(r"[\s-]+")


def alternatives(species: Taxon, checklist: Checklist,
                 limit: int = MAXIMUM_ALTERNATIVES) -> list[Alternative]:  # fmt: skip
    """``ChecklistAlternatives.find``: other species of the family on the checklist (never
    another family's, nor extinct or escaped ones), ranked by being in the same genus, then
    sharing the last word of the English name ("Xenops", "Swift"), then closeness in the
    family's sequence, then status."""
    family = _ancestor(species, TaxonType.FAMILY)
    if family is None:
        return []
    sequence: list[Taxon] = []
    _add_species(family, sequence)
    position = next((i for i, other in enumerate(sequence) if other.id == species.id), -1)
    genus = _ancestor(species, TaxonType.GENUS)
    group = _name_group(species)
    ranked = []
    for i, other in enumerate(sequence):
        if i == position:
            continue
        status = checklist.status(SightingTaxon.single(other.id))
        if status is None or status not in _STATUS_RANK:
            continue
        key = (not (genus is not None and genus is _ancestor(other, TaxonType.GENUS)),
               not (group is not None and group == _name_group(other)),
               abs(i - position) if position >= 0 else 2**31 - 1,
               _STATUS_RANK[status])  # fmt: skip
        ranked.append((key, Alternative(other, status)))
    ranked.sort(key=lambda item: item[0])  # stable, as Java's sort
    return [alternative for _key, alternative in ranked[:limit]]


def stored_taxon(species: Taxon, extended: str | None) -> tuple[SightingTaxon, str | None]:
    """A species as a sighting changed to it stores it, and the sighting's taxonomy (None: the
    base): an AviList species as its Clements one, as ``getSightingTaxonInBaseTaxonomy`` gives
    it; a species of the list's own taxonomy ``extended`` in that taxonomy."""
    taxon = SightingTaxon.single(species.id)
    if extended is not None:
        return taxon, extended
    taxonomy = species.taxonomy
    if isinstance(taxonomy, MappedTaxonomy):
        mapped = taxonomy.mapping_of(taxon)
        if mapped is None:
            raise ValueError(f"{species.id} has no Clements species")
        return mapped, None
    return taxon, None


def _name_group(species: Taxon) -> str | None:
    """The last word of a species' English name, lowercased ("xenops"), or None."""
    name = species.common_name
    if not name or not name.strip():
        return None
    words = [word for word in _WORDS.split(name) if word]
    return words[-1].lower() if words else None


def _add_species(taxon: Taxon, found: list[Taxon]) -> None:
    """The species within ``taxon``, in taxonomic order."""
    if taxon.type <= TaxonType.SPECIES:
        found.append(taxon)
        return
    for child in taxon.children:
        _add_species(child, found)


def _ancestor(taxon: Taxon, taxon_type: TaxonType) -> Taxon | None:
    """``ancestorOfType``: the nearest ancestor at ``taxon_type``, if the first one at or
    above it is at it."""
    ancestor = taxon.parent
    while ancestor is not None and ancestor.type < taxon_type:
        ancestor = ancestor.parent
    return ancestor if ancestor is not None and ancestor.type is taxon_type else None


def _as_species(resolved: Resolved | None, taxonomy: Taxonomy) -> Resolved | None:
    if resolved is None:
        return None
    if resolved.smallest_type is not TaxonType.SPECIES:
        return resolved.parent_of_at_least_type(TaxonType.SPECIES).resolve_internal(taxonomy)
    return resolved


def _tree_order(query_list: QueryList) -> list[str]:
    """Locations as ``addInHierarchyOrder`` walks them: each root, then depth first."""
    children: dict[str | None, list[str]] = {}
    for xml_id, place in query_list.places.items():
        children.setdefault(place.parent, []).append(xml_id)
    order: list[str] = []
    stack = list(reversed(children.get(None, [])))
    while stack:
        xml_id = stack.pop()
        order.append(xml_id)
        stack.extend(reversed(children.get(xml_id, [])))
    return order
