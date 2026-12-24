"""The steps Scythebill's one-time upgrades of places are made of, on a stored list: renames,
new codes, places that lose their code, and built-in places created when they're needed.

They are Scythebill's (``FixMultipleCountryNames``, ``LocationReplacements``,
``PredefinedLocations.getLocationByCodePossiblyCreating``) done with Pipit's location operations,
which keep its order of places and sightings. The upgrades are ``pipit.storage.ebird2026_states``
and ``pipit.storage.late_2026_places``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from pipit.domain.locations import (
    PREDEFINED_PREFIX,
    PredefinedLocation,
    PredefinedLocations,
    create_id,
)
from pipit.storage import location_ops as ops
from pipit.storage.errors import EditRefusedError
from pipit.storage.repository import load_locations

#: ``UNUSUAL_PARENT_CODES``.
_UNUSUAL_PARENTS = {"CW": "BQ", "SX": "BQ"}


@dataclass(frozen=True, slots=True)
class Pending:
    """A built-in place found in the predefined places but not added yet (``create``)."""

    parent: int | Pending
    place: PredefinedLocation


@dataclass(frozen=True, slots=True)
class NewPlace:
    """A new place of the user's (``Location.builder()`` without a code), not added yet."""

    parent: int
    name: str
    type: str | None


# ------------------------------------------------------------------ the location set


def by_code(connection: sqlite3.Connection, code: str) -> list[int]:
    """``getLocationsByCode``, in the order the places were added. (A US state stores its
    code without "US-"; no code looked up here is a US state's.)"""
    return [row for (row,) in connection.execute(
        "SELECT id FROM locations WHERE ebird_code = ? ORDER BY id", (code,))]  # fmt: skip


def _type(connection: sqlite3.Connection, row: int) -> str | None:
    found = connection.execute("SELECT type FROM locations WHERE id = ?", (row,)).fetchone()
    return None if found is None else found[0]


def _predefined_child(connection: sqlite3.Connection, predefined: PredefinedLocations,
                      parent: int, code: str) -> PredefinedLocation | None:  # fmt: skip
    """``getPredefinedLocationChildByCode``."""
    xml_id = ops.row_of_id(connection, parent)
    stack = load_locations(connection)
    while stack:
        location = stack.pop()
        if location.id == xml_id:
            return next((p for p in predefined.children(location) if p.code == code), None)
        stack.extend(location.children)
    return None


def possibly_creating(connection: sqlite3.Connection, predefined: PredefinedLocations,
                      code: str) -> int | Pending | None:  # fmt: skip
    """``getLocationByCodePossiblyCreating``: the place with the code (the last added), or a
    built-in one to create under its parent (found, or itself to create, by code)."""
    found = by_code(connection, code)
    if found:
        return found[-1]
    hyphen = code.rfind("-")
    parent_code = _UNUSUAL_PARENTS.get(code) if hyphen < 0 else code[:hyphen]
    if parent_code is None:
        return None
    for parent in by_code(connection, parent_code):
        place = _predefined_child(connection, predefined, parent, code)
        if place is not None:
            return Pending(parent, place)
    pending_parent = possibly_creating(connection, predefined, parent_code)
    if pending_parent is None or isinstance(pending_parent, Pending):
        return None  # a parent not in the list has no predefined children to look in
    place = _predefined_child(connection, predefined, pending_parent, code)
    return None if place is None else Pending(pending_parent, place)


