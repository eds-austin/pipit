"""The yearly taxonomy upgrade: a list recorded in an older eBird/Clements taxonomy, mapped to
the data pack's. Ported from Scythebill ``TaxonomyMappingLoader`` (the mapping, from the
pack's ``upgrade_*`` tables), ``UpgradeTrackerImpl`` and the taxon parts of
``XmlReportSetParsers.parseSightingTaxon``.

Each mapping goes straight from an old release to the current one (Scythebill chains them when
a release is made), so one step upgrades a list of any age. Only the base taxonomy is upgraded:
sightings in an extended taxonomy (mammals, say) are left as they are.

The upgrade notes two things for the notice afterwards: the new taxa worth checking by hand
(``warnings``), and the sightings that became a sp. (``sps``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import partial

from pipit.domain.locations import is_built_in, location_code
from pipit.domain.report import ChecklistEntry
from pipit.domain.report import ReportSet as Report
from pipit.imports.taxa import simplify_taxa
from pipit.query.checklists import Checklists, place_of
from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType, parent_of_type
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

_SSP = SightingTaxonType.SINGLE_WITH_SECONDARY_SUBSPECIES

#: The species on the nearest built-in checklist of a place (None: there is none).
ChecklistLookup = Callable[[str], "frozenset[str] | None"]


def taxonomy_label(taxonomy_id: str) -> str:
    """``clements2022`` as "eBird/Clements 2022"."""
    if taxonomy_id.startswith("clements"):
        return f"eBird/Clements {taxonomy_id.removeprefix('clements')}"
    return taxonomy_id


class UpgradeError(ValueError):
    """The list can't be upgraded: an ID without a mapping, or a mapping to nothing."""


@dataclass(frozen=True, slots=True)
class TaxonomyMapping:
    """``TaxonomyMappingLoader.LoadedMapping``: one old taxonomy to the current one."""

    previous_taxonomy_id: str
    singles: dict[str, SightingTaxon]
    warnings: frozenset[SightingTaxon]
    subspecies: dict[SightingTaxon, SightingTaxon]  # AviList subspecies -> new taxon

    @classmethod
    def from_rows(cls, previous_taxonomy_id: str, rows: Iterable[tuple[str, str, str]],
                  warnings: Iterable[str],
                  subspecies: Iterable[tuple[str, str, str]] = ()) -> TaxonomyMapping:  # fmt: skip
        """From (from ID, kind, to ID) rows (a MULT row's to IDs separated by commas), the
        warned new IDs, and (species ID, subspecies, new ID) supplement rows."""
        singles = {}
        for from_id, kind, to_id in rows:
            if kind == "MULT":
                singles[from_id] = SightingTaxon.sp(to_id.split(","))
            else:
                singles[from_id] = SightingTaxon.single(to_id)
        return cls(previous_taxonomy_id, singles,
                   frozenset(SightingTaxon.single(to_id) for to_id in warnings),
                   {SightingTaxon.with_secondary_subspecies(species, name):
                        SightingTaxon.single(to_id)
                    for species, name, to_id in subspecies})  # fmt: skip

    @classmethod
    def from_pack(cls, pack: DataPack, previous_taxonomy_id: str) -> TaxonomyMapping:
        return cls.from_rows(previous_taxonomy_id, pack.iter_upgrade_mappings(previous_taxonomy_id),
                             pack.upgrade_warnings(previous_taxonomy_id),
                             pack.iter_upgrade_subspecies(previous_taxonomy_id))  # fmt: skip


