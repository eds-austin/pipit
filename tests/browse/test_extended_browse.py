"""Browsing the list's own taxonomy (the test mammals in tests/fixtures/bsxm/taxonomies.bsxm):
only its sightings, rolled up to its species, and each location's species count; the birds
leave them out."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pipit.browse.locations import SpeciesRollup, extended_species_counts, species_at
from pipit.domain.locations import predefined_locations
from pipit.entry.taxa import EntryTaxa
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.taxonomy_ops import extended_taxonomy

FIXTURE = Path(__file__).parents[1] / "fixtures" / "bsxm" / "taxonomies.bsxm"


@pytest.mark.scythebill
def test_browse_the_lists_own_taxonomy(pack: Any, tmp_path: Path) -> None:
    result = import_bsxm(FIXTURE, tmp_path / "t.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        connection = database.connection
        taxonomy = extended_taxonomy(connection, "test-mammals")
        assert taxonomy is not None
        taxa = EntryTaxa(taxonomy, taxonomy)
        seen = species_at(connection, taxa, None, SpeciesRollup(taxa), taxonomy_id="test-mammals")
        assert [(s.key, s.common, s.sightings) for s in seen] == [
            ("spPanleo", "Lion", 3),
            ("spPanspe", "Cave Lion", 1),
        ]
        birds, _ = pack.load_base_and_avilist()
        bird_taxa = EntryTaxa(birds, birds)
        bird_keys = {s.key for s in species_at(connection, bird_taxa, None)}
        assert bird_keys and not bird_keys & {"spPanleo", "spPanspe"}
        counts = extended_species_counts(connection, taxa, "test-mammals")
        rows = dict(connection.execute("SELECT xml_id, id FROM locations"))
        assert counts[rows["coast"]] == 1  # the Coast and the Dunes inside it: lions
        assert counts[rows["lakmer"]] == 1
        assert counts[rows["_scyco_GB-ENG-KEN"]] == 1  # Kent (built-in on import): a cave lion
        assert counts[rows["_ct_unista"]] == 1  # the United States: lions, counted once
