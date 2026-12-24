"""Names for inferred trips, after where they spent their days (Scythebill's
``InferredTripNames``).

A place, or a pair of places, names the trip when it holds at least 90% of its days:

- abroad: one state ("Sabah, Malaysia"), else one country or a pair, else the region;
- in a home country, outside its home states: one state or a pair, else the country;
- in a home state: one county or a pair, else the state.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import date

from pipit.domain.report import Location
from pipit.inference.home_areas import java_order
from pipit.inference.places import ancestor_of_type

COVERING_SHARE = 0.9
NameOf = Callable[[Location], str]


def trip_name(
    away: Mapping[date, Sequence[Location]], *, home_states: Collection[Location] | None,
    region: Location | None, common_place: Location | None, name_of: NameOf,
) -> str:  # fmt: skip
    """``away``: each day's places away from home. ``home_states``: the home areas' states for
    a trip in a home country, None for one abroad (in ``region``, if it's known)."""
    states = _covering(away, "state")
    if home_states is not None and len(states) == 1 and states[0] in home_states:
        return _joined(_covering(away, "county") or states, name_of)
    if home_states is not None and states:
        return _joined(states, name_of)
    if len(states) == 1:
        country = ancestor_of_type(states[0], "country")
        name = name_of(states[0])
        return name if country is None else f"{name}, {name_of(country)}"
    countries = _covering(away, "country")
    if countries:
        return _joined(countries, name_of)
    place = region if home_states is None and region is not None else common_place
    return "" if place is None else name_of(place)


def _covering(away: Mapping[date, Sequence[Location]], kind: str) -> list[Location]:
    """The place, or pair of places, of ``kind`` holding at least 90% of the days."""
    days: dict[Location, set[date]] = {}
    for day, locations in away.items():
        for location in locations:
            place = ancestor_of_type(location, kind)
            if place is not None:
                days.setdefault(place, set()).add(day)
    ranked = sorted(days, key=lambda place: (-len(days[place]), java_order(place.name)))
    needed = COVERING_SHARE * len(away)
    for count in (1, 2):
        top = ranked[:count]
        if len(top) == count and len(set().union(*(days[place] for place in top))) >= needed:
            return top
    return []


def _joined(places: Sequence[Location], name_of: NameOf) -> str:
    return " and ".join(name_of(place) for place in places)