@dataclass(slots=True)
class UpgradeTracker:
    """``UpgradeTrackerImpl``: maps old IDs to the base taxonomy (``base``), with the AviList
    taxonomy (``mapped``) for sightings with a secondary subspecies."""

    mapping: TaxonomyMapping
    base: Taxonomy
    mapped: MappedTaxonomy
    warnings: set[SightingTaxon] = field(default_factory=set)
    sps: set[SightingTaxon] = field(default_factory=set)

    @property
    def previous_taxonomy_id(self) -> str:
        return self.mapping.previous_taxonomy_id

    def _map(self, recorded_id: str) -> SightingTaxon:
        found = self.mapping.singles.get(recorded_id)
        if found is None:
            raise UpgradeError(f"No mapping for taxon {recorded_id}")
        return found

    def taxon_id(self, recorded_id: str, should_warn: bool) -> SightingTaxon:
        """``getTaxonId(String, boolean)``: the new taxon, noted if worth a warning or a sp."""
        new = self._map(recorded_id)
        if should_warn:
            if new in self.mapping.warnings:
                self.warnings.add(new)
            if new.type is SightingTaxonType.SP:
                self.sps.add(new)
        return new

    def taxon_ids(self, recorded_ids: Sequence[str]) -> list[str]:
        """``getTaxonId(Taxonomy, Iterable, boolean)``: every part mapped, then simplified
        (all of a species' subspecies become the species). Notes nothing."""
        found: dict[str, None] = {}
        for recorded_id in recorded_ids:
            found.update(dict.fromkeys(self._map(recorded_id).ids))
        return simplify_taxa(self.base, list(found))

    def with_subspecies(self, recorded: SightingTaxon, should_warn: bool) -> SightingTaxon:
        """``getTaxonIdOfSightingWithSsp``: the supplement's mapping; else the species' new
        taxon, with the subspecies found by name in AviList when it's mapped there; else the
        subspecies kept on a single new taxon."""
        explicit = self.mapping.subspecies.get(recorded)
        if explicit is not None:
            return explicit
        main = self.taxon_id(recorded.ids[0], should_warn)
        resolved = self.mapped.resolve_into(main)
        if resolved is None:
            return main
        found: Taxon | None = None
        for mapped_taxon in resolved.taxa:
            found = _find_subspecies(parent_of_type(mapped_taxon, TaxonType.SPECIES),
                                     recorded.subspecies or "")  # fmt: skip
            if found is not None:
                break
        if found is None:
            return _keep_subspecies(recorded, main)
        mapping = self.mapped.mapping(found)
        return _keep_subspecies(recorded, main) if mapping is None else mapping

    def checklist_resolved(self, recorded_id: str,
                           checklist: frozenset[str] | None) -> SightingTaxon:  # fmt: skip
        """``getChecklistResolvedTaxonId``: a new sp. narrowed to the species on the place's
        nearest built-in checklist (``checklist``), when any are and all are species."""
        new = self._map(recorded_id)
        if new.type is not SightingTaxonType.SP or checklist is None:
            return new
        plausible = []
        for taxon_id in new.ids:
            if self.base[taxon_id].type is not TaxonType.SPECIES:
                return new
            if taxon_id in checklist:
                plausible.append(taxon_id)
        return SightingTaxon.possibly_sp(plausible) if plausible else new


def _keep_subspecies(recorded: SightingTaxon, main: SightingTaxon) -> SightingTaxon:
    """``attemptToPreserveSspMapping``: a single new taxon keeps the subspecies name."""
    if main.type is SightingTaxonType.SINGLE:
        return SightingTaxon.with_secondary_subspecies(main.ids[0], recorded.subspecies or "")
    return main


def _find_subspecies(taxon: Taxon, name: str) -> Taxon | None:
    """``findSubspecies``: depth first, the subspecies named ``name``."""
    if taxon.type is TaxonType.SUBSPECIES and taxon.name == name:
        return taxon
    for child in taxon.children:
        found = _find_subspecies(child, name)
        if found is not None:
            return found
    return None


def upgrade_sighting_taxon(tracker: UpgradeTracker, recorded: SightingTaxon, *,
                           should_warn: bool = True) -> SightingTaxon:  # fmt: skip
    """``parseSightingTaxon`` for the base taxonomy: a sp. or hybrid has its parts mapped
    (one left is a single taxon); a single taxon or one with a subspecies maps as above."""
    if recorded.type is SightingTaxonType.SINGLE:
        new = tracker.taxon_id(recorded.ids[0], should_warn)
    elif recorded.type is _SSP:
        return tracker.with_subspecies(recorded, should_warn)
    else:
        parts = tracker.taxon_ids(recorded.ids)
        if len(parts) == 1:
            return SightingTaxon.single(parts[0])
        if recorded.type is SightingTaxonType.SP:
            return SightingTaxon.sp(parts)
        return SightingTaxon.hybrid(parts)
    for taxon_id in new.ids:
        if tracker.base.get(taxon_id) is None:
            raise UpgradeError(f"Invalid mapping {new}")
    return new


