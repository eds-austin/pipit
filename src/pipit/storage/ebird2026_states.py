"""Scythebill's one-time upgrade ``EBird2026States``, on a stored list: eBird's 2026 changes to
states in South Korea, Moldova and Vietnam, and a few renames.

- **Renames** (``FixMultipleCountryNames``): a place with one of the codes takes its new
  name, and moves to the end of its parent's places (Scythebill re-adds it). If a sibling
  already has that name, the sibling's places and sightings move into it and the sibling goes
  (unless that would clash with a name inside it).
- **South Korea**: Gangwon-do and Jeju-do take new codes (KR-51, KR-50): each old place is
  merged into the new built-in one.
- **Moldova**: the old Chisinau (MD-CH) becomes a place of its own, "<name> (former raion)",
  without a code.
- **Vietnam**: provinces were merged in 2025. In two passes (so that codes that swap, like
  VN-33 and VN-66, don't collide), every old province becomes a code-less place, then either
  merges into its province's new built-in place, or (when absorbed) moves inside the province
  it now belongs to.

The steps are Scythebill's (``LocationReplacements``, ``PredefinedLocations.
getLocationByCodePossiblyCreating``) done with Pipit's location operations, which keep its
order of places and sightings.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from pipit.domain.locations import PREDEFINED_PREFIX, PredefinedLocation, PredefinedLocations
from pipit.domain.locations import create_id as _create_id
from pipit.storage import location_ops as ops
from pipit.storage.repository import load_locations

NAME = "EBird2026States"

#: Same-code renames: eBird code -> new name.
RENAMES = {
    "AR-B": "Buenos Aires Province", "SC-04": "Au Cap", "SC-13": "Grand'Anse Mahé",
    "SC-14": "Grand'Anse Praslin", "SC-16": "La Riviere Anglaise", "KR-11": "Seoul",
    "KR-26": "Busan", "KR-27": "Daegu", "KR-28": "Incheon", "KR-29": "Gwangju",
    "KR-30": "Daejeon", "KR-31": "Ulsan", "KR-41": "Gyeonggi-do", "KR-43": "Chungcheongbuk-do",
    "KR-44": "Chungcheongnam-do", "KR-45": "Jeollabuk-do", "KR-46": "Jeollanam-do",
    "KR-47": "Gyeongsangbuk-do", "KR-48": "Gyeongsangnam-do",
}  # fmt: skip
KOREA_RECODES = {"KR-42": "KR-51", "KR-49": "KR-50"}
MOLDOVA_LEGACY_CODE = "MD-CH"
#: Old code -> new code, for provinces that survive (some swap codes).
VIETNAM_SURVIVORS = {
    "VN-01": "VN-12", "VN-02": "VN-15", "VN-04": "VN-04", "VN-05": "VN-14", "VN-07": "VN-08",
    "VN-09": "VN-20", "VN-13": "VN-22", "VN-18": "VN-37", "VN-21": "VN-38", "VN-22": "VN-40",
    "VN-23": "VN-42", "VN-25": "VN-44", "VN-26": "VN-46", "VN-29": "VN-51", "VN-30": "VN-52",
    "VN-33": "VN-66", "VN-34": "VN-56", "VN-35": "VN-68", "VN-37": "VN-80", "VN-39": "VN-75",
    "VN-44": "VN-91", "VN-45": "VN-82", "VN-48": "VN-92", "VN-49": "VN-86", "VN-56": "VN-24",
    "VN-59": "VN-96", "VN-60": "VN-48", "VN-62": "VN-31", "VN-64": "VN-01", "VN-65": "VN-79",
    "VN-66": "VN-33", "VN-68": "VN-25", "VN-69": "VN-19", "VN-71": "VN-11",
}  # fmt: skip
#: Old code -> the code of the province that absorbed it.
VIETNAM_ABSORBED = {
    "VN-03": "VN-08", "VN-06": "VN-15", "VN-14": "VN-25", "VN-15": "VN-01", "VN-20": "VN-33",
    "VN-24": "VN-44", "VN-27": "VN-48", "VN-28": "VN-51", "VN-31": "VN-52", "VN-32": "VN-66",
    "VN-36": "VN-56", "VN-40": "VN-68", "VN-41": "VN-80", "VN-43": "VN-79", "VN-46": "VN-82",
    "VN-47": "VN-91", "VN-50": "VN-86", "VN-51": "VN-86", "VN-52": "VN-92", "VN-53": "VN-19",
    "VN-54": "VN-24", "VN-55": "VN-96", "VN-57": "VN-79", "VN-58": "VN-75", "VN-61": "VN-31",
    "VN-63": "VN-37", "VN-67": "VN-37", "VN-70": "VN-25", "VN-72": "VN-68", "VN-73": "VN-92",
}  # fmt: skip
#: ``UNUSUAL_PARENT_CODES``.
_UNUSUAL_PARENTS = {"CW": "BQ", "SX": "BQ"}


@dataclass(frozen=True, slots=True)
class _Pending:
    """A built-in place found in the predefined places but not added yet (``create``)."""

    parent: int | _Pending
    place: PredefinedLocation


@dataclass(frozen=True, slots=True)
class _New:
    """A new place of the user's (``Location.builder()`` without a code), not added yet."""

    parent: int
    name: str
    type: str | None


