"""Scythebill's one-time upgrade ``EBird2026States``, on a stored list: eBird's 2026 changes to
states in South Korea, Moldova and Vietnam, and a few renames.

- **Renames**: a place with one of the codes takes its new name (``place_steps.rename``).
- **South Korea**: Gangwon-do and Jeju-do take new codes (KR-51, KR-50): each old place is
  merged into the new built-in one.
- **Moldova**: the old Chisinau (MD-CH) becomes a place of its own, "<name> (former raion)",
  without a code.
- **Vietnam**: provinces were merged in 2025. In two passes (so that codes that swap, like
  VN-33 and VN-66, don't collide), every old province becomes a code-less place, then either
  merges into its province's new built-in place, or (when absorbed) moves inside the province
  it now belongs to.

The steps shared with other upgrades are in ``pipit.storage.place_steps``.
"""

from __future__ import annotations

import sqlite3

from pipit.domain.locations import PredefinedLocations
from pipit.storage import location_ops as ops
from pipit.storage.place_steps import (
    by_code,
    ensure,
    possibly_creating,
    recode,
    rename,
    replace,
    without_code,
)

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


def ebird_2026_states(connection: sqlite3.Connection, predefined: PredefinedLocations) -> bool:
    """``EBird2026States.upgrade``; True if the list changed."""
    changed = rename(connection, RENAMES)
    changed |= recode(connection, predefined, KOREA_RECODES)
    changed |= _moldova(connection)
    changed |= _vietnam(connection, predefined)
    return changed


def _moldova(connection: sqlite3.Connection) -> bool:
    changed = False
    for row in by_code(connection, MOLDOVA_LEGACY_CODE):
        name = ops.location_row(connection, row).name + " (former raion)"
        without_code(connection, row, name=name)
        changed = True
    return changed


def _vietnam(connection: sqlite3.Connection, predefined: PredefinedLocations) -> bool:
    codes = [*VIETNAM_SURVIVORS, *(c for c in VIETNAM_ABSORBED if c not in VIETNAM_SURVIVORS)]
    if not any(by_code(connection, code) for code in codes):
        return False
    # Vacate: every old province becomes a code-less place of the same name.
    holders: dict[str, int] = {}
    for code in codes:
        for old in by_code(connection, code):
            holders[code] = without_code(connection, old)
    # Reassign: into the province's new built-in place, or inside the one that absorbed it.
    for code, holder in holders.items():
        survivor = VIETNAM_SURVIVORS.get(code)
        if survivor is not None:
            new = possibly_creating(connection, predefined, survivor)
            if new is not None:
                replace(connection, new, holder)
            continue
        parent = possibly_creating(connection, predefined, VIETNAM_ABSORBED[code])
        if parent is not None:
            ops.move_location(connection, holder, ensure(connection, parent))
    return True
