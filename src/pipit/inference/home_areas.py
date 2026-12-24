"""Home areas suggested from where the sightings are (Scythebill's ``HomeAreaInference``), and
fitted around the user's own (``TripInference.effectiveHomeAreas``).

For each month, look at the days with sightings in the year around it. The candidate is the most
specific place holding at least 60% of them. It becomes home once it has been the candidate for
six months running, from the first of those. A candidate containing the current home (thin data
reaching only "California") never replaces it. Suggestions never overlap each other.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from pipit.domain.report import Location
from pipit.inference.places import is_in
from pipit.inference.settings import HomeArea, YearMonth
from pipit.inference.sighting_days import SightingDays

MAJORITY_SHARE = 0.6
MONTHS_TO_BECOME_HOME = 6
WINDOW_MONTHS_BEFORE = 6
WINDOW_MONTHS_AFTER = 5
MINIMUM_DAYS_IN_WINDOW = 8
#: Regions are too broad to be a home area, and untyped places too narrow.
HOME_TYPES = frozenset({"country", "state", "county", "city", "town", "park"})


def effective_home_areas(days: SightingDays, own: Sequence[HomeArea]) -> tuple[HomeArea, ...]:
    """The user's ``own`` areas, then suggestions for the months none of those cover."""
    areas = list(own)
    for suggested in infer_home_areas(days):
        areas += _outside(suggested, own)
    return tuple(areas)


def infer_home_areas(days: SightingDays) -> list[HomeArea]:
    """Suggested home areas, oldest first. Saved trips' days are time away, so left out."""
    by_month: dict[YearMonth, list[set[Location]]] = {}
    for day, locations in days.by_day.items():
        if day not in days.saved_trip_days:
            by_month.setdefault(YearMonth.of(day), []).append(_possible_homes(locations))
    if not by_month:
        return []

    found: list[HomeArea] = []
    home: Location | None = None
    home_start = run_start = month = min(by_month)
    run_place: Location | None = None
    run_length = 0
    last = max(by_month)
    while month <= last:
        candidate = _candidate(month, by_month)
        if home is not None and candidate is not None and is_in(home, candidate):
            run_place, run_length = home, MONTHS_TO_BECOME_HOME  # thin data, not a move
        else:
            if candidate is not None and candidate is run_place:
                run_length += 1
            else:
                run_place, run_start, run_length = candidate, month, 1
            if (
                run_place is not None
                and run_length >= MONTHS_TO_BECOME_HOME
                and run_place is not home
            ):
                if home is not None:
                    found.append(HomeArea(home.id, home_start, run_start.plus(-1), False))
                home, home_start = run_place, run_start
        month = month.plus(1)
    if home is not None:
        found.append(HomeArea(home.id, home_start, None, False))
    return found


def _candidate(
    month: YearMonth, by_month: Mapping[YearMonth, list[set[Location]]]
) -> Location | None:
    day_count = 0
    counts: Counter[Location] = Counter()
    for offset in range(-WINDOW_MONTHS_BEFORE, WINDOW_MONTHS_AFTER + 1):
        for places in by_month.get(month.plus(offset), ()):
            day_count += 1
            counts.update(places)
    if day_count < MINIMUM_DAYS_IN_WINDOW:
        return None
    needed = MAJORITY_SHARE * day_count
    return min(
        (place for place, count in counts.items() if count >= needed),
        key=lambda place: (-_depth(place), -counts[place], java_order(place.name)),
        default=None,
    )


def java_order(name: str) -> bytes:
    """A key that sorts names as Java compares strings (by UTF-16 unit)."""
    return name.encode("utf-16-be", "surrogatepass")


def _possible_homes(locations: Iterable[Location]) -> set[Location]:
    """Every place that could be a home area and contains one of ``locations``."""
    places: set[Location] = set()
    for location in locations:
        current: Location | None = location
        while current is not None:
            if current.type in HOME_TYPES:
                places.add(current)
            current = current.parent
    return places


def _depth(location: Location) -> int:
    depth = 0
    current = location.parent
    while current is not None:
        depth += 1
        current = current.parent
    return depth


def _outside(area: HomeArea, others: Iterable[HomeArea]) -> list[HomeArea]:
    """The parts of ``area`` that none of ``others`` cover."""
    pieces = [area]
    for other in others:
        remaining: list[HomeArea] = []
        for piece in pieces:
            ends_before = piece.end is not None and piece.end < other.start
            starts_after = other.end is not None and other.end < piece.start
            if ends_before or starts_after:
                remaining.append(piece)
                continue
            if piece.start < other.start:
                remaining.append(
                    HomeArea(piece.location_id, piece.start, other.start.plus(-1), False)
                )
            if other.end is not None and (piece.end is None or piece.end > other.end):
                remaining.append(HomeArea(piece.location_id, other.end.plus(1), piece.end, False))
        pieces = remaining
    return pieces
