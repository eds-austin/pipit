"""Finding taxa from imported names: ``TaxonResolver``, ``TaxonPossibilities`` and
``FieldTaxonImporter``'s name splitting.

Ported from Scythebill ``ui/.../imports/TaxonResolver.java``, ``TaxonPossibilities.java``,
``TaxonImporter.java`` and ``TaxonUtils.simplifyTaxa``. A name is looked up by exact common
name, exact scientific name, near common names (only a fallback for a name that is exactly an
alternate one), the genus, alternate names, then as a "sp." or hybrid; what's found is a
primary taxon (or two of equal merit) and alternates, chosen between with the checklist of
where each sighting was made. Everything found is a sighting taxon of the base taxonomy,
whichever taxonomy the names are looked up in.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from pipit.imports.near_common_names import NearCommonNames, NearNameIndex, near_key, words_of
from pipit.imports.near_scientific_names import NearScientificNames, stem
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import (
    Taxon,
    Taxonomy,
    TaxonType,
    full_name,
    parent_of_at_least_type,
    parent_of_type_or_none,
    simplify_taxa,
    visit,
)
from pipit_taxonomy.taxa.sighting_taxon import Resolved, SightingTaxon, SightingTaxonType

#: A checklist's status for a sighting taxon of the taxonomy it is asked in, or None.
StatusOf = Callable[[SightingTaxon], str | None]

_SINGLES = (SightingTaxonType.SINGLE, SightingTaxonType.SINGLE_WITH_SECONDARY_SUBSPECIES)
_COMMON_WITH_FORM = re.compile(r"^(.+) \(.*\)$", re.DOTALL)
_IN_PART = " - in part"
#: Guava ``CharMatcher.whitespace()``.
WHITESPACE = frozenset(
    chr(code)
    for code in (
        0x09,
        0x0A,
        0x0B,
        0x0C,
        0x0D,
        0x20,
        0x85,
        0xA0,
        0x1680,
        *range(0x2000, 0x200B),
        0x2028,
        0x2029,
        0x202F,
        0x205F,
        0x3000,
    )
)


def java_trim(text: str) -> str:
    """Guava ``CharMatcher.whitespace().trimFrom``."""
    start = 0
    end = len(text)
    while start < end and text[start] in WHITESPACE:
        start += 1
    while end > start and text[end - 1] in WHITESPACE:
        end -= 1
    return text[start:end]


def whitespace_count(text: str) -> int:
    return sum(1 for character in text if character in WHITESPACE)


def resolve(taxon: SightingTaxon, taxonomy: Taxonomy) -> Resolved | None:
    """``SightingTaxon.resolve``: a base sighting taxon in ``taxonomy``."""
    if isinstance(taxonomy, MappedTaxonomy):
        return taxonomy.resolve_into(taxon)
    return taxon.resolve_internal(taxonomy)


def base_of(taxonomy: Taxonomy) -> Taxonomy:
    return taxonomy.base if isinstance(taxonomy, MappedTaxonomy) else taxonomy


def _is_child_of(parent: Taxon, child: Taxon) -> bool:
    """``TaxonUtils.isChildOf``: strictly below."""
    current = child.parent
    while current is not None:
        if current is parent:
            return True
        current = current.parent
    return False


# ------------------------------------------------------------------ possibilities


@dataclass(slots=True)
class TaxonPossibilities:
    """A primary taxon (and maybe a second of equal merit) and alternates, as base sighting
    taxa; ``choose`` picks between them with a checklist."""

    primary: SightingTaxon
    good_match: bool
    another_primary: SightingTaxon | None = None
    alternates: list[SightingTaxon] | None = field(default=None)

    @staticmethod
    def adding(base: TaxonPossibilities | None, more: SightingTaxon,
               good_match: bool = False) -> TaxonPossibilities:  # fmt: skip
        if base is None:
            return TaxonPossibilities(more, good_match)
        if base.primary == more:
            return base
        if base.alternates is None:
            base.alternates = []
        if more not in base.alternates:
            base.alternates.append(more)
        return base

    @staticmethod
    def with_primary(base: TaxonPossibilities | None, another: SightingTaxon,
                     good_match: bool) -> TaxonPossibilities:  # fmt: skip
        if base is not None and base.another_primary is None and base.primary != another:
            if not base.good_match and good_match:
                replaced = TaxonPossibilities(another, good_match)
                replaced.another_primary = base.primary
                return replaced
            base.another_primary = another
            return base
        return TaxonPossibilities.adding(base, another, good_match)

    @property
    def has_alternates(self) -> bool:
        return self.alternates is not None or self.another_primary is not None

    def choose(self, status_of: StatusOf | None, taxonomy: Taxonomy) -> SightingTaxon:
        chosen = self._choose(status_of, taxonomy)
        if chosen.type is SightingTaxonType.SP:
            chosen = SightingTaxon.possibly_sp(simplify_taxa(base_of(taxonomy), list(chosen.ids)))
        return chosen

    def chose_sp_to_resolve(self, chosen: SightingTaxon) -> bool:
        return chosen.type is SightingTaxonType.SP and self.primary.type is not SightingTaxonType.SP

    def _choose(self, status_of: StatusOf | None, taxonomy: Taxonomy) -> SightingTaxon:
        if self.alternates is None and self.another_primary is None:
            return self.primary
        if status_of is None:
            if self.another_primary is None:
                return self.primary
            return _unify([self.primary, self.another_primary], taxonomy)
        if self.primary.type not in _SINGLES:
            return self.primary
        valid = [
            taxon
            for taxon in (self.primary, self.another_primary)
            if taxon is not None and _status(status_of, taxonomy, taxon) is not None
        ]
        if valid:
            return _unify(valid, taxonomy)
        if self.alternates is not None:
            others: list[SightingTaxon] = []
            rarities: list[SightingTaxon] = []
            for alternate in self.alternates:
                status = _status(status_of, taxonomy, alternate)
                if status in ("RARITY", "RARITY_FROM_INTRODUCED"):
                    rarities.append(alternate)
                elif status is not None:
                    others.append(alternate)
            if others:
                return _unify(others, taxonomy)
            if rarities:
                return _unify(rarities, taxonomy)
        if self.another_primary is None:
            return self.primary
        return _unify([self.primary, self.another_primary], taxonomy)


def _status(status_of: StatusOf, taxonomy: Taxonomy, taxon: SightingTaxon) -> str | None:
    resolved = resolve(taxon, taxonomy)
    assert resolved is not None
    return status_of(resolved.parent_of_at_least_type(TaxonType.SPECIES))


def _unify(taxa: list[SightingTaxon], taxonomy: Taxonomy) -> SightingTaxon:
    if len(taxa) == 1:
        return taxa[0]
    resolved_all = [resolve(taxon, taxonomy) for taxon in taxa]
    resolved = sorted((r for r in resolved_all if r is not None), key=lambda r: r.smallest_type)
    if len({r.smallest_type for r in resolved}) > 1:
        most_specific = resolved[0]
        if all(_is_parent_of(most_specific, other) for other in resolved[1:]):
            found = most_specific.sighting_taxon
            if isinstance(taxonomy, MappedTaxonomy):
                mapped = taxonomy.mapping_of(found)
                assert mapped is not None
                found = mapped
            return found
        species = list(dict.fromkeys(r.parent_of_at_least_type(TaxonType.SPECIES)
                                     for r in resolved))  # fmt: skip
        if isinstance(taxonomy, MappedTaxonomy):
            species = [mapped for taxon in species
                       if (mapped := taxonomy.mapping_of(taxon)) is not None]  # fmt: skip
        taxa = species
    ids = list(dict.fromkeys(taxon_id for taxon in taxa for taxon_id in taxon.ids))
    return SightingTaxon.possibly_sp(ids)


def _is_parent_of(most_specific: Resolved, maybe_parent: Resolved) -> bool:
    if most_specific.type is not SightingTaxonType.SINGLE:
        return False
    if maybe_parent.type is not SightingTaxonType.SINGLE:
        return False
    return _is_child_of(maybe_parent.taxon, most_specific.taxon)


# ------------------------------------------------------------------ names


@dataclass(slots=True)
class TbdTaxon:
    """``TaxonImporter.TbdTaxon``: an imported name left for the user to resolve."""

    common_name: str | None = None
    scientific_name: str | None = None
    subspecies: str | None = None
    location_ids: dict[str, None] = field(default_factory=dict)
    unresolved_location_names: dict[str, None] = field(default_factory=dict)
    #: The taxonomy to resolve it in: the import's, unless the file names another for it.
    taxonomy: Taxonomy | None = None

    def should_ignore(self) -> bool:
        """Definitely a "sp." (like eBird's "duck sp."): never asked about."""
        common = self.common_name
        scientific = self.scientific_name
        return (common is not None and (common.endswith(" sp.") or common.endswith(" sp.)"))
                and (scientific is None or scientific.endswith(" sp.")
                     or scientific.endswith(" sp.)")))  # fmt: skip


def normalize_common_name(name: str, subspecies: str | None = None) -> str:
    if subspecies is not None and name.find(subspecies) > 0:
        for ending in (f" ({subspecies}(", f" [{subspecies}]"):
            if name.endswith(ending):
                name = name[: -len(ending)]
    return (name.lower()
            .replace("grey", "gray").replace("ç", "c").replace("ñ", "n").replace("\u00b4", "'")
            .replace("\u2010", " ").replace("-", " ").replace("chequer", "checker")
            .replace("racquet", "racket").replace("ö", "oe").replace("ü", "ue")
            .replace("colour", "color"))  # fmt: skip


def _java_lower(text: str) -> str:
    """``toLowerCase(Locale.ROOT)`` (Python's ``lower`` agrees for the names in taxonomies)."""
    return text.lower()


def _split_sp(text: str) -> list[str]:
    """``Splitter.on('/').trimResults(whitespace).omitEmptyStrings()``."""
    return [part for part in (java_trim(piece) for piece in text.split("/")) if part]


class TaxonResolver:
    """Names to taxa in one taxonomy (falling back to the base, for a mapped one)."""

    def __init__(self, taxonomy: Taxonomy, maximum_name_distance: int = 2) -> None:
        self.taxonomy = taxonomy
        self.maximum_name_distance = maximum_name_distance
        self._genus_names: dict[str, Taxon] = {}
        self._species_names: dict[str, list[Taxon]] = {}
        self._common_names: dict[str, list[Taxon]] = {}
        #: By ``_alternate_key``, so hyphens and spaces don't matter.
        self._alternate_common_names: dict[str, list[Taxon]] = {}
        #: With their spaces, for near matching.
        self._spaced_alternate_names: dict[str, list[Taxon]] = {}
        self._alternate_sci_names: dict[str, list[Taxon]] = {}
        self._common_index: NearNameIndex[Taxon] = NearNameIndex()
        #: Every word of a current common name.
        self._real_words: set[str] = set()
        self._build_indices()
        #: Alternate common names of just one taxon.
        self._alternate_index: NearNameIndex[Taxon] = NearNameIndex()
        for name, taxa in self._spaced_alternate_names.items():
            if len(taxa) == 1:
                self._add_near_name(self._alternate_index, name, taxa[0])
        self._near_common_names = NearCommonNames(self._real_words)
        self._near_scientific_names = NearScientificNames(taxonomy)
        self._base_resolver: TaxonResolver | None = None

    # -------------------------------------------------------------- indices

    @staticmethod
    def _put(index: dict[str, list[Taxon]], key: str, taxon: Taxon) -> None:
        """A ``LinkedHashMultimap``: each taxon once per key."""
        found = index.setdefault(key, [])
        if taxon not in found:
            found.append(taxon)

    def _add_alternate_common_names(self, taxon: Taxon) -> None:
        for alternate in taxon.alternate_common_names:
            name = normalize_common_name(_remove_in_part(alternate))
            self._put(self._alternate_common_names, _alternate_key(name), taxon)
            self._put(self._spaced_alternate_names, name, taxon)

    @staticmethod
    def _add_near_name(index: NearNameIndex[Taxon], normalized_name: str, taxon: Taxon) -> None:
        index.add(near_key(normalized_name), taxon)

    def _add_real_words(self, common_name: str) -> None:
        self._real_words.update(words_of(near_key(normalize_common_name(common_name))))

    def _build_indices(self) -> None:
        root = self.taxonomy.root
        assert root is not None
        put = self._put

        def visitor(taxon: Taxon) -> bool:
            if taxon.type is TaxonType.GENUS:
                self._genus_names[_java_lower(taxon.name)] = taxon
            elif taxon.type is TaxonType.SPECIES:
                put(self._species_names, _java_lower(full_name(taxon)), taxon)
                for alternate in taxon.alternate_names:
                    put(self._alternate_sci_names, _java_lower(alternate), taxon)
                if taxon.common_name is not None:
                    put(self._common_names, normalize_common_name(taxon.common_name), taxon)
                    self._add_near_name(
                        self._common_index, normalize_common_name(taxon.common_name), taxon
                    )
                    self._add_real_words(taxon.common_name)
                    self._add_alternate_common_names(taxon)
                    undescribed = taxon.common_name.find(" (undesc")
                    if undescribed > 0:
                        short = normalize_common_name(taxon.common_name[:undescribed])
                        put(self._common_names, short, taxon)
                        self._add_near_name(self._common_index, short, taxon)
            elif taxon.type is TaxonType.GROUP:
                put(self._species_names, _java_lower(full_name(taxon)), taxon)
                for alternate in taxon.alternate_names:
                    put(self._alternate_sci_names, _java_lower(alternate), taxon)
                if taxon.common_name is not None:
                    put(self._common_names, normalize_common_name(taxon.common_name), taxon)
                    self._add_real_words(taxon.common_name)
                self._add_alternate_common_names(taxon)
            elif taxon.type is TaxonType.SUBSPECIES:
                self._add_alternate_common_names(taxon)
            return True

        visit(root, visitor)

    # -------------------------------------------------------------- lookups

    def map(self, common_name: str | None, sci_name: str | None,
            subspecies: str | None) -> TaxonPossibilities | None:  # fmt: skip
        found = self._map_here(common_name, sci_name, subspecies)
        if found is None and isinstance(self.taxonomy, MappedTaxonomy):
            if self._base_resolver is None:
                self._base_resolver = TaxonResolver(self.taxonomy.base,
                                                    self.maximum_name_distance)  # fmt: skip
            found = self._base_resolver.map(common_name, sci_name, subspecies)
        return found

    def _map_here(self, common_name: str | None, sci_name: str | None,
                  subspecies: str | None) -> TaxonPossibilities | None:  # fmt: skip
        found: TaxonPossibilities | None = None
        if common_name is not None:
            common_name = normalize_common_name(common_name, subspecies)
            taxa = self._common_names.get(common_name, [])
            if len(taxa) == 1:
                taxon = self._sighting_taxon(taxa[0], subspecies)
                good = (self._good_scientific_name(taxon, sci_name, subspecies)
                        or self._names_no_other_species(taxa[0], sci_name))  # fmt: skip
                found = TaxonPossibilities.with_primary(found, taxon, good)
            elif len(taxa) > 1 and sci_name is not None:
                good_taxa = list(dict.fromkeys(
                    st for candidate in taxa
                    if self._good_scientific_name(
                        st := self._sighting_taxon(candidate, subspecies), sci_name, subspecies)
                ))  # fmt: skip
                if len(good_taxa) == 1:
                    found = TaxonPossibilities.with_primary(found, good_taxa[0], good_match=True)
        if sci_name is not None:
            sci_name = _java_lower(sci_name)
            taxa = self._species_names.get(sci_name, [])
            if len(taxa) == 1:
                taxon = self._sighting_taxon(taxa[0], subspecies)
                found = TaxonPossibilities.with_primary(
                    found, taxon, self._good_common_name(taxon, common_name)
                )
        # A near common name doesn't beat an exact alternate one: "Phillipine
        # Collared-Dove" is an old name of Sunda Collared-Dove, not a misspelt Philippine one.
        # It's added after the alternates, for a checklist to choose.
        near: SightingTaxon | None = None
        if found is None and common_name is not None:
            near = self._near_common_name(common_name, sci_name, subspecies)
            if near is not None and not self._alternates_named(common_name):
                found = TaxonPossibilities.adding(found, near)
        if sci_name is not None and found is None:
            in_genus = self._find_in_genus(sci_name)
            if in_genus is not None and self._in_alternate_names_species(in_genus, sci_name):
                found = TaxonPossibilities.adding(found, self._sighting_taxon(in_genus, subspecies))
        if common_name is not None:
            found = self._alternate_common(found, common_name, subspecies, near)
        if sci_name is not None:
            first = found is None
            for alternate in self._alternate_sci_names.get(sci_name, []):
                taxon = self._sighting_taxon(alternate, subspecies)
                found = (TaxonPossibilities.with_primary(found, taxon, good_match=False) if first
                         else TaxonPossibilities.adding(found, taxon))  # fmt: skip
        if sci_name is not None and found is None:
            found = self._spuhs_in_scientific_name(sci_name)
        if common_name is not None and found is None:
            found = self._spuhs_in_common_name(common_name)
        return found

    def _near_matches(self, index: NearNameIndex[Taxon], common_name: str) -> list[Taxon]:
        """The taxa whose name in ``index`` a normalized name is a variant of."""
        if self.maximum_name_distance == 0:
            return []
        return self._near_common_names.near_matches(
            index, near_key(common_name), self.maximum_name_distance
        )

    def _near_common_name(self, common_name: str, sci_name: str | None,
                          subspecies: str | None) -> SightingTaxon | None:  # fmt: skip
        """The one taxon a common name is a variant of, or the better fit for the scientific
        name's epithet in its genus."""
        near = self._near_matches(self._common_index, common_name)
        if len(near) != 1:
            return None
        if sci_name is not None:
            parts = sci_name.split(" ")
            if len(parts) >= 2:
                genus = parent_of_type_or_none(near[0], TaxonType.GENUS)
                in_genus = self.find_match_within(genus, parts[1], prefer_groups=False)
                if in_genus is not None:
                    return self._sighting_taxon(in_genus, subspecies)
        return self._sighting_taxon(near[0], subspecies)

    def _alternates_named(self, common_name: str) -> list[Taxon]:
        return self._alternate_common_names.get(_alternate_key(common_name), [])

    def _in_alternate_names_species(self, taxon: Taxon, sci_name: str) -> bool:
        """``withinAlternateSciNameSpecies``: whether a taxon found in the genus is in a species
        the name is an alternate of (True if it's no alternate). "Colluricincla ferruginea" is
        Pseudorectes ferrugineus, which left the genus, not C. megarhyncha ferruginea."""
        named = self._alternate_sci_names.get(sci_name)
        if not named:
            return True
        species = parent_of_at_least_type(taxon, TaxonType.SPECIES)
        return any(parent_of_at_least_type(other, TaxonType.SPECIES) is species for other in named)

    def _alternate_common(self, found: TaxonPossibilities | None, common_name: str,
                          subspecies: str | None, near_name: SightingTaxon | None,
                          ) -> TaxonPossibilities | None:  # fmt: skip
        """Adds the taxa with an alternate common name, then ``near_name`` (what the name is
        near, as a current name) if there were any."""
        first = found is None
        alternates = self._alternates_named(common_name)
        for alternate in alternates:
            taxon = self._sighting_taxon(alternate, subspecies)
            found = (TaxonPossibilities.with_primary(found, taxon, good_match=False) if first
                     else TaxonPossibilities.adding(found, taxon))  # fmt: skip
        if alternates and near_name is not None:
            found = TaxonPossibilities.adding(found, near_name)
        if found is None and len(common_name) > 4:
            for near in self._near_matches(self._alternate_index, common_name):
                found = TaxonPossibilities.with_primary(
                    found, self._sighting_taxon(near, subspecies), good_match=False
                )
        match = _COMMON_WITH_FORM.match(common_name)
        if match is not None:
            reduced = match.group(1)
            taxa = self._common_names.get(reduced, [])
            if len(taxa) == 1:
                found = TaxonPossibilities.adding(found, self._sighting_taxon(taxa[0], subspecies))
            taxa = self._alternates_named(reduced)
            if len(taxa) == 1:
                found = TaxonPossibilities.adding(found, self._sighting_taxon(taxa[0], subspecies))
        return found

    def _good_scientific_name(self, taxon: SightingTaxon, sci_name: str | None,
                              subspecies: str | None) -> bool:  # fmt: skip
        if not sci_name:
            return True
        resolved = resolve(taxon, self.taxonomy)
        assert resolved is not None
        if resolved.type is not SightingTaxonType.SINGLE:
            return True
        space = sci_name.find(" ")
        if space > 0:
            sci_name = sci_name[space + 1 :]
        name = stem(resolved.taxon.name)
        return name == stem(sci_name) or (subspecies is not None and name == stem(subspecies))

    def _good_common_name(self, taxon: SightingTaxon, common_name: str | None) -> bool:
        if not common_name:
            return True
        resolved = resolve(taxon, self.taxonomy)
        assert resolved is not None
        if resolved.type is not SightingTaxonType.SINGLE:
            return True
        found = resolved.taxon
        if common_name == found.common_name:
            return True
        return found.type <= TaxonType.SPECIES and any(
            normalize_common_name(alternate) == common_name
            for alternate in found.alternate_common_names
        )

    def _names_no_other_species(self, taxon: Taxon, sci_name: str | None) -> bool:
        if sci_name is None:
            return True
        normalized = _java_lower(sci_name)
        named: set[Taxon] = set(self._species_names.get(normalized, []))
        named.update(self._alternate_sci_names.get(normalized, []))
        in_genus = self._find_in_genus(normalized)
        if in_genus is not None:
            named.add(in_genus)
        parts = normalized.split(" ")
        genus = parent_of_type_or_none(taxon, TaxonType.GENUS)
        if len(parts) == 2 and genus is not None:
            found = self.find_match_within(genus, parts[1], prefer_groups=False)
            if found is not None:
                named.add(found)
        species = parent_of_at_least_type(taxon, TaxonType.SPECIES)
        return all(parent_of_at_least_type(other, TaxonType.SPECIES) is species
                   for other in named)  # fmt: skip

    def _find_in_genus(self, sci_name: str) -> Taxon | None:
        """``findTaxonByScientificNameInGenus``."""
        parts = sci_name.split(" ")
        match: Taxon | None = None
        if len(parts) >= 2:
            if parts[1] == "sp.":
                return None
            if len(parts) == 2:
                genus = self._genus_names.get(parts[0])
                if genus is not None:
                    match = self.find_match_within(genus, parts[1], prefer_groups=True)
        if match is not None and match.type is TaxonType.SUBSPECIES:
            match = match.parent
        return match

    def _find_exact_and_in_genus(self, sci_name: str) -> Taxon | None:
        taxa = self._species_names.get(sci_name, [])
        if len(taxa) == 1:
            return taxa[0]
        return self._find_in_genus(sci_name)

    def _species_for_common_name(self, common_name: str) -> Taxon | None:
        common_name = normalize_common_name(common_name)
        taxa = self._common_names.get(common_name, [])
        if len(taxa) == 1:
            return taxa[0]
        near = self._near_matches(self._common_index, common_name)
        return near[0] if len(near) == 1 else None

    def _species_possibly_appending(self, common_name: str, append_from: str) -> Taxon | None:
        """The name, else the name with the last word of ``append_from`` ("Baltimore" and
        "Bullock's Oriole"). Scythebill's loop to try more words never runs a second time."""
        taxon = self._species_for_common_name(common_name)
        if taxon is not None:
            return taxon
        last_space = append_from.rfind(" ")
        if last_space > 0:
            return self._species_for_common_name(common_name + append_from[last_space:])
        return None

    def _spuhs_in_scientific_name(self, sci_name: str) -> TaxonPossibilities | None:
        hybrid = False
        split: list[str] | None = None
        if "/" in sci_name:
            split = _split_sp(sci_name)
        elif " x " in sci_name:
            hybrid = True
            split = sci_name.split(" x ")
        if split is None or len(split) < 2:
            return None
        first = split[0]
        first_taxon = self._find_exact_and_in_genus(first)
        if first_taxon is None:
            return None
        taxa = [first_taxon.id]
        for written in split[1:]:
            # "Bubulcus ibis/coromandus": the genus is the first name's
            part = written if " " in written else first[: first.find(" ") + 1] + written
            more = self._find_exact_and_in_genus(part)
            if more is None:
                return None
            if more.id not in taxa:
                taxa.append(more.id)
        return TaxonPossibilities.adding(None, self._multiple(first_taxon, taxa, hybrid))

    def _spuhs_in_common_name(self, common_name: str) -> TaxonPossibilities | None:
        hybrid = False
        split: list[str] | None = None
        if "/" in common_name:
            split = _split_sp(common_name)
        elif " x " in common_name:
            hybrid = True
            split = common_name.split(" x ")
        found: TaxonPossibilities | None = None
        if split is not None and len(split) >= 2:
            last = split[-1]
            last_taxon = self._species_for_common_name(last)
            if last_taxon is None and " (" in last:
                last = last[: last.find(" (")]
                last_taxon = self._species_for_common_name(last)
            if last_taxon is not None:
                taxa = [last_taxon.id]
                complete = True
                for part in split[:-1]:
                    more = self._species_possibly_appending(part, last)
                    if more is None:
                        complete = False
                        break
                    taxa.append(more.id)
                if complete:
                    found = TaxonPossibilities.adding(
                        None, self._multiple(last_taxon, taxa, hybrid)
                    )
        if found is None:
            found = self._warbler_hybrids(common_name)
        return found

    def _warbler_hybrids(self, common_name: str) -> TaxonPossibilities | None:
        """Hybrids eBird gives names of their own."""
        if "brewster's warbler" in common_name or "lawrence's warbler" in common_name:
            names = ("Blue-winged Warbler", "Golden-winged Warbler")
        elif "sutton's warbler" in common_name:
            names = ("Yellow-throated Warbler", "Northern Parula")
        else:
            return None
        parents = [self._species_for_common_name(name) for name in names]
        if parents[0] is None or parents[1] is None:
            return None
        return TaxonPossibilities.adding(None, SightingTaxon.hybrid(p.id for p in parents
                                                                    if p is not None))  # fmt: skip

    def _multiple(self, taxon: Taxon, ids: list[str], hybrid: bool) -> SightingTaxon:
        """A sp. or hybrid, or the one taxon if every name is the same one (Scythebill's
        import fails on "Mallard x Mallard"; Pipit imports a Mallard)."""
        ids = list(dict.fromkeys(ids))
        if len(ids) == 1:
            found = SightingTaxon.single(ids[0])
        elif hybrid:
            found = SightingTaxon.hybrid(ids)
        else:
            found = SightingTaxon.sp(ids)
        if isinstance(taxon.taxonomy, MappedTaxonomy):
            mapped = taxon.taxonomy.mapping_of(found)
            assert mapped is not None
            return mapped
        return found

    # -------------------------------------------------------------- subspecies

    def _sighting_taxon(self, taxon: Taxon, subspecies: str | None) -> SightingTaxon:
        """``getTaxon``: the taxon (or the named subspecies in it), in the base taxonomy."""
        found = SightingTaxon.single(taxon.id)
        if subspecies is not None:
            if "/" in subspecies:
                ids = [match.id for name in _split_sp(subspecies)
                       if (match := self.find_match_within(taxon, name, prefer_groups=False))
                       is not None]  # fmt: skip
                if ids:
                    found = SightingTaxon.possibly_sp(ids)
            else:
                match = self.find_match_within(taxon, subspecies, prefer_groups=False)
                if match is None:
                    match = self.find_match_within(parent_of_type_or_none(taxon, TaxonType.GENUS),
                                                   subspecies, prefer_groups=False)  # fmt: skip
                if match is not None:
                    found = SightingTaxon.single(match.id)
        mapped_taxonomy = taxon.taxonomy
        if isinstance(mapped_taxonomy, MappedTaxonomy):
            mapping = mapped_taxonomy.mapping_of(found)
            if mapping is None:
                mapping = mapped_taxonomy.mapping(taxon)
            assert mapping is not None, f"{taxon} has no mapping"
            return mapping
        return found

    def find_match_within(self, parent: Taxon | None, name: str,
                          prefer_groups: bool) -> Taxon | None:  # fmt: skip
        """``TaxonResolver.findMatchWithin``: the one taxon below ``parent`` with this epithet,
        or a variant of it."""
        if parent is None:
            return None
        return self._near_scientific_names.find_within(
            parent, name, prefer_groups=prefer_groups, maximum_edits=self.maximum_name_distance
        )


def _remove_in_part(name: str) -> str:
    return name[: -len(_IN_PART)] if name.endswith(_IN_PART) else name


def _alternate_key(normalized_name: str) -> str:
    """An alternate common name's key: without spaces ("Cuckoo-shrike", "Cuckooshrike")."""
    return normalized_name.replace(" ", "")


# ------------------------------------------------------------------ binomials


def has_subspecies(text: str) -> bool:
    """``EBirdMyDataImporter.hasSubspecies``: more than one space, and not a hybrid."""
    return whitespace_count(text) > 1 and " x " not in text


def second_space(text: str) -> int:
    first = next((i for i, c in enumerate(text) if c in WHITESPACE), -1)
    if first < 0:
        return -1
    return next((i for i in range(first + 1, len(text)) if text[i] in WHITESPACE), -1)


def just_binomial(text: str) -> str:
    """``EBirdMyDataImporter.JustBinomial``."""
    return text[: second_space(text)] if has_subspecies(text) else text


def after_binomial(text: str) -> str | None:
    """``EBirdMyDataImporter.AfterBinomial``."""
    return text[second_space(text) + 1 :] if has_subspecies(text) else None


def empty_to_none(text: str | None) -> str | None:
    return text or None


def first_or_none[T](items: Sequence[T]) -> T | None:
    return items[0] if items else None


def ordered(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))