def ebird_2026_states(connection: sqlite3.Connection, predefined: PredefinedLocations) -> bool:
    """``EBird2026States.upgrade``; True if the list changed."""
    changed = _renames(connection)
    changed |= _korea(connection, predefined)
    changed |= _moldova(connection)
    changed |= _vietnam(connection, predefined)
    return changed


# ------------------------------------------------------------------ the location set


def _by_code(connection: sqlite3.Connection, code: str) -> list[int]:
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


def _possibly_creating(connection: sqlite3.Connection, predefined: PredefinedLocations,
                       code: str) -> int | _Pending | None:  # fmt: skip
    """``getLocationByCodePossiblyCreating``: the place with the code (the last added), or a
    built-in one to create under its parent (found, or itself to create, by code)."""
    found = _by_code(connection, code)
    if found:
        return found[-1]
    hyphen = code.rfind("-")
    parent_code = _UNUSUAL_PARENTS.get(code) if hyphen < 0 else code[:hyphen]
    if parent_code is None:
        return None
    for parent in _by_code(connection, parent_code):
        place = _predefined_child(connection, predefined, parent, code)
        if place is not None:
            return _Pending(parent, place)
    pending_parent = _possibly_creating(connection, predefined, parent_code)
    if pending_parent is None or isinstance(pending_parent, _Pending):
        return None  # a parent not in the list has no predefined children to look in
    place = _predefined_child(connection, predefined, pending_parent, code)
    return None if place is None else _Pending(pending_parent, place)


def _ensure(connection: sqlite3.Connection, place: int | _Pending | _New) -> int:
    """``ensureAdded``: add the place (at the end of its parent's) unless it's in already."""
    if isinstance(place, int):
        return place
    ids = {xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM locations")}
    if isinstance(place, _New):
        parent, name, place_type, code = place.parent, place.name, place.type, None
        xml_id = _create_id(name, ids)
    else:
        parent = _ensure(connection, place.parent)
        name, place_type, code = place.place.name, place.place.type, place.place.code
        xml_id = _create_id(name, ids, PREDEFINED_PREFIX, code)
    connection.execute(
        "INSERT INTO locations(xml_id, parent_id, ord, type, name, ebird_code) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (xml_id, parent, ops.next_order(connection, parent), place_type, name, code),
    )  # fmt: skip
    return ops.row_of(connection, xml_id)


def _replace(connection: sqlite3.Connection, new: int | _Pending | _New, old: int) -> int:
    """``LocationReplacements.replaceLocation(new, old)``: the old place is renamed (freeing
    its name) and loses its code, the new one is added, and the old one merged into it."""
    source = ops.location_row(connection, old)
    connection.execute("UPDATE locations SET name = ?, ebird_code = NULL WHERE id = ?",
                       (ops.MERGED_PREFIX + source.name, old))  # fmt: skip
    row = _ensure(connection, new)
    ops.merge_location(connection, old, row)
    return row


# ------------------------------------------------------------------ the steps


def _renames(connection: sqlite3.Connection) -> bool:
    changed = False
    for code, name in RENAMES.items():
        for row in _by_code(connection, code):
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


def _korea(connection: sqlite3.Connection, predefined: PredefinedLocations) -> bool:
    changed = False
    for old_code, new_code in KOREA_RECODES.items():
        for old in _by_code(connection, old_code):
            new = _possibly_creating(connection, predefined, new_code)
            if new is None or new == old:
                continue
            _replace(connection, new, old)
            changed = True
    return changed


def _moldova(connection: sqlite3.Connection) -> bool:
    changed = False
    for row in _by_code(connection, MOLDOVA_LEGACY_CODE):
        state = ops.location_row(connection, row)
        assert state.parent is not None
        legacy = _New(state.parent, state.name + " (former raion)", _type(connection, row))
        _replace(connection, legacy, row)
        changed = True
    return changed


def _vietnam(connection: sqlite3.Connection, predefined: PredefinedLocations) -> bool:
    codes = [*VIETNAM_SURVIVORS, *(c for c in VIETNAM_ABSORBED if c not in VIETNAM_SURVIVORS)]
    if not any(_by_code(connection, code) for code in codes):
        return False
    # Vacate: every old province becomes a code-less place of the same name.
    holders: dict[str, int] = {}
    for code in codes:
        for old in _by_code(connection, code):
            state = ops.location_row(connection, old)
            assert state.parent is not None
            holders[code] = _replace(connection, _New(state.parent, state.name,
                                                      _type(connection, old)), old)  # fmt: skip
    # Reassign: into the province's new built-in place, or inside the one that absorbed it.
    for code, holder in holders.items():
        survivor = VIETNAM_SURVIVORS.get(code)
        if survivor is not None:
            new = _possibly_creating(connection, predefined, survivor)
            if new is not None:
                _replace(connection, new, holder)
            continue
        parent = _possibly_creating(connection, predefined, VIETNAM_ABSORBED[code])
        if parent is not None:
            ops.move_location(connection, holder, _ensure(connection, parent))
    return True
