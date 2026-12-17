"""What entry needs to know about an open list: its places (and built-in places not yet in
it), the checklist for a place, and which species are already on the life list."""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import time

from pipit.bsxm.writer import checklist_entries
from pipit.domain.locations import (
    PredefinedLocation,
    PredefinedLocations,
    is_built_in,
    location_code,
)
from pipit.domain.partial_date import PartialDate, compare_partial_dates, parse_partial_date
from pipit.domain.place_labels import location_label
from pipit.domain.report import Location
from pipit.domain.values import parse_time
from pipit.ebird.hotspots import Placement, innermost
from pipit.entry.scorer import location_scores
from pipit.entry.session import EntrySession, LocationChoice, LocationKind
from pipit.query.checklists import Checklists
from pipit.query.engine import CountingPreferences
from pipit.query.model import QueryList, load_query_list
from pipit.storage.repository import load_locations
from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.search.indexer import Indexer, bits_of
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType


@dataclass(frozen=True, slots=True)
class _Place:
    choice: LocationChoice
    location: Location | None  # existing ones
    uses: int


#: An extended taxon's checklist status suffix -> the status as the pack stores it.
_SUFFIX_STATUS = {"": "", "E": "endemic", "I": "introduced", "EX": "extinct", "R": "rarity",
                  "RI": "rarity-from-introduced", "PI": "provisionally-introduced",
                  "ES": "escaped"}  # fmt: skip


