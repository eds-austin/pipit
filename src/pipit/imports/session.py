"""One import, step by step, on a list held in memory.

Ported from Scythebill ``ui/.../imports/SightingsImporter.java``, ``CsvSightingsImporter.java``,
``ParsedLocationIds.java``, ``DefaultSightingStatus.java``, ``ImportCleanup.java`` and
``ImportController.java`` (without its dialogs). The steps, in Scythebill's order, each run
once:

1. ``check``: refuse a file with no row that reads (eBird's message when no date parses).
2. ``dates``: for a mass export, the dates new to the list; ``only_dates`` narrows the import
   to them ("import only the new dates?").
3. ``read_places_and_taxa``: places (all rows), then names (the rows imported); returns the
   names left to the user. ``resolve`` records what the user chose for them, and
   ``place_unplaced`` where the locations in ``unplaced`` are.
4. ``read_sightings``: the sightings, merging repeats of a taxon on one checklist (with the
   observers the file names, ``pipit.imports.observers``); returns how many the list already
   has (same date, time and taxon). A list with observers asks who saw an import that
   doesn't say (``needs_observers``, ``choose_observers``: ``ImportChooseUsersPanel``).
5. ``finish``: add them (dropping or overwriting duplicates, as chosen), with their checklists'
   details; remove new places and trips nothing uses. In a list with observers the question
   is ``checkDuplicatesWithUsers``'s (``observer_duplicates``, ``after_locations``).

A Scythebill CSV may name each row's taxonomy (``taxonomy_of``; Scythebill 8071a92cd): names
are read, resolved, merged and checked for duplicates in their own taxonomy, the import's
first, and rows in a taxonomy the list doesn't have are left out (``missing_taxonomy_ids``).

Scythebill counts duplicates with a Bloom filter, which can over-count by a few in tens of
thousands; Pipit counts exactly. Only what the question offers could differ; dropping and
overwriting use exact matches in both.
"""

from __future__ import annotations

import contextlib
import copy
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import time
from functools import cmp_to_key
from typing import Any

from pipit.domain.java_hash import hashmap_order, list_hash, string_hash
from pipit.domain.locations import location_code
from pipit.domain.partial_date import PartialDate, compare_partial_dates, parse_partial_date
from pipit.domain.report import (
    SIGHTING_STATUSES,
    Location,
    ObservationType,
    ReportSet,
    Sighting,
    Trip,
    User,
    Visit,
    VisitField,
    VisitKey,
)
from pipit.domain.values import ApproximateNumber, LatLong, float32
from pipit.imports.fields import DateParseError
from pipit.imports.freeform import Entry, FreeformLocationResolver, Unresolved
from pipit.imports.observers import ObserverMapper
from pipit.imports.places import (
    LocationShortcuts,
    PlaceBuilder,
    Places,
    is_same_or_inside,
    load_aliases,
)
from pipit.imports.scythebill_csv import taxonomy_for_column_value
from pipit.imports.source import ImportSource, VisitFields
from pipit.imports.taxa import (
    StatusOf,
    TaxonPossibilities,
    TaxonResolver,
    TbdTaxon,
    resolve,
)
from pipit.imports.trips import TripImporter, delete_emptied_trips
from pipit.query.checklists import Checklist, Checklists
from pipit.storage.observer_ops import (
    Observer,
    ObserverError,
    check_observer,
    collapse_name,
    new_observer_id,
    with_chosen_observers,
)
from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.maps.lookup import CodeLookup
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

NO_DATE = parse_partial_date("1900-01-01")
_DUPLICATE_SHARE = 0.0001  # ImportController.FALSE_POSITIVES


class ImportRefusedError(ValueError):
    """The file can't be imported; the message says why."""


@dataclass(frozen=True, slots=True)
class ImportedRow:
    """A row as the file has it: its date (None: none, or it doesn't read) and species."""

    date: PartialDate | None
    species: str


@dataclass(frozen=True, slots=True)
class NewDates:
    """``computeNewDates``: dates in the file, and those of them the list doesn't have."""

    in_file: int
    new: list[PartialDate]


