"""The list's own taxonomies: deleting one gives exactly Scythebill's file
(tools/oracle/TaxonomyOps.java on tests/fixtures/bsxm/taxonomies.bsxm: its sightings go, and a
visit left without sightings loses its details), and one undo takes it back."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, dump

from pipit.storage import integrity
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.taxonomy_ops import (
    TaxonomyError,
    delete_taxonomy,
    extended_taxonomy,
    list_taxonomies,
)


@pytest.fixture
def database(pack: Any, tmp_path: Path) -> Any:
    result = import_bsxm(FIXTURES / "taxonomies.bsxm", tmp_path / "t.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         pack.predefined_locations())  # fmt: skip
    with ListDatabase.open(result.list_path) as opened:
        yield opened


@pytest.mark.scythebill
def test_import_matches_scythebill(database: ListDatabase, tmp_path: Path) -> None:
    export_bsxm(database, tmp_path / "out.bsxm")
    expected = FIXTURES / "taxonomies.unchanged.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_list_taxonomies(database: ListDatabase) -> None:
    (mammals,) = list_taxonomies(database.connection)
    assert (mammals.taxonomy_id, mammals.name, mammals.sightings) == (
        "test-mammals",
        "Test Mammals",
        4,
    )
    assert mammals.species > 0 and mammals.credits == ("Made for tests",)
    assert mammals.link_title == "Example"
    taxonomy = extended_taxonomy(database.connection, "test-mammals")
    assert taxonomy is not None and taxonomy.get("spPanleo") is not None
    assert extended_taxonomy(database.connection, "nothing") is None


@pytest.mark.scythebill
def test_delete_matches_scythebill(database: ListDatabase, tmp_path: Path) -> None:
    before = dump(database.connection)
    with database.action("Delete Test Mammals") as connection:
        assert delete_taxonomy(connection, "test-mammals") == 4
    assert integrity.check(database.connection) == []
    assert list_taxonomies(database.connection) == []
    export_bsxm(database, tmp_path / "out.bsxm")
    expected = FIXTURES / "taxonomies.delete.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()
    database.undo()
    assert dump(database.connection) == before
    with pytest.raises(TaxonomyError), database.action("again") as connection:
        delete_taxonomy(connection, "nothing")


@pytest.mark.scythebill
def test_deleting_a_visits_last_sighting_drops_its_details(database: ListDatabase,
                                                           tmp_path: Path) -> None:  # fmt: skip
    """The Species screen's delete, as Scythebill's: the cave lion was the only sighting of
    its visit, so the visit's details go too (TaxonomyOps.java removeSighting:spPanspe)."""
    from pipit.storage.sighting_ops import delete_sighting

    (row,) = database.connection.execute(
        "SELECT id FROM sightings WHERE taxon_id = 'spPanspe'"
    ).fetchone()
    before = dump(database.connection)
    with database.action("Delete sighting") as connection:
        delete_sighting(connection, row)
    export_bsxm(database, tmp_path / "out.bsxm")
    expected = FIXTURES / "taxonomies.remove_sighting.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()
    database.undo()
    assert dump(database.connection) == before
