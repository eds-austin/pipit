"""Where each unplaced location is: one page of the import dialog per location, on which the
user says it's one of the places there are, or a new one inside another.

Ported from Scythebill's ``ui/.../imports/ImportResolveLocationsPanel.java``, without what
needs coordinates (nearby places, the country at a point) and its hints, which only
BirdLasser imports have.

Nothing joins the run's places until ``ImportRun.place_unplaced`` takes the answers: a new
location answered on one page is offered on the others, and one the user went back and
changed leaves nothing behind.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from pipit.domain.place_labels import location_label
from pipit.domain.report import Location
from pipit.imports.freeform import Unresolved
from pipit.imports.places import Places
from pipit_taxonomy.search.indexer import Indexer, bits_of

#: Built-in places in the order they're suggested: "per" is Peru before Perkins County.
_BUILT_IN_RANKS = {"country": 1, "state": 2, "county": 3}


class UnplacedLocations:
    """The pages in turn, and the answers so far. The current page's answer is ``chosen``
    if ``existing``, else a new location called ``name`` inside ``parent``."""

    def __init__(self, places: Places, unplaced: Sequence[Unresolved]) -> None:
        self._places = places
        self._unplaced = list(unplaced)
        self._known = [location for location in places.walk() if not location.restored]
        self._index = _index_of(places, self._known)
        #: The answers, by location key.
        self.answers: dict[str, Location] = {}
        self.index = 0
        self.existing = False
        self.chosen: Location | None = None
        self.name = ""
        self.parent: Location | None = None
        self._show()

    def __len__(self) -> int:
        return len(self._unplaced)

    @property
    def current(self) -> Unresolved:
        return self._unplaced[self.index]

    # ------------------------------------------------------------ the page

    def _show(self) -> None:
        """``setIndex``: a page's answer as given before; else one of the places there are
        when any matches the name (chosen already, if just one is called exactly that), else
        a new one."""
        current = self.current
        self.name, self.parent = current.name, current.preferred_parent
        self.chosen = None
        answer = self.answers.get(current.key)
        if answer is not None:
            self.existing = bool(answer.id) or answer in self._added_elsewhere()
            if self.existing:
                self.chosen = answer
            else:
                self.name, self.parent = answer.name, answer.parent
            return
        matches = self.find(current.name)
        self.existing = bool(matches)
        exact = [location for location in matches if current.name in self._names(location)]
        if len(exact) == 1:
            self.chosen = exact[0]

    def find(self, query: str) -> list[Location]:
        """Places whose names match (word prefixes), with those answered on other pages: the
        one answered for this same name first, then exact names, then the list's own, then
        built-in ones from countries down."""
        if not query.strip():
            return []
        query = query.strip()
        added = self._added_elsewhere()
        found = [self._known[i] for i in _find(self._index, query, len(self._known))]
        found += [added[i] for i in _find(_index_of(self._places, added), query, len(added))]
        # Long names are past what the index matches (as in Scythebill)
        found += [place for place in (*self._known, *added) if query in self._names(place)]
        same_name = self._answered_for(query)
        if same_name is not None:
            found.append(same_name)
        distinct = {id(location): location for location in found}.values()
        return sorted(distinct, key=lambda location: (
            location is not same_name, query not in self._names(location),
            self._rank(location), location_label(location).text.lower()))  # fmt: skip

    @property
    def ready(self) -> bool:
        """Whether the page has its answer."""
        if self.existing:
            return self.chosen is not None
        return bool(self.name.strip()) and self.parent is not None

    def next(self) -> bool:
        """Take the page's answer and go on; False after the last (or if it has none)."""
        if not self.ready:
            return True
        answer = self.chosen if self.existing else self._new_location()
        assert answer is not None
        self.answers[self.current.key] = answer
        if self.index + 1 == len(self._unplaced):
            return False
        self.index += 1
        self._show()
        return True

    def back(self) -> None:
        if self.index > 0:
            self.index -= 1
            self._show()

    # ------------------------------------------------------------ new locations

    def _new_location(self) -> Location:
        """``Locations.normalizeLocation``: the place of that name there, if there's one."""
        assert self.parent is not None
        name = self.name.strip()
        there = self.parent.child_named(name)
        if there is not None:
            return there
        for added in self._added(self.answers.values()):
            if added.parent is self.parent and added.name == name:
                return added
        return self._places.new_location(name, None, self.parent)

    def _added(self, answers: Iterable[Location]) -> list[Location]:
        """The new locations among ``answers``, and those they're inside: not in the run's
        places yet."""
        found: dict[int, Location] = {}
        for answer in answers:
            location: Location | None = answer
            while location is not None and not location.id:
                found[id(location)] = location
                location = location.parent
        return list(found.values())

    def _added_elsewhere(self) -> list[Location]:
        return self._added(
            answer for key, answer in self.answers.items() if key != self.current.key
        )

    def _answered_for(self, name: str) -> Location | None:
        """``resolvedLocationsByName``: the last other page's answer for this name."""
        found = None
        for place in self._unplaced:
            answer = self.answers.get(place.key)
            if (answer is not None and place.key != self.current.key
                    and (place.name == name or name in self._names(answer))):  # fmt: skip
                found = answer
        return found

    def _rank(self, location: Location) -> int:
        if not self._places.is_built_in(location):
            return 0
        return _BUILT_IN_RANKS.get(location.type or "", len(_BUILT_IN_RANKS) + 1)

    def _names(self, location: Location) -> tuple[str, str]:
        return location.name, self._places.display_name(location)


def _index_of(places: Places, locations: Sequence[Location]) -> Indexer:
    """Each location under its name (entry i), then under its display name (i + how many)."""
    indexer = Indexer()
    for location in locations:
        indexer.add(location.name)
    for location in locations:
        indexer.add(places.display_name(location))
    return indexer.freeze(warm=False)


def _find(index: Indexer, query: str, count: int) -> list[int]:
    return sorted({entry % count for entry in bits_of(index.find(query))}) if count else []
