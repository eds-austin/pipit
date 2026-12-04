"""The Settings screen: its eBird section (whether Pipit may ask eBird's web service, off
until turned on, and the user's eBird API key, kept in the system keyring, never in Pipit's
settings file), and the open list's observers (``pipit.storage.observer_ops``: turning them
on and off, adding, editing and deleting, each one undo step)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.ebird import api
from pipit.storage import observer_ops
from pipit.storage.observer_ops import Observer
from pipit.ui.backend.list_model import DictListModel

log = logging.getLogger(__name__)


class SettingsBackend(QObject):
    changed = Signal()
    observersChanged = Signal()

    def __init__(self, app: Any, *, read_key: Callable[[], str | None] = api.stored_key,
                 write_key: Callable[[str | None], None] = api.store_key) -> None:  # fmt: skip
        super().__init__()
        self._app = app
        self._read_key = read_key
        self._write_key = write_key
        self._has_key: bool | None = None
        self._observers: list[Observer] = []
        self._sightings = 0
        self.observers_model = DictListModel(["xmlId", "name", "abbreviation", "label"])
        app.listChanged.connect(self._reload_observers)
        app.dataChanged.connect(self._reload_observers)
        self._reload_observers()

    @Property(bool, notify=changed)
    def ebirdOnline(self) -> bool:
        return bool(self._app.settings.ebird_online)

    @Slot(bool)
    def setEbirdOnline(self, online: bool) -> None:
        self._app.update_settings(ebird_online=online)
        self.changed.emit()

    @Property(bool, notify=changed)
    def hasEbirdKey(self) -> bool:
        if self._has_key is None:
            self._has_key = self._read_key() is not None
        return self._has_key

    @Slot(str, result=bool)
    def saveEbirdKey(self, key: str) -> bool:
        key = key.strip()
        if not key:
            return False
        try:
            self._write_key(key)
        except Exception as error:  # a keyring backend failing, or none at all
            log.warning("could not store the eBird API key: %s", error)
            self._app.message.emit(f"Could not keep the key in the system keyring: {error}")
            return False
        self._has_key = True
        self.changed.emit()
        self._app.message.emit("eBird API key saved in the system keyring")
        return True

    @Slot()
    def forgetEbirdKey(self) -> None:
        try:
            self._write_key(None)
        except Exception as error:
            log.warning("could not remove the eBird API key: %s", error)
        self._has_key = False
        self.changed.emit()
        self._app.message.emit("eBird API key removed")

    # ------------------------------------------------------------ observers

    @Slot()
    def _reload_observers(self) -> None:
        database = self._app.database
        connection = None if database is None else database.connection
        self._observers = [] if connection is None else observer_ops.observers(connection)
        self._sightings = 0 if connection is None else int(
            connection.execute("SELECT count(*) FROM sightings").fetchone()[0]
        )  # fmt: skip
        self.observers_model.replace_all([
            {"xmlId": o.xml_id, "name": o.name or "", "abbreviation": o.abbreviation or "",
             "label": f"{o.name} ({o.abbreviation})" if o.name and o.abbreviation else o.label}
            for o in observer_ops.sorted_observers(self._observers)
        ])  # fmt: skip
        self.observersChanged.emit()

    @Property(bool, notify=observersChanged)
    def hasList(self) -> bool:
        return self._app.database is not None

    @Property(int, notify=observersChanged)
    def observerCount(self) -> int:
        return len(self._observers)

    @Property(int, notify=observersChanged)
    def sightingCount(self) -> int:
        return self._sightings

    @Property(QObject, constant=True)
    def observers(self) -> DictListModel:
        return self.observers_model

    @Slot(str, str, result=str)
    def suggestAbbreviation(self, name: str, editing: str) -> str:
        """What the abbreviation becomes while the name is typed and it isn't."""
        return observer_ops.suggest_abbreviation(self._observers, name, editing or None)

    @Slot(str, str, str, result=str)
    def observerProblem(self, name: str, abbreviation: str, editing: str) -> str:
        """Why this observer can't be saved, or "" if it can."""
        return observer_ops.check_observer(self._observers, name, abbreviation,
                                           editing or None) or ""  # fmt: skip

    @Slot(str, str, result=bool)
    def addObserver(self, name: str, abbreviation: str) -> bool:
        label = observer_ops.collapse_name(name) or abbreviation
        return self._app.edits.apply(
            f"Add observer {label}",
            lambda c: observer_ops.add_observer(c, name, abbreviation),
        ) is not None  # fmt: skip

    @Slot(str, str, str, result=bool)
    def editObserver(self, xml_id: str, name: str, abbreviation: str) -> bool:
        label = observer_ops.collapse_name(name) or abbreviation
        return self._app.edits.apply(
            f"Edit observer {label}",
            lambda c: observer_ops.edit_observer(c, xml_id, name, abbreviation),
        ) is not None  # fmt: skip

    @Slot(str, str, bool, result=bool)
    def turnOnObservers(self, name: str, abbreviation: str, add_to_all: bool) -> bool:
        """The list's first observer; ``add_to_all``: every sighting is theirs."""
        return self._app.edits.apply(
            "Turn on observers",
            lambda c: observer_ops.turn_on(c, name, abbreviation, add_to_all=add_to_all),
        ) is not None  # fmt: skip

    @Slot(str, result="QVariantMap")
    def observerUsage(self, xml_id: str) -> dict[str, int]:
        """How many sightings this observer is on, and how many have no one else: what
        deleting them asks about."""
        database = self._app.database
        if database is None:
            return {"sightings": 0, "onlyTheirs": 0}
        usage = observer_ops.observer_usage(database.connection, xml_id)
        return {"sightings": usage.sightings, "onlyTheirs": usage.only_theirs}

    @Slot(str, bool, result=bool)
    def deleteObserver(self, xml_id: str, drop_only_theirs: bool) -> bool:
        """The observer off every sighting and out of the list; with ``drop_only_theirs``,
        the sightings that were only theirs deleted too."""
        found = next((o for o in self._observers if o.xml_id == xml_id), None)
        label = found.label if found else xml_id

        def done(dropped: int) -> str:
            if not dropped:
                return f"Deleted observer {label}"
            noun = "sighting" if dropped == 1 else "sightings"
            return f"Deleted observer {label} and {dropped} {noun} only they saw"

        return self._app.edits.apply(
            f"Delete observer {label}",
            lambda c: observer_ops.delete_observer(c, xml_id, drop_only_theirs=drop_only_theirs),
            done=done,
        ) is not None  # fmt: skip

    @Slot(result=bool)
    def turnOffObservers(self) -> bool:
        """No observers: every one deleted, and who saw each sighting forgotten."""
        return self._app.edits.apply("Turn off observers", observer_ops.turn_off) is not None
