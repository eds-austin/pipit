"""What query results keep per taxonomy, without a data pack."""

from __future__ import annotations

import gc
import weakref

from pipit.query.results import QueryResults, ResultsBuilder, taxonomy_index
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType


def _taxonomy() -> Taxonomy:
    taxonomy = Taxonomy("test", "Test")
    aves = taxonomy.add("classAve", TaxonType.CLASS, "Aves", None)
    order = taxonomy.add("ordA", TaxonType.ORDER, "A", aves)
    family = taxonomy.add("famA", TaxonType.FAMILY, "A", order)
    genus = taxonomy.add("geA", TaxonType.GENUS, "A", family)
    taxonomy.add("spAa", TaxonType.SPECIES, "a", genus)
    return taxonomy


def test_a_taxonomy_is_freed_after_it_is_queried() -> None:
    """Opening a list loads its taxonomies again, so indexes that outlive a taxonomy (or keep
    it alive) add about 70 MB for each list opened (#158)."""
    taxonomy = _taxonomy()
    assert taxonomy_index(taxonomy) == {"classAve": 0, "ordA": 1, "famA": 2, "geA": 3, "spAa": 4}
    assert taxonomy_index(taxonomy) is taxonomy_index(taxonomy)  # computed once
    results = QueryResults(
        taxonomy, ResultsBuilder(sightings={"spAa": []}), TaxonType.SPECIES, None
    )
    assert [resolved.taxon.id for resolved in results.taxa] == ["famA", "spAa"]

    freed = weakref.ref(taxonomy)
    del taxonomy, results
    gc.collect()
    assert freed() is None
