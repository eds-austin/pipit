"""The cut (#38): sightings marked with Ctrl+X to move with Ctrl+V. Cutting only marks them;
nothing in the list changes until the paste, which ends the cut. It lasts across screens (not
across a restart). Another list clears it, and a cut sighting that goes (deleted, or undone)
drops out of it.

QML sees it as ``cut``; the screens' backends reach it as ``app.cut``. Methods connected to
signals are slots (see tests/ui/test_metaobjects.py).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.storage.move_sightings import Pasted


def sightings_text(count: int) -> str:
    """ "1 sighting" or "3 sightings"."""
    return "1 sighting" if count == 1 else f"{count} sightings"


def pasted_text(pasted: Pasted, target: str) -> str:
    """The status bar after a paste: "Moved 3 sightings to Mallard, 1 merged, 1 already
    there; trip Spring deleted (no sightings left)"."""
    text = f"Moved {sightings_text(pasted.moved)} to {target}"
    if pasted.merged:
        text += f", {pasted.merged} merged"
    if pasted.already:
        text += f", {pasted.already} already there"
    for trip in pasted.trips_deleted:
        text += f"; trip {trip} deleted (no sightings left)"
    return text


class SightingCut(QObject):
    changed = Signal()

    def __init__(self, connection: Callable[[], sqlite3.Connection | None],
                 message: Callable[[str], object]) -> None:  # fmt: skip
        super().__init__()
        self._connection = connection
        self._message = message
        self._ids: list[int] = []

    @property
    def sighting_ids(self) -> list[int]:
        """The cut sightings, in the order they were cut."""
        return list(self._ids)

    @Property(int, notify=changed)
    def count(self) -> int:
        return len(self._ids)

    @Property("QVariantList", notify=changed)
    def ids(self) -> list[int]:
        return list(self._ids)

    @Slot(int, result=bool)
    def has(self, sighting_id: int) -> bool:
        return sighting_id in self._ids

    def toggle(self, sighting_id: int) -> None:
        """Ctrl+X: the sighting into the cut, or out of it if it's in."""
        if sighting_id in self._ids:
            self._ids.remove(sighting_id)
        else:
            self._ids.append(sighting_id)
        self._changed()

    def add(self, sighting_id: int) -> None:
        """Shift+Up/Down: the sighting into the cut (staying if it's in)."""
        if sighting_id not in self._ids:
            self._ids.append(sighting_id)
            self._changed()

    @Slot()
    def clear(self) -> None:
        """Clear cut: nothing is cut any more (nothing in the list changes)."""
        if self._ids:
            self._ids = []
            self.changed.emit()
            self._message("Cut cleared")

    def pasted(self) -> None:
        """The paste is done: the cut ends, quietly (the paste says what it did)."""
        self._ids = []
        self.changed.emit()

    @Slot()
    def forget(self) -> None:
        """Another list (or none): the cut is of the old one."""
        if self._ids:
            self._ids = []
            self.changed.emit()

    @Slot()
    def prune(self) -> None:
        """After any change: cut sightings no longer in the list drop out."""
        connection = self._connection()
        if not self._ids or connection is None:
            return
        marks = ",".join("?" * len(self._ids))
        found = {row for (row,) in connection.execute(
            f"SELECT id FROM sightings WHERE id IN ({marks})", self._ids)}  # fmt: skip
        if len(found) != len(self._ids):
            self._ids = [sighting for sighting in self._ids if sighting in found]
            self.changed.emit()

    @Slot(str)
    def notHere(self, what: str) -> None:
        """The palette's Cut or Paste on a screen without sightings to cut or species to
        paste onto: say where it works."""
        self._message(
            "Paste onto a species (Species, Ctrl+3), a location (Locations, Ctrl+4) or a trip "
            "(Trips, Ctrl+5)"
            if what == "paste"
            else "Cut a sighting on the Species screen or in checklist status"
        )

    def _changed(self) -> None:
        self.changed.emit()
        if self._ids:
            cut = sightings_text(len(self._ids))
            self._message(f"{cut} cut · Ctrl+V on a species, location or trip moves them")
        else:
            self._message("Nothing cut")
