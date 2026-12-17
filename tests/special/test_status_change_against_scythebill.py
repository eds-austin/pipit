"""The checklist status report's Change to a possible alternative, saved exactly as Scythebill
saves it (tools/oracle/ChangeSightings.java: ``changeSelectedSightingsTo``, then save): a
species' sightings at a location (one an sp. of its subspecies), a subspecies, a trip's
sighting, an AviList species (stored as its Clements one), and a mammal of the list's own
taxonomy. The species case goes through the report's browser, which gathers the sightings."""

from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.output.names import PlaceNames
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.special.checklist_status import stored_taxon
from pipit.special.status_browser import StatusBrowser
from pipit.storage import integrity
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.repository import load_extended_taxonomies
from pipit.storage.sighting_ops import change_taxa

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPECTED = FIXTURES / "oracle" / "checklist_status"

#: name, list, taxonomy, the species changed to, the sightings (positions; None: through the
#: browser, Costa Rica's Common Ostriches)
CASES = [
    ("species", "checklist_status", "clements", "spStrutmol", None),
    ("subspecies", "checklist_status", "clements", "spFratecor", [91]),
    ("trip", "checklist_status", "clements", "spCairimos", [82]),
    ("avilist", "checklist_status", "avilist", "spRamosvio", [95]),
    ("mammals", "queries_mammals", "test-mammals-q", "sp0022", [6001]),
]


@pytest.mark.scythebill
@pytest.mark.parametrize(("name", "listed", "taxonomy_id", "species_id", "positions"), CASES,
                         ids=[case[0] for case in CASES])  # fmt: skip
def test_change_matches_scythebill(pack: Any, tmp_path: Path, name: str, listed: str,
                                   taxonomy_id: str, species_id: str,
                                   positions: list[int] | None) -> None:  # fmt: skip
    result = import_bsxm(FIXTURES / "bsxm" / f"{listed}.bsxm", tmp_path / "l.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        query_list = load_query_list(database.connection)
        clements, avilist = pack.load_base_and_avilist()
        taxonomies = {"clements": clements, "avilist": avilist}
        taxonomies.update((t.id, t) for t in load_extended_taxonomies(database.connection))
        taxonomy = taxonomies[taxonomy_id]
        extended = taxonomy_id if taxonomy_id not in ("clements", "avilist") else None
        if positions is None:
            checklists = Checklists(pack, database.connection, query_list)
            browser = StatusBrowser(query_list, checklists, taxonomy, "NOT_FOUND",
                                    PlaceNames(query_list.places))  # fmt: skip
            assert browser.choose("_ct_cosric")
            browser.choose_species([row.species.id for row in browser.species].index("spStrutcam"))
            targets = browser.change_targets()
        else:
            targets = [query_list.sightings[i] for i in positions]
        assert targets
        taxon, stored_in = stored_taxon(taxonomy[species_id], extended)
        with database.action("Change") as writing:
            change_taxa(writing, [(s.row, taxon) for s in targets], stored_in)
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
    want = gzip.decompress((EXPECTED / f"change_{name}.scythebill.bsxm.gz").read_bytes())
    assert (tmp_path / "out.bsxm").read_bytes() == want