def upgrade_checklist_taxon(tracker: UpgradeTracker, recorded: SightingTaxon,
                            checklist: Callable[[], frozenset[str] | None],
                            ) -> SightingTaxon:  # fmt: skip
    """``parseSightingTaxon`` for a custom checklist's entry (``DONT_WARN_AND_AGGRESSIVELY_
    RESOLVE``): nothing noted, and a single taxon that became a sp. narrowed by the place's
    nearest built-in checklist (``checklist``, looked up only when needed)."""
    new = upgrade_sighting_taxon(tracker, recorded, should_warn=False)
    if recorded.type is SightingTaxonType.SINGLE and new.type is SightingTaxonType.SP:
        new = tracker.checklist_resolved(recorded.ids[0], checklist())
    return new


def upgrade_report(report: Report, tracker: UpgradeTracker, nearest: ChecklistLookup) -> None:
    """Upgrade a parsed list in place (``XmlReportSetImport`` with an upgrade tracker): the
    base taxonomy's sightings, then the custom checklists' entries (two that become the same
    taxon are one, at the first one's place, with the last one's status). ``nearest``: the
    species on a place's nearest built-in checklist."""
    for sighting in report.sightings:
        if sighting.taxonomy_id is None:
            sighting.taxon = upgrade_sighting_taxon(tracker, sighting.taxon)
    for custom in report.checklists:
        merged: dict[SightingTaxon, str | None] = {}
        lookup = partial(nearest, custom.location_id)
        for entry in custom.entries:
            taxon = upgrade_checklist_taxon(tracker, entry.taxon, lookup)
            merged[taxon] = entry.status
        custom.entries = [ChecklistEntry(taxon, status) for taxon, status in merged.items()]
    report.taxonomy_id = tracker.base.id


def nearest_checklists(pack: DataPack, report: Report) -> ChecklistLookup:
    """``getNearestBuiltInChecklist`` over the file's own places, in the pack's base
    taxonomy, cached by place."""
    places = [place_of(location.id, name=location.name, place_type=location.type,
                       code=location_code(location), ebird_code=location.ebird_code,
                       parent=None if location.parent is None else location.parent.id,
                       built_in=is_built_in(location))
              for location in report.iter_locations()]  # fmt: skip
    checklists = Checklists.from_places(pack, places)
    cache: dict[str, frozenset[str] | None] = {}

    def lookup(location_id: str) -> frozenset[str] | None:
        if location_id not in cache:
            cache[location_id] = checklists.nearest_built_in_species(pack.base_taxonomy_id,
                                                                     location_id)  # fmt: skip
        return cache[location_id]

    return lookup


@dataclass(slots=True)
class TaxonomyUpgrader:
    """What an import needs to upgrade a list: the pack, and its taxonomies (loaded only when
    a list needs them)."""

    pack: DataPack
    taxonomies: Callable[[], tuple[Taxonomy, MappedTaxonomy]]

    def upgradable_from(self) -> list[str]:
        return self.pack.upgrade_taxonomies()

    def upgrade(self, report: Report) -> UpgradeTracker:
        base, mapped = self.taxonomies()
        tracker = tracker_for(self.pack, base, mapped, report.taxonomy_id)
        if tracker is None:
            raise UpgradeError(f"No mapping from the {report.taxonomy_id} taxonomy")
        upgrade_report(report, tracker, nearest_checklists(self.pack, report))
        return tracker


def tracker_for(pack: DataPack, base: Taxonomy, mapped: MappedTaxonomy,
                previous_taxonomy_id: str) -> UpgradeTracker | None:  # fmt: skip
    """``TaxonomyMappings.getTracker``: None when the pack can't upgrade from that taxonomy."""
    if previous_taxonomy_id not in pack.upgrade_taxonomies():
        return None
    return UpgradeTracker(TaxonomyMapping.from_pack(pack, previous_taxonomy_id), base, mapped)
