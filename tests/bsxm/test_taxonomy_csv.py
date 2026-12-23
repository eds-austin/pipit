"""A list's own taxonomy as CSV, exactly as Scythebill's Manage taxonomies reads and writes
it (tools/oracle/TaxonomyCsvOracle.java). Exporting the test mammals' three versions gives
Scythebill's bytes; reading those exports back, and the made-up files in
tests/fixtures/taxonomy_csv (every column, upper case and underscores, split common names,
statuses, location codes with their suffixes, trinomials, colliding IDs, no Genus column),
gives the taxonomy Scythebill reads, compared as the .btxm it saves; each file Scythebill
refuses, Pipit refuses with the same message."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipit.bsxm.btxm import read_btxm, write_btxm
from pipit.bsxm.taxonomy_csv import TaxonomyCsvError, read_taxonomy_csv, write_taxonomy_csv

FIXTURES = Path(__file__).parents[1] / "fixtures"
CSV = FIXTURES / "taxonomy_csv"
VERSIONS = [
    "test-mammals", "test-mammals.v2", "test-mammals.v3",
    "regions.unordered", "regions.shipped", "regions.shipped_empty",
]  # fmt: skip
READ = sorted(
    [path.name for path in CSV.glob("*.csv") if ".scythebill." not in path.name]
    + [f"{version}.scythebill.csv" for version in VERSIONS]
)


@pytest.mark.parametrize("version", VERSIONS)
def test_export_matches_scythebill(version: str) -> None:
    taxonomy, _warnings = read_btxm((FIXTURES / "btxm" / f"{version}.btxm").read_bytes())
    assert write_taxonomy_csv(taxonomy) == (CSV / f"{version}.scythebill.csv").read_bytes()


@pytest.mark.parametrize("name", READ)
def test_import_matches_scythebill(name: str) -> None:
    stem = name.removesuffix(".csv").removesuffix(".scythebill")
    expected = CSV / f"{stem}.scythebill.btxm"
    data = (CSV / name).read_bytes()
    error = expected.with_name(expected.name + ".error")
    if error.exists():
        message = error.read_text().strip().partition(": ")[2]
        with pytest.raises(TaxonomyCsvError) as raised:
            read_taxonomy_csv(data)
        assert str(raised.value) == message
        return
    assert write_btxm(read_taxonomy_csv(data)) == expected.read_bytes()


def test_a_round_trip_keeps_the_names_not_the_ids() -> None:
    """Exported and read back, the test mammals keep every order, family, genus, species
    and subspecies, with their names, but not their IDs: reading a CSV makes new ones from
    the names, as Scythebill does (so adding it to a list that has the taxonomy matches the
    sightings by name, as for a newer version)."""
    taxonomy, _warnings = read_btxm((FIXTURES / "btxm" / "test-mammals.btxm").read_bytes())
    again = read_taxonomy_csv(write_taxonomy_csv(taxonomy))

    def tree(found: object) -> list[tuple[str, str, str | None]]:
        return [(t.type.name, t.name, t.common_name) for t in found.walk()  # type: ignore[attr-defined]
                if t.type.name not in ("CLASS", "GROUP")]  # fmt: skip

    assert tree(again) == tree(taxonomy)
    assert [t.id for t in again.walk()] != [t.id for t in taxonomy.walk()]
