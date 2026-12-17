"""What a taxon recorded in an older eBird/Clements taxonomy becomes in the data pack's.

Ported from Scythebill ``TaxonomyMappingLoader`` (the mapping, from the pack's ``upgrade_*``
tables), ``UpgradeTrackerImpl`` and the taxon parts of ``XmlReportSetParsers.
parseSightingTaxon``. Each mapping goes straight from an old release to the current one, so one
step upgrades a taxon of any age.

This is the part every app that stores taxa shares, so that Pipit and the media manager settle
the same split the same way. Applying it to a list (reading the sightings, writing them back,
the notice, Resolve splits) is the app's: ``pipit.upgrade`` in Pipit.

An upgrade gives either ``Upgraded`` (the new taxon, and what the notice after an upgrade
would mention about it) or ``Unsettled`` (the mapping can't say, and why). That holds for a
pack that passed validation (every mapping points at a current taxon): a sp., hybrid or
subspecies mapped to an ID the base lacks raises ``KeyError``, as it always has.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType, parent_of_type, simplify_taxa
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

if TYPE_CHECKING:
    from pipit_taxonomy.datapack.pack import DataPack

_SSP = SightingTaxonType.SINGLE_WITH_SECONDARY_SUBSPECIES


def taxonomy_label(taxonomy_id: str) -> str:
    """``clements2022`` as "eBird/Clements 2022"."""
    if taxonomy_id.startswith("clements"):
        return f"eBird/Clements {taxonomy_id.removeprefix('clements')}"
    return taxonomy_id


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


@dataclass(frozen=True, slots=True)
class Upgraded:
    """A recorded taxon's new taxon, and what the notice after an upgrade would say of it."""

    taxon: SightingTaxon
    #: The new taxon the mapping says is worth checking by hand, if it is one.
    to_check: SightingTaxon | None = None
    #: The sp. a single taxon became (its species was split and the mapping can't say which
    #: part it was), if it did.
    new_sp: SightingTaxon | None = None


class UnsettledReason(Enum):
    """Why the mapping can't say what a recorded taxon becomes."""

    #: The mapping has nothing for one of the taxon's IDs.
    NO_MAPPING = "No mapping for taxon"
    #: The mapping gives an ID the current taxonomy doesn't have.
    INVALID_MAPPING = "Invalid mapping"


@dataclass(frozen=True, slots=True)
class Unsettled:
    """A recorded taxon the mapping can't upgrade: why, and the ID or taxon at fault."""

    reason: UnsettledReason
    #: The old ID without a mapping, or the new taxon that isn't in the current taxonomy.
    subject: str | SightingTaxon

    @property
    def message(self) -> str:
        return f"{self.reason.value} {self.subject}"


#: The result of upgrading one recorded taxon.
Outcome = Upgraded | Unsettled


class _UnsettledError(Exception):
    def __init__(self, outcome: Unsettled) -> None:
        super().__init__(outcome.message)
        self.outcome = outcome