class ListContext:
    def __init__(self, connection: sqlite3.Connection, pack: DataPack,
                 predefined: PredefinedLocations) -> None:  # fmt: skip
        self._pack = pack
        self._predefined = predefined
        self._regions = {
            taxonomy_id: set(pack.checklist_regions(taxonomy_id))
            for (taxonomy_id,) in pack.connection.execute("SELECT id FROM taxonomies")
        }
        self._checklists: dict[tuple[str, str], dict[str, str]] = {}
        self._extended: dict[str, dict[str, dict[str, str]]] = {}
        #: the last ranking's checklists, whose data-pack caches outlive a reload
        self._pack_checklists: Checklists | None = None
        self.reload(connection)

    def reload(self, connection: sqlite3.Connection) -> None:
        """Re-read the list (after saving): places, uses and recorded taxa."""
        self.roots = load_locations(connection)
        self.locations: dict[str, Location] = {}
        stack = list(self.roots)
        while stack:
            location = stack.pop()
            self.locations[location.id] = location
            stack.extend(location.children)
        uses = Counter(
            dict(connection.execute(
                "SELECT location_xml_id, count(*) FROM sightings GROUP BY location_xml_id"
            ).fetchall())
        )  # fmt: skip
        codes = {location_code(location) for location in self.locations.values()}
        places: list[_Place] = []
        for location in self.locations.values():
            if location.restored:
                continue
            choice = LocationChoice(LocationKind.EXISTING, location.name,
                                    location_label(location).text, xml_id=location.id)  # fmt: skip
            places.append(_Place(choice, location, uses.get(location.id, 0)))
            if is_built_in(location):
                for predefined in self._predefined.children(location):
                    if predefined.code in codes:
                        continue
                    offered = Location("", predefined.name, None, parent=location)
                    label = location_label(offered).text
                    choice = LocationChoice(
                        LocationKind.PREDEFINED, predefined.name, label,
                        parent_xml_id=location.id, type=predefined.type, code=predefined.code,
                    )  # fmt: skip
                    places.append(_Place(choice, None, -1))
        places.sort(key=lambda place: (-place.uses, place.choice.label.lower()))
        self._places = places
        self._names = {place.choice.name.casefold() for place in places}
        indexer = Indexer()
        for place in places:
            indexer.add(place.choice.name)
        self._place_index = indexer.freeze()
        self._recorded = _load_recorded(connection)
        self._seen: dict[tuple[str, frozenset[str], SeenCutoff | None], frozenset[str]] = {}
        self._extended = {}
        self._connection = connection
        self._scoring: tuple[QueryList, Checklists] | None = None
        self._scores: dict[tuple[str | None, str | None, str, int | None], dict[str, int]] = {}

    # ------------------------------------------------------------ places

    def find_places(self, query: str, limit: int = 12) -> list[LocationChoice]:
        """Places whose names match (word prefixes), most-used first, built-in places after
        the list's own."""
        if not query.strip():
            return [place.choice for place in self._places[:limit] if place.uses > 0]
        hits = sorted(bits_of(self._place_index.find(query)))
        return [self._places[i].choice for i in hits[:limit]]

    def has_place_named(self, name: str) -> bool:
        """Whether a place (the list's own or built-in) has exactly this name, case aside."""
        return name.strip().casefold() in self._names

    def new_place_label(self, name: str, parent: LocationChoice) -> str | None:
        """The label of a place called ``name`` being added directly in ``parent``, one of
        the list's own places or a built-in one ``find_places`` offered (None for others)."""
        if parent.kind is LocationKind.EXISTING and parent.xml_id in self.locations:
            above = location_label(self.locations[parent.xml_id])
        elif parent.kind is LocationKind.PREDEFINED and parent.parent_xml_id in self.locations:
            offered = Location("", parent.name, parent.type,
                               parent=self.locations[parent.parent_xml_id])  # fmt: skip
            above = location_label(offered)
        else:
            return None
        return above.inside(name).text + " (new)"

    def location(self, xml_id: str) -> Location | None:
        return self.locations.get(xml_id)

    @property
    def predefined(self) -> PredefinedLocations:
        return self._predefined

    def by_code(self, code: str) -> Location | None:
        """The list's location with this eBird code (``LocationSet.getLocationByCode``)."""
        return next((loc for loc in self.locations.values() if location_code(loc) == code), None)

    def placement_of(self, choice: LocationChoice) -> Placement | None:
        """Where a new location (``LocationKind.NEW``) goes, as a ``Placement``."""
        if choice.kind is not LocationKind.NEW:
            return None
        created: list[PredefinedLocation] = []
        inside = choice.inside
        parent_xml_id = choice.parent_xml_id
        while inside is not None:  # built-in locations to create first, outermost last
            if inside.kind is not LocationKind.PREDEFINED or inside.code is None:
                return None
            created.append(PredefinedLocation(inside.name, inside.code, inside.type or "state"))
            parent_xml_id = inside.parent_xml_id
            inside = inside.inside
        parent = None if parent_xml_id is None else self.locations.get(parent_xml_id)
        return None if parent is None else Placement(parent, tuple(reversed(created)))

    def new_choice(
        self,
        placement: Placement,
        name: str,
        *,
        latitude: str | None = None,
        longitude: str | None = None,
        hotspot: str | None = None,
    ) -> LocationChoice:
        """A new location called ``name`` placed by ``placement``."""
        inside: LocationChoice | None = None
        container = placement.parent
        for created in placement.create:
            label = location_label(Location("", created.name, None, parent=container)).text
            inside = LocationChoice(
                LocationKind.PREDEFINED, created.name, label, parent_xml_id=placement.parent.id,
                type=created.type, code=created.code, inside=inside,
            )  # fmt: skip
            container = Location("", created.name, created.type, parent=container)
        new = Location("", name, None, parent=innermost(placement))
        label = location_label(new).text + " (new)"
        return LocationChoice(
            LocationKind.NEW, name, label, parent_xml_id=placement.parent.id, latitude=latitude,
            longitude=longitude, hotspot=hotspot, inside=inside,
        )  # fmt: skip

    # ------------------------------------------------------------ checklists

    def checklist_for(
        self, choice: LocationChoice | None, taxonomy_id: str, extended: Taxonomy | None = None
    ) -> dict[str, str] | None:
        """The built-in checklist of the nearest enclosing region that has one. With
        ``extended`` (one of the list's own taxonomies), its checklists, from each taxon's
        codes (``ExtendedTaxonomyChecklists``)."""
        if choice is None:
            return None
        codes: list[str] = []
        for built_in in (choice, choice.inside):
            if built_in is not None and built_in.kind is LocationKind.PREDEFINED and built_in.code:
                codes.append(built_in.code)
        start = self.locations.get(choice.xml_id or choice.parent_xml_id or "")
        while start is not None:
            code = location_code(start)
            if code:
                codes.append(code)
            start = start.parent
        if extended is not None:
            by_code = self._extended_checklists(extended)
            return next((by_code[code] for code in codes if code in by_code), None)
        regions = self._regions.get(taxonomy_id, set())
        for code in codes:
            if code in regions:
                key = (taxonomy_id, code)
                if key not in self._checklists:
                    self._checklists[key] = {
                        row.taxon_id: row.status for row in self._pack.checklist(taxonomy_id, code)
                    }
                return self._checklists[key]
        return None

    def _extended_checklists(self, taxonomy: Taxonomy) -> dict[str, dict[str, str]]:
        found = self._extended.get(taxonomy.id)
        if found is None:
            found = {}
            for taxon in taxonomy.walk():
                for code, suffix in checklist_entries(taxon).items():
                    found.setdefault(code, {})[taxon.id] = _SUFFIX_STATUS[suffix]
            self._extended[taxonomy.id] = found
        return found

    # ------------------------------------------------------------ ranking

    def scores(
        self, choice: LocationChoice | None, display: Taxonomy, month: int | None,
        extended: bool = False,
    ) -> dict[str, int]:  # fmt: skip
        """Scythebill's ``LocationTaxonScorer`` for entering at ``choice`` in ``month``
        (pipit.entry.scorer): from the place, or the existing place it's in. A built-in
        place not in the list yet counts with its checklist, as Scythebill adds it."""
        if choice is None:
            return {}
        built_in = choice if choice.kind is LocationKind.PREDEFINED else choice.inside
        code = built_in.code if built_in is not None else None
        location = choice.xml_id or choice.parent_xml_id
        key = (location, code, display.id, month)
        if key not in self._scores:
            query_list, checklists = self._scoring_lists()
            new_place = checklists.checklist_for_codes(display, [code]) if code else None
            self._scores[key] = location_scores(
                display, query_list, checklists, location, month, new_place=new_place,
                taxonomy_id=display.id if extended else None,
            )  # fmt: skip
        return self._scores[key]

    def editor_scores(self, xml_id: str, display: Taxonomy) -> dict[str, int]:
        """The checklist editor's ranking (``EditChecklistPanel``): Scythebill scores an
        empty list for the place's parent, with no date, so only the built-in checklists
        above count."""
        location = self.locations.get(xml_id)
        parent = None if location is None or location.parent is None else location.parent.id
        key = (parent, "editor", display.id, None)
        if key not in self._scores:
            query_list, checklists = self._scoring_lists()
            self._scores[key] = location_scores(
                display, query_list, checklists, parent, None, sightings=[],
                custom_checklists=False,
            )  # fmt: skip
        return self._scores[key]

    def _scoring_lists(self) -> tuple[QueryList, Checklists]:
        if self._scoring is None:
            query_list = load_query_list(self._connection)
            checklists = Checklists(self._pack, self._connection, query_list)
            if self._pack_checklists is not None:
                checklists.keep_pack_caches(self._pack_checklists)
            self._pack_checklists = checklists
            self._scoring = (query_list, checklists)
        return self._scoring

    # ------------------------------------------------------------ life list

    def seen_species(self, display: Taxonomy, observers: Iterable[str] = (),
                     cutoff: SeenCutoff | None = None) -> frozenset[str]:  # fmt: skip
        """Species of ``display`` already seen, for lifer badges and the search's ranking,
        as ``SingleLocationSpeciesListPanel`` scans the list: countable sightings only
        (``QueryPreferences.getRecordedPredicate``); with ``observers`` (Who), only those at
        least one of them saw (``SightingPredicates.includesAnyOfUsers``); with ``cutoff``,
        none after the entry's date and time, nor the entry's own."""
        who = frozenset(observers)
        key = (display.id, who, cutoff)
        if key in self._seen:
            return self._seen[key]
        species: set[str] = set()
        # the birds' (base) sightings, or those of the list's own taxonomy ``display`` is
        wanted = (
            None
            if display.id in self._regions or isinstance(display, MappedTaxonomy)
            else display.id
        )
        for (taxonomy_id, taxon_id), sightings in self._recorded.items():
            if taxonomy_id != wanted or not any(
                _counts_as_seen(sighting, who, cutoff) for sighting in sightings
            ):
                continue
            for taxon in _resolve(display, taxon_id):
                current: Taxon | None = taxon
                while current is not None and current.type is not TaxonType.SPECIES:
                    current = current.parent
                if current is not None:
                    species.add(current.id)
        self._seen[key] = frozenset(species)
        return self._seen[key]


