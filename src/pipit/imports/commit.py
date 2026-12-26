"""Storing a finished import in the list: one undoable action, checked to export exactly as
the import's result, else nothing is stored. The sp. the import made from names that fit more
than one species are kept for Resolve splits in the same action (``ImportController``)."""

from __future__ import annotations

import sqlite3

from pipit.bsxm.writer import write_bsxm
from pipit.domain.report import Photo
from pipit.imports.session import ImportOutcome, ImportRun
from pipit.storage.database import ListDatabase
from pipit.storage.import_ops import store_import
from pipit.storage.repository import load_photos, load_report
from pipit.storage.sighting_ops import set_sps_to_resolve, sps_to_resolve


class ImportStoreError(RuntimeError):
    """The stored list didn't come out as the import's result; nothing was changed."""


def store(database: ListDatabase, run: ImportRun, outcome: ImportOutcome, label: str) -> None:
    with database.action(label) as connection:
        _take_in_new_links(connection, run)
        expected = write_bsxm(run.report)
        store_import(connection, run.report, run.original_sightings, outcome.removed,
                     outcome.added)  # fmt: skip
        if outcome.sp_to_resolve:
            # Added to any still waiting from an upgrade: Scythebill replaces them, but it
            # forgets them when its window closes, and Pipit keeps them until Done.
            pending = sps_to_resolve(connection) | frozenset(outcome.sp_to_resolve)
            set_sps_to_resolve(connection, pending)
        if write_bsxm(load_report(connection)) != expected:
            raise ImportStoreError("the stored list does not export as the import made it")


def _take_in_new_links(connection: sqlite3.Connection, run: ImportRun) -> None:
    """Photo links another app (``pipit.photo_links``) changed since the import read the list
    are kept, with the ones the import adds after them. Without this, storing the import would
    put back the old ones on trips and visits, and the check would fail for those on sightings."""
    now = _stored_photos(connection)
    if len(now) != len(run.loaded_photos):
        return  # changed in more than its links: the check says so
    for (item, loaded), stored in zip(run.loaded_photos, now, strict=True):
        if stored == loaded or item.photos[: len(loaded)] != loaded:
            continue
        have = {photo.uri for photo in stored}
        item.photos = stored + [p for p in item.photos[len(loaded) :] if p.uri not in have]


def _stored_photos(connection: sqlite3.Connection) -> list[list[Photo]]:
    """The photo links of every sighting, visit and trip, in ``ImportRun.loaded_photos``'s
    order."""
    photos = load_photos(connection)
    return [
        photos[owner].get(row, [])
        for table, owner in (
            ("sightings", "sighting_id"),
            ("visits", "visit_id"),
            ("trips", "trip_id"),
        )
        for (row,) in connection.execute(f"SELECT id FROM {table} ORDER BY ord")
    ]
