"""The Taxonomies screen for QML (Scythebill's Manage taxonomies, and its choice of the current
taxonomy): the two bird taxonomies (AviList, eBird/Clements: a view of the same sightings) and
the list's own taxonomies (mammals, say), each with what's in it; choosing one to browse on the
Species and Locations screens; deleting one of the list's own (with its sightings, one undo
step). Resolve splits, after a taxonomy upgrade, is in ``UpgradeBackend``.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.storage.taxonomy_ops import TaxonomyError, delete_taxonomy, list_taxonomies
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.list_model import DictListModel

_BIRDS = (
    ("avilist", "AviList",
     "The AviList checklist's species, groups and names. Your sightings are kept in "
     "eBird/Clements, so switching changes only how they're shown."),
    ("clements", "eBird/Clements",
     "The taxonomy eBird uses, and the one your sightings are kept in."),
)  # fmt: skip


class TaxonomiesBackend(QObject):
    changed = Signal()

    def __init__(self, app: AppController) -> None:
        super().__init__()
        self._app = app
        self._rows: list[dict[str, Any]] = []
        self._resolve_requested = False
        self.rows_model = DictListModel(
            ["key", "kind", "name", "detail", "species", "sightings", "credits", "current"]
        )
        app.listChanged.connect(self._reload)
        app.dataChanged.connect(self._reload)
        app.taxaReadyChanged.connect(self._reload)
        self._reload()

    def _reload(self) -> None:
        current = self._app.browseTaxonomy
        rows: list[dict[str, Any]] = []
        for key, fallback, detail in _BIRDS:
            taxa = self._app.taxa.get(key)
            rows.append({"key": key, "kind": "birds",
                         "name": taxa.display.name if taxa else fallback, "detail": detail,
                         "species": 0, "sightings": 0, "credits": "",
                         "current": key == current})  # fmt: skip
        database = self._app.database
        if database is not None:
            for found in list_taxonomies(database.connection):
                rows.append({"key": found.taxonomy_id, "kind": "list", "name": found.name,
                             "detail": f"Taxa pages on {found.link_title}"
                             if found.link_title else "",
                             "species": found.species, "sightings": found.sightings,
                             "credits": " · ".join(found.credits),
                             "current": found.taxonomy_id == current})  # fmt: skip
        self._rows = rows
        self.rows_model.reset(rows)
        self.changed.emit()

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Property("QVariantList", notify=changed)
    def keys(self) -> list[str]:
        return [row["key"] for row in self._rows]

    @Property("QVariantList", notify=changed)
    def kinds(self) -> list[str]:
        return [row["kind"] for row in self._rows]

    @Property(str, notify=changed)
    def current(self) -> str:
        return str(self._app.browseTaxonomy)

    @Slot(str)
    def browse(self, key: str) -> None:
        if key in (row["key"] for row in self._rows):
            self._app.setBrowseTaxonomy(key)

    @Slot(str, result="QVariantMap")
    def describe(self, key: str) -> dict[str, Any]:
        return next((row for row in self._rows if row["key"] == key), {})

    @Slot(str)
    def deleteTaxonomy(self, key: str) -> None:
        """Delete one of the list's own taxonomies and its sightings (one undo step)."""
        database = self._app.database
        row = self.describe(key)
        if database is None or row.get("kind") != "list" or database.read_only:
            return
        try:
            with database.action(f"Delete {row['name']}") as connection:
                removed = delete_taxonomy(connection, key)
        except TaxonomyError as error:
            self._app.message.emit(str(error))
            return
        if self._app.browse_extended == key:
            self._app.setBrowseTaxonomy(self._app.settings.display_taxonomy)
        self._app.forget_extended()
        self._app.message.emit(
            f"Deleted {row['name']} and its {removed} "
            f"{'sighting' if removed == 1 else 'sightings'} (Ctrl+Z undoes)"
        )
        self._app.changed()

    # ------------------------------------------------------------ Resolve splits

    @Slot()
    def requestResolve(self) -> None:
        """After an upgrade: open the screen on Resolve splits."""
        self._resolve_requested = True

    @Slot(result=bool)
    def takeResolveRequest(self) -> bool:
        requested = self._resolve_requested
        self._resolve_requested = False
        return requested
