"""The checklist status report as a browser (Scythebill's ``ChecklistStatusReportPanel``,
c4a8d8b62): a tree of the locations with problems, their ancestors shown greyed to place
them; the species at the chosen location; and that species' sightings. Qt-free: the
Special screen's ``StatusReportBackend`` adapts it.

A browser is made afresh whenever the report runs (the status changed, or the list did);
``keep`` carries the old one's choices over, as ``refreshProblems`` does: the same location
if it still has problems, else the nearest one that does, then the same species, or the one
now at its place."""

from __future__ import annotations

from dataclasses import dataclass

from pipit.output.names import PlaceNames
from pipit.query.checklists import Checklist, Checklists
from pipit.query.engine import Resolver
from pipit.query.model import QSighting, QueryList
from pipit.query.results import taxonomy_index
from pipit.special.checklist_status import (
    Alternative,
    Problems,
    alternatives,
    matcher,
    problems,
    species_of,
    suggests_misidentification,
)
from pipit.taxa.model import Taxon, Taxonomy

#: Countries named with their parent in the browser (``CODES_WITH_MULTIPLE_REGIONS``).
_NAMED_WITH_PARENT = frozenset({"XX", "RU", "ID"})


@dataclass(frozen=True, slots=True)
class TreeRow:
    """A row of the location tree, in pre-order."""

    xml_id: str
    name: str
    depth: int
    problem: bool  # it has problems, so it can be chosen; else it's there to place them
    species: int  # how many species have problems there (0 for the others)
    custom: bool  # its checklist is the list's own


@dataclass(frozen=True, slots=True)
class SpeciesRow:
    """A species with problems at the chosen location, and those sightings, newest first."""

    species: Taxon
    sightings: tuple[QSighting, ...]


