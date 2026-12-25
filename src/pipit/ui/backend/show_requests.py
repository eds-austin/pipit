"""Showing a sighting, a visit or a trip asked for from outside (#86): by the command line at
startup, or by a second ``pipit`` while this one runs (``pipit.show_request``).

Each target is shown selected on the screen that lists it, a sighting on Species, a visit on
Locations and a trip on Trips, and nothing is opened for editing. A target waits while a dialog
is open (another screen would take the keys from it) or while the taxonomies load, and only the
latest one waits.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from pipit.show_request import (
    TOKEN_VARIABLE,
    Listener,
    ShowRequest,
    SightingTarget,
    Target,
    TripTarget,
    VisitTarget,
    answer_line,
)
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.entry_backend import EntryBackend
from pipit.ui.backend.locations_backend import LocationsBackend
from pipit.ui.backend.shell import Shell
from pipit.ui.backend.species_backend import SpeciesBackend
from pipit.ui.backend.trips_backend import TripsBackend

log = logging.getLogger(__name__)


def _same_file(one: Path, other: Path) -> bool:
    try:
        return one.samefile(other)
    except OSError:  # one of them is gone
        return False


class ShowRequests(QObject):
    dialogOpenChanged = Signal()
    #: A target is on this screen ("species", say), which gives its list the keys. The index
    #: is the visit's on Locations, or -1.
    shown = Signal(str, int)

    def __init__(self, app: AppController, shell: Shell, species: SpeciesBackend,
                 locations: LocationsBackend, trips: TripsBackend,
                 *, entry: EntryBackend, listener: Listener | None = None) -> None:  # fmt: skip
        """``listener``: where another ``pipit`` asks (None: nowhere)."""
        super().__init__()
        self._app = app
        self._shell = shell
        self._species = species
        self._locations = locations
        self._trips = trips
        self._entry = entry
        #: The taxonomy an unsaved entry was in, and the one a sighting changed it to
        self._entry_taxonomy: tuple[str, str] | None = None
        self._dialog_open = False
        self._waiting: tuple[Path, Target] | None = None
        self._listener = listener
        self._window: Any = None
        self._server: QLocalServer | None = None
        # Connected after the screens' backends, so they have the list and taxa by then
        app.dataChanged.connect(self._show_waiting)
        app.taxaReadyChanged.connect(self._show_waiting)
        app.listChanged.connect(self._forget_entry_taxonomy)
        shell.currentChanged.connect(self._restore_entry_taxonomy)

    # ------------------------------------------------------------ showing

    def show(self, list_path: Path, target: Target) -> None:
        """Show a target of the list at ``list_path``, as soon as it can be."""
        self._waiting = (list_path, target)
        if self._dialog_open:
            self._app.message.emit(f"Close this to see the {target.noun}")
        self._show_waiting()

    @Property(bool, notify=dialogOpenChanged)
    def dialogOpen(self) -> bool:
        """Whether a dialog or the palette has the keys (Main.qml says)."""
        return self._dialog_open

    @dialogOpen.setter  # type: ignore[no-redef]
    def dialogOpen(self, is_open: bool) -> None:
        if is_open == self._dialog_open:
            return
        self._dialog_open = is_open
        self.dialogOpenChanged.emit()
        if not is_open:  # once it's gone, unless it was making way for another
            QTimer.singleShot(0, self._show_waiting)

    @Slot()
    def _show_waiting(self) -> None:
        if self._waiting is None or self._dialog_open:
            return
        database = self._app.database
        if database is None:  # there's no data pack yet: the list opens once there is
            return
        list_path, target = self._waiting
        if not _same_file(database.path, list_path):  # another list was opened instead
            self._waiting = None
            return
        match target:
            case SightingTarget():
                self._show_sighting(target)
            case VisitTarget():
                self._waiting = None
                self._show_visit(target)
            case TripTarget():
                self._waiting = None
                self._show_trip(target)

    def _find(self, query: str, *values: str | None) -> Any:
        """The first row, or None. A list that opened read-only, damaged or too old to have
        the column, has no answer."""
        try:
            return self._app.database.connection.execute(query, values).fetchone()
        except sqlite3.Error:
            log.exception("could not look for what was asked for")
            return None

    def _say_unknown(self, target: Target) -> None:
        self._app.message.emit(f"That {target.noun} isn't in {self._app.listName}")

    def _show_sighting(self, target: SightingTarget) -> None:
        found = self._find("SELECT id, taxonomy_id FROM sightings WHERE uuid = ?", target.uuid)
        if found is None:
            self._waiting = None
            self._say_unknown(target)
            return
        self._shell.go("species")
        if not self._app.taxaReady:
            return  # the screen says they're loading
        self._waiting = None  # first: changing the taxonomy comes back here
        before = self._app.browseTaxonomy
        if not self._species.show_sighting(*found):
            self._app.message.emit("Species can't show that sighting")
        self._remember_entry_taxonomy(before)
        self.shown.emit("species", -1)

    # Enter sightings searches the taxonomy being browsed. Choosing one on Taxonomies is meant
    # to change it there; a sighting shown from outside isn't, so an unsaved entry goes back to
    # its own when the user goes back to it.

    def _remember_entry_taxonomy(self, before: str) -> None:
        now = self._app.browseTaxonomy
        if now == before or not self._entry.hasDraft:
            return
        kept = self._entry_taxonomy
        own = kept[0] if kept is not None and kept[1] == before else before
        self._entry_taxonomy = None if own == now else (own, now)

    @Slot()
    def _forget_entry_taxonomy(self) -> None:
        self._entry_taxonomy = None

    @Slot()
    def _restore_entry_taxonomy(self) -> None:
        if self._shell.currentKey != "enter" or self._entry_taxonomy is None:
            return
        own, shown = self._entry_taxonomy
        self._entry_taxonomy = None
        if self._app.browseTaxonomy == shown:  # not changed since, on Taxonomies
            self._app.setBrowseTaxonomy(own)

    def _show_visit(self, visit: VisitTarget) -> None:
        key = (visit.location_xml_id, visit.date, visit.start_time)
        has_sightings = self._find(
            "SELECT 1 FROM sightings WHERE location_xml_id = ? AND date = ? "
            "AND coalesce(time, '') = coalesce(?, '')", *key)  # fmt: skip
        known = has_sightings or self._find(
            "SELECT 1 FROM visits WHERE location_xml_id = ? AND date = ? "
            "AND coalesce(start_time, '') = coalesce(?, '')", *key)  # fmt: skip
        if known is None or not self._locations.has_place(visit.location_xml_id):
            self._say_unknown(visit)
            return
        self._shell.go("locations")
        index = self._locations.show_visit(*key)
        if index < 0:
            self._app.message.emit(
                "That visit has no sightings, so it isn't listed at its location"
            )
        self.shown.emit("locations", index)

    def _show_trip(self, target: TripTarget) -> None:
        if self._find("SELECT 1 FROM trips WHERE xml_id = ?", target.xml_id) is None:
            self._say_unknown(target)
            return
        self._shell.go("trips")
        if not self._trips.showTrip(target.xml_id):
            self._app.message.emit("Trips can't show that trip")
        self.shown.emit("trips", -1)

    # ------------------------------------------------------------ requests from another pipit

    def listen(self, window: Any) -> None:
        """Answer other starts from now on; ``window`` comes forward for them."""
        self._window = window
        if self._listener is None:
            return
        server = QLocalServer(self)
        server.newConnection.connect(self._connected)
        self._listener.socket.setblocking(False)
        if not server.listen(self._listener.socket.fileno()):
            log.warning("can't be asked to show anything: %s", server.errorString())
            self._listener.close()
            return
        self._listener.socket.detach()  # Qt closes it now
        self._server = server

    def close(self) -> None:
        """Stop listening."""
        if self._server is not None:
            self._server.close()
            self._server = None
        if self._listener is not None:
            self._listener.close()
            self._listener = None

    @Slot()
    def _connected(self) -> None:
        while self._server is not None and self._server.hasPendingConnections():
            connection = self._server.nextPendingConnection()
            connection.disconnected.connect(connection.deleteLater)
            connection.readyRead.connect(partial(self._read, connection))
            self._read(connection)  # it may all be here already

    def _read(self, connection: QLocalSocket) -> None:
        if not connection.canReadLine():
            return
        request = ShowRequest.from_line(bytes(connection.readLine().data()))
        taken = request is not None and self._is_ours(request)
        connection.write(answer_line(taken=taken))
        connection.disconnectFromServer()  # once that's written
        if request is not None and taken:
            self._come_forward(request.token)
            # From the event loop, so the asker has its answer first
            QTimer.singleShot(0, partial(self.show, request.list_path, request.target))

    def _is_ours(self, request: ShowRequest) -> bool:
        database = self._app.database
        return (
            database is not None
            and time.monotonic() < request.until
            and _same_file(database.path, request.list_path)
        )

    def _come_forward(self, token: str) -> None:
        """Without a token, Wayland may only mark the window as wanting attention."""
        if token:
            os.environ[TOKEN_VARIABLE] = token
        try:
            self.activate()
        finally:
            os.environ.pop(TOKEN_VARIABLE, None)

    def activate(self) -> None:
        window = self._window
        if window.windowStates() & Qt.WindowState.WindowMinimized:
            window.setWindowStates(window.windowStates() & ~Qt.WindowState.WindowMinimized)
        window.raise_()
        window.requestActivate()


def open_at_start(app: AppController, requests: ShowRequests, path: Path,
                  target: Target | None) -> Callable[[], None]:  # fmt: skip
    """Open the list the app starts with, before its window is loaded. Call what this returns
    once it is: it puts what opening the list had to say in the status bar, which wasn't there
    to say it, and then shows ``target``."""
    messages: list[str] = []

    def keep(message: str) -> None:
        messages.append(message)

    app.message.connect(keep)
    opened = app.open_path(path)
    app.message.disconnect(keep)

    def after_load() -> None:
        if messages:
            app.message.emit(messages[-1])
        # With no data pack yet, the list opens when one is found, and the target then.
        if target is not None and (opened or app.pack is None):
            requests.show(path, target)

    return after_load
