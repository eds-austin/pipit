"""``TaxonResolver``: Scythebill's own ``TaxonResolverTest``, case for case, on its two test
taxonomies. Names recorded from Scythebill on the real taxonomies are in
test_names_against_scythebill.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipit.imports.taxa import StatusOf, TaxonPossibilities, TaxonResolver
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.xml_reader import read_taxonomy

FIXTURES = Path(__file__).parents[1] / "fixtures" / "taxon_resolver"


@pytest.fixture(scope="module")
def ratites() -> Taxonomy:
    return read_taxonomy(FIXTURES / "test_taxonomy.xml")


@pytest.fixture(scope="module")
def alternates() -> Taxonomy:
    """Species with alternate common names close to other species' names."""
    return read_taxonomy(FIXTURES / "alternate_names_taxonomy.xml")


def _checklist(*ids: str) -> StatusOf:
    native = {SightingTaxon.single(taxon_id) for taxon_id in ids}
    return lambda taxon: "NATIVE" if taxon in native else None


def _map(taxonomy: Taxonomy, common: str | None, sci: str | None = None,
         subspecies: str | None = None) -> TaxonPossibilities:  # fmt: skip
    found = TaxonResolver(taxonomy).map(common, sci, subspecies)
    assert found is not None
    return found


def _ids(taxonomy: Taxonomy, found: TaxonPossibilities, status_of: StatusOf | None) -> list[str]:
    return sorted(found.choose(status_of, taxonomy).ids)


def test_an_alternate_scientific_name_is_still_its_group(alternates: Taxonomy) -> None:
    found = _map(alternates, None, "Vanellus cayennensis")
    assert _ids(alternates, found, None) == ["grVanelchicay"]


def test_an_alternate_scientific_name_is_not_another_species(alternates: Taxonomy) -> None:
    """Not Colluricincla megarhyncha ferruginea, in the genus it left."""
    found = _map(alternates, None, "Colluricincla ferruginea")
    assert _ids(alternates, found, None) == ["spPseudfer"]


def test_an_alternate_common_name_beats_a_near_one(alternates: Taxonomy) -> None:
    found = _map(alternates, "Common Teal")  # two letters from Common Tern
    britain = _checklist("spAnascre", "spStern2hir1")
    assert _ids(alternates, found, britain) == ["spAnascre"]
    assert _ids(alternates, found, None) == ["spAnascre"]


def test_a_split_species_name_beats_a_near_one(alternates: Taxonomy) -> None:
    """Two letters from Willow Warbler; Dendroica is now Setophaga."""
    found = _map(alternates, "Yellow Warbler", "Dendroica petechia")
    assert _ids(alternates, found, None) == ["spSetop1aes", "spSetop1pet"]
    assert _ids(alternates, found, _checklist("spSetop1aes")) == ["spSetop1aes"]


@pytest.mark.parametrize("name", ["Rufous Shrikethrush", "Rufous Shrike-thrush"])
def test_a_groups_in_part_name(alternates: Taxonomy, name: str) -> None:
    assert _ids(alternates, _map(alternates, name), None) == ["grCollumeg[ru"]


def test_another_birds_name_is_not_even_a_fallback(alternates: Taxonomy) -> None:
    found = _map(alternates, "Yellow Warbler")
    europe = _checklist("spPhyll5tro")  # Willow Warbler
    assert _ids(alternates, found, europe) == ["spSetop1aes", "spSetop1pet"]


def test_a_near_common_name_is_a_fallback_for_a_checklist(alternates: Taxonomy) -> None:
    """Clements has it, misspelled, for Sunda Collared-Dove."""
    found = _map(alternates, "Phillipine Collared-Dove")
    assert _ids(alternates, found, _checklist("spStrepdus")) == ["spStrepdus"]
    assert _ids(alternates, found, _checklist("spStrepbit")) == ["spStrepbit"]


@pytest.mark.parametrize(
    ("common", "sci", "subspecies", "expected"),
    [
        ("Rock Pigeon (Feral Pigeon)", None, None, SightingTaxon.single("grColumliv(Fe")),
        (None, "Columba livia", "(Feral Pigeon)", SightingTaxon.single("grColumliv(Fe")),
        ("Lesser x Greater Rhea", None, None, SightingTaxon.hybrid(["spRheaame", "spRheapen"])),
        ("Lesser x Greater Rhea (hybrid)", None, None,
         SightingTaxon.hybrid(["spRheaame", "spRheapen"])),
        # Not a subspecies there, but a species in the genus: a split
        (None, "Struthio camelus", "molybdophanes", SightingTaxon.single("spStrutmol")),
        # Another Latin ending: massaicus, and the group pennata
        (None, "Struthio camelus", "massaica", SightingTaxon.single("sspStrutcam[camas")),
        (None, "Rhea pennata", "pennatus", SightingTaxon.single("grRheapenpen")),
        # ... only within the species: massaicus is Common Ostrich's
        (None, "Struthio molybdophanes", "massaica", SightingTaxon.single("spStrutmol")),
    ],
)  # fmt: skip
def test_names(ratites: Taxonomy, common: str | None, sci: str | None, subspecies: str | None,
               expected: SightingTaxon) -> None:  # fmt: skip
    assert _map(ratites, common, sci, subspecies).choose(None, ratites) == expected


def test_a_name_only_the_base_taxonomy_has(ratites: Taxonomy) -> None:
    mapped = MappedTaxonomy(ratites, "mapped", "Mapped")
    root = mapped.add("root", TaxonType.CLASS, "Aves", None)
    genus = mapped.add("genus", TaxonType.GENUS, "Mappedus", root)
    mappings = {}
    for base in [t for t in ratites.walk() if t.type is TaxonType.SPECIES]:
        taxon = mapped.add(f"mapped-{base.id}", TaxonType.SPECIES, base.name, genus)
        taxon.common_name = base.common_name
        mappings[taxon] = SightingTaxon.single(base.id)
    mapped.set_mappings(mappings)
    # An alternate name of Greater Rhea only in the base taxonomy
    assert _map(mapped, "Common Rhea").choose(None, mapped) == SightingTaxon.single("spRheaame")


@pytest.mark.parametrize(
    ("sci", "good"),
    [("Rheus nonexistens", True), ("Rhea americanus", True), ("Rhea pennata", False),
     ("Struthio pennata", False)],
)  # fmt: skip
def test_whether_a_common_name_is_doubtful(ratites: Taxonomy, sci: str, good: bool) -> None:
    found = _map(ratites, "Greater Rhea", sci)
    assert found.good_match is good
    if sci == "Rheus nonexistens":
        assert found.choose(None, ratites) == SightingTaxon.single("spRheaame")
