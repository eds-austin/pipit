"""After a taxonomy upgrade: the notice, and resolving the sp. it left.

Ported from Scythebill's ``TaxonomyUpgradeNotice`` (the two lists it shows, and the offer to
resolve with checklists), ``ChecklistResolution`` (its eBird/Clements path: a sp. narrowed to
the species on the sighting's nearest built-in checklist), ``ChecklistResolutionResults``
("X will become Y") and the choices ``SpResolverComboBox`` gives a sp. on the Resolve splits
screen. As in Scythebill, all of it works in eBird/Clements, whatever the display taxonomy.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cmp_to_key

from pipit.output.names import ordered_taxa
from pipit.query.checklists import Checklists
from pipit.query.model import QSighting
from pipit.query.sorting import taxonomic_comparator
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType, parent_of_type
from pipit_taxonomy.taxa.sighting_taxon import Resolved, SightingTaxon, SightingTaxonType

#: The species on the nearest built-in checklist of a place (None: there is none, or no place).
NearestChecklist = Callable[["str | None"], "frozenset[str] | None"]


def still_sp(base: Taxonomy, taxa: Iterable[SightingTaxon]) -> list[Resolved]:
    """``TaxonomyUpgradeNotice.getTaxonNames``: the taxa that are a sp. in ``base``, in
    taxonomic order (the notice lists only these, the taxa to check included)."""
    compare = taxonomic_comparator(base)
    found = [
        resolved
        for resolved in (taxon.resolve_internal(base) for taxon in set(taxa))
        if resolved.type is SightingTaxonType.SP
    ]
    found.sort(key=cmp_to_key(compare))
    distinct: list[Resolved] = []
    for resolved in found:  # a TreeSet: one of each that compares equal
        if not distinct or compare(distinct[-1], resolved) != 0:
            distinct.append(resolved)
    return distinct


@dataclass(frozen=True, slots=True)
class Becomes:
    """One line of ``ChecklistResolutionResults``: a sp. and what it will become."""

    before: Resolved
    after: tuple[Resolved, ...]


@dataclass(frozen=True, slots=True)
class ChecklistPlan:
    """What ``ChecklistResolution.attemptChecklistResolution`` found."""

    #: The sightings that change (row, new taxon), in list order.
    changes: tuple[tuple[int, SightingTaxon], ...]
    #: Of those, how many are still a sp. (narrowed, but not to one species).
    still_sp: int
    #: The sightings to resolve that no checklist narrows.
    unchanged: int
    #: The sp. left to resolve by hand afterwards.
    remaining: frozenset[SightingTaxon]
    becomes: tuple[Becomes, ...]

    @property
    def considered(self) -> int:
        return self.unchanged + len(self.changes)

    @property
    def resolved(self) -> int:
        return len(self.changes) - self.still_sp


def plan_checklist_resolution(
    base: Taxonomy,
    sightings: Iterable[QSighting],
    to_resolve: frozenset[SightingTaxon],
    nearest: NearestChecklist,
) -> ChecklistPlan | None:
    """``attemptChecklistResolution`` for eBird/Clements, without excluded statuses: each
    sighting of a sp. in ``to_resolve`` keeps the IDs whose species is on its location's
    nearest built-in checklist, when some but not all are. None when nothing changes."""
    changes: list[tuple[int, SightingTaxon]] = []
    mappings: dict[SightingTaxon, dict[SightingTaxon, None]] = {}
    remaining: set[SightingTaxon] = set()
    still = 0
    unchanged = 0
    for sighting in sightings:
        old = sighting.taxon
        if sighting.taxonomy_id is not None or old not in to_resolve:
            continue
        checklist = nearest(sighting.location_xml_id)
        if checklist is None:
            remaining.add(old)
            unchanged += 1
            continue
        new = narrow(base, old, checklist)
        if new is None:
            mappings.setdefault(old, {})[old] = None
            remaining.add(old)
            unchanged += 1
            continue
        mappings.setdefault(old, {})[new] = None
        changes.append((sighting.row, new))
        if new.type is SightingTaxonType.SP:
            still += 1
            remaining.add(new)
    if not changes:
        return None
    return ChecklistPlan(
        tuple(changes), still, unchanged, frozenset(remaining), _becomes(base, mappings)
    )


def narrow(base: Taxonomy, taxon: SightingTaxon, checklist: frozenset[str]) -> SightingTaxon | None:
    """``resolveAgainstChecklist`` (eBird/Clements): the IDs whose species is on the
    checklist, when some but not all are; otherwise None."""
    plausible = [
        taxon_id
        for taxon_id in taxon.ids
        if parent_of_type(base[taxon_id], TaxonType.SPECIES).id in checklist
    ]
    if not plausible or len(plausible) == len(taxon.ids):
        return None
    return SightingTaxon.possibly_sp(plausible)


def _becomes(
    base: Taxonomy, mappings: dict[SightingTaxon, dict[SightingTaxon, None]]
) -> tuple[Becomes, ...]:
    """``ChecklistResolutionResults``: by the sp., in taxonomic order, each with what it
    becomes in taxonomic order, leaving out the sp. no checklist changed."""
    key = cmp_to_key(taxonomic_comparator(base))
    lines = []
    for before, afters in mappings.items():
        resolved = before.resolve_internal(base)
        if list(afters) == [before]:
            continue
        after = sorted((a.resolve_internal(base) for a in afters), key=key)
        lines.append(Becomes(resolved, tuple(after)))
    lines.sort(key=lambda line: key(line.before))
    return tuple(lines)


def to_resolve(base: Taxonomy, sps: Iterable[SightingTaxon]) -> frozenset[SightingTaxon]:
    """The notice's ``sightingTaxaToUpgrade``: the upgrade's sp. that are still a sp."""
    return frozenset(t for t in sps if t.resolve_internal(base).type is SightingTaxonType.SP)


def in_taxonomy(display: Taxonomy, base: Taxonomy, taxon: SightingTaxon) -> Resolved | None:
    """``SightingTaxon.resolve``: a base sighting's taxon as ``display`` has it."""
    if isinstance(display, MappedTaxonomy):
        return display.resolve_into(taxon)
    return taxon.resolve_internal(base)


