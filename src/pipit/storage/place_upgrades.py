"""The one-time upgrades of places that Pipit does on a stored list, and which of them this data
pack can do."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Container
from dataclasses import dataclass, field

from pipit.bsxm.upgrades import ONE_TIME_UPGRADERS, STORED_LIST_UPGRADERS
from pipit.domain.locations import PredefinedLocations
from pipit.storage import ebird2026_states, late_2026_places

#: By the name recorded in the file.
_UPGRADES: dict[str, Callable[[sqlite3.Connection, PredefinedLocations], bool]] = {
    ebird2026_states.NAME: ebird2026_states.ebird_2026_states,
    late_2026_places.COUNTRY_NAMES_2026: late_2026_places.country_names_2026,
    late_2026_places.EBIRD_LATE_2026_STATES: late_2026_places.ebird_late_2026_states,
    late_2026_places.UK_AND_IRELAND_COUNTIES: late_2026_places.uk_and_ireland_counties,
}
#: The upgrades that need a pack with eBird's late-2026 places, and the places that show it.
_LATE_2026 = frozenset({late_2026_places.COUNTRY_NAMES_2026,
                        late_2026_places.EBIRD_LATE_2026_STATES,
                        late_2026_places.UK_AND_IRELAND_COUNTIES})  # fmt: skip
_LATE_2026_PLACES = ("DK-01", "GB-ENG-IOS", "IE-C-GY", "IE-L-DN", "IE-M-CK", "IE-M-TY")


def unavailable_upgrades(predefined: PredefinedLocations | None) -> frozenset[str]:
    """The upgrades that can't be done with these built-in places, so must not be recorded as
    done either: a newer pack does them."""
    if predefined is not None and all(predefined.has_code(code) for code in _LATE_2026_PLACES):
        return frozenset()
    return _LATE_2026


def pending_upgrades(connection: sqlite3.Connection,
                     predefined: PredefinedLocations) -> list[str]:  # fmt: skip
    """The upgrades of places a stored list hasn't had and this pack can do, in order."""
    done = {name for (name,) in connection.execute("SELECT name FROM one_time_upgrades")}
    done |= unavailable_upgrades(predefined)
    return [name for name in ONE_TIME_UPGRADERS
            if name in STORED_LIST_UPGRADERS and name not in done]  # fmt: skip


def run_place_upgrades(connection: sqlite3.Connection, names: Container[str],
                       predefined: PredefinedLocations) -> None:  # fmt: skip
    """Do those of ``names`` that change places, in Scythebill's order. One-time upgrades run
    before ``ReassignNewBuiltInLocations``."""
    for name in ONE_TIME_UPGRADERS:
        if name in names and name in STORED_LIST_UPGRADERS:
            _UPGRADES[name](connection, predefined)


# ------------------------------------------------------------------ what changed, for the notice


@dataclass(frozen=True, slots=True)
class PlaceChanges:
    """What an upgrade did to a list's places, by name, each in the list's order."""

    #: Old name, new name.
    renamed: list[tuple[str, str]] = field(default_factory=list)
    #: Built-in places that are now the user's own, without an eBird code.
    now_custom: list[str] = field(default_factory=list)
    #: Built-in places the list didn't have.
    now_built_in: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.renamed or self.now_custom or self.now_built_in)


type NamedPlaces = dict[int, tuple[str, str | None]]


def named_places(connection: sqlite3.Connection) -> NamedPlaces:
    """Every place's name and eBird code, by its row: a renamed place keeps its row. (A file ID
    can pass to another place, as when two Vietnamese provinces swap codes.)"""
    return {row: (name, code) for row, name, code in connection.execute(
        "SELECT id, name, ebird_code FROM locations ORDER BY id")}  # fmt: skip


def place_changes(before: NamedPlaces, after: NamedPlaces) -> PlaceChanges:
    built_in = {name for name, code in before.values() if code is not None}
    renamed, added = [], []
    for row, (name, code) in after.items():
        old_name, old_code = before.get(row, (name, None))
        if row not in before or old_code != code:
            added.append((name, code))
        elif old_name != name:
            renamed.append((old_name, name))
    return PlaceChanges(
        renamed=renamed,
        now_custom=[name for name, code in added if code is None],
        now_built_in=[name for name, code in added if code is not None and name not in built_in],
    )
