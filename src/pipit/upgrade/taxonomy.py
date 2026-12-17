"""The yearly taxonomy upgrade of a list: a list recorded in an older eBird/Clements taxonomy,
brought to the data pack's. What each taxon becomes is the shared mapping core's
(``pipit_taxonomy.upgrade.mapping``); this applies it to a list, as Scythebill's
``XmlReportSetImport`` does with an upgrade tracker: the base taxonomy's sightings and the custom
checklists' entries. Sightings in an extended taxonomy (mammals, say) are left as they are.

The upgrade notes two things for the notice afterwards: the new taxa worth checking by hand
(``warnings``), and the sightings that became a sp. (``sps``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial

from pipit.domain.locations import is_built_in, location_code
from pipit.domain.report import ChecklistEntry
from pipit.domain.report import ReportSet as Report
from pipit.query.checklists import Checklists, place_of
from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.upgrade.mapping import Outcome, TaxonUpgrade, Unsettled, Upgraded

#: The species on the nearest built-in checklist of a place (None: there is none).
ChecklistLookup = Callable[[str], "frozenset[str] | None"]


class UpgradeError(ValueError):
    """The list can't be upgraded: a taxon the mapping can't settle."""


@dataclass(slots=True)
class UpgradeTracker:
    """``UpgradeTrackerImpl``: a list's upgrade through the shared mapping core
    (``TaxonUpgrade``), noting for the notice the new taxa worth checking (``warnings``) and
    the sightings that became a sp. (``sps``)."""

    upgrade: TaxonUpgrade
    warnings: set[SightingTaxon] = field(default_factory=set)
    sps: set[SightingTaxon] = field(default_factory=set)

    @property
    def base(self) -> Taxonomy:
        return self.upgrade.base

    @property
    def previous_taxonomy_id(self) -> str:
        return self.upgrade.previous_taxonomy_id

    def sighting_taxon(self, recorded: SightingTaxon) -> SightingTaxon:
        """A sighting's new taxon, noted if worth a warning or a new sp."""
        upgraded = _settled(self.upgrade.sighting_taxon(recorded))
        if upgraded.to_check is not None:
            self.warnings.add(upgraded.to_check)
        if upgraded.new_sp is not None:
            self.sps.add(upgraded.new_sp)
        return upgraded.taxon

    def checklist_taxon(
        self, recorded: SightingTaxon, checklist: Callable[[], frozenset[str] | None]
    ) -> SightingTaxon:
        """A custom checklist entry's new taxon (notes nothing)."""
        return _settled(self.upgrade.checklist_taxon(recorded, checklist)).taxon


def _settled(outcome: Outcome) -> Upgraded:
    if isinstance(outcome, Unsettled):
        raise UpgradeError(outcome.message)
    return outcome


def upgrade_report(report: Report, tracker: UpgradeTracker, nearest: ChecklistLookup) -> None:
    """Upgrade a parsed list in place (``XmlReportSetImport`` with an upgrade tracker): the
    base taxonomy's sightings, then the custom checklists' entries (two that become the same
    taxon are one, at the first one's place, with the last one's status). ``nearest``: the
    species on a place's nearest built-in checklist."""
    for sighting in report.sightings:
        if sighting.taxonomy_id is None:
            sighting.taxon = tracker.sighting_taxon(sighting.taxon)
    for custom in report.checklists:
        merged: dict[SightingTaxon, str | None] = {}
        lookup = partial(nearest, custom.location_id)
        for entry in custom.entries:
            taxon = tracker.checklist_taxon(entry.taxon, lookup)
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
    upgrade = TaxonUpgrade.from_pack(pack, base, mapped, previous_taxonomy_id)
    return None if upgrade is None else UpgradeTracker(upgrade)
