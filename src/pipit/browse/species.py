"""The Species screen's data: the display taxonomy as a list (families as headings, each
species with what was seen of it), and the sightings of one entry with their details.

Entries are the Locations screen's roll-up (``species_at`` over the whole list): a
subspecies or group counts as its species; a sp., hybrid or genus-level sighting is its
own entry, listed where it falls in taxonomic order; another taxonomy (mammals) follows
the birds.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from pipit.browse.dates import date_key, display_date
from pipit.browse.locations import SpeciesSeen
from pipit.domain.partial_date import PartialDate, parse_partial_date
from pipit.domain.place_labels import PlaceLabel, place_label
from pipit.entry.taxa import EntryTaxa
from pipit_taxonomy.taxa.model import TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.taxon_rows import decode, taxon_columns

DATE_RANGE = " \u2013 "  # an en dash between two dates
_FLAG_TEXT = (("heard_only", "heard only"), ("male", "male"), ("female", "female"),
              ("adult", "adult"), ("immature", "immature"), ("photographed", "photo"))  # fmt: skip


@dataclass(frozen=True, slots=True)
class TaxonRow:
    key: str  # "" for a family heading
    heading: bool
    common: str
    scientific: str
    sightings: int
    first_text: str
    last_text: str
    is_species: bool


def taxonomy_rows(
    taxa: EntryTaxa,
    seen: Iterable[SpeciesSeen],
    *,
    only_seen: bool = True,
    query: str = "",
) -> list[TaxonRow]:
    """Families (as headings) and their species in taxonomic order. With ``only_seen``,
    only what has a sighting; ``query`` keeps entries whose common or scientific name
    contains it. Species whose banding code is ``query`` (``EntryTaxa.banding_species``)
    come first, under their own heading, and not again in their family. Entries that are
    not one species (sp., hybrid, genus-level) are listed where they fall."""
    by_key = {entry.key: entry for entry in seen}
    needle = query.strip().casefold()
    coded = taxa.banding_species(needle) if needle else frozenset()

    def wanted(common: str, scientific: str) -> bool:
        return not needle or needle in common.casefold() or needle in scientific.casefold()

    rows = _banding_rows(taxa, by_key, coded, needle, only_seen=only_seen)
    # Entries that aren't a species of the display taxonomy, by taxonomic position.
    extras = sorted(
        (entry for entry in by_key.values() if not _is_display_species(taxa, entry.key)),
        key=lambda entry: (entry.order, entry.key),
    )
    extra_index = 0
    family_name = ""
    family_scientific = ""
    family_shown = True

    def emit(row: TaxonRow) -> None:
        nonlocal family_shown
        if not family_shown and family_name:
            rows.append(TaxonRow("", True, family_name, family_scientific, 0, "", "", False))
            family_shown = True
        rows.append(row)

    for taxon in taxa.display.walk():
        if taxon.disabled:
            continue
        if taxon.type is TaxonType.FAMILY:
            family_name = taxon.common_name or taxon.name
            family_scientific = taxon.name
            family_shown = False
            continue
        if taxon.type is not TaxonType.SPECIES or taxon.id in coded:
            continue
        order = taxa.order(taxon.id)
        while extra_index < len(extras) and extras[extra_index].order < order:
            entry = extras[extra_index]
            extra_index += 1
            if wanted(entry.common, entry.scientific):
                emit(_from_entry(entry))
        entry_seen = by_key.get(taxon.id)
        if entry_seen is not None:
            if wanted(entry_seen.common, entry_seen.scientific):
                emit(_from_entry(entry_seen))
        elif not only_seen:
            common, scientific = taxa.names(taxon.id)
            if wanted(common, scientific):
                emit(TaxonRow(taxon.id, False, common, scientific, 0, "", "", True))
    for entry in extras[extra_index:]:  # anything unresolved
        heading = "Not in this taxonomy"
        if heading != family_name:
            family_name, family_scientific, family_shown = heading, "", False
        if wanted(entry.common, entry.scientific):
            emit(_from_entry(entry))
    return rows


def _from_entry(entry: SpeciesSeen) -> TaxonRow:
    return TaxonRow(entry.key, False, entry.common, entry.scientific, entry.sightings,
                    entry.first_text, entry.last_text, entry.is_species)  # fmt: skip


def _banding_rows(taxa: EntryTaxa, by_key: dict[str, SpeciesSeen], coded: frozenset[str],
                  code: str, *, only_seen: bool) -> list[TaxonRow]:  # fmt: skip
    """The species whose banding code ``code`` is, under their own heading (none if none
    is listed)."""
    rows: list[TaxonRow] = []
    for taxon in taxa.display.walk():
        if taxon.id not in coded:
            continue
        entry_seen = by_key.get(taxon.id)
        if entry_seen is None and only_seen:
            continue
        if not rows:
            rows.append(TaxonRow("", True, f"Banding code {code.upper()}", "", 0, "", "", False))
        if entry_seen is not None:
            rows.append(_from_entry(entry_seen))
        else:
            common, scientific = taxa.names(taxon.id)
            rows.append(TaxonRow(taxon.id, False, common, scientific, 0, "", "", True))
    return rows


def _is_display_species(taxa: EntryTaxa, key: str) -> bool:
    taxon = taxa.display.get(key)
    return taxon is not None and taxon.type is TaxonType.SPECIES


@dataclass(frozen=True, slots=True)
class SightingRow:
    sighting_id: int
    date_text: str
    time_text: str
    place: str  # "Lake Merritt · Bay Area, California"
    location_xml_id: str | None
    date_raw: str | None
    as_recorded: str  # the taxon as recorded, when it is narrower than the entry ("" else)
    count: str  # "" when present with no count
    flags: str  # "heard only · photo"
    status: str
    breeding: str
    notes: str
    trip: str
    sort_key: tuple[tuple[int, int, int], str, int]


def sightings_of(
    connection: sqlite3.Connection, taxa: EntryTaxa, entry: SpeciesSeen
) -> list[SightingRow]:
    """The entry's sightings, newest first, with where, when and every detail."""
    return sighting_rows(connection, taxa, entry.key, entry.sighting_ids)


