"""Editing one sighting's details, as ``SightingEditor.qml`` does wherever it's shown (the
Species screen, the checklist status report): its details for the editor, and saving or
deleting it as one undo step. Place, date and species change through its visit."""

from __future__ import annotations

import sqlite3
from typing import Any

from pipit.browse.species import SightingRow
from pipit.domain.report import BREEDING_CODES, SIGHTING_STATUSES
from pipit.storage import sighting_ops
from pipit.storage.sighting_ops import SightingDetails, SightingError
from pipit.ui.backend.app_controller import AppController

#: Status labels, as Scythebill shows them (``Messages.getText(SightingStatus)``).
STATUS_LABELS = {
    "none": "(None)", "notAccepted": "Not accepted", "bvd": "Better view desired",
    "intro": "Introduced", "provisionallyIntroduced": "Provisionally introduced",
    "notEstablished": "Not established",
    "restrained": "Restrained", "domestic": "Domestic", "idUncertain": "Uncertain ID",
    "unsatisfactoryViews": "Unsatisfactory views", "notByMe": "Not by me", "dead": "Dead",
    "signs": "Signs only",
}  # fmt: skip
#: What the editor's choices need (``statuses``, ``statusLabels``, ``breedingCodes``).
STATUSES = list(SIGHTING_STATUSES)
STATUS_LABEL_LIST = [STATUS_LABELS.get(status, status) for status in SIGHTING_STATUSES]
BREEDING = list(BREEDING_CODES)


#: A sightings list's roles (``SightingList.qml``).
LIST_ROLES = ["sightingId", "date", "time", "place", "asRecorded", "count", "flags", "status",
              "breeding", "notes", "trip", "resolved"]  # fmt: skip


def list_row(row: SightingRow, resolved: bool = False) -> dict[str, Any]:
    """``row`` as a sightings list shows it (``resolved``: fixed, in the checklist status
    report)."""
    return {"sightingId": row.sighting_id, "date": row.date_text, "time": row.time_text,
            "place": row.place, "asRecorded": row.as_recorded, "count": row.count,
            "flags": row.flags, "status": STATUS_LABELS.get(row.status, row.status),
            "breeding": row.breeding, "notes": row.notes, "trip": row.trip,
            "resolved": resolved}  # fmt: skip


def details(connection: sqlite3.Connection, row: SightingRow) -> dict[str, Any]:
    """What the editor shows of ``row``'s sighting ({} if it's gone)."""
    try:
        found = sighting_ops.read_details(connection, row.sighting_id)
    except SightingError:
        return {}
    return {
        "sightingId": row.sighting_id, "date": row.date_text, "time": row.time_text,
        "place": row.place, "asRecorded": row.as_recorded, "trip": row.trip,
        "locationXmlId": row.location_xml_id or "", "dateRaw": row.date_raw or "",
        "count": found.count, "heardOnly": found.heard_only,
        "male": found.male, "female": found.female, "adult": found.adult,
        "immature": found.immature, "photographed": found.photographed,
        "status": found.status, "breeding": found.breeding, "notes": found.notes,
        "canOpenVisit": bool(row.location_xml_id and row.date_raw and not row.trip),
    }  # fmt: skip


def save(app: AppController, label: str, sighting_id: int, values: dict[str, Any]) -> bool:
    """Save the editor's ``values`` as one undo step called ``label``."""
    found = SightingDetails(
        count=str(values.get("count", "")),
        heard_only=bool(values.get("heardOnly")), male=bool(values.get("male")),
        female=bool(values.get("female")), adult=bool(values.get("adult")),
        immature=bool(values.get("immature")),
        photographed=bool(values.get("photographed")),
        status=str(values.get("status", "none")), breeding=str(values.get("breeding", "")),
        notes=str(values.get("notes", "")),
    )  # fmt: skip
    return (
        app.edits.apply(label, lambda c: sighting_ops.update_details(c, sighting_id, found))
        is not None
    )


def delete(app: AppController, label: str, sighting_id: int) -> bool:
    """Delete the sighting as one undo step called ``label``."""
    return (
        app.edits.apply(label, lambda c: sighting_ops.delete_sighting(c, sighting_id)) is not None
    )
