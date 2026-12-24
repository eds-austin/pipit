"""eBird's late-2026 places in a whole list: ``places_2026.bsxm`` (made by
tools/oracle/make_places_2026_fixture.py, with every place the three upgrades change) exports
byte for byte as Scythebill's load, upgrade and save (tools/oracle/RoundTrip.java), both imported
and stored by an earlier Pipit and upgraded in place. And the upgrade in place itself: once, after
a snapshot, all or nothing, and only with a pack that has the new places."""

from __future__ import annotations

import gzip
import zipfile
from pathlib import Path
from typing import Any

import pytest

from pipit.bsxm.reader import read_bsxm
from pipit.bsxm.writer import write_bsxm
from pipit.domain.locations import PredefinedLocations, predefined_locations
from pipit.storage import pack_upgrade
from pipit.storage.database import ListDatabase
from pipit.storage.lists import ImportFailedError, OpenedList, export_bsxm, import_bsxm, open_list
from pipit.storage.repository import save_report
from pipit.storage.sighting_ops import set_sps_to_resolve, sps_to_resolve
from pipit.upgrade.taxonomy import TaxonomyUpgrader
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"
PLACES = FIXTURES / "places_2026.bsxm"
EXPECTED = FIXTURES / "places_2026.scythebill.bsxm"
LATE_2026 = ["CountryNames2026", "EBirdLate2026States", "EBird2026UkAndIrelandCounties"]

pytestmark = pytest.mark.scythebill


class AnyTaxon:
    def __contains__(self, _item: object) -> bool:
        return True


@pytest.fixture(scope="module")
def upgrader(pack: Any) -> TaxonomyUpgrader:
    loaded: list[Any] = []

    def taxonomies() -> Any:
        if not loaded:
            loaded.append(pack.load_base_and_avilist())
        return loaded[0]

    return TaxonomyUpgrader(pack, taxonomies)


@pytest.fixture(scope="module")
def predefined(pack: Any) -> PredefinedLocations:
    return predefined_locations(pack)


@pytest.fixture(scope="module")
def older(pack: Any) -> PredefinedLocations:
    """The built-in places of a pack from before eBird's late-2026 ones."""
    old_codes = {"IE-C-GY": "IE-C-G", "IE-L-DN": "IE-L-D", "IE-M-CK": "IE-M-CO",
                 "IE-M-TY": "IE-M-TA"}  # fmt: skip
    header, *rows = pack.location_rows("all-states.csv")
    kept = [[old_codes.get(row[0], row[0]), *row[1:]] for row in rows
            if row and row[0] != "GB-ENG-IOS" and not row[0].startswith("DK-")]  # fmt: skip
    kept += [[f"DK-{n}", f"Region {n}", "Denmark", "State"] for n in range(81, 86)]
    return PredefinedLocations.from_rows([header, *kept], pack.location_rows("us-counties.csv"))


def stored(path: Path, source: Path = PLACES, taxonomy: str = "clements2026") -> bytes:
    """The file as an earlier Pipit stored it, with a change to undo; returns its export."""
    data = source.read_bytes()
    if source.suffix == ".gz":
        data = gzip.decompress(data)
    report = read_bsxm(data, taxonomy, AnyTaxon()).report
    with ListDatabase.create(path) as database:
        with database.bulk("Import") as connection:
            save_report(connection, report)
        with database.action("Edit") as connection:
            connection.execute("UPDATE sightings SET description = 'x' WHERE ord = 0")
        with database.action("Edit back") as connection:
            connection.execute("UPDATE sightings SET description = NULL WHERE ord = 0")
        assert database.undo_label() == "Edit back"
    return write_bsxm(report)


def opened(path: Path, pack: Any, upgrader: TaxonomyUpgrader,
           predefined: PredefinedLocations) -> OpenedList:  # fmt: skip
    return open_list(path, pack.base_taxon_ids(), path.parent / "backups", upgrader=upgrader,
                     predefined=predefined)  # fmt: skip


def recorded(database: ListDatabase) -> list[str]:
    return [name for (name,) in database.connection.execute(
        "SELECT name FROM one_time_upgrades ORDER BY ord")]  # fmt: skip


def exported(database: ListDatabase, tmp_path: Path) -> bytes:
    export_bsxm(database, tmp_path / "out.bsxm")
    return (tmp_path / "out.bsxm").read_bytes()


def snapshots(tmp_path: Path) -> list[Path]:
    return sorted((tmp_path / "backups").rglob("pre-*.zip"))


