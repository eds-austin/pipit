"""The list's own taxonomies: deleting one gives exactly Scythebill's file
(tools/oracle/TaxonomyOps.java on tests/fixtures/bsxm/taxonomies.bsxm: its sightings go, and a
visit left without sightings loses its details), and one undo takes it back."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, dump

from pipit.domain.locations import predefined_locations
from pipit.storage import integrity
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.taxonomy_ops import (
    TaxonomyError,
    delete_taxonomy,
    extended_taxonomy,
    list_taxonomies,
)
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon


@pytest.fixture
def database(pack: Any, tmp_path: Path) -> Any:
    result = import_bsxm(FIXTURES / "taxonomies.bsxm", tmp_path / "t.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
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


# ------------------------------------------------------------------ .btxm files


BTXM = FIXTURES.parent / "btxm"


def _import(pack: Any, name: str, tmp_path: Path) -> ListDatabase:
    result = import_bsxm(FIXTURES / name, tmp_path / f"{name}.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    return ListDatabase.open(result.list_path)


def _read(name: str) -> Any:
    from pipit.bsxm.btxm import read_btxm

    taxonomy, warnings = read_btxm((BTXM / name).read_bytes())
    assert warnings == []
    return taxonomy


@pytest.mark.scythebill
def test_export_matches_scythebill(database: ListDatabase) -> None:
    from pipit.bsxm.btxm import write_btxm

    taxonomy = extended_taxonomy(database.connection, "test-mammals")
    assert taxonomy is not None
    assert write_btxm(taxonomy) == (BTXM / "test-mammals.btxm").read_bytes()


@pytest.mark.scythebill
def test_install_matches_scythebill(pack: Any, tmp_path: Path) -> None:
    from pipit.storage.taxonomy_ops import install_taxonomy

    with _import(pack, "trips.bsxm", tmp_path) as database:
        before = dump(database.connection)
        with database.action("Add Test Mammals") as connection:
            install_taxonomy(connection, _read("test-mammals.btxm"))
        export_bsxm(database, tmp_path / "out.bsxm")
        expected = FIXTURES / "trips.install_mammals.scythebill.bsxm"
        assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()
        with pytest.raises(TaxonomyError), database.action("again") as connection:
            install_taxonomy(connection, _read("test-mammals.btxm"))
        database.undo()
        assert dump(database.connection) == before


@pytest.mark.scythebill
def test_replace_matches_scythebill(database: ListDatabase, tmp_path: Path) -> None:
    """Every sighting maps (new IDs; the cave lion by its scientific name). Scythebill's
    file, except that Pipit keeps the details of the visit of only mammals, which Scythebill
    loses (it removes every sighting before adding them back)."""
    from pipit.storage.taxonomy_ops import plan_replacement, replace_taxonomy

    before = dump(database.connection)
    plan = plan_replacement(database.connection, _read("test-mammals.v2.btxm"))
    assert plan.failed == [] and len(plan.upgraded) == 4
    with database.action("Replace Test Mammals") as connection:
        assert replace_taxonomy(connection, plan) == 0
    assert integrity.check(database.connection) == []
    export_bsxm(database, tmp_path / "out.bsxm")
    scythebill = (FIXTURES / "taxonomies.replace.scythebill.bsxm").read_text(encoding="utf-8")
    kept = (
        '  <visit-info loc="_scyco_GB-ENG-KEN" date="2026-09-09" time="09:00" '
        'observationType="incidental">\n    <comments>mammals only</comments>\n  </visit-info>\n'
    )
    assert kept not in scythebill
    upgrades = scythebill.index("  <one-time-upgrade>")
    expected = scythebill[:upgrades] + kept + scythebill[upgrades:]
    assert (tmp_path / "out.bsxm").read_text(encoding="utf-8") == expected
    database.undo()
    assert dump(database.connection) == before


@pytest.mark.scythebill
def test_replace_leaving_out_what_doesnt_map(database: ListDatabase, tmp_path: Path) -> None:
    """The cave lion is gone from v3: its sighting can't be mapped. Left out, the list is
    Scythebill's after its upgrade is committed (the visit of only that sighting loses its
    details, as in Scythebill)."""
    from pipit.storage.taxonomy_ops import plan_replacement, replace_taxonomy

    plan = plan_replacement(database.connection, _read("test-mammals.v3.btxm"))
    failed = [f"{','.join(s.taxon.ids)} {s.location_xml_id}" for s in plan.failed]
    recorded = (BTXM / "replace_failed.txt").read_text().splitlines()
    assert failed == [line.rsplit(" ", 3)[0] for line in recorded]
    with database.action("Replace Test Mammals") as connection:
        assert replace_taxonomy(connection, plan) == 1
    export_bsxm(database, tmp_path / "out.bsxm")
    expected = FIXTURES / "taxonomies.replace_failed.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_replace_choosing_for_what_doesnt_map(database: ListDatabase, tmp_path: Path) -> None:
    """Given a taxon instead, the sighting is kept whole (visit details too) and goes to the
    end, after the mapped ones."""
    from pipit.storage.taxonomy_ops import plan_replacement, replace_taxonomy

    plan = plan_replacement(database.connection, _read("test-mammals.v3.btxm"))
    (cave,) = plan.failed
    with database.action("Replace Test Mammals") as connection:
        replace_taxonomy(connection, plan, {cave.row: SightingTaxon.single("spPanleo2")})
    export_bsxm(database, tmp_path / "out.bsxm")
    text = (tmp_path / "out.bsxm").read_text(encoding="utf-8")
    sightings = [line for line in text.splitlines() if "<sighting " in line]
    last = '  <sighting taxonomy="test-mammals" taxon="spPanleo2" loc="_scyco_GB-ENG-KEN" '
    assert sightings[-1] == last + 'date="2026-09-09" time="09:00"/>'
    assert "<comments>mammals only</comments>" in text