def sighting_rows(connection: sqlite3.Connection, taxa: EntryTaxa, entry_key: str,
                  sighting_ids: list[int]) -> list[SightingRow]:  # fmt: skip
    """Some sightings of the taxonomy row ``entry_key`` (a species, say), newest first, with
    where, when and every detail."""
    if not sighting_ids:
        return []
    places = place_labels(connection)
    trips = dict(connection.execute("SELECT xml_id, coalesce(name, xml_id) FROM trips"))
    trip_spans = {
        xml_id: (parse_partial_date(start), parse_partial_date(end))
        for xml_id, start, end in connection.execute(
            "SELECT xml_id, start_date, end_date FROM trips"
        )
    }
    marks = ",".join("?" * len(sighting_ids))
    rows = []
    for (sighting, taxonomy_id, kind, taxon_id, subspecies, parts, location, date, year, month,
         day, time, count, male, female, immature, adult, heard_only, photographed, status,
         breeding, description, trip) in connection.execute(
        f"SELECT id, taxonomy_id, {taxon_columns()}, location_xml_id, date, date_y, "
        "date_m, date_d, time, count, male, female, immature, adult, heard_only, "
        f"photographed, status, breeding, description, trip_xml_id FROM sightings "
        f"WHERE id IN ({marks})",
        sighting_ids,
    ):  # fmt: skip
        flags = {"heard_only": heard_only, "male": male, "female": female, "adult": adult,
                 "immature": immature, "photographed": photographed}  # fmt: skip
        rows.append(
            SightingRow(
                sighting, _date_text(year, month, day, trip_spans.get(trip)), time or "",
                places.get(location, "No place") if location else "No place", location, date,
                _as_recorded(taxa, entry_key, taxonomy_id,
                             decode(kind, taxon_id, subspecies, parts)),
                count or "",
                " · ".join(text for flag, text in _FLAG_TEXT if flags[flag]),
                "" if status == "none" else status, breeding, description or "",
                trips.get(trip, "") if trip else "",
                (_sort_date(year, month, day, trip_spans.get(trip)), time or "", sighting),
            )
        )  # fmt: skip
    rows.sort(key=lambda row: row.sort_key, reverse=True)
    return rows


def _date_text(year: int | None, month: int | None, day: int | None,
               span: tuple[PartialDate, PartialDate] | None) -> str:  # fmt: skip
    """The sighting's date; an undated one on a trip shows the trip's first and last days."""
    if (year, month, day) == (None, None, None) and span is not None:
        start, end = span
        first = display_date(start.year, start.month, start.day)
        last = display_date(end.year, end.month, end.day)
        return first if first == last else f"{first}{DATE_RANGE}{last}"
    return display_date(year, month, day)


def _sort_date(year: int | None, month: int | None, day: int | None,
               span: tuple[PartialDate, PartialDate] | None) -> tuple[int, int, int]:  # fmt: skip
    if (year, month, day) == (None, None, None) and span is not None:
        return date_key(span[0].year, span[0].month, span[0].day)
    return date_key(year, month, day)


def _as_recorded(
    taxa: EntryTaxa, entry_key: str, taxonomy_id: str | None, stored: SightingTaxon
) -> str:
    """The recorded subspecies or group, when it is narrower than the entry (``taxa`` is
    the taxonomy the sighting is in: the birds, or the list's own being browsed)."""
    if stored.is_multiple:
        return ""
    if taxonomy_id is not None and taxa.display.id != taxonomy_id:
        return ""
    shown = taxa.row_id(stored)
    if shown is None or shown == entry_key:
        return ""
    common, scientific = taxa.names(shown)
    return scientific if common == scientific or not common else f"{common} ({scientific})"


def place_labels(connection: sqlite3.Connection) -> dict[str, str]:
    """Each place as "name · up to three places it is in" (regions left out)."""
    return {xml_id: label.text for xml_id, label in place_label_parts(connection).items()}


def place_label_parts(connection: sqlite3.Connection) -> dict[str, PlaceLabel]:
    """Each place's label, its name and path apart."""
    rows = {
        xml_id: (name, parent, kind)
        for xml_id, name, parent, kind in connection.execute(
            "SELECT l.xml_id, l.name, p.xml_id, l.type FROM locations l "
            "LEFT JOIN locations p ON p.id = l.parent_id"
        )
    }

    def parents(current: str | None) -> Iterable[tuple[str, str | None]]:
        while current is not None:
            parent_name, current, parent_kind = rows[current]
            yield parent_name, parent_kind

    return {xml_id: place_label(name, parents(parent))
            for xml_id, (name, parent, _kind) in rows.items()}  # fmt: skip
