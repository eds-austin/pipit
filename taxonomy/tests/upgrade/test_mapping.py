"""The taxonomy upgrade's mapping core on its own: what a taxon recorded in an older taxonomy
becomes, on a small hand-made base taxonomy, an AviList view over it and a mapping to it. No
list, no data pack."""

from __future__ import annotations

import io

import pytest

from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.xml_reader import read_mapped_taxonomy, read_taxonomy
from pipit_taxonomy.upgrade.mapping import (
    TaxonomyMapping,
    TaxonUpgrade,
    Unsettled,
    UnsettledReason,
    Upgraded,
    taxonomy_label,
)

NS = 'xmlns="http://www.adamwiner.com/checklist/1.0"'

BASE = f"""<?xml version="1.0" encoding="UTF-8"?>
<taxonomy {NS} id="clements2026" name="eBird/Clements 2026">
  <class name="Aves" id="classAve"><common-name>Birds</common-name>
    <order name="Testiformes" id="ordTes"><common-name>Testers</common-name>
      <family name="Testidae" id="famTes"><common-name>Test birds</common-name>
        <genus name="Testus" id="geTes">
          <species name="alpha" id="spA"><common-name>Alpha Bird</common-name>
            <subspecies name="x" id="sspAx"/><subspecies name="y" id="sspAy"/>
          </species>
          <species name="beta" id="spB"><common-name>Beta Bird</common-name>
            <subspecies name="b1" id="sspB1"/><subspecies name="b2" id="sspB2"/>
          </species>
          <species name="gamma" id="spC"><common-name>Gamma Bird</common-name></species>
          <species name="delta" id="spD"><common-name>Delta Bird</common-name></species>
          <species name="epsilon" id="spE"><common-name>Epsilon Bird</common-name></species>
        </genus>
      </family>
    </order>
  </class>
</taxonomy>
"""

# AviList: Alpha with x, y and a subspecies z Clements doesn't have; Beta; Gamma and Delta
# as two species. Epsilon isn't in it.
MAPPED = f"""<?xml version="1.0" encoding="UTF-8"?>
<taxonomy {NS} id="avilist2026" name="AviList 2026">
  <class name="Aves" id="mclassAve"><common-name>Birds</common-name>
    <order name="Testiformes" id="mordTes"><common-name>Testers</common-name>
      <family name="Testidae" id="mfamTes"><common-name>Test birds</common-name>
        <genus name="Testus" id="mgeTes">
          <species name="alpha" id="avA"><common-name>Alpha Bird</common-name><map>spA</map>
            <subspecies name="x" id="avAx"><map>sspAx</map></subspecies>
            <subspecies name="y" id="avAy"><map>sspAy</map></subspecies>
            <subspecies name="z" id="avAz"><map>spA</map><sspmap>z</sspmap></subspecies>
          </species>
          <species name="beta" id="avB"><common-name>Beta Bird</common-name><map>spB</map>
            <subspecies name="b1" id="avB1"><map>sspB1</map></subspecies>
            <subspecies name="b2" id="avB2"><map>sspB2</map></subspecies>
          </species>
          <species name="gamma" id="avC"><common-name>Gamma Bird</common-name><map>spC</map>
          </species>
          <species name="delta" id="avD"><common-name>Delta Bird</common-name><map>spD</map>
          </species>
        </genus>
      </family>
    </order>
  </class>
</taxonomy>
"""

# clements2025 to clements2026: a rename, a lump (oldA2 into Alpha), a split, one worth
# checking, two subspecies, a mapping to an ID the base doesn't have, one unchanged, and a
# subspecies supplement row.
ROWS = [
    ("oldA", "SING", "spA"),
    ("oldB", "SING", "spB"),
    ("oldB1", "SING", "sspB1"),
    ("oldB2", "SING", "sspB2"),
    ("oldCD", "MULT", "spC,spD"),
    ("oldE", "SING", "spE"),
    ("oldGone", "SING", "spGone"),
    ("oldA2", "SING", "spA"),
]
WARNINGS = ["spE"]
SUBSPECIES = [("oldB", "b9", "sspB2")]


