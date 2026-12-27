"""Searching for a location by name while importing: which one an unplaced location is
(``pipit.imports.unplaced``), or a column of ticks is for (``pipit.imports.column_page``).

Ported from the location field of Scythebill's import panels (``IndexerPanel`` over
``LocationIdToString``'s indexers).
"""

from __future__ import annotations

from collections.abc import Sequence

from pipit.domain.place_labels import location_label
from pipit.domain.report import Location
from pipit.imports.places import Places
from pipit_taxonomy.search.indexer import Indexer, bits_of

#: Built-in places in the order they're suggested: "per" is Peru before Perkins County.
_BUILT_IN_RANKS = {"country": 1, "state": 2, "county": 3}


class LocationSearch:
    """The list's locations and the built-in ones, as they are when this is made."""

    def __init__(self, places: Places) -> None:
        self._places = places
        self.known = [location for location in places.walk() if not location.restored]
        self._index = self._index_of(self.known)

    def find(self, query: str, added: Sequence[Location] = (),
             first: Location | None = None) -> list[Location]:  # fmt: skip
        """Locations whose names match (word prefixes), with those of ``added`` (not in the
        list yet) that do: ``first`` before all others, then exact names, then the list's
        own, then built-in ones from countries down."""
        query = query.strip()
        if not query:
            return []
        found = [self.known[i] for i in _find(self._index, query, len(self.known))]
        found += [added[i] for i in _find(self._index_of(added), query, len(added))]
        # Long names are past what the index matches (as in Scythebill)
        found += [place for place in (*self.known, *added) if query in self.names(place)]
        if first is not None:
            found.append(first)
        distinct = {id(location): location for location in found}.values()
        return sorted(distinct, key=lambda location: (
            location is not first, query not in self.names(location),
            self._rank(location), location_label(location).text.lower()))  # fmt: skip

    def names(self, location: Location) -> tuple[str, str]:
        return location.name, self._places.display_name(location)

    def _rank(self, location: Location) -> int:
        if not self._places.is_built_in(location):
            return 0
        return _BUILT_IN_RANKS.get(location.type or "", len(_BUILT_IN_RANKS) + 1)

    def _index_of(self, locations: Sequence[Location]) -> Indexer:
        """Each location under its name (entry i), then its display name (i + how many)."""
        indexer = Indexer()
        for location in locations:
            indexer.add(location.name)
        for location in locations:
            indexer.add(self._places.display_name(location))
        return indexer.freeze(warm=False)


def _find(index: Indexer, query: str, count: int) -> list[int]:
    return sorted({entry % count for entry in bits_of(index.find(query))}) if count else []
