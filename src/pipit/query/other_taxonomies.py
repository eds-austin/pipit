"""The sightings of a query in the list's other taxonomies, for Scythebill's "show all
taxonomies" option of the trip report and Save as spreadsheet.

``QueryProcessor.includingIncompatibleSightings`` keeps the matching sightings of taxonomies
other than the one queried (``QueryResults.incompatible``), each resolved in its own
taxonomy: the birds in eBird/Clements (as Scythebill resolves a base sighting), one of the
list's own taxonomies in itself. ``getIncompatibleTaxonomies`` and
``getIncompatibleTaxaAsList`` then give each taxonomy's taxa as their own list. Here each
other taxonomy gets a ``QueryResults`` of its own, which the writers treat as they treat the
main one.

Scythebill keys these by ``Taxonomy`` objects, which hash by identity, so with more than one
other taxonomy its order changes from run to run; Pipit's is the order given (the birds
first, then the list's own taxonomies in the list's order).
"""

from __future__ import annotations

from collections.abc import Sequence

from pipit.query.engine import Resolver
from pipit.query.results import QueryResults, ResultsBuilder
from pipit.taxa.mapped import MappedTaxonomy
from pipit.taxa.model import Taxonomy, TaxonType
from pipit.taxa.sighting_taxon import SightingTaxon

#: A taxonomy sightings can be in: its ID (None: the birds) and the taxonomy they're
#: resolved in.
OtherTaxonomy = tuple[str | None, Taxonomy]


def other_taxonomy_results(results: QueryResults, others: Sequence[OtherTaxonomy], *,
                           include_families: bool = True
                           ) -> list[tuple[str | None, QueryResults]]:  # fmt: skip
    """``getIncompatibleTaxonomies``, each (by ID) with its taxa (``getIncompatibleTaxaAsList``) and
    sightings, for the taxonomies in ``others`` that have some of ``results.incompatible``.
    Sightings are resolved as the query resolved its own (``resolveAll``: always, unless
    the query lists subspecies in a taxonomy of its own)."""
    depth = results.smallest_type
    resolve_all = depth is not TaxonType.SUBSPECIES or isinstance(results.taxonomy,
                                                                  MappedTaxonomy)  # fmt: skip
    found: list[tuple[str | None, QueryResults]] = []
    for taxonomy_id, taxonomy in others:
        sightings = [s for s in results.incompatible if s.taxonomy_id == taxonomy_id]
        if not sightings:
            continue
        resolver = Resolver(taxonomy, taxonomy_id)
        builder = ResultsBuilder()
        for sighting in sightings:
            taxon: SightingTaxon | None = sighting.taxon
            if resolve_all:
                taxon = resolver.sighting_at(sighting, depth)
                if taxon is None:
                    continue
            assert taxon is not None
            annotation = None if results.annotate is None else results.annotate(sighting, taxon)
            builder.add(sighting, taxon, annotation)
        other = QueryResults(taxonomy, builder, depth, results.countable, include_families)
        other.resolve = resolver
        other.annotate = results.annotate
        found.append((taxonomy_id, other))
    return found
