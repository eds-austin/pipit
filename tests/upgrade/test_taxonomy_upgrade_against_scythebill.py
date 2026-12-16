"""The taxonomy upgrade exactly as Scythebill's load-upgrade-save (tools/oracle/RoundTrip.java)
on lists in Clements 2025, 2022 and 2015 (tools/oracle/make_upgrade_fixtures.py): the imported
list exports byte for byte as Scythebill saves it (sightings, sp., hybrids, subspecies, custom
checklists narrowed by built-in ones, mammal sightings untouched), with the same notes (the
taxa to check, the sightings that became a sp.). The 2025 list is one the 2025 release would
have saved, so it also gets the one-time upgrade EBird2026States (South Korean, Moldovan and
Vietnamese states): the simulated 2025 to 2026 upgrade."""

from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

import pytest

from pipit.bsxm.upgrades import UpgradeRefusedError
from pipit.domain.locations import predefined_locations
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.upgrade.taxonomy import TaxonomyUpgrader, UpgradeTracker

FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"
YEARS = ("2025", "2022", "2015")


@pytest.fixture(scope="module")
def upgrader(pack: Any) -> TaxonomyUpgrader:
    loaded: list[Any] = []

    def taxonomies() -> Any:
        if not loaded:
            loaded.append(pack.load_base_and_avilist())
        return loaded[0]

    return TaxonomyUpgrader(pack, taxonomies)


def notes(tracker: UpgradeTracker) -> list[str]:
    """The notes as RoundTrip.java writes them."""
    return sorted([f"previous {tracker.previous_taxonomy_id}",
                   *(f"warn {t.type.name} {','.join(t.ids)}" for t in tracker.warnings),
                   *(f"sp {','.join(t.ids)}" for t in tracker.sps)])  # fmt: skip


@pytest.mark.scythebill
@pytest.mark.parametrize("year", YEARS)
def test_upgrade_matches_scythebill(pack: Any, upgrader: TaxonomyUpgrader, year: str,
                                    tmp_path: Path) -> None:  # fmt: skip
    source = tmp_path / f"upgrade_{year}.bsxm"
    source.write_bytes(gzip.decompress((FIXTURES / f"upgrade_{year}.bsxm.gz").read_bytes()))
    result = import_bsxm(source, tmp_path / "list.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack),
                         upgrader=upgrader)  # fmt: skip
    with ListDatabase.open(result.list_path) as opened:
        export_bsxm(opened, tmp_path / "out.bsxm")
    expected = gzip.decompress((FIXTURES / f"upgrade_{year}.scythebill.bsxm.gz").read_bytes())
    assert (tmp_path / "out.bsxm").read_bytes() == expected
    assert result.taxonomy_upgrade is not None
    recorded = (FIXTURES / f"upgrade_{year}.notes.txt").read_text().splitlines()
    assert notes(result.taxonomy_upgrade) == recorded
    assert ("EBird2026States" in result.upgrades_applied) == (year == "2025")


@pytest.mark.scythebill
def test_unknown_old_taxonomy_is_refused(pack: Any, upgrader: TaxonomyUpgrader,
                                         tmp_path: Path) -> None:  # fmt: skip
    """A taxonomy the pack has no mapping from is still refused, and leaves nothing."""
    text = gzip.decompress((FIXTURES / "upgrade_2022.bsxm.gz").read_bytes())
    source = tmp_path / "old.bsxm"
    source.write_bytes(text.replace(b'taxonomy="clements2022"', b'taxonomy="clements2014"', 1))
    target = tmp_path / "old.pipit"
    with pytest.raises(UpgradeRefusedError, match="clements2014"):
        import_bsxm(source, target, pack.base_taxonomy_id, pack.base_taxon_ids(),
                    predefined_locations(pack), upgrader=upgrader)  # fmt: skip
    assert not target.exists()


@pytest.mark.scythebill
def test_old_taxonomy_without_upgrader_is_refused(pack: Any, tmp_path: Path) -> None:
    source = tmp_path / "old.bsxm"
    source.write_bytes(gzip.decompress((FIXTURES / "upgrade_2025.bsxm.gz").read_bytes()))
    with pytest.raises(UpgradeRefusedError, match="clements2025"):
        import_bsxm(source, tmp_path / "old.pipit", pack.base_taxonomy_id, pack.base_taxon_ids())