def _resolve(display: Taxonomy, base_id: str) -> list[Taxon]:
    if isinstance(display, MappedTaxonomy):
        resolved = display.resolve_into(SightingTaxon.single(base_id))
        if resolved is None or resolved.type is not SightingTaxonType.SINGLE:
            return []
        return [resolved.taxon]
    taxon = display.get(base_id)
    return [taxon] if taxon is not None else []


# ------------------------------------------------------------------ already seen


@dataclass(frozen=True)
class SeenCutoff:
    """The entry being made, for what counts as seen before it (``SingleLocationSpeciesList
    Panel``'s scan). ``date`` and ``time``: later sightings don't count (on ``date``, a
    sighting with a later time; with no ``time``, the whole day counts). ``places`` and
    ``own_date``: sightings at one of those places on that exact date are the entry's own
    (likely being edited), so they don't count either."""

    date: PartialDate | None = None
    time: time | None = None
    places: frozenset[str] = frozenset()
    own_date: PartialDate | None = None


def seen_cutoff(session: EntrySession) -> SeenCutoff:
    """The session's cutoff. A trip with an end date: that date (``getEndDate``; Pipit keeps
    no end time). Otherwise the date, and the latest start time of its places, as an entry
    of several places ends with its last (no time when one has none: the whole day counts).
    The entry's own: its recorded places on its date."""
    places = [slot.location for slot in session.slots if slot.location is not None]
    date: PartialDate | None
    clock: time | None
    if session.trip is not None and session.trip.end_date is not None:
        date, clock = session.trip.end_date, None
    else:
        times = [slot.start_time for slot in session.slots if slot.location is not None]
        date = session.date
        clock = max(times) if times and None not in times else None  # type: ignore[type-var]
    own = frozenset(place.xml_id for place in places
                    if place.kind is LocationKind.EXISTING and place.xml_id)  # fmt: skip
    return SeenCutoff(date=date, time=clock, places=own, own_date=session.date)


