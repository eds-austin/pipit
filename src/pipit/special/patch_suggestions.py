"""Places to suggest for a year comparison, which works best for somewhere visited often.
Ported from Scythebill's ``ui/.../panels/reports/PatchSuggestions.java``.

The suggestions are the site visited most, then the first two built-in places containing it
(such as its county and state). When no site has more than ``MINIMUM_VISITS`` visits, they
are the busiest county, else state, else country, and the two built-in places containing it.
A visit is a place, a date and a start time with a sighting (``VisitInfoKey``).

Scythebill finds "the busiest" by walking a hash map, so between places with the same number
of visits its choice depends on hash order. Pipit takes the first in the list's own order.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from pipit.query.fields_simple import visit_key
from pipit.query.model import QPlace, QSighting

#: A site (or county, state or country) needs more visits than this to be suggested.
MINIMUM_VISITS = 30


def count_visits(sightings: Iterable[QSighting], places: Mapping[str, QPlace]) -> dict[str, int]:
    """``countVisits``: the visits (distinct place, date and start time) to each place."""
    visits = {key for key in map(visit_key, sightings) if key is not None}
    counts: dict[str, int] = {}
    for place_id, _date, _start in visits:
        if place_id in places:
            counts[place_id] = counts.get(place_id, 0) + 1
    return counts


def _suggestable(place: QPlace) -> bool:
    """A built-in place other than the whole world (which has no parent)."""
    return place.built_in and place.parent is not None


def _parents(place: QPlace, places: Mapping[str, QPlace]) -> Iterable[QPlace]:
    parent = places.get(place.parent) if place.parent else None
    while parent is not None:
        yield parent
        parent = places.get(parent.parent) if parent.parent else None


def _with_built_in_parents(place: QPlace, places: Mapping[str, QPlace]) -> list[str]:
    """``place``, then the first two built-in places containing it."""
    found = [place.xml_id]
    for parent in _parents(place, places):
        if len(found) >= 3:
            break
        if _suggestable(parent):
            found.append(parent.xml_id)
    return found


def _busiest(visits: Mapping[str, int], order: Mapping[str, int]) -> str | None:
    """The place with the most visits; between equals, the first in the list's order."""
    if not visits:
        return None
    return min(visits, key=lambda xml_id: (-visits[xml_id], order.get(xml_id, len(order))))


def suggest(visits: Mapping[str, int], places: Mapping[str, QPlace]) -> list[str]:
    """``suggest``: up to three places, narrowest first, or none."""
    order = {xml_id: i for i, xml_id in enumerate(places)}
    site = _busiest(visits, order)
    if site is None:
        return []
    if visits[site] > MINIMUM_VISITS:
        return _with_built_in_parents(places[site], places)
    # No busy site: each visit counts toward every built-in place containing it
    by_built_in: dict[str, int] = {}
    for xml_id, count in visits.items():
        place = places[xml_id]
        for container in (place, *_parents(place, places)):
            if _suggestable(container):
                by_built_in[container.xml_id] = by_built_in.get(container.xml_id, 0) + count
    for kind in ("county", "state"):
        busiest = _busiest({k: v for k, v in by_built_in.items() if places[k].type == kind},
                           order)  # fmt: skip
        if busiest is not None and by_built_in[busiest] > MINIMUM_VISITS:
            return _with_built_in_parents(places[busiest], places)
    country = _busiest({k: v for k, v in by_built_in.items() if places[k].type == "country"},
                       order)  # fmt: skip
    return [] if country is None else _with_built_in_parents(places[country], places)
