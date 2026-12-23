"""The regions of a list's own taxonomies (the places a regional one covers) in ``.btxm``
files, exactly as Scythebill 21.7 reads and writes them (tools/oracle/make_regions_fixtures.py):
out of order with spaces, empty entries, a repeat and an exclusion; a taxonomy Scythebill
ships, saved before there were regions; and one with an empty attribute."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipit.bsxm.btxm import read_btxm, write_btxm

BTXM = Path(__file__).parents[1] / "fixtures" / "btxm"


@pytest.mark.parametrize(
    ("name", "regions"),
    [("unordered", {"US", "CA", "-US-HI"}), ("shipped", {"US", "CA", "-US-HI"}),
     ("shipped_empty", set())],
)  # fmt: skip
def test_btxm_matches_scythebill(name: str, regions: set[str]) -> None:
    taxonomy, warnings = read_btxm((BTXM / f"regions.{name}.btxm").read_bytes())
    assert warnings == []
    assert taxonomy.regions == regions
    assert write_btxm(taxonomy) == (BTXM / f"regions.{name}.scythebill.btxm").read_bytes()
