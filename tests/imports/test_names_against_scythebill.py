"""Imported names looked up as Scythebill's own ``TaxonResolver`` looks them up, recorded by
tools/oracle/NameOracle.java: in Clements and AviList, at both distances importers use."""

from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

import pytest

from pipit.imports.taxa import TaxonPossibilities, TaxonResolver
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

RECORDED = Path(__file__).parents[1] / "fixtures" / "oracle" / "names.tsv.gz"


def _taxon(taxon: SightingTaxon | None) -> str:
    if taxon is None:
        return ""
    if taxon.type is SightingTaxonType.SINGLE_WITH_SECONDARY_SUBSPECIES:
        return f"{taxon.ids[0]}:{taxon.subspecies}"
    return ("+" if taxon.type is SightingTaxonType.HYBRID else "/").join(sorted(taxon.ids))


def _written(found: TaxonPossibilities | None) -> str:
    if found is None:
        return "-"
    alternates = ",".join(_taxon(taxon) for taxon in found.alternates or [])
    match = "good" if found.good_match else "doubtful"
    return f"{_taxon(found.primary)}|{_taxon(found.another_primary)}|{alternates}|{match}"


@pytest.mark.scythebill
def test_names_are_found_as_scythebill_finds_them(pack: Any) -> None:
    clements, avilist = pack.load_base_and_avilist()
    resolvers = {
        f"{taxonomy.id} at {distance}": TaxonResolver(taxonomy, maximum_name_distance=distance)
        for taxonomy in (clements, avilist)
        for distance in (1, 2)
    }
    lines = gzip.decompress(RECORDED.read_bytes()).decode("utf-8").splitlines()
    assert len(lines) > 500
    different = []
    for line in lines:
        common, sci, subspecies, *expected = line.split("\t")
        for (where, resolver), answer in zip(resolvers.items(), expected, strict=True):
            found = _written(resolver.map(common or None, sci or None, subspecies or None))
            if found != answer:
                different.append(f"{common!r} {sci!r} {subspecies!r} in {where}: "
                                 f"{found}, not {answer}")  # fmt: skip
    assert not different, "\n".join(different[:20])
