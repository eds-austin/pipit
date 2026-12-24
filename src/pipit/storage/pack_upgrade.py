"""Bringing a stored list up to a newer data pack: its taxonomy (the yearly upgrade), its
places, or both.

A list kept in last year's eBird/Clements, or one that hasn't had an upgrade of places this pack
can do (``pipit.storage.place_upgrades``), opens with a newer pack. Scythebill upgrades a file as
it loads it; Pipit does the same to the stored list, once, when it opens:

1. a snapshot (``pre-taxonomy-upgrade-<time>.zip`` or, when only places change,
   ``pre-places-upgrade-<time>.zip``; never rotated away);
2. if its taxonomy is older, the list loaded and upgraded exactly as an imported file is
   (``pipit.upgrade.taxonomy``), and the changed taxa written back where they are (sightings
   keep their place and row);
3. the one-time upgrades it hasn't had recorded, and the stored list exported and compared byte
   for byte with the upgraded one;
4. those upgrades done, then Scythebill's on-load ``ReassignNewBuiltInLocations`` against the
   new pack's built-in locations.

It all happens in one transaction, so a failure leaves the list as it was. Undo history is
cleared (it refers to the old taxa and places). After a taxonomy upgrade so is any sp. left to
resolve from an earlier one (the notice afterwards lists the new ones).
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
from pipit.storage.errors import EditRefusedError
from pipit.storage.location_ops import reassign_new_built_in_locations
from pipit.storage.place_upgrades import (
    PlaceChanges,
    named_places,
    pending_upgrades,
    place_changes,
    run_place_upgrades,
    unavailable_upgrades,
)
from pipit.storage.repository import load_report
from pipit.storage.sighting_ops import set_taxon
from pipit.upgrade.taxonomy import TaxonomyUpgrader, UpgradeError, UpgradeTracker
from pipit_taxonomy.taxa.taxon_rows import decode, joined_row, taxon_columns
from pipit_taxonomy.upgrade.mapping import taxonomy_label


class PackUpgradeError(RuntimeError):
    pass


@dataclass
class PackUpgrade:
    #: The taxonomy upgrade; None when only places changed.
    tracker: UpgradeTracker | None
    snapshot: Path
    #: The one-time upgrades done, by the names recorded.
    upgrades_applied: list[str] = field(default_factory=list)
    #: What became of the list's places.
    places: PlaceChanges = field(default_factory=PlaceChanges)


def list_taxonomy(connection: sqlite3.Connection) -> str | None:
    row = connection.execute("SELECT value FROM meta WHERE key = 'taxonomy_id'").fetchone()
    return None if row is None else str(row[0])


def needs_upgrade(connection: sqlite3.Connection, base_taxonomy_id: str,
                  predefined: PredefinedLocations | None = None) -> bool:  # fmt: skip
    """Whether the list is in another taxonomy than the pack's, or hasn't had an upgrade of
    places that the pack can do."""
    if list_taxonomy(connection) != base_taxonomy_id:
        return True
    return predefined is not None and bool(pending_upgrades(connection, predefined))


def upgrade_stored_list(
    database: ListDatabase,
    upgrader: TaxonomyUpgrader,
    predefined: PredefinedLocations,
    backups_root: Path,
) -> PackUpgrade:
    """Upgrade the open list to the pack's taxonomy and places (see the module). Raises
    ``PackUpgradeError`` when it can't, leaving the list untouched."""
    try:
        return _upgrade(database, upgrader, predefined, backups_root)
    except (UpgradeError, EditRefusedError, sqlite3.Error, OSError) as error:
        raise PackUpgradeError(f"the list couldn't be upgraded: {error}") from error


def _upgrade(
    database: ListDatabase,
    upgrader: TaxonomyUpgrader,
    predefined: PredefinedLocations,
    backups_root: Path,
) -> PackUpgrade:
    connection = database.connection
    previous = list_taxonomy(connection)
    base_id = upgrader.pack.base_taxonomy_id
    new_taxonomy = previous != base_id
    if new_taxonomy and (previous is None or previous not in upgrader.upgradable_from()):
        raise PackUpgradeError(
            f"This list is in {taxonomy_label(previous or 'no taxonomy')}, and this data pack "
            f"({taxonomy_label(base_id)}) can't upgrade from it."
        )
    report = load_report(connection)
    tracker = upgrader.upgrade(report) if new_taxonomy else None
    if tracker is None:
        applied = pending_upgrades(connection, predefined)
        report.one_time_upgrades += applied
    else:
        applied = apply_upgrades(report, unavailable_upgrades(predefined))
        unported = [name for name in applied if name not in STORED_LIST_UPGRADERS]
        if unported:  # import ran these already; a stored list never needs them
            raise PackUpgradeError(f"the list still needs {', '.join(unported)}")
    expected = write_bsxm(report)
    operation = "places-upgrade" if tracker is None else "taxonomy-upgrade"
    snapshot = backup.snapshot(connection, database.path, backups_root, operation)
    label = "Upgrade places" if tracker is None else f"Upgrade to {tracker.base.name}"
    with database.bulk(label) as writing:
        if tracker is not None:
            _write_taxa(writing, report)
            writing.execute("UPDATE meta SET value = ? WHERE key = 'taxonomy_id'", (base_id,))
            writing.execute("DELETE FROM sps_to_resolve")
        first: int = writing.execute(
            "SELECT coalesce(max(ord), -1) + 1 FROM one_time_upgrades"
        ).fetchone()[0]
        writing.executemany(
            "INSERT INTO one_time_upgrades(ord, name) VALUES (?, ?)",
            [(first + i, name) for i, name in enumerate(applied)],
        )
        if write_bsxm(load_report(writing)) != expected:
            raise PackUpgradeError("the upgraded list does not export identically; not upgraded")
        before = named_places(writing)
        run_place_upgrades(writing, applied, predefined)
        reassign_new_built_in_locations(writing, predefined)
        places = place_changes(before, named_places(writing))
        writing.execute("DELETE FROM undo_log")
        writing.execute("DELETE FROM undo_actions")
    return PackUpgrade(tracker, snapshot, applied, places)


def _write_taxa(connection: sqlite3.Connection, report: ReportSet) -> None:
    """Write the upgraded report's taxa back: each base-taxonomy sighting where it is, and
    each custom checklist's entries (an upgrade may merge two)."""
    rows = [row for (row,) in connection.execute("SELECT id FROM sightings ORDER BY ord")]
    if len(rows) != len(report.sightings):
        raise PackUpgradeError("the list changed while it was being upgraded")
    stored = {
        row: decode(*columns)
        for row, *columns in connection.execute(f"SELECT id, {taxon_columns()} FROM sightings")
    }
    for row, sighting in zip(rows, report.sightings, strict=True):
        if sighting.taxonomy_id is None and stored[row] != sighting.taxon:
            set_taxon(connection, row, sighting.taxon)
    checklists = [row for (row,) in connection.execute("SELECT id FROM checklists ORDER BY ord")]
    for checklist, custom in zip(checklists, report.checklists, strict=True):
        connection.execute("DELETE FROM checklist_entries WHERE checklist_id = ?", (checklist,))
        connection.executemany(
            "INSERT INTO checklist_entries(checklist_id, ord, kind, taxon_ids, subspecies, "
            "status) VALUES (?, ?, ?, ?, ?, ?)",
            [(checklist, i, *joined_row(entry.taxon), entry.status)
             for i, entry in enumerate(custom.entries)],
        )  # fmt: skip
