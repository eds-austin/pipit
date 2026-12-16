"""A custom checklist as Scythebill's editor shows it (``EditChecklistPanel``): each entry
resolved into the display taxonomy, in taxonomic order (``ResolvedComparator``, the port in
``pipit.entry.commit``); entries that can't be shown go last. Adding a species stores its
base taxon (``getSightingTaxonInBaseTaxonomy``) and keeps the order; one already on the
list is not added twice.

A new checklist can start from your sightings there (``checklist_from_sightings``).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cmp_to_key

from pipit.entry.commit import StoredTaxon, compare_stored
from pipit.entry.taxa import EntryTaxa
from pipit.query.engine import EngineContext, run_predicate
from pipit.storage.checklist_ops import ChecklistEntry
from pipit_taxonomy.taxa.model import TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon


@dataclass(frozen=True, slots=True)
class ChecklistRow:
    entry: ChecklistEntry
    row_id: str | None  # in the display taxonomy; None if it can't be shown
    common: str
    scientific: str

    @property
    def status(self) -> str | None:
        return self.entry.status


def _row(taxa: EntryTaxa, entry: ChecklistEntry) -> ChecklistRow:
    row_id = taxa.row_id(entry.taxon)
    if row_id is None:
        label = "/".join(entry.taxon.ids)
        return ChecklistRow(entry, None, f"Not in {taxa.display.name} ({label})", "")
    common, scientific = taxa.names(row_id)
    return ChecklistRow(entry, row_id, common, scientific)


def _comparable(taxa: EntryTaxa, row: ChecklistRow) -> StoredTaxon | None:
    if row.row_id is None:
        return None
    separator = "/" if "/" in row.row_id else "+" if "+" in row.row_id else ""
    parts = row.row_id.split(separator) if separator else [row.row_id]
    positions = tuple(taxa.order(part) for part in parts)
    kind = "sp" if separator == "/" else "hybrid" if separator == "+" else "single"
    return StoredTaxon(row.entry.taxon, None, min(positions), positions, kind)


def sort_rows(taxa: EntryTaxa, rows: list[ChecklistRow]) -> list[ChecklistRow]:
    keyed = [(row, _comparable(taxa, row)) for row in rows]

    def compare(left: tuple[ChecklistRow, StoredTaxon | None],
                right: tuple[ChecklistRow, StoredTaxon | None]) -> int:  # fmt: skip
        if left[1] is None or right[1] is None:  # nulls last, as ResolvedComparator
            return (left[1] is None) - (right[1] is None)
        return compare_stored(left[1], right[1])

    return [row for row, _ in sorted(keyed, key=cmp_to_key(compare))]


def checklist_rows(taxa: EntryTaxa, entries: list[ChecklistEntry]) -> list[ChecklistRow]:
    return sort_rows(taxa, [_row(taxa, entry) for entry in entries])


def add_species(
    taxa: EntryTaxa, rows: list[ChecklistRow], display_taxon_id: str
) -> tuple[list[ChecklistRow], int]:
    """``addResolved``: the rows with the species added (as native), and its index; a
    species already on the list stays as it is."""
    stored = taxa.stored(display_taxon_id)
    if stored is None:
        raise ValueError(f"{display_taxon_id} can't be stored")
    entry = ChecklistEntry(stored.taxon)
    for index, row in enumerate(rows):
        if row.entry.taxon == entry.taxon:
            return rows, index
    added = sort_rows(taxa, [*rows, _row(taxa, entry)])
    return added, next(i for i, row in enumerate(added) if row.entry.taxon == entry.taxon)


def with_status(row: ChecklistRow, status: str | None) -> ChecklistRow:
    return replace(row, entry=replace(row.entry, status=status))


# ------------------------------------------------------------------ from your sightings

#: ``CreateChecklistPanel.yourSightings``: a sighting status -> the checklist status it gives
#: (None: native). Statuses not here (uncertain, not accepted, domestic, restrained, poor
#: views, dead, not by me, signs) decide nothing; another sighting of the taxon may.
_FROM_SIGHTING_STATUS: dict[str, str | None] = {
    "none": None, "bvd": None, "intro": "introduced",
    "provisionallyIntroduced": "provisionally-introduced",
    "notEstablished": "escaped",
}  # fmt: skip


def checklist_from_sightings(context: EngineContext, location_xml_id: str) -> list[ChecklistEntry]:
    """``CreateChecklistPanel.yourSightings``: every sighting in the location or inside it,
    by anyone, in ``context`` (eBird/Clements at subspecies depth, as Scythebill asks). Each
    taxon the query finds, but a family, gives its species (``getParentOfAtLeastType``; a
    sp. or hybrid of several, theirs), with the status of its first sighting that decides
    one; a later taxon of the same species replaces the status (Scythebill's map ``put``)."""
    within = context.query_list.places_within(location_xml_id)
    results = run_predicate(lambda sighting: sighting.location_xml_id in within, context)
    statuses: dict[SightingTaxon, str | None] = {}
    for resolved in results.taxa:
        if resolved.smallest_type is TaxonType.FAMILY:
            continue
        for sighting in results.sightings_of(resolved):
            if sighting.status in _FROM_SIGHTING_STATUS:
                statuses[resolved.parent_of_at_least_type(TaxonType.SPECIES)] = (
                    _FROM_SIGHTING_STATUS[sighting.status]
                )
                break
    return [ChecklistEntry(taxon, status) for taxon, status in statuses.items()]
