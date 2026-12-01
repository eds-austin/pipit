"""Bringing a stored list up to a newer data pack's taxonomy (the yearly upgrade).

A list kept in last year's eBird/Clements opens with this year's pack. Scythebill upgrades a
file as it loads it; Pipit does the same to the stored list, once, when it opens:

1. a snapshot (``pre-taxonomy-upgrade-<time>.zip``, never rotated away);
2. the list loaded and upgraded exactly as an imported file is (``pipit.upgrade.taxonomy``),
   and the changed taxa written back where they are (sightings keep their place and row);
3. the stored list exported and compared byte for byte with the upgraded one;
4. the one-time upgrades it hasn't had (``EBird2026States``), then Scythebill's on-load
   ``ReassignNewBuiltInLocations`` against the new pack's built-in locations.

It all happens in one transaction, so a failure leaves the list as it was. Undo history is
cleared (it refers to the old taxa), and so is any sp. left to resolve from an earlier
upgrade (the notice afterwards lists the new ones).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from pipit.bsxm.upgrades import STORED_LIST_UPGRADERS, apply_upgrades
from pipit.bsxm.writer import write_bsxm
from pipit.domain.locations import PredefinedLocations
from pipit.domain.report import ReportSet
from pipit.storage import backup
from pipit.storage.database import ListDatabase
from pipit.storage.ebird2026_states import NAME as EBIRD_2026_STATES
from pipit.storage.ebird2026_states import ebird_2026_states
from pipit.storage.location_ops import reassign_new_built_in_locations
from pipit.storage.repository import KIND_OF_TAXON, load_report
from pipit.storage.sighting_ops import set_taxon
from pipit.upgrade.taxonomy import TaxonomyUpgrader, UpgradeError, UpgradeTracker, taxonomy_label


class PackUpgradeError(RuntimeError):
    pass


@dataclass
class PackUpgrade:
    tracker: UpgradeTracker
    snapshot: Path
    upgrades_applied: list[str] = field(default_factory=list)
    #: Locations replaced by new built-in ones.
    reassigned: list[str] = field(default_factory=list)


def list_taxonomy(connection: sqlite3.Connection) -> str | None:
    row = connection.execute("SELECT value FROM meta WHERE key = 'taxonomy_id'").fetchone()
    return None if row is None else str(row[0])


def needs_upgrade(connection: sqlite3.Connection, base_taxonomy_id: str) -> bool:
    return list_taxonomy(connection) != base_taxonomy_id


def upgrade_stored_list(
    database: ListDatabase,
    upgrader: TaxonomyUpgrader,
    predefined: PredefinedLocations,
    backups_root: Path,
) -> PackUpgrade:
    """Upgrade the open list to the pack's taxonomy (see the module). Raises
    ``PackUpgradeError`` when it can't, leaving the list untouched."""
    connection = database.connection
    previous = list_taxonomy(connection)
    base_id = upgrader.pack.base_taxonomy_id
    if previous is None or previous not in upgrader.upgradable_from():
        raise PackUpgradeError(
            f"This list is in {taxonomy_label(previous or 'no taxonomy')}, and this data pack "
            f"({taxonomy_label(base_id)}) can't upgrade from it."
        )
    report = load_report(connection)
    try:
        tracker = upgrader.upgrade(report)
    except UpgradeError as error:
        raise PackUpgradeError(str(error)) from error
    applied = apply_upgrades(report)
    unported = [name for name in applied if name not in STORED_LIST_UPGRADERS]
    if unported:  # import ran these already; a stored list never needs them
        raise PackUpgradeError(f"the list still needs {', '.join(unported)}")
    expected = write_bsxm(report)
    snapshot = backup.snapshot(connection, database.path, backups_root, "taxonomy-upgrade")
    reassigned: list[str] = []
    with database.bulk(f"Upgrade to {tracker.base.name}") as writing:
        _write_taxa(writing, report)
        writing.execute("UPDATE meta SET value = ? WHERE key = 'taxonomy_id'", (base_id,))
        first: int = writing.execute(
            "SELECT coalesce(max(ord), -1) + 1 FROM one_time_upgrades"
        ).fetchone()[0]
        writing.executemany(
            "INSERT INTO one_time_upgrades(ord, name) VALUES (?, ?)",
            [(first + i, name) for i, name in enumerate(applied)],
        )
        if write_bsxm(load_report(writing)) != expected:
            raise PackUpgradeError("the upgraded list does not export identically; not upgraded")
        if EBIRD_2026_STATES in applied:  # one-time, so before the reassignment, as Scythebill
            ebird_2026_states(writing, predefined)
        reassigned = reassign_new_built_in_locations(writing, predefined)
        writing.execute("DELETE FROM sps_to_resolve")
        writing.execute("DELETE FROM undo_log")
        writing.execute("DELETE FROM undo_actions")
    return PackUpgrade(tracker, snapshot, applied, reassigned)


def _write_taxa(connection: sqlite3.Connection, report: ReportSet) -> None:
    """Write the upgraded report's taxa back: each base-taxonomy sighting where it is, and
    each custom checklist's entries (an upgrade may merge two)."""
    rows = [row for (row,) in connection.execute("SELECT id FROM sightings ORDER BY ord")]
    if len(rows) != len(report.sightings):
        raise PackUpgradeError("the list changed while it was being upgraded")
    stored = _stored_taxa(connection)
    for row, sighting in zip(rows, report.sightings, strict=True):
        if sighting.taxonomy_id is None and stored[row] != (
            KIND_OF_TAXON[sighting.taxon.type],
            sighting.taxon.ids,
            sighting.taxon.subspecies,
        ):
            set_taxon(connection, row, sighting.taxon)
    checklists = [row for (row,) in connection.execute("SELECT id FROM checklists ORDER BY ord")]
    for checklist, custom in zip(checklists, report.checklists, strict=True):
        connection.execute("DELETE FROM checklist_entries WHERE checklist_id = ?", (checklist,))
        connection.executemany(
            "INSERT INTO checklist_entries(checklist_id, ord, kind, taxon_ids, subspecies, "
            "status) VALUES (?, ?, ?, ?, ?, ?)",
            [(checklist, i, KIND_OF_TAXON[entry.taxon.type], ",".join(entry.taxon.ids),
              entry.taxon.subspecies, entry.status)
             for i, entry in enumerate(custom.entries)],
        )  # fmt: skip


def _stored_taxa(
    connection: sqlite3.Connection,
) -> dict[int, tuple[str, tuple[str, ...], str | None]]:
    parts: dict[int, list[str]] = {}
    for sighting, taxon_id in connection.execute(
        "SELECT sighting_id, taxon_id FROM sighting_taxa ORDER BY sighting_id, ord"
    ):
        parts.setdefault(sighting, []).append(taxon_id)
    return {
        row: (kind, (taxon_id,) if taxon_id is not None else tuple(parts.get(row, ())), subspecies)
        for row, kind, taxon_id, subspecies in connection.execute(
            "SELECT id, kind, taxon_id, subspecies FROM sightings"
        )
    }
