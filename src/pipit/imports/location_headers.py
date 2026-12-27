"""The locations a spreadsheet's column header may name, for columns of ticks for one ("Essex",
"Spain").

Ported from Scythebill ``ui/.../imports/PlaceHeaders.java``: what handwritten location text
would read the header as, plus words that name a list rather than a location ("British"),
which such text never means.
"""

from __future__ import annotations

from pipit.domain.report import Location
from pipit.imports.freeform import FreeformLocationResolver
from pipit.imports.places import PlaceBuilder, Places, normalize_alias
from pipit_taxonomy.datapack.pack import DataPack

#: Words for a location's list, without spaces, and the location's code.
_LIST_NAMES = {"british": "GB", "britishlist": "GB", "britain": "GB"}


class LocationHeaders:
    """Looks headers up among the built-in locations in ``places``, adding none."""

    def __init__(self, places: Places, pack: DataPack) -> None:
        builder = PlaceBuilder.of(places, pack)
        self._shortcuts = builder.shortcuts
        # A header is read on its own, with no species seen there to go by
        self._resolver = FreeformLocationResolver(builder, lambda _: frozenset(), lambda _: None)

    def find(self, header: str) -> list[Location]:
        """The location a header names, several if it could be any of them ("Essex"), or
        none."""
        code = _LIST_NAMES.get(normalize_alias(header).replace(" ", ""))
        if code is None:
            return self._resolver.built_in_places(header)
        location = self._shortcuts.country_from_code_with_child(code, None)
        return [] if location is None else [location]
