"""The open list, the data pack and the taxonomies, shared by every screen.

Taxonomies take about two seconds to load, so they load on a worker thread; screens that
need them watch ``taxaReady``. The list itself opens at once (with its integrity checks;
a damaged list opens read-only and says why).

The screens query the list through one ``ListSession``; it's invalidated just before
``listChanged``, ``dataChanged`` and ``taxaReadyChanged`` go out, so a screen that counts
again on one of them never sees the list as it was.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from pipit.config import paths
from pipit.config.settings import AppSettings, save_settings
from pipit.domain.locations import predefined_locations
from pipit.entry.context import ListContext
from pipit.entry.taxa import EntryTaxa
from pipit.maps.geography import MapGeography
from pipit.query.engine import EngineContext
from pipit.query.session import ListSession
from pipit.storage import drafts
from pipit.storage.lists import LIST_SUFFIX, OpenedList, import_bsxm, open_list
from pipit.storage.taxonomy_ops import extended_taxonomy
from pipit.ui.backend.dispatch import Dispatcher, run_in_thread
from pipit.ui.backend.hotspot_lookup import HotspotLookup
from pipit.ui.backend.list_edit import ListEditor
from pipit.ui.backend.sighting_cut import SightingCut
from pipit.upgrade.taxonomy import TaxonomyUpgrader
from pipit_taxonomy.datapack.locate import find_pack
from pipit_taxonomy.datapack.pack import DataPack, PackError
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType
from pipit_taxonomy.upgrade.mapping import taxonomy_label

log = logging.getLogger(__name__)


class AppController(QObject):
    listChanged = Signal()
    taxaReadyChanged = Signal()
    dataChanged = Signal()  # the list's contents changed (save, undo, redo)
    message = Signal(str)  # a short toast for the status bar
    #: The list was upgraded to a newer taxonomy: its UpgradeTracker, and the snapshot taken
    #: first ("" for an import, which leaves the Scythebill file as it was).
    taxonomyUpgraded = Signal(object, str)

    def __init__(
        self,
        settings: AppSettings,
        save: Callable[[AppSettings], None] = save_settings,
        pack_path: Path | None = None,
        backups_root: Path | None = None,
        load_in_background: bool = True,
    ) -> None:
        super().__init__()
        self._settings = settings
        self._save = save
        self._backups_root = backups_root
        self._dispatcher = Dispatcher()
        self._opened: OpenedList | None = None
        self._session: ListSession | None = None
        #: Every change a screen makes to the list goes through this.
        self.edits = ListEditor(lambda: self.database, self.message.emit, self.changed)
        #: Sightings marked to move (#38); connected first, so screens see it pruned.
        self.cut = SightingCut(
            lambda: None if self.database is None else self.database.connection,
            self.message.emit,
        )
        self.listChanged.connect(self.cut.forget)
        self.dataChanged.connect(self.cut.prune)
        #: eBird hotspots for new locations (only when the user has turned eBird on).
        self.hotspots = HotspotLookup(self._dispatcher, lambda: self._settings.ebird_online)
        self._browse_extended: str | None = None
        self._extended_cache: dict[str, EntryTaxa] = {}
        #: An upgrade not yet shown (one at startup happens before the screens exist).
        self.unannounced_upgrade: tuple[Any, str] | None = None
        self.context: ListContext | None = None
        self.taxa: dict[str, EntryTaxa] = {}
        self.pack: DataPack | None = None
        self._pack_error = ""
        try:
            self.pack = DataPack(find_pack(pack_path))
        except (PackError, OSError) as error:
            self._pack_error = str(error)
        #: What the maps draw (None without a data pack).
        self.map_geography = None if self.pack is None else MapGeography(self.pack)
        if self.pack is not None:
            self._predefined = predefined_locations(self.pack)
            self._base_ids = self.pack.base_taxon_ids()
            if load_in_background:
                pack_file = self.pack.path
                run_in_thread("load-taxa", lambda: self._load_taxa(pack_file))
        self._load_on_open = not load_in_background

    # ------------------------------------------------------------ taxa

    @staticmethod
    def _build_taxa(pack_file: Path) -> dict[str, EntryTaxa]:
        with DataPack(pack_file) as pack:  # own connection: this may run on a worker thread
            base, avilist = pack.load_base_and_avilist()
        return {"avilist": EntryTaxa(base, avilist), "clements": EntryTaxa(base, base)}

    def _load_taxa(self, pack_file: Path) -> None:
        loaded = self._build_taxa(pack_file)
        self._dispatcher.post(lambda: self._taxa_loaded(loaded))

    def _taxa_loaded(self, loaded: dict[str, EntryTaxa]) -> None:
        self.taxa = loaded
        self._invalidate_session()
        self.taxaReadyChanged.emit()

    def _upgrade_taxonomies(self) -> tuple[Taxonomy, MappedTaxonomy]:
        """The base and AviList taxonomies for a taxonomy upgrade: the loaded ones, or (when
        a list needs upgrading before they're ready) loaded now."""
        loaded = self.taxa.get("avilist")
        if loaded is not None and isinstance(loaded.display, MappedTaxonomy):
            return loaded.base, loaded.display
        assert self.pack is not None
        return self.pack.load_base_and_avilist()

    @property
    def settings(self) -> AppSettings:
        return self._settings

    def update_settings(self, **changes: Any) -> None:
        """Change and save app settings (unknown names raise TypeError)."""
        self._settings = replace(self._settings, **changes).validated()
        self._save(self._settings)

    @Property(bool, notify=taxaReadyChanged)
    def taxaReady(self) -> bool:
        return bool(self.taxa)

    @property
    def entry_taxa(self) -> EntryTaxa | None:
        """The bird taxonomy shown: AviList or eBird/Clements (Settings)."""
        return self.taxa.get(self._settings.display_taxonomy)

    # ------------------------------------------------------------ browse taxonomy

    @property
    def browse_extended(self) -> str | None:
        """The list's own taxonomy being browsed (mammals, say), or None for the birds."""
        return self._browse_extended

    @property
    def browse_taxa(self) -> EntryTaxa | None:
        """What the Species and Locations screens browse: the list's own taxonomy when one
        is chosen, otherwise the bird taxonomy (``entry_taxa``)."""
        if self._browse_extended is None:
            return self.entry_taxa
        found = self.taxa_for_sighting(self._browse_extended)
        if found is None:  # deleted, or another list
            self._browse_extended = None
            return self.entry_taxa
        return found

    def taxa_for_sighting(self, taxonomy_id: str | None) -> EntryTaxa | None:
        """The taxa a sighting of ``taxonomy_id`` is shown in on its own: the birds' (None)
        in eBird/Clements, as Scythebill resolves a base sighting; one of the list's own
        taxonomies in itself (loaded once, until the list or its taxonomies change)."""
        if taxonomy_id is None:
            return self.taxa.get("clements")
        found = self._extended_cache.get(taxonomy_id)
        if found is None and self.database is not None:
            taxonomy = extended_taxonomy(self.database.connection, taxonomy_id)
            if taxonomy is None:
                return None
            found = self._extended_cache[taxonomy_id] = EntryTaxa(taxonomy, taxonomy,
                                                                  extended=taxonomy_id)  # fmt: skip
        return found

    def taxa_for_row(self, taxonomy_id: str) -> EntryTaxa | None:
        """The taxa an Enter sightings row was chosen in, by the taxonomy's ID: AviList,
        eBird/Clements or one of the list's own."""
        for taxa in self.taxa.values():
            if taxa.display.id == taxonomy_id:
                return taxa
        return self.taxa_for_sighting(taxonomy_id)

    @Property(str, notify=taxaReadyChanged)
    def browseTaxonomy(self) -> str:
        """ "avilist", "clements", or the id of the list's own taxonomy being browsed."""
        return self._browse_extended or self._settings.display_taxonomy

    @Property(str, notify=taxaReadyChanged)
    def browseTaxonomyName(self) -> str:
        taxa = self.browse_taxa
        return taxa.display.name if taxa else ""

    @Property(bool, notify=taxaReadyChanged)
    def browsingBirds(self) -> bool:
        return self._browse_extended is None

    @Slot(str)
    def setBrowseTaxonomy(self, key: str) -> None:
        """Browse "avilist" or "clements" (and show birds in it everywhere; saved), or the
        id of one of the list's own taxonomies (on Species and Locations, until the list
        closes)."""
        if key in ("avilist", "clements"):
            if key != self._settings.display_taxonomy:
                self.update_settings(display_taxonomy=key)
            self._browse_extended = None
        else:
            self._browse_extended = key
        self._invalidate_session()
        self.taxaReadyChanged.emit()

    def forget_extended(self) -> None:
        """The list's own taxonomies changed (one deleted): browse again from scratch."""
        self._extended_cache = {}
        self._invalidate_session()
        self.taxaReadyChanged.emit()

    @Property(str, notify=taxaReadyChanged)
    def displayTaxonomyName(self) -> str:
        taxa = self.entry_taxa
        return taxa.display.name if taxa else ""

    # ------------------------------------------------------------ the list

    @property
    def database(self):  # type: ignore[no-untyped-def]
        return None if self._opened is None else self._opened.database

    @property
    def list_session(self) -> ListSession | None:
        """The open list for queries (None when no list is open)."""
        database = self.database
        if database is None:
            return None
        if self._session is None:
            self._session = ListSession(database.connection, self.pack)
        return self._session

    def browse_context(self, depth: TaxonType = TaxonType.SPECIES) -> EngineContext | None:
        """The engine context for the taxonomy being browsed (the birds, or the list's own),
        or None until a list is open and the taxonomies have loaded."""
        session = self.list_session
        taxa = self.browse_taxa
        if session is None or taxa is None:
            return None
        return session.context(taxa.display, depth, extended=self._browse_extended)

    def _invalidate_session(self) -> None:
        if self._session is not None:
            self._session.invalidate()

    @property
    def backups_root(self) -> Path:
        return self._backups_root or paths.backups_dir()

    @Property(bool, notify=listChanged)
    def hasList(self) -> bool:
        return self._opened is not None

    @Property(str, notify=listChanged)
    def listName(self) -> str:
        return "" if self._opened is None else self._opened.database.path.stem

    @Property(bool, notify=listChanged)
    def readOnly(self) -> bool:
        return self._opened is not None and self._opened.read_only

    @Property("QStringList", notify=listChanged)
    def problems(self) -> list[str]:
        return [] if self._opened is None else list(self._opened.problems)

    @Property(str, notify=listChanged)
    def packProblem(self) -> str:
        return self._pack_error

    @Property(int, notify=dataChanged)
    def sightingCount(self) -> int:
        if self._opened is None:
            return 0
        row = self._opened.database.connection.execute("SELECT count(*) FROM sightings").fetchone()
        return int(row[0])

    @Property(str, notify=dataChanged)
    def undoLabel(self) -> str:
        database = self.database
        return "" if database is None or database.read_only else database.undo_label() or ""

    @Property(str, notify=dataChanged)
    def redoLabel(self) -> str:
        database = self.database
        return "" if database is None or database.read_only else database.redo_label() or ""

    def open_path(self, path: Path) -> bool:
        if self.pack is None:
            self.message.emit(self._pack_error or "No data pack")
            return False
        self.close_list()
        try:
            self._opened = open_list(
                path,
                self._base_ids,
                self._backups_root or paths.backups_dir(),
                upgrader=TaxonomyUpgrader(self.pack, self._upgrade_taxonomies),
                predefined=self._predefined,
            )
        except Exception as error:
            log.exception("could not open %s", path)
            self.message.emit(f"Could not open {path.name}: {error}")
            return False
        if self._load_on_open and not self.taxa:
            self._taxa_loaded(self._build_taxa(self.pack.path))
        self.context = ListContext(self._opened.database.connection, self.pack, self._predefined)
        self._settings = replace(self._settings, last_list=str(path))
        self._save(self._settings)
        self._session = None
        self.listChanged.emit()
        self.dataChanged.emit()
        if self._opened.problems:
            self.message.emit(f"{path.stem} opened read-only: {self._opened.problems[0]}")
        upgraded = self._opened.pack_upgrade
        if upgraded is not None:
            tracker = upgraded.tracker
            self.message.emit(f"Upgraded {path.stem} from "
                              f"{taxonomy_label(tracker.previous_taxonomy_id)} to "
                              f"{tracker.base.name}")  # fmt: skip
            if not self._opened.read_only:
                self.unannounced_upgrade = (tracker, upgraded.snapshot.name)
                self.taxonomyUpgraded.emit(tracker, upgraded.snapshot.name)
        return True

    def close_list(self) -> None:
        if self._opened is not None:
            self._browse_extended = None
            self._extended_cache = {}
            self._opened.database.close()
            self._opened = None
            self.context = None
            self._session = None
            self.listChanged.emit()

    def reopen_last(self) -> None:
        last = self._settings.last_list
        if last and Path(last).is_file():
            self.open_path(Path(last))

    @Slot(QUrl)
    def openList(self, url: QUrl) -> None:
        self.open_path(Path(url.toLocalFile()))

    @Slot(QUrl)
    def importScythebill(self, url: QUrl) -> None:
        source = Path(url.toLocalFile())
        if self.pack is None:
            self.message.emit(self._pack_error or "No data pack")
            return
        target = paths.lists_dir() / (source.stem + LIST_SUFFIX)
        number = 2
        while target.exists():
            target = paths.lists_dir() / f"{source.stem} {number}{LIST_SUFFIX}"
            number += 1
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            result = import_bsxm(
                source,
                target,
                self.pack.base_taxonomy_id,
                self._base_ids,
                self._predefined,
                upgrader=TaxonomyUpgrader(self.pack, self._upgrade_taxonomies),
            )
        except Exception as error:
            self.message.emit(f"Could not import {source.name}: {error}")
            return
        self.open_path(target)
        upgraded = result.taxonomy_upgrade
        upgrade = ""
        if upgraded is not None:
            upgrade = (
                f", upgraded from {taxonomy_label(upgraded.previous_taxonomy_id)} "
                f"to {upgraded.base.name}"
            )
        self.message.emit(f"Imported {result.sightings} sightings from {source.name}{upgrade}")
        if upgraded is not None and self._opened is not None and not self.database.read_only:
            self.unannounced_upgrade = (upgraded, "")
            self.taxonomyUpgraded.emit(upgraded, "")

    # ------------------------------------------------------------ changes

    def changed(self) -> None:
        """Call after saving: refreshes the list context and every view."""
        if self._opened is not None and self.context is not None:
            self.context.reload(self._opened.database.connection)
        self._invalidate_session()
        self.dataChanged.emit()

    @Slot()
    def undo(self) -> None:
        database = self.database
        if database is None or database.read_only:
            return
        label = database.undo()
        self.changed()
        self.message.emit(f"Undid: {label}" if label else "Nothing to undo")

    @Slot()
    def redo(self) -> None:
        database = self.database
        if database is None or database.read_only:
            return
        label = database.redo()
        self.changed()
        self.message.emit(f"Redid: {label}" if label else "Nothing to redo")

    # ------------------------------------------------------------ drafts

    def save_draft(self, session_json: str) -> None:
        if self.database is not None:
            drafts.save_draft(self.database, session_json)

    def load_draft(self) -> str | None:
        return None if self.database is None else drafts.load_draft(self.database)

    def clear_draft(self) -> None:
        if self.database is not None:
            drafts.clear_draft(self.database)