def test_import_matches_scythebill(pack: Any, predefined: PredefinedLocations,
                                   tmp_path: Path) -> None:  # fmt: skip
    result = import_bsxm(PLACES, tmp_path / "l.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined)  # fmt: skip
    assert result.upgrades_applied == LATE_2026
    with ListDatabase.open(result.list_path) as database:
        assert exported(database, tmp_path) == EXPECTED.read_bytes()


def test_stored_list_is_upgraded_once_as_scythebill(
    pack: Any, upgrader: TaxonomyUpgrader, predefined: PredefinedLocations, tmp_path: Path
) -> None:
    path = tmp_path / "list.pipit"
    before = stored(path)
    sp = frozenset({SightingTaxon(SightingTaxonType.SP, ("spAnaspla", "spAnasrub"))})
    with ListDatabase.open(path) as database, database.bulk("sp.") as connection:
        set_sps_to_resolve(connection, sp)

    found = opened(path, pack, upgrader, predefined)
    with found.database as database:
        assert found.problems == [] and not found.read_only
        upgrade = found.pack_upgrade
        assert upgrade is not None and upgrade.tracker is None
        assert upgrade.upgrades_applied == LATE_2026
        assert recorded(database)[-3:] == LATE_2026
        assert exported(database, tmp_path) == EXPECTED.read_bytes()
        assert database.undo_label() is None and database.redo_label() is None
        # The taxonomy is the same, so the sp. still to resolve are too.
        assert sps_to_resolve(database.connection) == sp
        places = upgrade.places
        assert ("Omagh", "Tyrone") in places.renamed
        assert ("Lódzkie", "Łódzkie") in places.renamed
        assert {"Merseyside", "Region Hovedstaden"} <= set(places.now_custom)
        assert {"Isles of Scilly", "Fyn", "København"} <= set(places.now_built_in)
        assert "Galway" not in places.now_built_in  # built in before, by another code
    assert snapshots(tmp_path) == [upgrade.snapshot]
    assert upgrade.snapshot.name.startswith("pre-places-upgrade-")
    with zipfile.ZipFile(upgrade.snapshot) as archive:
        assert archive.read("list.bsxm") == before

    # A second open changes nothing.
    again = opened(path, pack, upgrader, predefined)
    with again.database as database:
        assert again.pack_upgrade is None and again.problems == []
        assert exported(database, tmp_path) == EXPECTED.read_bytes()
    assert snapshots(tmp_path) == [upgrade.snapshot]


def test_a_list_with_none_of_the_places_is_recorded_as_done(
    pack: Any, upgrader: TaxonomyUpgrader, predefined: PredefinedLocations, tmp_path: Path
) -> None:
    source = tmp_path / "new.bsxm"
    text = (FIXTURES / "new_list.scythebill.bsxm").read_text(encoding="utf-8")
    for name in LATE_2026:
        text = text.replace(f"  <one-time-upgrade>{name}</one-time-upgrade>\n", "")
    source.write_text(text, encoding="utf-8")
    path = tmp_path / "list.pipit"
    with ListDatabase.create(path) as database, database.bulk("Import") as connection:
        save_report(connection, read_bsxm(source.read_bytes(), "clements2026", AnyTaxon()).report)
    found = opened(path, pack, upgrader, predefined)
    with found.database as database:
        assert found.pack_upgrade is not None and not found.pack_upgrade.places
        assert recorded(database)[-3:] == LATE_2026


def test_a_failure_leaves_the_list_as_it_was(
    pack: Any, upgrader: TaxonomyUpgrader, predefined: PredefinedLocations, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """After the upgrades themselves, so everything they did is rolled back."""
    path = tmp_path / "list.pipit"
    before = stored(path)

    def fails(*_args: object) -> list[str]:
        raise OSError("disk full")

    monkeypatch.setattr(pack_upgrade, "reassign_new_built_in_locations", fails)
    found = opened(path, pack, upgrader, predefined)
    with found.database as database:
        assert found.read_only and found.pack_upgrade is None
        assert "disk full" in found.problems[0]
        assert exported(database, tmp_path) == before
        assert not set(LATE_2026) & set(recorded(database))
        assert database.undo_label() == "Edit back"
    monkeypatch.undo()
    # Next time it works.
    found = opened(path, pack, upgrader, predefined)
    with found.database as database:
        assert found.pack_upgrade is not None
        assert exported(database, tmp_path) == EXPECTED.read_bytes()


def test_taxonomy_and_places_together(
    pack: Any, upgrader: TaxonomyUpgrader, predefined: PredefinedLocations, tmp_path: Path
) -> None:
    """A list from the 2025 data needs both: one snapshot, one notice, Scythebill's result."""
    path = tmp_path / "list.pipit"
    before = stored(path, FIXTURES / "upgrade_2025.bsxm.gz", "clements2025")
    found = opened(path, pack, upgrader, predefined)
    with found.database as database:
        upgrade = found.pack_upgrade
        assert upgrade is not None and upgrade.tracker is not None
        assert upgrade.upgrades_applied == ["EBird2026States", *LATE_2026]
        assert upgrade.places.renamed == [
            ("Buenos Aires", "Buenos Aires Province"),
            ("Lódzkie", "Łódzkie"),
            ("Pusan", "Busan"),
            ("Seoul-teukbyeolsi", "Seoul"),
        ]  # not Dak Lak and Hung Yen, which swapped codes
        expected = gzip.decompress((FIXTURES / "upgrade_2025.scythebill.bsxm.gz").read_bytes())
        assert exported(database, tmp_path) == expected
        assert database.undo_label() is None
    assert snapshots(tmp_path) == [upgrade.snapshot]
    assert upgrade.snapshot.name.startswith("pre-taxonomy-upgrade-")
    with zipfile.ZipFile(upgrade.snapshot) as archive:
        assert archive.read("list.bsxm") == before
    again = opened(path, pack, upgrader, predefined)
    with again.database:
        assert again.pack_upgrade is None


def test_an_older_pack_leaves_them_for_a_newer_one(
    pack: Any, upgrader: TaxonomyUpgrader, predefined: PredefinedLocations,
    older: PredefinedLocations, tmp_path: Path,
) -> None:  # fmt: skip
    """Neither importing nor opening with a pack that lacks the new places does the upgrades or
    records them; the first open with a newer pack does."""
    path = tmp_path / "list.pipit"
    result = import_bsxm(PLACES, path, pack.base_taxonomy_id, pack.base_taxon_ids(), older)
    assert result.upgrades_applied == []
    found = opened(path, pack, upgrader, older)
    with found.database as database:
        assert found.pack_upgrade is None and found.problems == []
        assert not set(LATE_2026) & set(recorded(database))
        codes = {code for (code,) in database.connection.execute(
            "SELECT ebird_code FROM locations")}  # fmt: skip
        assert {"IE-C-G", "DK-84", "GB-ENG-KWL", "TH-S"} <= codes
    assert snapshots(tmp_path) == []

    newer = opened(path, pack, upgrader, predefined)
    with newer.database as database:
        assert newer.pack_upgrade is not None
        assert newer.pack_upgrade.upgrades_applied == LATE_2026
        assert exported(database, tmp_path) == EXPECTED.read_bytes()


def test_an_older_pack_upgrades_only_the_taxonomy(
    pack: Any, upgrader: TaxonomyUpgrader, older: PredefinedLocations, tmp_path: Path
) -> None:
    path = tmp_path / "list.pipit"
    stored(path, FIXTURES / "upgrade_2025.bsxm.gz", "clements2025")
    found = opened(path, pack, upgrader, older)
    with found.database as database:
        assert found.pack_upgrade is not None
        assert found.pack_upgrade.upgrades_applied == ["EBird2026States"]
        assert not set(LATE_2026) & set(recorded(database))


def test_a_taken_name_stops_the_upgrade_and_says_so(
    pack: Any, upgrader: TaxonomyUpgrader, predefined: PredefinedLocations, tmp_path: Path
) -> None:
    """Scythebill fails to load such a list ("Location Isles of Scilly already exists in
    England"), so there's no result to match: nothing changes, and the reason names it."""
    england = 'name="England" ebirdCode="GB-ENG">\n'
    text = PLACES.read_text(encoding="utf-8")
    assert text.count(england) == 1
    source = tmp_path / "taken.bsxm"
    source.write_text(
        text.replace(england, england + '<location id="mine" name="Isles of Scilly"/>\n'),
        encoding="utf-8",
    )
    reason = "new Isles of Scilly can't be added, as England already has a location of yours"
    with pytest.raises(ImportFailedError, match=reason):
        import_bsxm(source, tmp_path / "l.pipit", pack.base_taxonomy_id,
                    pack.base_taxon_ids(), predefined)  # fmt: skip
    assert not (tmp_path / "l.pipit").exists()

    path = tmp_path / "list.pipit"
    before = stored(path, source)
    found = opened(path, pack, upgrader, predefined)
    with found.database as database:
        assert found.read_only and found.pack_upgrade is None
        assert reason in found.problems[0]
        assert exported(database, tmp_path) == before
