"""The open list's inferred trips (``pipit.inference``), worked out on a worker thread and kept
up to date, as Scythebill's ``InferredTrips`` keeps them.

They're only worked out while a screen shows them (``set_active``), once and then again after
each change. A result is kept only if nothing changed while it was worked out; otherwise it's
thrown away and worked out again. Until new ones are ready, ``trips`` gives the last ones, which
the list may have changed under: check ``current`` before saving or hiding one.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from pipit.inference.places import pack_outlines
from pipit.inference.settings import read_settings
from pipit.inference.sighting_days import SightingDays
from pipit.inference.trips import HiddenTrip, InferredTrip, hidden_trips, infer_trips
from pipit.output.export_jobs import uses_miles
from pipit.output.names import location_display_name
from pipit.storage.database import ListDatabase
from pipit.storage.list_preferences import preferences_text
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.dispatch import Dispatcher, run_in_thread
from pipit.ui.backend.units import system_country
from pipit_taxonomy.datapack.pack import DataPack

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Inputs:
    """What trips are worked out from: a list, as of a change, and the unit of the default
    local distance."""

    list_path: Path
    pack_path: Path
    change: int
    miles: bool


@dataclass(frozen=True, slots=True)
class _Found:
    trips: tuple[InferredTrip, ...] = ()
    hidden: tuple[HiddenTrip, ...] = ()


def _work_out(inputs: _Inputs) -> _Found:
    """On a worker thread: from the list as last committed, on connections of its own."""
    with DataPack(inputs.pack_path) as pack:
        outlines = pack_outlines(pack)
        bundle = pack.location_display_names()
    with ListDatabase.open(inputs.list_path, read_only=True) as database:
        database.connection.execute("BEGIN")  # one state of the list for every query
        days = SightingDays.from_database(database.connection, outlines)
        settings = read_settings(preferences_text(database.connection), miles=inputs.miles)
    return _Found(
        infer_trips(days, settings, lambda place: location_display_name(place, bundle)).trips,
        hidden_trips(days, settings, lambda place: location_display_name(place, bundle)),
    )


class InferredTrips(QObject):
    changed = Signal()  # new ones are ready
    tripsChanged = Signal()  # ``trips`` gives others: new ones, or some were left out
    workingOutChanged = Signal()

    def __init__(
        self,
        app: AppController,
        run: Callable[[str, Callable[[], object]], object] = run_in_thread,
    ) -> None:
        super().__init__()
        self._app = app
        self._run = run
        self._dispatcher = Dispatcher()
        self._active: set[str] = set()  # the screens showing them
        self._change = 0  # counts the list's changes
        self._running = False
        self._found = _Found()
        self._found_from: _Inputs | None = None
        self.runs = 0  # finished ones
        app.listChanged.connect(self._another_list)
        app.dataChanged.connect(self._list_changed)
        app.settingsChanged.connect(self._refresh)  # the distance unit

    def _inputs(self) -> _Inputs | None:
        database, pack = self._app.database, self._app.pack
        if database is None or pack is None:
            return None
        miles = uses_miles(self._app.settings.distance_unit, system_country())
        return _Inputs(Path(database.path), pack.path, self._change, miles)

    # ------------------------------------------------------------ what was found

    @property
    def trips(self) -> tuple[InferredTrip, ...]:
        """The inferred trips, newest first: the last ones worked out (none, at first)."""
        return self._found.trips

    @property
    def hidden(self) -> tuple[HiddenTrip, ...]:
        """The trips made of days hidden as "not a trip", newest first."""
        return self._found.hidden

    @property
    def current(self) -> bool:
        """Whether they're worked out from the list and settings as they are now."""
        return self._found_from is not None and self._found_from == self._inputs()

    @property
    def working_out(self) -> bool:
        return self._running

    def find(self, trip_id: str) -> InferredTrip | None:
        return next((trip for trip in self.trips if trip.id == trip_id), None)

    def leave_out(self, trips: Iterable[InferredTrip]) -> None:
        """These were just saved, merged or hidden: leave them out until new ones are ready."""
        gone = set(trips)
        kept = tuple(trip for trip in self.trips if trip not in gone)
        self._found = replace(self._found, trips=kept)
        self.tripsChanged.emit()

    def check_current(self) -> bool:
        """Whether they're ``current``; if not, the status bar says to wait. An old one, from
        before a change that hasn't been worked through yet, must not be saved or hidden."""
        if not self.current:
            self._app.message.emit(
                "Still working out trips from your last change: try again in a moment"
            )
        return self.current

    # ------------------------------------------------------------ keeping up

    def set_active(self, screen: str, active: bool) -> None:
        """Whether ``screen`` shows them; while any does, they're worked out when anything
        changes."""
        if active:
            self._active.add(screen)
        else:
            self._active.discard(screen)
        self._refresh()

    @Slot()
    def _another_list(self) -> None:
        self._found = _Found()
        self._found_from = None
        self.tripsChanged.emit()
        self._list_changed()

    @Slot()
    def _list_changed(self) -> None:
        self._change += 1
        self._refresh()

    @Slot()
    def _refresh(self) -> None:
        """Start working them out if anything changed, unless that's under way (it looks again
        when it's done)."""
        inputs = self._inputs()
        if not self._active or self._running or inputs is None or inputs == self._found_from:
            return
        self._running = True
        self.workingOutChanged.emit()
        self._run("infer-trips", lambda: self._work(inputs))

    def _work(self, inputs: _Inputs) -> None:
        found: _Found | None = None
        try:
            found = _work_out(inputs)
        except Exception:
            log.exception("working out trips failed")
        self._dispatcher.post(lambda: self._done(inputs, found))

    def _done(self, inputs: _Inputs, found: _Found | None) -> None:
        self._running = False
        self.runs += 1
        if inputs != self._inputs():
            self._refresh()
            self.workingOutChanged.emit()
            return
        self._found = found or _Found()
        self._found_from = inputs  # a failed run too: the same list would fail again
        if found is None:
            self._app.message.emit("Couldn't work out trips from your sightings")
        self.workingOutChanged.emit()
        self.changed.emit()
        self.tripsChanged.emit()