class StatusBrowser:
    def __init__(self, query_list: QueryList, checklists: Checklists, taxonomy: Taxonomy,
                 choice: str, names: PlaceNames, *, resolver: Resolver | None = None,
                 extended: str | None = None) -> None:  # fmt: skip
        self._query_list = query_list
        self._checklists = checklists
        self._taxonomy = taxonomy
        self._choice = choice
        self._names = names
        self._resolve = resolver or Resolver(taxonomy, extended)
        self.problems: Problems = problems(query_list, checklists, taxonomy, choice,
                                           self._resolve)  # fmt: skip
        self.tree: list[TreeRow] = self._tree()
        self._rows = {row.xml_id: i for i, row in enumerate(self.tree)}
        self.location: str | None = None
        self.species: list[SpeciesRow] = []
        self.species_index = -1
        self.choose_row(0)

    # ------------------------------------------------------------ the location tree

    def _tree(self) -> list[TreeRow]:
        """The problem locations and every location above one, siblings sorted by their names
        as shown (``LocationTreeModel``; case ignored, where Scythebill uses a collator)."""
        places = self._query_list.places
        found = set(self.problems.locations)
        shown: set[str] = set()
        for xml_id in found:
            current: str | None = xml_id
            while current is not None and current not in shown:
                shown.add(current)
                current = places[current].parent if current in places else None
        children: dict[str | None, list[str]] = {}
        for xml_id in shown:
            children.setdefault(places[xml_id].parent, []).append(xml_id)
        for siblings in children.values():
            siblings.sort(key=lambda xml_id: self._names.name_with_type(places[xml_id]).casefold())
        rows: list[TreeRow] = []

        def add(xml_id: str, depth: int) -> None:
            problem = xml_id in found
            checklist = self._checklists.checklist(self._taxonomy, xml_id) if problem else None
            rows.append(TreeRow(xml_id, self._names.name(places[xml_id]), depth, problem,
                                self.problems.species_count(xml_id),
                                checklist is not None and not checklist.built_in))  # fmt: skip
            for child in children.get(xml_id, []):
                add(child, depth + 1)

        for root in children.get(None, []):
            add(root, 0)
        return rows

    @property
    def row(self) -> int:
        """The chosen location's row (-1: none)."""
        return -1 if self.location is None else self._rows[self.location]

    def choose(self, xml_id: str) -> bool:
        """Choose a location with problems (False: it has none, and nothing changes)."""
        if xml_id not in self.problems.sightings:
            return False
        if xml_id != self.location:
            self.location = xml_id
            self.species = self._species_at(xml_id)
            self.species_index = 0 if self.species else -1
        return True

    def choose_row(self, row: int) -> bool:
        """Choose the problem location at or after tree row ``row``, else the last before it
        (``nearestProblemPath``)."""
        row = max(row, 0)
        after = (r for r in range(row, len(self.tree)) if self.tree[r].problem)
        before = (r for r in range(min(row, len(self.tree)) - 1, -1, -1) if self.tree[r].problem)
        found = next(after, None)
        if found is None:
            found = next(before, None)
        return found is not None and self.choose(self.tree[found].xml_id)

    def step(self, rows: int) -> bool:
        """Choose the problem location ``rows`` rows on (back when negative), skipping the
        greyed ones; past either end, the last one there is."""
        if self.location is None:
            return self.choose_row(0)
        direction = 1 if rows > 0 else -1
        target = max(0, min(len(self.tree) - 1, self.row + rows))
        beyond = range(target, len(self.tree)) if direction > 0 else range(target, -1, -1)
        for r in [*beyond, *range(target, self.row, -direction)]:
            if r != self.row and self.tree[r].problem:
                return self.choose(self.tree[r].xml_id)
        return False

    def checklist_name(self, xml_id: str) -> str:
        """The location as the browser names it: a country split across regions (Russia,
        Indonesia) with its parent, as ``checklistName`` does."""
        place = self._query_list.places.get(xml_id)
        if place is None:
            return xml_id
        name = self._names.name(place)
        parent = self._query_list.places.get(place.parent) if place.parent else None
        if place.code in _NAMED_WITH_PARENT and parent is not None:
            return f"{name} ({self._names.name(parent)})"
        return name

    def location_name(self) -> str:
        """The chosen location as the species information names it: without its parent,
        unlike the tree (``LocationNames.name``)."""
        place = None if self.location is None else self._query_list.places.get(self.location)
        return "" if place is None else self._names.name(place)

    def location_code(self) -> str | None:
        """The chosen location's code (``Locations.getLocationCode``), for the range map."""
        place = None if self.location is None else self._query_list.places.get(self.location)
        return None if place is None else place.code

    @property
    def taxonomy(self) -> Taxonomy:
        return self._taxonomy

    # ------------------------------------------------------------ the species there

    def _species_at(self, xml_id: str) -> list[SpeciesRow]:
        """The sightings ``matcher`` accepts at the location, by species in taxonomic
        order (the browser's query at species depth)."""
        checklist = self._checklists.checklist(self._taxonomy, xml_id)
        assert checklist is not None  # it has problems
        accepts = matcher(self._query_list, self._taxonomy, xml_id, checklist, self._choice,
                          resolver=self._resolve)  # fmt: skip
        by_species: dict[str, list[QSighting]] = {}
        taxa: dict[str, Taxon] = {}
        for sighting in self._query_list.sightings:
            if not accepts(sighting):
                continue
            species = species_of(sighting.taxon, self._resolve, self._taxonomy)
            assert species is not None  # the matcher accepts only single species
            taxa.setdefault(species.id, species)
            by_species.setdefault(species.id, []).append(sighting)
        index = taxonomy_index(self._taxonomy)
        return [SpeciesRow(taxa[key],
                           tuple(sorted(by_species[key], key=lambda s: s.recency, reverse=True)))
                for key in sorted(by_species, key=lambda key: index[key])]  # fmt: skip

    @property
    def chosen(self) -> SpeciesRow | None:
        return (
            self.species[self.species_index]
            if 0 <= self.species_index < len(self.species)
            else None
        )

    def choose_species(self, index: int) -> None:
        if self.species:
            self.species_index = max(0, min(index, len(self.species) - 1))

    @property
    def checklist(self) -> Checklist | None:
        """The chosen location's checklist."""
        if self.location is None:
            return None
        return self._checklists.checklist(self._taxonomy, self.location)

    def alternatives(self) -> list[Alternative]:
        """The chosen species' possible alternatives on the checklist (``updateAlternatives``):
        only for a status that suggests a misidentification."""
        chosen, checklist = self.chosen, self.checklist
        if chosen is None or checklist is None or not suggests_misidentification(self._choice):
            return []
        return alternatives(chosen.species, checklist)

    def change_targets(self, sighting: int | None = None) -> list[QSighting]:
        """What Change to an alternative changes (``changeSelectedSightingsTo``): the sighting
        ``sighting`` (its row) of the chosen species, or with None all its sightings at the
        location, in the list's order (as the panel gathers a species row's)."""
        chosen = self.chosen
        if chosen is None:
            return []
        if sighting is not None:
            return [s for s in chosen.sightings if s.row == sighting]
        return sorted(chosen.sightings, key=lambda s: s.order)

    # ------------------------------------------------------------ after a change

    def keep(self, old: StatusBrowser) -> None:
        """Take over ``old``'s choices where they still have problems (``refreshProblems``):
        its location, else the nearest one with problems from its row on; its species, else
        the one now at its place."""
        if old.location is None:
            return
        if not self.choose(old.location):
            self.choose_row(old.row)
            return
        if self.location == old.location and old.chosen is not None:
            keys = [row.species.id for row in self.species]
            if old.chosen.species.id in keys:
                self.species_index = keys.index(old.chosen.species.id)
            else:
                self.choose_species(old.species_index)