def ensure(connection: sqlite3.Connection, place: int | Pending | NewPlace) -> int:
    """``ensureAdded``: add the place (at the end of its parent's) unless it's in already.
    Refused, as Scythebill refuses it, when a sibling has its name."""
    if isinstance(place, int):
        return place
    ids = {xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM locations")}
    if isinstance(place, NewPlace):
        parent, name, place_type, code = place.parent, place.name, place.type, None
        xml_id = create_id(name, ids)
    else:
        parent = ensure(connection, place.parent)
        name, place_type, code = place.place.name, place.place.type, place.place.code
        xml_id = create_id(name, ids, PREDEFINED_PREFIX, code)
    if connection.execute("SELECT 1 FROM locations WHERE parent_id = ? AND name = ?",
                          (parent, name)).fetchone():  # fmt: skip
        inside = ops.location_row(connection, parent).name
        raise EditRefusedError(
            f"eBird's new {name} can't be added, as {inside} already has a location of yours "
            "with that name"
        )
    connection.execute(
        "INSERT INTO locations(xml_id, parent_id, ord, type, name, ebird_code) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (xml_id, parent, ops.next_order(connection, parent), place_type, name, code),
    )  # fmt: skip
    return ops.row_of(connection, xml_id)


def replace(connection: sqlite3.Connection, new: int | Pending | NewPlace, old: int) -> int:
    """``LocationReplacements.replaceLocation(new, old)``: the old place is renamed (freeing
    its name) and loses its code, the new one is added, and the old one merged into it."""
    source = ops.location_row(connection, old)
    connection.execute("UPDATE locations SET name = ?, ebird_code = NULL WHERE id = ?",
                       (ops.MERGED_PREFIX + source.name, old))  # fmt: skip
    row = ensure(connection, new)
    ops.merge_location(connection, old, row)
    return row


# ------------------------------------------------------------------ the steps


def rename(connection: sqlite3.Connection, names: Mapping[str, str]) -> bool:
    """``FixMultipleCountryNames.upgrade``: each place with one of the codes takes its new name,
    and moves to the end of its parent's places (Scythebill re-adds it). If a sibling already has
    that name, the sibling's places and sightings move into it and the sibling goes (unless that
    would clash with a name inside it)."""
    changed = False
    for code, name in names.items():
        for row in by_code(connection, code):
            if ops.location_row(connection, row).name != name:
                _fix_name(connection, row, name)
                changed = True
    return changed


def _fix_name(connection: sqlite3.Connection, row: int, name: str) -> None:
    """``FixMultipleCountryNames.fixName``."""
    location = ops.location_row(connection, row)
    assert location.parent is not None
    existing = ops.child_named(connection, location.parent, name)
    if existing is not None:
        if ops.child_named(connection, row, name) is not None:
            return
        children = ops.children(connection, existing.row)
        if any(ops.child_named(connection, row, child.name) is not None for child in children):
            return
        for child in children:
            ops.reparent(connection, child.row, row)
        ops.reparent(connection, existing.row, row)
        connection.execute("UPDATE locations SET name = ?, ebird_code = NULL WHERE id = ?",
                           (ops.MERGED_PREFIX + existing.name, existing.row))  # fmt: skip
        ops.delete_location(connection, existing.row)
    # ReportSet.replaceLocation: the renamed place is added again, at the end of its parent's
    connection.execute("UPDATE locations SET name = ? WHERE id = ?", (name, row))
    ops.reparent(connection, row, location.parent)


def recode(connection: sqlite3.Connection, predefined: PredefinedLocations,
           codes: Mapping[str, str]) -> bool:  # fmt: skip
    """Each place with an old code is merged into the built-in place with its new one."""
    changed = False
    for old_code, new_code in codes.items():
        for old in by_code(connection, old_code):
            new = possibly_creating(connection, predefined, new_code)
            if new is None or new == old:
                continue
            replace(connection, new, old)
            changed = True
    return changed


def without_code(connection: sqlite3.Connection, row: int, *, name: str | None = None,
                 place_type: str | None = None) -> int:  # fmt: skip
    """The place in ``row`` becomes one of the user's, without a code, where it was: its own
    name and type unless given others. Returns its new row."""
    location = ops.location_row(connection, row)
    assert location.parent is not None
    return replace(connection, NewPlace(location.parent, name or location.name,
                                        place_type or _type(connection, row)), row)  # fmt: skip


def remove_codes(connection: sqlite3.Connection, codes: Iterable[str]) -> bool:
    """Every place with one of the codes becomes one of the user's (``without_code``)."""
    changed = False
    for code in codes:
        for row in by_code(connection, code):
            without_code(connection, row)
            changed = True
    return changed