def resolve_groups(
    display: Taxonomy,
    base: Taxonomy,
    sightings: Iterable[QSighting],
    taxa: frozenset[SightingTaxon],
) -> list[tuple[Resolved, list[QSighting]]]:
    """Resolve splits' groups, in the bird taxonomy you prefer, as ``ResolveTaxaPanel`` is
    shown in it: the sightings of a sp. still to resolve, by that sp. as ``display`` has it,
    in its taxonomic order (``ResolvedComparator``; ones that compare equal are one group).
    Only those still a sp. there: in AviList, a sp. that AviList doesn't split is hidden
    (``getQueryDefinition``'s ``MappedTaxonomy`` predicate)."""
    found: dict[SightingTaxon, tuple[Resolved, list[QSighting]]] = {}
    for sighting in sightings_to_resolve(sightings, taxa):
        resolved = in_taxonomy(display, base, sighting.taxon)
        if resolved is None or resolved.type is not SightingTaxonType.SP:
            continue
        found.setdefault(resolved.sighting_taxon, (resolved, []))[1].append(sighting)
    compare = taxonomic_comparator(display)

    def by_taxon(a: tuple[Resolved, list[QSighting]], b: tuple[Resolved, list[QSighting]]) -> int:
        return compare(a[0], b[0])

    ordered = sorted(found.values(), key=cmp_to_key(by_taxon))
    groups: list[tuple[Resolved, list[QSighting]]] = []
    for resolved, group in ordered:  # a TreeMap: one entry for those that compare equal
        if groups and compare(groups[-1][0], resolved) == 0:
            groups[-1][1].extend(group)
        else:
            groups.append((resolved, list(group)))
    return groups


def choices_of(resolved: Resolved) -> list[Resolved]:
    """``SpResolverComboBox`` for a sp. as shown: each of its taxa (after "Keep as sp."),
    in taxonomic order (``MultipleResolved.resolvedTaxa``)."""
    return [Resolved.of(t) for t in ordered_taxa(resolved)]


def to_base(display: Taxonomy, chosen: Resolved) -> SightingTaxon:
    """``getSightingTaxonInBaseTaxonomy``: a choice made in ``display``, as a sighting stores
    it (an AviList taxon mapped back to eBird/Clements)."""
    if isinstance(display, MappedTaxonomy):
        mapped = display.mapping_of(chosen.sighting_taxon)
        if mapped is None:
            raise ValueError(f"{chosen.sighting_taxon} has no mapping in {display.base.id}")
        return mapped
    return chosen.sighting_taxon


def sightings_to_resolve(
    sightings: Iterable[QSighting], taxa: frozenset[SightingTaxon]
) -> list[QSighting]:
    """The Resolve splits screen's sightings (``ResolveTaxaPanel``'s query): those of a sp.
    still to resolve."""
    return [s for s in sightings if s.taxonomy_id is None and s.taxon in taxa]


def nearest_checklist(checklists: Checklists, taxonomy_id: str) -> NearestChecklist:
    """``getNearestBuiltInChecklist``'s species for a sighting's place, cached by place."""
    cache: dict[str, frozenset[str] | None] = {}

    def lookup(location_xml_id: str | None) -> frozenset[str] | None:
        if location_xml_id is None:  # no place, no checklist
            return None
        if location_xml_id not in cache:
            cache[location_xml_id] = checklists.nearest_built_in_species(
                taxonomy_id, location_xml_id
            )
        return cache[location_xml_id]

    return lookup