@dataclass(frozen=True, slots=True)
class TaxonUpgrade:
    """``UpgradeTrackerImpl`` without the tracking: maps taxa recorded in one old taxonomy to
    the base taxonomy (``base``), with the AviList taxonomy (``mapped``) for taxa with a
    secondary subspecies. Only the base taxonomy is upgraded: a taxon of an extended taxonomy
    (mammals, say) is not for it."""

    mapping: TaxonomyMapping
    base: Taxonomy
    mapped: MappedTaxonomy

    @classmethod
    def from_pack(cls, pack: DataPack, base: Taxonomy, mapped: MappedTaxonomy,
                  previous_taxonomy_id: str) -> TaxonUpgrade | None:  # fmt: skip
        """``TaxonomyMappings.getTracker``: None when the pack can't upgrade from that
        taxonomy."""
        if previous_taxonomy_id not in pack.upgrade_taxonomies():
            return None
        return cls(TaxonomyMapping.from_pack(pack, previous_taxonomy_id), base, mapped)

    @property
    def previous_taxonomy_id(self) -> str:
        return self.mapping.previous_taxonomy_id

    def sighting_taxon(self, recorded: SightingTaxon) -> Outcome:
        """``parseSightingTaxon`` for the base taxonomy: a sp. or hybrid has its parts mapped
        and simplified (one left is a single taxon); a single taxon takes its mapping; one with
        a subspecies takes the supplement's mapping, else its species' with the subspecies
        found by name in AviList, else its species' keeping the subspecies name."""
        try:
            return self._sighting_taxon(recorded)
        except _UnsettledError as error:
            return error.outcome

    def checklist_taxon(self, recorded: SightingTaxon,
                        checklist: Callable[[], frozenset[str] | None]) -> Outcome:  # fmt: skip
        """``parseSightingTaxon`` for a custom checklist's entry (``DONT_WARN_AND_AGGRESSIVELY_
        RESOLVE``): nothing for the notice, and a single taxon that became a sp. narrowed to
        the species on the place's nearest built-in checklist (``checklist``, the species IDs,
        looked up only when needed; None when there is none)."""
        outcome = self.sighting_taxon(recorded)
        if isinstance(outcome, Unsettled):
            return outcome
        new = outcome.taxon
        if recorded.type is SightingTaxonType.SINGLE and new.type is SightingTaxonType.SP:
            new = self._checklist_resolved(recorded.ids[0], checklist())
        return Upgraded(new)

    def _sighting_taxon(self, recorded: SightingTaxon) -> Upgraded:
        if recorded.type is _SSP:
            return self._with_subspecies(recorded)
        if recorded.type is not SightingTaxonType.SINGLE:
            parts = self._taxon_ids(recorded.ids)
            if len(parts) == 1:
                return Upgraded(SightingTaxon.single(parts[0]))
            if recorded.type is SightingTaxonType.SP:
                return Upgraded(SightingTaxon.sp(parts))
            return Upgraded(SightingTaxon.hybrid(parts))
        upgraded = self._noted(recorded.ids[0])
        for taxon_id in upgraded.taxon.ids:
            if self.base.get(taxon_id) is None:
                raise _UnsettledError(Unsettled(UnsettledReason.INVALID_MAPPING, upgraded.taxon))
        return upgraded

    def _map(self, recorded_id: str) -> SightingTaxon:
        found = self.mapping.singles.get(recorded_id)
        if found is None:
            raise _UnsettledError(Unsettled(UnsettledReason.NO_MAPPING, recorded_id))
        return found

    def _noted(self, recorded_id: str) -> Upgraded:
        """``getTaxonId(String, true)``: the new taxon, with whether it is worth a warning or
        a new sp."""
        new = self._map(recorded_id)
        return Upgraded(new,
                        to_check=new if new in self.mapping.warnings else None,
                        new_sp=new if new.type is SightingTaxonType.SP else None)  # fmt: skip

    def _taxon_ids(self, recorded_ids: Sequence[str]) -> list[str]:
        """``getTaxonId(Taxonomy, Iterable, boolean)``: every part mapped, then simplified
        (all of a species' subspecies become the species)."""
        found: dict[str, None] = {}
        for recorded_id in recorded_ids:
            found.update(dict.fromkeys(self._map(recorded_id).ids))
        return simplify_taxa(self.base, list(found))

    def _with_subspecies(self, recorded: SightingTaxon) -> Upgraded:
        """``getTaxonIdOfSightingWithSsp``. What the notice hears of is the species' new taxon,
        even where the subspecies changes the result; nothing when the supplement settles it."""
        explicit = self.mapping.subspecies.get(recorded)
        if explicit is not None:
            return Upgraded(explicit)
        noted = self._noted(recorded.ids[0])
        main = noted.taxon
        resolved = self.mapped.resolve_into(main)
        if resolved is None:
            return noted
        found: Taxon | None = None
        for mapped_taxon in resolved.taxa:
            found = _find_subspecies(parent_of_type(mapped_taxon, TaxonType.SPECIES),
                                     recorded.subspecies or "")  # fmt: skip
            if found is not None:
                break
        mapping = None if found is None else self.mapped.mapping(found)
        new = _keep_subspecies(recorded, main) if mapping is None else mapping
        return Upgraded(new, to_check=noted.to_check, new_sp=noted.new_sp)

    def _checklist_resolved(self, recorded_id: str,
                            checklist: frozenset[str] | None) -> SightingTaxon:  # fmt: skip
        """``getChecklistResolvedTaxonId``: a new sp. narrowed to the species on the place's
        nearest built-in checklist, when any are and all are species."""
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