@pytest.fixture(scope="module")
def upgrade() -> TaxonUpgrade:
    base = read_taxonomy(io.BytesIO(BASE.encode()))
    mapped = read_mapped_taxonomy(io.BytesIO(MAPPED.encode()), base)
    mapping = TaxonomyMapping.from_rows("clements2025", ROWS, WARNINGS, SUBSPECIES)
    return TaxonUpgrade(mapping, base, mapped)


single = SightingTaxon.single
sp = SightingTaxon.sp
hybrid = SightingTaxon.hybrid
ssp = SightingTaxon.with_secondary_subspecies


def test_mapping_from_rows() -> None:
    mapping = TaxonomyMapping.from_rows("clements2025", ROWS, WARNINGS, SUBSPECIES)
    assert mapping.singles["oldCD"] == sp(["spC", "spD"])
    assert mapping.singles["oldA"] == single("spA")
    assert mapping.warnings == {single("spE")}
    assert mapping.subspecies == {ssp("oldB", "b9"): single("sspB2")}


# ------------------------------------------------------------ a single taxon


def test_renamed(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(single("oldA")) == Upgraded(single("spA"))


def test_split_becomes_a_new_sp(upgrade: TaxonUpgrade) -> None:
    new = sp(["spC", "spD"])
    assert upgrade.sighting_taxon(single("oldCD")) == Upgraded(new, new_sp=new)


def test_worth_checking(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(single("oldE")) == Upgraded(single("spE"), to_check=single("spE"))


# ------------------------------------------------------------ a sp. or hybrid


def test_sp_parts_are_mapped(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(sp(["oldA", "oldE"])) == Upgraded(sp(["spA", "spE"]))


def test_sp_of_a_species_subspecies_becomes_the_species(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(sp(["oldB1", "oldB2"])) == Upgraded(single("spB"))


def test_sp_that_takes_in_a_split_is_not_a_new_sp(upgrade: TaxonUpgrade) -> None:
    """Only a single taxon that became a sp. is news: a sp. was one already."""
    assert upgrade.sighting_taxon(sp(["oldA", "oldCD"])) == Upgraded(sp(["spA", "spC", "spD"]))


def test_hybrid(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(hybrid(["oldA", "oldB"])) == Upgraded(hybrid(["spA", "spB"]))


def test_sp_of_lumped_parts_is_one_taxon(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(sp(["oldA", "oldA2"])) == Upgraded(single("spA"))
    assert upgrade.sighting_taxon(hybrid(["oldA", "oldA2"])) == Upgraded(single("spA"))


def test_sp_of_a_species_and_one_of_its_subspecies_stays_a_sp(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(sp(["oldB", "oldB1"])) == Upgraded(sp(["spB", "sspB1"]))


# ------------------------------------------------------------ a single taxon with a subspecies


def test_subspecies_supplement_settles_it(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(ssp("oldB", "b9")) == Upgraded(single("sspB2"))


def test_subspecies_found_by_name_in_avilist(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(ssp("oldA", "x")) == Upgraded(single("sspAx"))


def test_avilist_only_subspecies_keeps_its_name(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(ssp("oldA", "z")) == Upgraded(ssp("spA", "z"))


def test_unknown_subspecies_name_is_kept_on_the_new_species(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(ssp("oldA", "q")) == Upgraded(ssp("spA", "q"))


def test_subspecies_of_a_split_species_is_dropped_for_the_sp(upgrade: TaxonUpgrade) -> None:
    new = sp(["spC", "spD"])
    assert upgrade.sighting_taxon(ssp("oldCD", "q")) == Upgraded(new, new_sp=new)


def test_subspecies_of_a_species_not_in_avilist(upgrade: TaxonUpgrade) -> None:
    """Scythebill keeps the name only when AviList has the species: here it is lost."""
    assert upgrade.sighting_taxon(ssp("oldE", "q")) == Upgraded(
        single("spE"), to_check=single("spE")
    )


# ------------------------------------------------------------ what can't be settled


def test_no_mapping(upgrade: TaxonUpgrade) -> None:
    outcome = upgrade.sighting_taxon(single("oldX"))
    assert outcome == Unsettled(UnsettledReason.NO_MAPPING, "oldX")
    assert isinstance(outcome, Unsettled)
    assert outcome.message == "No mapping for taxon oldX"


def test_no_mapping_for_a_part(upgrade: TaxonUpgrade) -> None:
    assert upgrade.sighting_taxon(sp(["oldA", "oldX"])) == Unsettled(
        UnsettledReason.NO_MAPPING, "oldX"
    )
    assert upgrade.sighting_taxon(ssp("oldX", "x")) == Unsettled(UnsettledReason.NO_MAPPING, "oldX")


def test_mapping_to_an_id_the_taxonomy_lacks(upgrade: TaxonUpgrade) -> None:
    outcome = upgrade.sighting_taxon(single("oldGone"))
    assert outcome == Unsettled(UnsettledReason.INVALID_MAPPING, single("spGone"))
    assert isinstance(outcome, Unsettled)
    assert outcome.message.startswith("Invalid mapping ")


# ------------------------------------------------------------ a custom checklist's entry


def test_checklist_entry_narrowed_by_the_built_in_checklist(upgrade: TaxonUpgrade) -> None:
    assert upgrade.checklist_taxon(single("oldCD"), lambda: frozenset({"spC"})) == Upgraded(
        single("spC")
    )


def test_checklist_entry_stays_a_sp_without_a_checklist_or_a_match(upgrade: TaxonUpgrade) -> None:
    assert upgrade.checklist_taxon(single("oldCD"), lambda: None) == Upgraded(sp(["spC", "spD"]))
    assert upgrade.checklist_taxon(single("oldCD"), lambda: frozenset({"spA"})) == Upgraded(
        sp(["spC", "spD"])
    )


def test_checklist_entry_notes_nothing(upgrade: TaxonUpgrade) -> None:
    assert upgrade.checklist_taxon(single("oldE"), lambda: None) == Upgraded(single("spE"))


def test_checklist_looked_up_only_when_needed(upgrade: TaxonUpgrade) -> None:
    def no_lookup() -> frozenset[str] | None:
        raise AssertionError("looked up a checklist for a taxon that didn't become a sp.")

    assert upgrade.checklist_taxon(single("oldA"), no_lookup) == Upgraded(single("spA"))
    assert upgrade.checklist_taxon(sp(["oldA", "oldCD"]), no_lookup) == Upgraded(
        sp(["spA", "spC", "spD"])
    )


def test_checklist_entry_unsettled(upgrade: TaxonUpgrade) -> None:
    assert upgrade.checklist_taxon(single("oldX"), lambda: None) == Unsettled(
        UnsettledReason.NO_MAPPING, "oldX"
    )


# ------------------------------------------------------------ from a pack


class _Pack:
    """What ``TaxonUpgrade.from_pack`` reads of a data pack."""

    def upgrade_taxonomies(self) -> list[str]:
        return ["clements2025"]

    def iter_upgrade_mappings(self, _previous: str) -> list[tuple[str, str, str]]:
        return ROWS

    def upgrade_warnings(self, _previous: str) -> list[str]:
        return WARNINGS

    def iter_upgrade_subspecies(self, _previous: str) -> list[tuple[str, str, str]]:
        return SUBSPECIES


def test_from_pack(upgrade: TaxonUpgrade) -> None:
    base: Taxonomy = upgrade.base
    mapped: MappedTaxonomy = upgrade.mapped
    found = TaxonUpgrade.from_pack(_Pack(), base, mapped, "clements2025")  # type: ignore[arg-type]
    assert found is not None
    assert found.previous_taxonomy_id == "clements2025"
    assert found.mapping == upgrade.mapping
    assert TaxonUpgrade.from_pack(_Pack(), base, mapped, "clements2014") is None  # type: ignore[arg-type]


def test_taxonomy_label() -> None:
    assert taxonomy_label("clements2022") == "eBird/Clements 2022"
    assert taxonomy_label("avilist2025") == "avilist2025"