@dataclass(frozen=True, slots=True)
class _Recorded:
    users: frozenset[str]
    location: str | None
    date: PartialDate | None  # ``getStartDateAsPartial``: its date, else its trip's start
    time: time | None
    countable: bool


def _load_recorded(connection: sqlite3.Connection) -> dict[tuple[str, str], list[_Recorded]]:
    """(taxonomy, taxon) -> its sightings, with what the seen scan tests; identical ones once."""
    preferences = CountingPreferences()  # Scythebill's defaults; Pipit has no settings for them
    dates: dict[str, PartialDate | None] = {}

    def date_of(text: str | None) -> PartialDate | None:
        if not text:
            return None
        if text not in dates:
            try:
                dates[text] = parse_partial_date(text)
            except ValueError:
                dates[text] = None
        return dates[text]

    recorded: dict[tuple[str, str], set[_Recorded]] = {}
    for (
        taxonomy_id,
        taxon_id,
        location,
        date,
        clock,
        trip_start,
        status,
        heard_only,
        users,
    ) in connection.execute(
        "SELECT s.taxonomy_id, s.taxon_id, s.location_xml_id, s.date, s.time, t.start_date, "
        "s.status, s.heard_only, group_concat(u.user_xml_id, char(31)) "
        "FROM sightings AS s LEFT JOIN trips AS t ON t.xml_id = s.trip_xml_id "
        "LEFT JOIN sighting_users AS u ON u.sighting_id = s.id "
        "WHERE s.taxon_id IS NOT NULL GROUP BY s.id"
    ):
        sighting = _Recorded(
            users=frozenset(users.split("\x1f")) if users else frozenset(),
            location=location,
            date=date_of(date) if date else date_of(trip_start),
            time=parse_time(clock) if clock else None,
            countable=preferences.recorded(status, bool(heard_only)),
        )
        recorded.setdefault((taxonomy_id, taxon_id), set()).add(sighting)
    return {key: list(sightings) for key, sightings in recorded.items()}


def _counts_as_seen(sighting: _Recorded, who: frozenset[str], cutoff: SeenCutoff | None) -> bool:
    if not sighting.countable or (who and who.isdisjoint(sighting.users)):
        return False
    if cutoff is None:
        return True
    if sighting.location in cutoff.places and sighting.date == cutoff.own_date:
        return False
    if cutoff.date is None or sighting.date is None:
        return True
    compared = compare_partial_dates(sighting.date, cutoff.date)
    if compared > 0:
        return False
    return not (compared == 0 and cutoff.time is not None and sighting.time is not None
                and sighting.time > cutoff.time)  # fmt: skip