@dataclass(slots=True)
class ReadCounts:
    """What reading the sightings found (``SightingsImporter``'s counters)."""

    found: int = 0
    failed: int = 0
    merged: int = 0
    spuhs_dropped: int = 0
    #: Rows in taxonomies the list doesn't have: in ``failed_rows``, not counted as failed.
    in_missing_taxonomies: int = 0
    failed_rows: list[list[str]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ObserverDuplicates:
    """``checkDuplicatesWithUsers``'s first look. ``step``: "plain" (the usual duplicate
    question, if any), "none" (no duplicates: import all) or "observers" (ask how to treat
    other observers' sightings); ``locations``: before that, how many duplicates are at other
    places ("all", "aFew", "many", "most" or "nearlyAll"), if any are: keep those apart?"""

    step: str
    locations: str | None = None


@dataclass(slots=True)
class ImportOutcome:
    added: list[Sighting]
    removed: list[Sighting]
    sp_to_resolve: list[SightingTaxon]
    visits_added: int = 0
    visits_replaced: int = 0


class ImportRun:
    """An import of one file into ``report`` (changed in place)."""

    def __init__(self, report: ReportSet, source: ImportSource, *, taxonomy: Taxonomy,
                 clements: Taxonomy, avilist: Taxonomy, pack: DataPack,
                 checklists: Checklists, places: Places | None = None) -> None:  # fmt: skip
        """``taxonomy``: the bird taxonomy shown, which rows that name none go into;
        ``clements`` and ``avilist``: for rows naming them; ``places``: ``report``'s, if
        they're made already (the column page searches them)."""
        self.report = report
        #: Whether the list had observers before (Scythebill: a user set).
        self.had_observers = bool(report.users)
        self._observers = (ObserverMapper(report)
                           if getattr(source, "names_observers", False) else None)  # fmt: skip
        #: The sightings as loaded, in stored order (for storing what the import removes).
        self.original_sightings = list(report.sightings)
        #: Each sighting's, visit's and trip's photo links as loaded: another app can change
        #: them while the import is open (``pipit.photo_links``).
        self.loaded_photos = [
            (item, list(item.photos))
            for items in (report.sightings, report.visits, report.trips)
            for item in items
        ]
        self.source = source
        self.taxonomy = taxonomy
        self.base = taxonomy.base if isinstance(taxonomy, MappedTaxonomy) else taxonomy
        self._clements = clements
        self._avilist = avilist
        #: Taxonomies by Taxonomy value (None: the list doesn't have it).
        self._by_value: dict[str, Taxonomy | None] = {}
        #: The Taxonomy values naming taxonomies the list doesn't have, as rows first give them.
        self.missing_taxonomy_ids: list[str] = []
        self.checklists = checklists
        self._extended_checklists: dict[tuple[str, str], Checklist | None] = {}
        self.places = Places.of(report, pack) if places is None else places
        translated = [(row[1].strip(), row[0].strip())
                      for locale in ("de", "fr", "nl")
                      for row in pack.location_rows(f"imported-countries-{locale}.csv")
                      if row]  # fmt: skip
        self.shortcuts = LocationShortcuts(self.places, translated)
        self.place_builder = PlaceBuilder(
            self.places,
            self.shortcuts,
            load_aliases(pack.location_rows("location-aliases.csv")),
            CodeLookup(pack).code_at,
        )
        self._dates_filter: frozenset[PartialDate] | None = None
        self._location_ids: dict[str, str | None] = {}
        self._location_codes: dict[str, str | None] = {}
        self._taxa: dict[str, TaxonPossibilities] = {}
        self._ignored: set[str] = set()
        self.resolved_taxa = 0
        self.counts = ReadCounts()
        self._imports: list[Sighting] = []
        #: The sightings added for ticks, so two rows of a species don't add one twice.
        self._ticks_added: set[tuple[SightingTaxon, str]] = set()
        self._visits: dict[VisitKey, Visit] = {}
        self._sp_to_resolve: dict[SightingTaxon, None] = {}
        self._locations_before = {location.id for location in report.iter_locations()}
        self._locations_before.update(self.places.by_id)
        self._trips_before = {trip.id for trip in report.trips}
        self._trip_importer: TripImporter | None = None
        self._resolvers: dict[str, TaxonResolver] = {}
        self._species_by_key: dict[str, SightingTaxon | None] = {}
        #: Handwritten locations that couldn't be placed, in the file's order: the user says
        #: where they are (``place_unplaced``).
        self.unplaced: list[Unresolved] = []
        self._trips_by_key: dict[str, Trip] = {}

    # -------------------------------------------------------------- 1. check

    def check(self) -> None:
        """``initialCheck``: some row's fields (other than place and name) must read."""
        for row in self._rows():
            try:
                self.source.map_fields(row, Sighting(SightingTaxon.single("")))
            except ValueError:  # DateParseError, or a date not in Scythebill's form
                continue
            return
        raise ImportRefusedError(self.source.unreadable_message)

    # -------------------------------------------------------------- 2. dates

    def dates(self) -> NewDates:
        """For a mass export: the file's dates (any that doesn't read stops the import),
        and those the list has no sighting on (outside private places)."""
        in_file: dict[PartialDate, None] = {}
        for row in self.source.rows:
            try:
                date = self.source.date(row)
            except DateParseError as error:
                raise ImportRefusedError(
                    f"A date in the file could not be read: {error}"
                ) from error
            if date is not None:
                in_file[date] = None
        private = {location.id for location in self.report.iter_locations() if location.private}
        existing = {
            sighting.date if sighting.date is not None else NO_DATE
            for sighting in self.report.sightings
            if sighting.taxonomy_id is None and sighting.location_id not in private
        }
        ordered = sorted(in_file, key=cmp_to_key(compare_partial_dates))
        return NewDates(len(ordered), [date for date in ordered if date not in existing])

    def only_dates(self, dates: Iterable[PartialDate]) -> None:
        """``onlyImportDatesIn``: import just these dates' rows (if the format can; for
        eBird's Record Format, Scythebill asks but imports every date anyway)."""
        if self.source.filters_dates:
            self._dates_filter = frozenset(dates)

    def _rows(self) -> list[list[str]]:
        """``importLines`` and ``skipLine``: the rows imported (all, or those on the chosen
        dates; without rows the format skips)."""
        rows = self.source.rows
        skip = getattr(self.source, "skip", None)
        if skip is not None:
            rows = [row for row in rows if not skip(row)]
        if self._dates_filter is None:
            return rows
        chosen = self._dates_filter
        return [row for row in rows if self.source.date(row) in chosen]

    # -------------------------------------------------------------- taxonomies

    def taxonomy_of(self, row: list[str]) -> Taxonomy | None:
        """``taxonomyOf``: the import's taxonomy, unless the file names another for the row;
        None for one the list doesn't have."""
        value_of = getattr(self.source, "taxonomy_value", None)
        value = "" if value_of is None else value_of(row)
        if not value:
            return self.taxonomy
        if value not in self._by_value:
            values: list[str] = getattr(self.source, "taxonomy_values", [])
            found = taxonomy_for_column_value(
                value, single_taxonomy_file=len(values) == 1, import_taxonomy=self.taxonomy,
                clements=self._clements, avilist=self._avilist,
                extended=self.report.extended_taxonomies)  # fmt: skip
            if found is None:
                self.missing_taxonomy_ids.append(value)
            self._by_value[value] = found
        return self._by_value[value]

    def taxonomy_name(self, taxonomy: Taxonomy) -> str:
        """``TaxonomyStore.displayName``: "eBird/Clements", "AviList", or the list's own
        taxonomy's name."""
        if taxonomy is self._clements:
            return "eBird/Clements"
        if taxonomy is self._avilist:
            return "AviList"
        return taxonomy.name

    def counts_by_taxonomy(self, sightings: list[Sighting]) -> list[tuple[str, int]]:
        """``byScanTaxonomy``'s counts: how many sightings are in each taxonomy, the birds
        (in the taxonomy shown) first, then the others as the sightings first have them."""
        counts: dict[str | None, int] = {None: 0}
        for sighting in sightings:
            counts[sighting.taxonomy_id] = counts.get(sighting.taxonomy_id, 0) + 1
        extended = {taxonomy.id: taxonomy for taxonomy in self.report.extended_taxonomies}
        return [(self.taxonomy_name(self.taxonomy if key is None else extended[key]), count)
                for key, count in counts.items() if count]  # fmt: skip

    def _is_bird(self, taxonomy: Taxonomy) -> bool:
        """eBird/Clements or AviList, not one of the list's own (``areCompatible`` with the
        import's)."""
        base = taxonomy.base if isinstance(taxonomy, MappedTaxonomy) else taxonomy
        return base is self.base

    def _checklist_at(self, location_key: str, taxonomy: Taxonomy) -> Checklist | None:
        """``checklistAt``: the nearest built-in checklist of a row's place, in the row's
        taxonomy."""
        if self._is_bird(taxonomy):
            code = self._location_codes.get(location_key)
            return None if code is None else self.checklists.checklist_for_codes(taxonomy, [code])
        key = (location_key, taxonomy.id)
        if key not in self._extended_checklists:
            location_id = self._location_ids.get(location_key)
            location = None if location_id is None else self.places.by_id.get(location_id)
            self._extended_checklists[key] = (
                None if location is None else self._nearest_extended(location, taxonomy)
            )
        return self._extended_checklists[key]

    def _nearest_extended(self, location: Location, taxonomy: Taxonomy) -> Checklist | None:
        """``getNearestBuiltInChecklist`` in one of the list's own taxonomies: from the place
        up, the first built-in place with a checklist."""
        current: Location | None = location
        while current is not None:
            if self.places.is_built_in(current):
                code = self._checklist_code(current)
                found = self.checklists.extended_built_in(taxonomy, current.id, code)
                if found is not None:
                    return found
            current = current.parent
        return None

    # -------------------------------------------------------------- 3. places and names

    def read_places_and_taxa(self) -> dict[str, TbdTaxon]:
        """``parseLocationIds`` then ``parseTaxonomyIds``. Returns the names to ask about
        (by key), leaving out eBird's "sp." entries, which are dropped quietly. The
        locations to ask about afterwards are in ``unplaced``."""
        self._read_places()
        tbd = self._read_taxa()
        self._ignored = {key for key, taxon in tbd.items() if taxon.should_ignore()}
        return {
            key: taxon
            for key, taxon in tbd.items()
            if not taxon.should_ignore() and (taxon.common_name or taxon.scientific_name)
        }

    def _read_places(self) -> None:
        first_line = 1 if self.source.header is None else 2
        source: Any = self.source
        freeform_text = getattr(source, "freeform_text", None)
        freeform: dict[str, Entry] = {}
        for number, row in enumerate(self.source.rows, start=first_line):
            if self.taxonomy_of(row) is None:
                continue  # not imported, so its place isn't needed
            key = self.source.location_key(row)
            text = None if freeform_text is None else freeform_text(row)
            if text is not None:
                if not source.skip(row):  # a row of totals' text isn't a place
                    self._collect_freeform(freeform, key, text, row)
                continue
            if key in self._location_ids:
                self._note_coordinates(key, row)
                continue
            try:
                location = self.place_builder.add(
                    self.source.imported_location(row, self.shortcuts)
                )
            except (ValueError, AssertionError) as error:
                if getattr(self.source, "place_errors_fail_rows", False):
                    continue  # Scythebill logs it; the place's rows won't import
                raise ImportRefusedError(f"The import failed on line {number}: {error}") from error
            if location is None:
                if getattr(self.source, "place_errors_fail_rows", False):
                    # No location at all: the rows import without one (``ParsedLocationIds
                    # .put`` of null, Scythebill 8d87c0b24)
                    self._location_ids[key] = None
                    continue
                raise ImportRefusedError(f"The import failed on line {number}: no location")
            self._put_place(key, location)
        if freeform:
            self._resolve_freeform(freeform)

    def _collect_freeform(self, entries: dict[str, Entry], key: str, text: str,
                          row: list[str]) -> None:  # fmt: skip
        """``collectFreeformEntry``: a row of handwritten location text, counted with the
        others of its location key (``pipit.imports.freeform``)."""
        source: Any = self.source
        coordinates = source.coordinates(row)
        entry = entries.get(key)
        if entry is None:
            entry = entries[key] = Entry(
                key, text,
                latitude=coordinates[0] if coordinates else None,
                longitude=coordinates[1] if coordinates else None,
                description=source.location_description(row),
            )  # fmt: skip
        elif coordinates is not None and entry.latitude and entry.longitude:
            with contextlib.suppress(ValueError):
                if LatLong.parse(entry.latitude, entry.longitude) != LatLong.parse(*coordinates):
                    source.multiple_coordinates.add(key)
        entry.row_count += 1
        day = source.full_date(row)
        if day is not None:
            entry.dates[day] += 1
        # Species evidence is only read in the import's own taxonomy
        species = self._unambiguous_species(row) if self.taxonomy_of(row) is self.taxonomy else None
        if species is not None:
            entry.species[species] = None

    def _unambiguous_species(self, row: list[str]) -> SightingTaxon | None:
        """A row's species (raised to species), if its names match one taxon well and
        nothing else."""
        resolver = self._resolver(self.taxonomy)
        key = self.source.taxon_key(row)
        if key not in self._species_by_key:
            found = resolver.map(*self.source.names(row, resolver))
            species = None
            if found is not None and found.good_match and not found.has_alternates:
                resolved = resolve(found.choose(None, self.taxonomy), self.taxonomy)
                if resolved is not None:
                    species = resolved.parent_of_at_least_type(TaxonType.SPECIES)
            self._species_by_key[key] = species
        return self._species_by_key[key]

    def _resolve_freeform(self, entries: dict[str, Entry]) -> None:
        """Places the handwritten text, together; what can't be placed is kept in
        ``unplaced``, for ``place_unplaced``."""

        def species_range(species: SightingTaxon) -> frozenset[str]:
            return self.checklists.species_range(self.taxonomy, species.ids)

        resolver = FreeformLocationResolver(self.place_builder, species_range,
                                            self._checklist_code)  # fmt: skip
        unplaced: list[Unresolved] = []
        for key, resolution in resolver.resolve(list(entries.values())).items():
            if isinstance(resolution, Unresolved):
                unplaced.append(resolution)
                continue
            self._put_place(key, resolution.location)
        self.unplaced = unplaced

    def _put_place(self, key: str, location: Location) -> None:
        self._location_ids[key] = location.id
        self._location_codes[key] = self._nearest_checklist_code(location)

    def _note_coordinates(self, key: str, row: list[str]) -> None:
        """A place seen again with other coordinates than it has (Scythebill CSV: they go
        into the sightings' descriptions)."""
        coordinates_of = getattr(self.source, "coordinates", None)
        location_id = self._location_ids.get(key)
        if coordinates_of is None or location_id is None:
            return
        coordinates = coordinates_of(row)
        location = self.places.by_id.get(location_id)
        if coordinates is None or location is None or location.lat_long is None:
            return
        try:
            lat_long = LatLong.parse(*coordinates)
        except ValueError:
            return
        if lat_long != location.lat_long:
            self.source.multiple_coordinates.add(key)  # type: ignore[attr-defined]

    def _read_taxa(self) -> dict[str, TbdTaxon]:
        doubtful: dict[str, tuple[TaxonPossibilities, TbdTaxon, dict[str, None]]] = {}
        tbd: dict[str, TbdTaxon] = {}
        self.resolved_taxa = 0
        for row in self._rows():
            taxonomy = self.taxonomy_of(row)
            if taxonomy is None:
                continue  # read_sightings leaves it out
            key = self.source.taxon_key(row)
            location_key = self.source.location_key(row)
            if key in doubtful:
                _, later, places = doubtful[key]
                self._note_place(later, location_key)
                places[location_key] = None
            elif key in tbd:
                self._note_place(tbd[key], location_key)
            elif key not in self._taxa:
                resolver = self._resolver(taxonomy)
                common, binomial, rest = self.source.names(row, resolver)
                found = resolver.map(common, binomial, rest)
                if found is not None and found.good_match:
                    self._taxa[key] = found
                    self.resolved_taxa += 1
                elif found is not None:
                    later = TbdTaxon(common, binomial, rest or None, taxonomy=taxonomy)
                    self._note_place(later, location_key)
                    doubtful[key] = (found, later, {location_key: None})
                else:
                    later = TbdTaxon(common, binomial, rest or None, taxonomy=taxonomy)
                    self._note_place(later, location_key)
                    tbd[key] = later
        for key, (found, later, places) in doubtful.items():
            assert later.taxonomy is not None
            if self._matches_any_checklist(found, self._checklists_at(places, later.taxonomy),
                                           later.taxonomy):  # fmt: skip
                self._taxa[key] = found
                self.resolved_taxa += 1
            else:
                tbd[key] = later
        return self._in_taxonomy_order(tbd)

    def _resolver(self, taxonomy: Taxonomy) -> TaxonResolver:
        if taxonomy.id not in self._resolvers:
            self._resolvers[taxonomy.id] = TaxonResolver(
                taxonomy, maximum_name_distance=self.source.name_distance
            )
        return self._resolvers[taxonomy.id]

    def _in_taxonomy_order(self, tbd: dict[str, TbdTaxon]) -> dict[str, TbdTaxon]:
        """``inTaxonomyOrder``: one taxonomy after another, the import's first, then the
        others as the file first uses them; within a taxonomy, the order is unchanged."""
        by_taxonomy: dict[str, dict[str, TbdTaxon]] = {self.taxonomy.id: {}}
        for key, taxon in tbd.items():
            taxonomy = taxon.taxonomy or self.taxonomy
            by_taxonomy.setdefault(taxonomy.id, {})[key] = taxon
        return {key: taxon for group in by_taxonomy.values() for key, taxon in group.items()}

    def _note_place(self, taxon: TbdTaxon, location_key: str) -> None:
        location_id = self._location_ids.get(location_key)
        if location_id is not None:
            taxon.location_ids[location_id] = None

    def _checklists_at(self, location_keys: Iterable[str],
                       taxonomy: Taxonomy) -> list[Checklist]:  # fmt: skip
        """The checklists of the places a name was seen at, in its taxonomy (once each)."""
        if self._is_bird(taxonomy):
            codes = dict.fromkeys(self._location_codes.get(key) for key in location_keys)
            found = [self.checklists.checklist_for_codes(taxonomy, [code])
                     for code in codes if code is not None]  # fmt: skip
        else:
            found = list(dict.fromkeys(self._checklist_at(key, taxonomy) for key in location_keys))
        return [checklist for checklist in found if checklist is not None]

    def _matches_any_checklist(self, found: TaxonPossibilities, checklists: list[Checklist],
                               taxonomy: Taxonomy) -> bool:  # fmt: skip
        """``PossiblyBadTaxonMappings.matchesAnyChecklists``."""
        if not checklists:
            return True
        for checklist in checklists:
            status_of = checklist.status
            chosen = found.choose(status_of, taxonomy)
            resolved = resolve(chosen, taxonomy)
            assert resolved is not None
            species = resolved.parent_of_at_least_type(TaxonType.SPECIES)
            if species.type is SightingTaxonType.HYBRID:
                return True
            if species.type is SightingTaxonType.SP:
                if any(status_of(SightingTaxon.single(i)) is not None for i in species.ids):
                    return True
            elif status_of(species) is not None:
                return True
        return False

    def chosen_taxon(self, taxon_id: str, name: TbdTaxon) -> SightingTaxon:
        """A taxon of the name's taxonomy picked for it, as ``ImportResolveTaxaPanel`` takes
        it: its subspecies if the name has one there, in the base taxonomy."""
        taxonomy = name.taxonomy or self.taxonomy
        taxon = taxonomy[taxon_id]
        if name.subspecies and taxon.type is TaxonType.SPECIES:
            match = self._resolver(taxonomy).find_match_within(
                taxon, name.subspecies, prefer_groups=False
            )
            if match is not None:
                taxon = match
        if not isinstance(taxonomy, MappedTaxonomy):
            return SightingTaxon.single(taxon.id)
        mapped = taxonomy.mapping_of(SightingTaxon.single(taxon.id))
        if mapped is None and taxon.parent is not None:
            mapped = taxonomy.mapping_of(SightingTaxon.single(taxon.parent.id))
        if mapped is None:
            raise ValueError(f"{taxon.name} has no counterpart in {taxonomy.base.name}")
        return mapped

    def resolve(self, chosen: dict[str, SightingTaxon]) -> None:
        """The user's choices for names left to them (base taxa); others are dropped."""
        for key, taxon in chosen.items():
            self._taxa[key] = TaxonPossibilities(taxon, good_match=True)

    def place_unplaced(self, chosen: dict[str, Location]) -> None:
        """Where the user says the unplaced locations are, by key (the end of
        ``ImportResolveLocationsPanel``): new ones are added, with what they're inside."""
        for key, location in chosen.items():
            self.places.ensure_added(location)
            self._put_place(key, location)

    def rows_at(self, location_key: str) -> list[ImportedRow]:
        """The rows to import at a location, in the file's order: what there is to tell
        where it was (``importedSightingsAt``, but with names left out too)."""
        found = []
        for row in self._rows():
            taxonomy = self.taxonomy_of(row)
            if taxonomy is None or self.source.location_key(row) != location_key:
                continue
            try:
                date = self.source.date(row)
            except ValueError:
                date = None
            common, scientific, _ = self.source.names(row, self._resolver(taxonomy))
            found.append(ImportedRow(date, common or scientific or ""))
        return found

    # -------------------------------------------------------------- checklists

    def _nearest_checklist_code(self, location: Location) -> str | None:
        """``getNearestBuiltInChecklist``: the code of the nearest place (itself or above)
        with a built-in checklist."""
        current: Location | None = location
        while current is not None:
            code = self._checklist_code(current)
            if code is not None and self.checklists.checklist_for_codes(self.base, [code]):
                return code
            current = current.parent
        return None

    def _checklist_code(self, location: Location) -> str | None:
        """``ChecklistLocationCodes.getChecklistLocationCode``."""
        code = location_code(location)
        parent_name = location.parent.name if location.parent is not None else None
        if (code == "US" and parent_name != "North America") or code == "UM":
            return None
        if code == "BQ" and parent_name != "West Indies":
            return None
        if code in ("RU", "ID", "XX"):
            parent = location.parent
            while parent is not None:
                if self.places.is_built_in(parent) and parent.type == "region":
                    return f"{code}-{parent.name}"
                parent = parent.parent
            return None
        return code

    def _status_of(self, taxonomy: Taxonomy, code: str | None) -> StatusOf | None:
        if code is None:
            return None
        checklist = self.checklists.checklist_for_codes(taxonomy, [code])
        return None if checklist is None else checklist.status

    # -------------------------------------------------------------- 4. sightings

    def read_sightings(self) -> int:
        """``parseSightings``; returns how many imported sightings the list already has."""
        self._imports = []
        self._ticks_added = set()
        self._visits = {}
        self._builders: dict[VisitKey, Any] = {}
        # by visit, then taxon with its taxonomy (IDs are per taxonomy)
        by_visit: dict[tuple[VisitKey, str | None, SightingTaxon], Sighting] = {}
        for row in self._rows():
            taxonomy = self.taxonomy_of(row)
            if taxonomy is None:  # ``rowInMissingTaxonomy``: saved, but not a failure
                self.counts.in_missing_taxonomies += 1
                self.counts.failed_rows.append(row)
                continue
            self.counts.found += 1
            try:
                sighting = self._sighting(row, taxonomy)
            except (ValueError, KeyError):
                if self.source.taxon_key(row) in self._ignored:
                    self.counts.spuhs_dropped += 1
                    self.counts.found -= 1
                else:
                    self.counts.failed += 1
                    self.counts.failed_rows.append(row)
                continue
            key = _visit_key(sighting)
            if key is not None:
                taxon_key = (key, sighting.taxonomy_id, sighting.taxon)
                existing = by_visit.get(taxon_key)
                if existing is not None:
                    sighting = _merge(existing, sighting)
                    del self._imports[next(i for i, s in enumerate(self._imports) if s is existing)]
                    self.counts.found -= 1
                    self.counts.merged += 1
                by_visit[taxon_key] = sighting
            self._imports.append(sighting)
            if key is not None:
                try:
                    self._visit_of(key, row)
                except ValueError:
                    # Scythebill: the row fails, though its sighting is already in
                    self.counts.failed += 1
                    self.counts.failed_rows.append(row)
            self._add_locations_seen(row, sighting)
        builders = self._builders
        for key, builder in builders.items():
            visit = _visit(key, builder.fields())
            if visit is not None:
                self._visits[key] = visit
        return self._count_duplicates()

    def _add_locations_seen(self, row: list[str], row_sighting: Sighting) -> None:
        """``SpreadsheetImporter.addPlaceSightings``: an undated sighting of the row's species
        at each location it ticks, unless the row's own (``row_sighting``, merged or not) or one at
        another ticked location is inside it."""
        ticked_in = getattr(self.source, "locations_ticked", None)
        ids = [] if ticked_in is None else ticked_in(row)
        ticked = [self.places.by_id[location_id] for location_id in ids]
        own = (
            None
            if row_sighting.location_id is None
            else self.places.by_id[row_sighting.location_id]
        )
        for location in ticked:
            if is_same_or_inside(location, own) or any(
                other is not location and is_same_or_inside(location, other) for other in ticked
            ):
                continue
            key = (row_sighting.taxon, location.id)
            if key in self._ticks_added:
                continue
            self._ticks_added.add(key)
            sighting = Sighting(
                row_sighting.taxon, row_sighting.taxonomy_id, location_id=location.id
            )
            sighting.users = list(row_sighting.users)
            # A spreadsheet's rows are all in the taxonomy shown
            sighting.status = self._status_there(
                row_sighting.taxon, self.base,
                self._status_of(self.base, self._nearest_checklist_code(location)),
            )  # fmt: skip
            self._imports.append(sighting)

    def _visit_of(self, key: VisitKey, row: list[str]) -> None:
        """``lookForVisitInfo``: a row's checklist details replace the checklist's (eBird
        files), or add to them (Scythebill CSV, kept in the file's order)."""
        merge = getattr(self.source, "merge_visit", None)
        if merge is not None:
            self._builders[key] = merge(self._builders.get(key), row)
            return
        fields = self.source.visit(row)
        visit = None if fields is None else _visit(key, fields)
        if visit is not None:
            self._visits[key] = visit

    def _sighting(self, row: list[str], taxonomy: Taxonomy) -> Sighting:
        location_key = self.source.location_key(row)
        location_id = self._location_ids[location_key]
        possibilities = self._taxa[self.source.taxon_key(row)]
        checklist = (self._checklist_at(location_key, taxonomy)
                     if possibilities.has_alternates and location_id is not None
                     else None)  # fmt: skip
        chosen = possibilities.choose(None if checklist is None else checklist.status, taxonomy)
        bird = self._is_bird(taxonomy)
        # sp.'s are resolved afterwards, in the taxonomy shown
        if possibilities.chose_sp_to_resolve(chosen) and bird:
            self._sp_to_resolve[chosen] = None
        sighting = Sighting(chosen, None if bird else taxonomy.id, location_id=location_id)
        self.source.map_fields(row, sighting)
        if self._observers is not None:
            observers, names = self.source.observers(row)  # type: ignore[attr-defined]
            self._observers.map(observers, names, sighting)
        if sighting.status == "none" and getattr(self.source, "default_statuses", True):
            sighting.status = self._default_status(chosen, location_key, taxonomy)
        self._look_for_trip(row, sighting)
        if sighting.date == NO_DATE:
            sighting.date = None
            sighting.time = None
        return sighting

    def _look_for_trip(self, row: list[str], sighting: Sighting) -> None:
        """``lookForTripInfo``: the row's trip, found or made (once per start, end and name);
        only an undated sighting goes on it."""
        trip_info = getattr(self.source, "trip_info", None)
        found = None if trip_info is None else trip_info(row)
        if found is None:
            return
        key, info = found
        trip = self._trips_by_key.get(key)
        if trip is None:
            if self._trip_importer is None:
                self._trip_importer = TripImporter(self.report, self.places)
            info.location_id = sighting.location_id
            trip = self._trip_importer.create(info)
        self._trips_by_key[key] = trip
        if sighting.date is None:
            comments = getattr(self.source, "trip_comments", None)
            notes = None if comments is None else comments(row)
            if notes:  # ``addTripNotes``: unless the trip has them already
                if not trip.notes:
                    trip.notes = notes
                elif notes not in trip.notes:
                    trip.notes = f"{trip.notes}\n{notes}"
            sighting.trip_id = trip.id

    def _default_status(self, taxon: SightingTaxon, location_key: str,
                        taxonomy: Taxonomy) -> str:  # fmt: skip
        """``defaultSightingStatus``: at the row's place, in its base taxonomy."""
        if self._is_bird(taxonomy):
            code = self._location_codes.get(location_key)
            return self._status_there(taxon, self.base, self._status_of(self.base, code))
        checklist = self._checklist_at(location_key, taxonomy)
        return self._status_there(taxon, taxonomy, None if checklist is None else checklist.status)

    @staticmethod
    def _status_there(taxon: SightingTaxon, base: Taxonomy, status_of: StatusOf | None) -> str:
        """``DefaultSightingStatus.forTaxon``, by a place's checklist (``status_of``)."""
        status = "none"
        if taxon.type is SightingTaxonType.SINGLE:
            status = {"IN": "intro", "DO": "domestic"}.get(base[taxon.id].status, "none")
        if status in ("none", "domestic") and status_of is not None:
            found = status_of(taxon)
            if found in ("INTRODUCED", "RARITY_FROM_INTRODUCED"):
                status = "intro"
            elif found == "PROVISIONALLY_INTRODUCED":
                status = "provisionallyIntroduced"
            elif found == "ESCAPED":
                status = "notEstablished"
        return status

    def _count_duplicates(self) -> int:
        """``countDuplicates``, exactly."""
        if not self.report.sightings:
            return 0
        starts = self._trip_starts()
        existing = {_funnel(sighting, starts) for sighting in self.report.sightings}
        return sum(1 for sighting in self._imports if _funnel(sighting, starts) in existing)

    def _trip_starts(self) -> dict[str, PartialDate]:
        return {trip.id: trip.start_date for trip in self.report.trips}

    @property
    def imports(self) -> list[Sighting]:
        return self._imports

    def asks_about_duplicates(self, count: int) -> bool:
        return count > 0 and count > 2 * (len(self._imports) * _DUPLICATE_SHARE)

    # -------------------------------------------------------------- 4b. observers

    @property
    def needs_observers(self) -> bool:
        """A list with observers, and a file that doesn't name any: who saw them?"""
        return self.had_observers and self._observers is None

    def choose_observers(self, ids: Iterable[str]) -> None:
        """``ImportChooseUsersPanel``'s OK: every sighting's observers, and the choice kept
        as the list's chosen observers (``ChosenUsers``)."""
        chosen = list(dict.fromkeys(ids))
        known = {user.id for user in self.report.users}
        if not chosen or not set(chosen) <= known:
            raise ValueError("choose at least one of the list's observers")
        self.report.preferences_json = with_chosen_observers(self.report.preferences_json,
                                                             chosen)  # fmt: skip
        for sighting in self._imports:
            sighting.users = list(chosen)

    def add_observer(self, name: str, abbreviation: str) -> str:
        """New observer... while choosing (``UserDialog``, then ``UserSet.addUser``): added
        with the import; its ID. ``ObserverError`` says why one can't be."""
        found = [Observer(user.id, user.name, user.abbreviation) for user in self.report.users]
        problem = check_observer(found, name, abbreviation)
        if problem:
            raise ObserverError(problem)
        collapsed = collapse_name(name) or None
        xml_id = new_observer_id(collapsed, abbreviation or None, {o.xml_id for o in found})
        self.report.users.append(User(xml_id, collapsed, abbreviation or None))
        return xml_id

    def observer_duplicates(self, count: int) -> ObserverDuplicates:
        """``checkDuplicatesWithUsers`` up to its first question; ``count`` is
        ``read_sightings``'s."""
        if not self.report.users:
            return ObserverDuplicates("plain")
        overlap = self._overlap(by_location=False) if self.asks_about_duplicates(count) else None
        if overlap is None or overlap.total == 0:
            return ObserverDuplicates("none")
        if overlap.same_or_superset:
            return ObserverDuplicates("plain")
        here = self._overlap(by_location=True)
        if here.total == overlap.total:
            return ObserverDuplicates("observers")
        ratio = here.total / overlap.total
        kind = ("all" if here.total == 0 else "aFew" if ratio < 0.1 else "many" if ratio < 0.5
                else "most" if ratio < 0.95 else "nearlyAll")  # fmt: skip
        return ObserverDuplicates("observers", kind)

    def after_locations(self, separate: bool) -> str:
        """Separate sightings or Merge sightings: what's left to do. "none" (import
        all), "dropByLocation" (leave out duplicates at the same place) or "observers" (ask,
        keeping places apart if ``separate``)."""
        if not separate:
            return "observers"
        here = self._overlap(by_location=True)
        if here.total == 0:
            return "none"
        return "dropByLocation" if here.same_or_superset else "observers"

    def _existing_by_key(self, by_location: bool) -> dict[tuple[object, ...], Sighting]:
        """The list's sightings an import could duplicate, by key and taxon (the last one
        wins, as in Scythebill's table)."""
        starts = self._trip_starts()
        keys = {key for sighting in self._imports
                if (key := _duplicate_key(sighting, starts, by_location)) is not None}  # fmt: skip
        found: dict[tuple[object, ...], Sighting] = {}
        for sighting in self.report.sightings:
            key = _duplicate_key(sighting, starts, by_location)
            if key is not None and key in keys:
                found[(key, sighting.taxon)] = sighting
        return found

    def _overlap(self, *, by_location: bool) -> _Overlap:
        """``getUserOverlapStats``."""
        existing = self._existing_by_key(by_location)
        starts = self._trip_starts()
        overlap = _Overlap()
        for imported in self._imports:
            key = _duplicate_key(imported, starts, by_location)
            sighting = None if key is None else existing.get((key, imported.taxon))
            if sighting is None:
                continue
            theirs, ours = set(sighting.users), set(imported.users)
            if theirs == ours:
                overlap.same += 1
            elif theirs >= ours:
                overlap.superset += 1
            elif ours >= theirs:
                overlap.subset += 1
            else:
                overlap.different += 1
        return overlap

    def _merge_observers(self, imports: list[Sighting],
                         by_location: bool) -> tuple[list[Sighting], list[Sighting]]:  # fmt: skip
        """``mergeObservers``: a duplicate with other observers becomes a copy of the list's
        sighting with both; one with the same observers is left out."""
        existing = self._existing_by_key(by_location)
        starts = self._trip_starts()
        kept: list[Sighting] = []
        removed: list[Sighting] = []
        for imported in imports:
            key = _duplicate_key(imported, starts, by_location)
            sighting = None if key is None else existing.get((key, imported.taxon))
            if sighting is None:
                kept.append(imported)
            elif set(sighting.users) != set(imported.users):
                merged = copy.copy(sighting)
                merged.users = list(dict.fromkeys([*sighting.users, *imported.users]))
                kept.append(merged)
                removed.append(sighting)
        return kept, removed

    # -------------------------------------------------------------- 5. finish

    def finish(self, duplicates: str = "importAll", *, by_location: bool = False) -> ImportOutcome:
        """``finishImport``: ``duplicates`` is "importAll", "drop" or "overwrite" (the usual
        question), or, with observers, "dropByLocation", "mergeObservers", "preferImport" or
        "preferExisting" (keeping places apart if ``by_location``)."""
        imports = self._imports
        removed: list[Sighting] = []
        count = self._count_duplicates()
        if duplicates == "dropByLocation":
            imports = self._drop_duplicates(imports, by_location=True)
        elif duplicates == "mergeObservers":
            imports, removed = self._merge_observers(imports, by_location)
        elif duplicates == "preferImport":
            removed = self._existing_duplicates(imports, by_location=by_location)
        elif duplicates == "preferExisting":
            imports = self._drop_duplicates(imports, by_location=by_location)
        elif self.asks_about_duplicates(count):
            if duplicates == "drop" and count != len(imports):
                imports = self._drop_duplicates(imports)
            elif duplicates == "overwrite":
                removed = self._existing_duplicates(imports)
        removed_ids = {id(sighting) for sighting in removed}
        self.report.sightings[:] = [sighting for sighting in self.report.sightings
                                    if id(sighting) not in removed_ids]  # fmt: skip
        for sighting in imports:
            if sighting.location_id is not None:
                self.places.ensure_added(self.places.by_id[sighting.location_id])
        self.report.sightings.extend(imports)
        delete_emptied_trips(self.report, removed, self.places)
        visits_added, visits_replaced = self._put_visits()
        self._clean_up()
        sp_to_resolve = list(self._sp_to_resolve)
        if isinstance(self.taxonomy, MappedTaxonomy):
            sp_to_resolve = [taxon for taxon in sp_to_resolve
                             if (found := resolve(taxon, self.taxonomy)) is not None
                             and found.type is SightingTaxonType.SP]  # fmt: skip
        return ImportOutcome(imports, removed, sp_to_resolve, visits_added, visits_replaced)

    def _put_visits(self) -> tuple[int, int]:
        """The checklists' details, in Scythebill's (hash) order; one that needs a start
        time but has none becomes historical. Returns how many were added and replaced."""
        added = replaced = 0
        keys = list(self._visits)
        index = {visit.key: i for i, visit in enumerate(self.report.visits)}
        if not getattr(self.source, "accumulates_visits", False):  # a Java HashMap's order
            keys = hashmap_order(keys, [_visit_key_hash(key) for key in keys], 16)
        for key in keys:
            visit = self._visits[key]
            if key.start_time is None and VisitField.START_TIME in visit.observation_type.required:
                visit = _with_type(visit, ObservationType.HISTORICAL)
            if key in index:
                self.report.visits[index[key]] = visit
                replaced += 1
            else:
                index[key] = len(self.report.visits)
                self.report.visits.append(visit)
                added += 1
        return added, replaced

    def _drop_duplicates(self, imports: list[Sighting], *,
                         by_location: bool = False) -> list[Sighting]:  # fmt: skip
        """``dropDuplicates``: each taxonomy's sightings compared on their own, birds in the
        import's taxonomy (so AviList compares AviList taxa); in the import's order."""
        groups: dict[str | None, list[Sighting]] = {}
        for sighting in imports:
            groups.setdefault(sighting.taxonomy_id, []).append(sighting)
        if len(groups) <= 1:
            return self._drop_duplicates_in(self.taxonomy, None, imports, by_location)
        extended = {taxonomy.id: taxonomy for taxonomy in self.report.extended_taxonomies}
        kept: set[int] = set()
        for taxonomy_id, group in groups.items():
            taxonomy = self.taxonomy if taxonomy_id is None else extended[taxonomy_id]
            found = self._drop_duplicates_in(taxonomy, taxonomy_id, group, by_location)
            kept.update(id(sighting) for sighting in found)
        return [sighting for sighting in imports if id(sighting) in kept]

    def _drop_duplicates_in(self, taxonomy: Taxonomy, taxonomy_id: str | None,
                            imports: list[Sighting],
                            by_location: bool) -> list[Sighting]:  # fmt: skip
        """``dropDuplicatesIn``: against the list's sightings of one taxonomy (``taxonomy_id``
        as stored: None for the birds)."""
        mapped = isinstance(taxonomy, MappedTaxonomy)

        def taxon_of(sighting: Sighting) -> object:
            if not mapped:
                return sighting.taxon
            found = resolve(sighting.taxon, taxonomy)
            return None if found is None else found.sighting_taxon

        starts = self._trip_starts()
        keys = {
            key
            for sighting in imports
            if (key := _duplicate_key(sighting, starts, by_location)) is not None
        }
        existing = {
            (key, taxon_of(sighting))
            for sighting in self.report.sightings
            if sighting.taxonomy_id == taxonomy_id
            and (key := _duplicate_key(sighting, starts, by_location)) is not None
            and key in keys
        }
        return [sighting for sighting in imports
                if (key := _duplicate_key(sighting, starts, by_location)) is None
                or (key, taxon_of(sighting)) not in existing]  # fmt: skip

    def _existing_duplicates(self, imports: list[Sighting], *,
                             by_location: bool = False) -> list[Sighting]:  # fmt: skip
        starts = self._trip_starts()
        imported = {
            (key, sighting.taxon)
            for sighting in imports
            if (key := _duplicate_key(sighting, starts, by_location)) is not None
        }
        return [sighting for sighting in self.report.sightings
                if (_duplicate_key(sighting, starts, by_location), sighting.taxon)
                in imported]  # fmt: skip

    def _move_to_parent(self, location: Location) -> None:
        """``ReportSet.deleteLocation``: a deleted place's checklist details (unless its
        parent has some for the same visit) and trips go to its parent."""
        parent = location.parent
        visits = self.report.visits
        keys = {visit.key for visit in visits}
        for visit in [visit for visit in visits if visit.key.location_id == location.id]:
            if parent is not None:
                moved = VisitKey(parent.id, visit.key.date, visit.key.start_time)
                if moved not in keys:
                    keys.add(moved)
                    visits.append(Visit(moved, visit.observation_type, visit.area_hectares,
                                        visit.distance_km, visit.duration_minutes,
                                        visit.party_size, visit.comments, visit.complete,
                                        list(visit.photos)))  # fmt: skip
            visits.remove(visit)
        for trip in self.report.trips:
            if trip.location_id == location.id:
                trip.location_id = None if parent is None else parent.id

    def _clean_up(self) -> None:
        """``ImportCleanup.cleanUnneededLocationsAndTrips``, then ``LocationsToSave``."""
        with_sightings = {s.location_id for s in self.report.sightings if s.location_id}
        while True:
            unneeded = [location for location in self.places.walk()
                        if location.id not in self._locations_before
                        and location.id not in with_sightings
                        and not self.places.is_built_in(location)
                        and not location.children]  # fmt: skip
            if not unneeded:
                break
            for location in unneeded:
                self._move_to_parent(location)
                self.places.delete(location)
        trips_used = {s.trip_id for s in self.report.sightings if s.trip_id}
        self.report.trips[:] = [
            trip
            for trip in self.report.trips
            if trip.id in self._trips_before or trip.id in trips_used
        ]
        referenced = set(with_sightings)
        referenced.update(t.location_id for t in self.report.trips if t.location_id)
        referenced.update(visit.key.location_id for visit in self.report.visits)
        referenced.update(checklist.location_id for checklist in self.report.checklists)
        self.places.trim_unused(referenced)


# ------------------------------------------------------------------ helpers


def _visit_key(sighting: Sighting) -> VisitKey | None:
    """``VisitInfoKey.forSighting``."""
    if sighting.location_id is None or sighting.date is None:
        return None
    return VisitKey(sighting.location_id, sighting.date, sighting.time)


def _visit(key: VisitKey, fields: VisitFields) -> Visit | None:
    """``VisitInfo.Builder.build`` (historical if a required field is missing), kept only
    if it has more than a protocol (``hasData``; incidental counts)."""
    visit = Visit(key, fields.observation_type,
                  area_hectares=None if fields.area_hectares is None
                  else float32(fields.area_hectares),
                  distance_km=None if fields.distance_km is None else float32(fields.distance_km),
                  duration_minutes=fields.duration_minutes, party_size=fields.party_size,
                  complete=fields.complete,
                  comments=fields.comments, photos=list(fields.photos))  # fmt: skip
    visit = _checked(visit)
    has_data = (
        visit.area_hectares is not None
        or visit.distance_km is not None
        or visit.duration_minutes is not None
        or visit.comments is not None
        or visit.party_size is not None
        or visit.complete
        or visit.observation_type is ObservationType.INCIDENTAL
        or bool(visit.photos)
    )
    return visit if has_data else None


def _checked(visit: Visit) -> Visit:
    required = visit.observation_type.required
    if ((VisitField.AREA in required and visit.area_hectares is None)
            or (VisitField.DURATION in required and visit.duration_minutes is None)
            or (VisitField.DISTANCE in required and visit.distance_km is None)
            or (VisitField.PARTY_SIZE in required and visit.party_size is None)):  # fmt: skip
        visit.observation_type = ObservationType.HISTORICAL
    hidden = visit.observation_type.hidden
    if VisitField.AREA in hidden:
        visit.area_hectares = None
    if VisitField.DURATION in hidden:
        visit.duration_minutes = None
    if VisitField.DISTANCE in hidden:
        visit.distance_km = None
    if VisitField.PARTY_SIZE in hidden:
        visit.party_size = None
    return visit


def _with_type(visit: Visit, observation_type: ObservationType) -> Visit:
    """``asBuilder().withObservationType(...).build()``."""
    return _checked(Visit(visit.key, observation_type, visit.area_hectares, visit.distance_km,
                          visit.duration_minutes, visit.party_size, visit.comments,
                          visit.complete, list(visit.photos)))  # fmt: skip


def _merge(existing: Sighting, new: Sighting) -> Sighting:
    """``Sighting.mergeWith``."""
    merged = Sighting(existing.taxon, existing.taxonomy_id, existing.location_id, existing.date,
                      existing.time, existing.trip_id, existing.count)  # fmt: skip
    merged.adult = existing.adult or new.adult
    merged.female = existing.female or new.female
    merged.male = existing.male or new.male
    merged.immature = existing.immature or new.immature
    merged.photographed = existing.photographed or new.photographed
    merged.photos = [*existing.photos, *new.photos]
    merged.heard_only = existing.heard_only and new.heard_only
    merged.breeding = existing.breeding or new.breeding
    if existing.count is not None and new.count is not None:
        merged.count = _plus(existing.count, new.count)
    merged.status = min(existing.status, new.status, key=SIGHTING_STATUSES.index)
    if existing.description is None:
        merged.description = new.description
    elif new.description is not None:
        merged.description = existing.description + "\n" + new.description
    else:
        merged.description = existing.description
    merged.users = (
        list(dict.fromkeys([*existing.users, *new.users])) if existing.users else list(new.users)
    )
    return merged


def _plus(first: ApproximateNumber, second: ApproximateNumber) -> ApproximateNumber:
    total = first.number + second.number
    if first.is_exact:
        return ApproximateNumber(total, second.prefix)
    return ApproximateNumber(total, first.prefix)


def _funnel(sighting: Sighting, trip_starts: dict[str, PartialDate]) -> tuple[object, ...]:
    """``SightingFunnel``'s fields: start date, time, taxonomy and taxon."""
    return (_start_date(sighting, trip_starts), sighting.time, sighting.taxonomy_id,
            sighting.taxon.type, sighting.taxon.ids)  # fmt: skip


def _start_date(sighting: Sighting, trip_starts: dict[str, PartialDate]) -> PartialDate | None:
    """``getStartDateAsPartial``: an undated sighting on a trip has the trip's start."""
    if sighting.date is not None or sighting.trip_id is None:
        return sighting.date
    return trip_starts.get(sighting.trip_id)


def _duplicate_key(sighting: Sighting, trip_starts: dict[str, PartialDate],
                   by_location: bool = False) -> tuple[object, ...] | None:  # fmt: skip
    """``DuplicateSightingKey.forSighting``: start date, time and taxonomy (not the place);
    ``forSightingWithLocation`` with the place."""
    date = _start_date(sighting, trip_starts)
    if date is None:
        return None
    if by_location:
        return (date, sighting.time, sighting.taxonomy_id, sighting.location_id)
    return (date, sighting.time, sighting.taxonomy_id)


@dataclass(slots=True)
class _Overlap:
    """``UserOverlapStats``: duplicates whose list sighting has the same observers, more
    (a superset), fewer (a subset), or others."""

    same: int = 0
    superset: int = 0
    subset: int = 0
    different: int = 0

    @property
    def total(self) -> int:
        return self.same + self.superset + self.subset + self.different

    @property
    def same_or_superset(self) -> bool:
        return self.subset == 0 and self.different == 0


def _int32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x80000000 else value


def _partial_date_hash(date: PartialDate) -> int:
    ordinals = list_hash(int(field) for field, _ in date.fields)
    values = list_hash(_int32(value) for _, value in date.fields)
    return _int32(31 * ordinals + values)


def _time_hash(value: time | None) -> int:
    """``java.time.LocalTime.hashCode``."""
    if value is None:
        return 0
    nanos = ((value.hour * 60 + value.minute) * 60 + value.second) * 1_000_000_000
    return _int32(nanos ^ (nanos >> 32))


def _visit_key_hash(key: VisitKey) -> int:
    """``VisitInfoKey.hashCode``."""
    inner = _int32(31 * string_hash(key.location_id) + _partial_date_hash(key.date))
    return _int32(31 * inner + _time_hash(key.start_time))
