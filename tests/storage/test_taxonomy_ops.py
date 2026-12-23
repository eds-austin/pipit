"""The list's own taxonomies: deleting one gives exactly Scythebill's file
(tools/oracle/TaxonomyOps.java on tests/fixtures/bsxm/taxonomies.bsxm: its sightings go, and a
visit left without sightings loses its details), and one undo takes it back."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, before_regions, dump

from pipit.domain.locations import predefined_locations
from pipit.storage import integrity, migrate
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.repository import load_extended_taxonomies
from pipit.storage.taxonomy_ops import (
    TaxonomyError,
    delete_taxonomy,
    extended_taxonomy,
    install_taxonomy,
    list_taxonomies,
    plan_replacement,
    replace_taxonomy,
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


# ------------------------------------------------------------------ regions


def _exported(database: ListDatabase, tmp_path: Path) -> bytes:
    export_bsxm(database, tmp_path / "out.bsxm")
    return (tmp_path / "out.bsxm").read_bytes()


def _regions(database: ListDatabase) -> dict[str, frozenset[str]]:
    return {t.id: t.regions for t in load_extended_taxonomies(database.connection)}


@pytest.mark.scythebill
def test_a_list_with_regions_matches_scythebill(pack: Any, tmp_path: Path) -> None:
    """Regions out of order, a shipped taxonomy without the attribute, and one with an empty
    attribute, imported, stored and exported."""
    with _import(pack, "taxonomies_regions.bsxm", tmp_path) as database:
        expected = FIXTURES / "taxonomies_regions.unchanged.scythebill.bsxm"
        assert _exported(database, tmp_path) == expected.read_bytes()


@pytest.mark.scythebill
def test_a_list_from_before_regions(pack: Any, tmp_path: Path) -> None:
    """Never recorded isn't the same as none: a taxonomy Scythebill ships gets its regions,
    and any other has none."""
    database = _import(pack, "taxonomies_regions.bsxm", tmp_path)
    assert _regions(database)["United Kingdom Bees"] == set()
    before_regions(database.connection)
    database.close()
    with ListDatabase.open(database.path) as reopened:
        assert _regions(reopened) == {
            "test-mammals": set(),
            "OdonataNA": {"US", "CA", "-US-HI"},
            "United Kingdom Bees": {"GB", "GG", "IE", "IM", "JE"},
        }
        assert integrity.check(reopened.connection) == []


@pytest.mark.scythebill
def test_undoing_a_deletion_from_before_regions(pack: Any, tmp_path: Path) -> None:
    """A step recorded before there were regions brings the taxonomy back with the shipped
    ones."""
    database = _import(pack, "taxonomies_regions.bsxm", tmp_path)
    before_regions(database.connection)
    migrate.install_undo_triggers(database.connection)
    with database.action("Delete") as connection:
        delete_taxonomy(connection, "OdonataNA")
    database.close()
    with ListDatabase.open(database.path) as reopened:
        assert "OdonataNA" not in _regions(reopened)
        reopened.undo()
        assert _regions(reopened)["OdonataNA"] == {"US", "CA", "-US-HI"}


@pytest.mark.scythebill
def test_adding_a_taxonomy_keeps_its_regions(pack: Any, tmp_path: Path) -> None:
    with _import(pack, "trips.bsxm", tmp_path) as database:
        with database.action("Add") as connection:
            install_taxonomy(connection, _read("regions.shipped.btxm"))
        expected = (FIXTURES / "taxonomies_regions.install.scythebill.bsxm").read_bytes()
        assert _exported(database, tmp_path) == expected
        database.undo()
        assert _regions(database) == {}
        database.redo()
        assert _exported(database, tmp_path) == expected


@pytest.mark.scythebill
@pytest.mark.parametrize(
    ("source", "newer", "result"),
    [("taxonomies.bsxm", "regions.unordered.btxm", "added"),
     ("taxonomies_regions.bsxm", "test-mammals.v2.btxm", "cleared")],
)  # fmt: skip
def test_replacing_a_taxonomy_takes_the_new_regions(
    pack: Any, tmp_path: Path, source: str, newer: str, result: str
) -> None:
    """The newer version's regions, or none if it has none. The taxonomy lines are
    Scythebill's; test_replace_matches_scythebill covers the rest of the file."""
    recorded = (FIXTURES / f"taxonomies_regions.{result}.scythebill.bsxm").read_bytes()
    with _import(pack, source, tmp_path) as database:
        before = _exported(database, tmp_path)
        plan = plan_replacement(database.connection, _read(newer))
        with database.action("Replace") as connection:
            replace_taxonomy(connection, plan)
        after = _exported(database, tmp_path)
        assert _taxonomy_lines(after) == _taxonomy_lines(recorded)
        database.undo()
        assert _exported(database, tmp_path) == before
        database.redo()
        assert _exported(database, tmp_path) == after


def _taxonomy_lines(data: bytes) -> list[bytes]:
    return [line for line in data.splitlines() if b"<taxonomy " in line]
