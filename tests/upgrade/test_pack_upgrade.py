"""The yearly upgrade of a stored list: a Pipit list kept in last year's taxonomy, opened with
this year's data pack. The simulated 2025 to 2026 upgrade: lists stored in Clements 2025, 2022
and 2015 (as a Pipit of that year would have stored them, from the upgrade fixtures) open
upgraded, and export byte for byte as Scythebill's load-upgrade-save of the same files, with
the same notes, after a snapshot that holds the list as it was."""

from __future__ import annotations

import gzip
import zipfile
from pathlib import Path
from typing import Any

import pytest

from pipit.bsxm.reader import read_bsxm
from pipit.bsxm.writer import write_bsxm
from pipit.domain.locations import predefined_locations
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, open_list
from pipit.storage.repository import save_report
from pipit.upgrade.taxonomy import TaxonomyUpgrader

FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"
YEARS = ("2025", "2022", "2015")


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


def stored_in(year: str, path: Path) -> bytes:
    """The fixture stored as the Pipit of that year would have: in its own taxonomy, not
    upgraded. Returns the list's export before the upgrade."""
    data = gzip.decompress((FIXTURES / f"upgrade_{year}.bsxm.gz").read_bytes())
    old_taxonomy = f"clements{year}"
    report = read_bsxm(data, old_taxonomy, AnyTaxon()).report
    assert report.taxonomy_id == old_taxonomy
    database = ListDatabase.create(path)
    with database.bulk("Import") as connection:
        save_report(connection, report)
    database.close()
    return write_bsxm(report)


def notes(tracker: Any) -> list[str]:
    return sorted([f"previous {tracker.previous_taxonomy_id}",
                   *(f"warn {t.type.name} {','.join(t.ids)}" for t in tracker.warnings),
                   *(f"sp {','.join(t.ids)}" for t in tracker.sps)])  # fmt: skip


@pytest.mark.scythebill
@pytest.mark.parametrize("year", YEARS)
def test_stored_list_upgrades_as_scythebill(pack: Any, upgrader: TaxonomyUpgrader, year: str,
                                            tmp_path: Path) -> None:  # fmt: skip
    path = tmp_path / "list.pipit"
    before = stored_in(year, path)
    with ListDatabase.open(path) as database:
        ids = database.connection.execute("SELECT id, uuid FROM sightings ORDER BY id").fetchall()
        list_id = database.meta("list_id")
    backups = tmp_path / "backups"
    opened = open_list(path, pack.base_taxon_ids(), backups, upgrader=upgrader,
                       predefined=predefined_locations(pack))  # fmt: skip
    try:
        assert opened.problems == []
        upgrade = opened.pack_upgrade
        assert upgrade is not None
        export_bsxm(opened.database, tmp_path / "out.bsxm")
        expected = gzip.decompress((FIXTURES / f"upgrade_{year}.scythebill.bsxm.gz").read_bytes())
        assert (tmp_path / "out.bsxm").read_bytes() == expected
        recorded = (FIXTURES / f"upgrade_{year}.notes.txt").read_text().splitlines()
        assert notes(upgrade.tracker) == recorded
        assert ("EBird2026States" in upgrade.upgrades_applied) == (year == "2025")
        assert opened.database.undo_label() is None  # history of the old taxa is gone
        assert opened.database.meta("taxonomy_id") == pack.base_taxonomy_id
        assert list_id is not None and opened.database.meta("list_id") == list_id
        assert (
            opened.database.connection.execute(
                "SELECT id, uuid FROM sightings ORDER BY id"
            ).fetchall()
            == ids
        )
    finally:
        opened.database.close()
    # The snapshot holds the list as it was.
    assert upgrade.snapshot.name.startswith("pre-taxonomy-upgrade-")
    with zipfile.ZipFile(upgrade.snapshot) as archive:
        assert archive.read("list.bsxm") == before
    # Opening it again changes nothing more.
    again = open_list(path, pack.base_taxon_ids(), backups, upgrader=upgrader,
                      predefined=predefined_locations(pack))  # fmt: skip
    try:
        assert again.pack_upgrade is None and again.problems == []
    finally:
        again.database.close()


@pytest.mark.scythebill
def test_unknown_taxonomy_opens_read_only(pack: Any, upgrader: TaxonomyUpgrader,
                                          tmp_path: Path) -> None:  # fmt: skip
    path = tmp_path / "list.pipit"
    stored_in("2022", path)
    with ListDatabase.open(path) as database, database.bulk("old") as connection:
        connection.execute("UPDATE meta SET value = 'clements2014' WHERE key = 'taxonomy_id'")
    before = path.read_bytes()
    opened = open_list(path, pack.base_taxon_ids(), tmp_path / "backups", upgrader=upgrader,
                       predefined=predefined_locations(pack))  # fmt: skip
    try:
        assert opened.read_only and opened.pack_upgrade is None
        assert "clements2014" in opened.problems[0].replace("eBird/Clements ", "clements")
    finally:
        opened.database.close()
    assert path.read_bytes() == before
    assert not (tmp_path / "backups").exists() or not any((tmp_path / "backups").rglob("pre-*"))
