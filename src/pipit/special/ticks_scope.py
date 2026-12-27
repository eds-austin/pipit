"""What the total ticks map covers when the query has locations: Scythebill's
``TotalTicksMapPanel.recompute`` and ``mapCodesFor``.

It resolves a location's codes as the lifers map does (``location_codes``), with three
differences: a location row left empty is passed over (on the lifers map it's the whole
world); each code becomes the map regions it's drawn as; and when no location has a code (a
park, say), the map isn't scoped at all.
"""

from __future__ import annotations

from pipit.query.checklists import Checklists
from pipit.query.engine import StoredQuery
from pipit.special.lifers_map import (
    CLIP_BOUNDS,
    EXCLUDED_CODES,
    MapCodes,
    ScopeCodes,
    location_codes,
    query_locations,
)


def ticks_scope(query: StoredQuery, checklists: Checklists, codes: MapCodes) -> ScopeCodes | None:
    """The map regions the query's locations cover, and the countries they cut (None: the
    whole world). "Never" a location covers it too, as ``QueryPanel.getLocations`` has it."""
    included: set[str] = set()
    clip: dict[str, tuple[tuple[float, float, float, float], ...]] = {}
    for xml_id in query_locations(query):
        if xml_id is None:
            continue
        left_out = EXCLUDED_CODES.get(xml_id, frozenset())
        for code in location_codes(xml_id, checklists):
            if code not in left_out:
                included.update(codes.resolve(code))
        clip.update(CLIP_BOUNDS.get(xml_id, {}))
    return ScopeCodes(frozenset(included), frozenset(), clip) if included else None
