"""The trips of a place, year or day as Locations and the timeline list them, saved and
inferred (``pipit.browse.trips``), with the one chosen; and filing cut sightings into a trip,
which Trips and Locations share. QML: ``ShownTrips.qml``."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from functools import partial

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.trips import TripRow
from pipit.storage.move_sightings import (
    Pasted,
    already_in_trip,
    in_inferred_trip,
    paste_onto_inferred_trip,
    paste_onto_trip,
)
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.inferred_trips import InferredTrips
from pipit.ui.backend.list_edit import READ_ONLY
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.sighting_cut import pasted_text, sightings_text


class TripList(QObject):
    changed = Signal()
    workingOutChanged = Signal()

    def __init__(self, inferred: InferredTrips, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._inferred = inferred
        self._trips: list[TripRow] = []
        self._index = -1
        self._of: object = None  # the place or period they're the trips of
        self.rows_model = DictListModel(["xmlId", "name", "dates", "place", "inferred"])
        inferred.workingOutChanged.connect(self.workingOutChanged)

    def show(self, trips: Sequence[TripRow], place_name: Callable[[str], str], of: object) -> None:
        """List these, the trips ``of`` a place or period. If it's the one listed already, the
        trip chosen stays chosen, or else the one now in its place; if not, none is."""
        if of != self._of:
            self._of, self._index = of, -1
        chosen = self.chosen_id
        self._trips = list(trips)
        kept = next((i for i, trip in enumerate(self._trips) if trip.xml_id == chosen), None)
        self._index = min(self._index, len(self._trips) - 1) if kept is None else kept
        self.rows_model.reset([
            {"xmlId": trip.xml_id, "name": trip.shown_name, "dates": trip.dates,
             "place": place_name(trip.location_xml_id) if trip.location_xml_id else "",
             "inferred": trip.inferred is not None}
            for trip in self._trips
        ])  # fmt: skip
        self.changed.emit()

    @property
    def chosen(self) -> TripRow | None:
        return self._trips[self._index] if self._index >= 0 else None

    @property
    def chosen_id(self) -> str:
        chosen = self.chosen
        return "" if chosen is None else chosen.xml_id

    def choose(self, xml_id: str) -> None:
        for index, trip in enumerate(self._trips):
            if trip.xml_id == xml_id:
                self.select(index)

    # ------------------------------------------------------------ for QML

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Property(int, notify=changed)
    def index(self) -> int:
        return self._index

    @Property(str, notify=changed)
    def chosenId(self) -> str:
        return self.chosen_id

    @Property(bool, notify=changed)
    def chosenInferred(self) -> bool:
        return self.chosen is not None and self.chosen.inferred is not None

    @Property(bool, notify=workingOutChanged)
    def workingOut(self) -> bool:
        """Whether inferred trips are being worked out, so there may be more to come."""
        return self._inferred.working_out

    @Slot(int)
    def select(self, index: int) -> None:
        """Choose a trip: the nearest there is to ``index``."""
        index = max(0, min(index, len(self._trips) - 1)) if self._trips else -1
        if index != self._index:
            self._index = index
            self.changed.emit()


def _paste_onto_saved(
    connection: sqlite3.Connection, *, row: int, xml_id: str, cut: Sequence[int]
) -> tuple[int, Pasted]:
    """``paste_onto_trip``, returning the trip's row too, as for an inferred one."""
    return row, paste_onto_trip(connection, cut, xml_id)


def paste_cut_onto(app: AppController, inferred: InferredTrips, trip: TripRow | None) -> int | None:
    """Ctrl+V on a trip: the cut sightings are filed into it, one undo step, which saves an
    inferred one first; those already part of it stay. Returns the trip's row, or None (and the
    status bar says why) if nothing changed."""

    def refuse(message: str) -> int | None:
        app.message.emit(message)
        return None

    cut = app.cut.sighting_ids
    if not cut:
        return refuse("Nothing cut: Ctrl+X on a sighting cuts it")
    if app.readOnly:
        return refuse(READ_ONLY)
    if trip is None or app.database is None:
        return refuse("Choose a trip to paste onto")
    connection = app.database.connection
    name = f"trip {trip.shown_name}"
    if trip.inferred is None:
        already = already_in_trip(connection, cut, trip.xml_id)
        paste = partial(_paste_onto_saved, row=trip.row, xml_id=trip.xml_id, cut=cut)
    else:
        if not inferred.check_current():
            return None
        already = in_inferred_trip(connection, cut, trip.inferred)
        paste = partial(paste_onto_inferred_trip, sighting_ids=cut, trip=trip.inferred)
    moving = len(cut) - len(already)
    if not moving:
        return refuse(f"Already on {name}: nothing to move")
    saved = app.edits.apply(
        f"Move {sightings_text(moving)} to {name}",
        paste,
        done=lambda pasted: pasted_text(pasted[1], name),
    )
    if saved is None:
        return None
    if trip.inferred is not None:
        inferred.leave_out([trip.inferred])
    app.cut.pasted()
    return saved.value[0]
