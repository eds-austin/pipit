"""Changing one sighting from the browse screens (each call runs inside the caller's
``ListDatabase.action``, so it is one undo step).

The details are Scythebill's ``SightingInfo``: count (an ``ApproximateNumber`` such as "12"
or "~20"; empty means present), the six flags, status, breeding code and notes. Its place
and date change through Enter sightings (editing the visit), as in Scythebill; its taxon
changes here only when a sp. is resolved (``change_taxa``).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from pipit.domain.report import BREEDING_CODES, SIGHTING_STATUSES
from pipit.domain.values import ApproximateNumber
from pipit.storage.emptied_trips import delete_emptied_trips, trips_of
from pipit.storage.errors import EditRefusedError
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.taxon_rows import encode, joined, part_rows, split

FLAGS = ("heard_only", "male", "female", "adult", "immature", "photographed")


class SightingError(EditRefusedError):
    pass


@dataclass(frozen=True, slots=True)
class SightingDetails:
    count: str = ""
    heard_only: bool = False
    male: bool = False
    female: bool = False
    adult: bool = False
    immature: bool = False
    photographed: bool = False
    status: str = "none"
    breeding: str = ""
    notes: str = ""


def read_details(connection: sqlite3.Connection, sighting_id: int) -> SightingDetails:
    found = connection.execute(
        "SELECT count, heard_only, male, female, adult, immature, photographed, status, "
        "breeding, description FROM sightings WHERE id = ?",
        (sighting_id,),
    ).fetchone()
    if found is None:
        raise SightingError("That sighting no longer exists.")
    count, heard_only, male, female, adult, immature, photographed, status, breeding, notes = found
    return SightingDetails(
        count=count or "", heard_only=bool(heard_only), male=bool(male), female=bool(female),
        adult=bool(adult), immature=bool(immature), photographed=bool(photographed),
        status=status, breeding=breeding, notes=notes or "",
    )  # fmt: skip


def update_details(
    connection: sqlite3.Connection, sighting_id: int, details: SightingDetails
) -> None:
    text = details.count.strip()
    count = None
    if text and text.lower() != "x":
        parsed = ApproximateNumber.parse(text)
        if parsed is None:
            raise SightingError(f"“{text}” isn't a count (try 12, ~20 or >100).")
        count = str(parsed)
    if details.status not in SIGHTING_STATUSES:
        raise SightingError(f"Unknown status {details.status}.")
    if details.breeding not in BREEDING_CODES:
        raise SightingError(f"Unknown breeding code {details.breeding}.")
    cursor = connection.execute(
        "UPDATE sightings SET count = ?, heard_only = ?, male = ?, female = ?, adult = ?, "
        "immature = ?, photographed = ?, status = ?, breeding = ?, description = ? "
        "WHERE id = ?",
        (count, *(int(getattr(details, flag)) for flag in FLAGS), details.status,
         details.breeding, details.notes.rstrip() or None, sighting_id),
    )  # fmt: skip
    if cursor.rowcount == 0:
        raise SightingError("That sighting no longer exists.")


def delete_sighting(connection: sqlite3.Connection, sighting_id: int) -> None:
    """Its sp. parts, observers and photos go with it (foreign keys cascade)."""
    if remove_sightings(connection, "id = ?", (sighting_id,)) == 0:
        raise SightingError("That sighting no longer exists.")


def remove_sightings(connection: sqlite3.Connection, where: str,
                     params: tuple[object, ...]) -> int:  # fmt: skip
    """Delete the sightings matching ``where`` as Scythebill's ``mutator().removing(...)``
    does: a visit they were on that has no sightings left loses its details
    (``ReportSetMutatorImpl``; a sighting's visit is its place, date and time), and so does a
    trip they were part of that has none left (``deleteEmptiedTrips``). Returns how many
    went."""
    ids = [row for (row,) in connection.execute(f"SELECT id FROM sightings WHERE {where}", params)]
    trips = trips_of(connection, ids)
    keys = set(connection.execute(
        f"SELECT location_xml_id, date, coalesce(time, '') FROM sightings WHERE ({where}) "
        "AND location_xml_id IS NOT NULL AND date IS NOT NULL",
        params,
    ).fetchall())  # fmt: skip
    removed = connection.execute(f"DELETE FROM sightings WHERE {where}", params).rowcount
    drop_emptied_visits(connection, keys)
    delete_emptied_trips(connection, trips)
    return removed


def visit_keys(connection: sqlite3.Connection,
               sighting_ids: Iterable[int]) -> set[tuple[str, str, str]]:  # fmt: skip
    """The visits (place, date, time; '' for none) the sightings are on: those with both a
    place and a date."""
    ids = list(sighting_ids)
    if not ids:
        return set()
    return set(connection.execute(
        "SELECT location_xml_id, date, coalesce(time, '') FROM sightings "
        "WHERE id IN (SELECT value FROM json_each(?)) "
        "AND location_xml_id IS NOT NULL AND date IS NOT NULL",
        (json.dumps(ids),),
    ).fetchall())  # fmt: skip


def drop_emptied_visits(connection: sqlite3.Connection,
                        keys: Iterable[tuple[str, str, str]]) -> None:  # fmt: skip
    """Each visit of ``keys`` with no sightings left loses its details
    (``ReportSetMutatorImpl``)."""
    for location, date, time in keys:
        if connection.execute(
            "SELECT 1 FROM sightings WHERE location_xml_id = ? AND date = ? "
            "AND coalesce(time, '') = ? LIMIT 1",
            (location, date, time),
        ).fetchone() is None:  # fmt: skip
            connection.execute(
                "DELETE FROM visits WHERE location_xml_id = ? AND date = ? AND start_time = ?",
                (location, date, time),
            )


def move_to_end(connection: sqlite3.Connection, sighting_ids: list[int]) -> None:
    """Scythebill's remove-and-add: the sightings go to the end, in their order."""
    first: int = connection.execute("SELECT coalesce(max(ord), -1) + 1 FROM sightings").fetchone()[
        0
    ]
    for offset, sighting in enumerate(sighting_ids):
        connection.execute("UPDATE sightings SET ord = ? WHERE id = ?", (first + offset, sighting))


def set_taxon(connection: sqlite3.Connection, sighting: int, taxon: SightingTaxon,
              taxonomy_id: str | None = None) -> None:  # fmt: skip
    """Give a sighting a new taxon where it is (its place in the list kept). It must be in
    ``taxonomy_id`` (None: the base taxonomy)."""
    stored = encode(taxon)
    cursor = connection.execute(
        "UPDATE sightings SET kind = ?, taxon_id = ?, subspecies = ? "
        "WHERE id = ? AND taxonomy_id IS ?",
        (stored.kind, stored.taxon_id, stored.subspecies, sighting, taxonomy_id),
    )
    if cursor.rowcount == 0:
        raise SightingError("That sighting no longer exists.")
    connection.execute("DELETE FROM sighting_taxa WHERE sighting_id = ?", (sighting,))
    connection.executemany(
        "INSERT INTO sighting_taxa(sighting_id, ord, taxon_id) VALUES (?, ?, ?)",
        part_rows(sighting, stored),
    )


def change_taxa(connection: sqlite3.Connection, changes: list[tuple[int, SightingTaxon]],
                taxonomy_id: str | None = None) -> None:  # fmt: skip
    """Give each sighting its new taxon, in ``taxonomy_id`` (None: the base taxonomy), as
    Scythebill's ``removing(...).adding(...)`` does: the changed sightings go to the end, in
    this order."""
    for sighting, taxon in changes:
        set_taxon(connection, sighting, taxon, taxonomy_id)
    move_to_end(connection, [sighting for sighting, _ in changes])


# ------------------------------------------------------------------ sp. to resolve


def sps_to_resolve(connection: sqlite3.Connection) -> frozenset[SightingTaxon]:
    """The sp. a taxonomy upgrade left to resolve (empty when there are none)."""
    return frozenset(
        split("sp", ids, None)
        for (ids,) in connection.execute("SELECT taxon_ids FROM sps_to_resolve")
    )


def set_sps_to_resolve(connection: sqlite3.Connection, taxa: frozenset[SightingTaxon]) -> None:
    connection.execute("DELETE FROM sps_to_resolve")
    connection.executemany(
        "INSERT INTO sps_to_resolve(taxon_ids) VALUES (?)", sorted((joined(t),) for t in taxa)
    )
