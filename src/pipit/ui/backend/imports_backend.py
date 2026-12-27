"""Importing an eBird file (My Data, the Record Format or a life list), a Scythebill CSV or any
spreadsheet into the open list, as a sequence of questions and a review (QML: ImportDialog).

A spreadsheet's columns are matched first (``pipit.imports.column_page``).

One worker thread runs the whole import (``pipit.imports.session.ImportRun``) on its own
read-only connection and the data pack, and waits for the answers to Scythebill's
questions in turn: only the new dates?, which species are the names it didn't know?, where
are the locations it couldn't place?, what about sightings already in the list?, and finally
the review: store it or not. Storing
makes a backup snapshot first, then writes the import as one undo step.
"""

from __future__ import annotations

import csv
import functools
import logging
import queue
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from pipit.bsxm.btxm import BtxmError, read_btxm
from pipit.domain.locations import is_built_in
from pipit.domain.partial_date import format_partial_date
from pipit.domain.place_labels import location_label
from pipit.domain.report import Location, ReportSet
from pipit.ebird import api
from pipit.entry.taxa import EntryTaxa
from pipit.imports.column_page import ColumnPage, SpreadsheetFile, target_label
from pipit.imports.commit import ImportStoreError, store
from pipit.imports.driver import ImportCancelled, ImportDriver
from pipit.imports.ebird_checklist import header_names
from pipit.imports.formats import SPREADSHEET, detect, open_source
from pipit.imports.freeform import Unresolved
from pipit.imports.location_headers import LocationHeaders
from pipit.imports.my_data import MissingHeaderError
from pipit.imports.places import Places
from pipit.imports.scythebill_csv import UnsupportedFileError, missing_taxonomy_values
from pipit.imports.session import ImportOutcome, ImportRefusedError, ImportRun, NewDates
from pipit.imports.source import ImportSource
from pipit.imports.spreadsheet import SpreadsheetError
from pipit.imports.taxa import TbdTaxon
from pipit.imports.unplaced import UnplacedLocations, distance_text
from pipit.query.session import ListSession
from pipit.storage import backup
from pipit.storage.database import ListDatabase
from pipit.storage.observer_ops import (
    Observer,
    ObserverError,
    chosen_observers,
    matching_observers,
    observer_choices,
    suggest_abbreviation,
)
from pipit.storage.repository import load_report
from pipit.storage.taxonomy_ops import install_taxonomy
from pipit.ui.backend.dispatch import Dispatcher, run_in_thread
from pipit.ui.backend.list_model import DictListModel
from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.taxa import downloads
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

log = logging.getLogger(__name__)
_CANCEL = "cancel"
_SHOWN_PLACES = 200
_SHOWN_MATCHES = 20


@dataclass(frozen=True)
class _ChooseSheet:
    """The column page's answer when another of the workbook's sheets is chosen."""

    name: str


@dataclass(frozen=True)
class _Job:
    source: Path
    list_path: Path
    pack_path: Path
    display: Taxonomy
    clements: Taxonomy
    avilist: Taxonomy
    backups_root: Path
    ebird_online: bool


class ImportsBackend(QObject):
    changed = Signal()
    matchesChanged = Signal()
    placeShown = Signal()  # an unplaced location's page, to fill in from currentPlace
    columnsShown = Signal()  # a sheet's columns: the page is built afresh
    showResolve = Signal()  # go to Resolve splits: the import left sp. to resolve

    def __init__(self, app: Any, *,
                 make_api: Callable[[], api.EBirdApi | None] | None = None) -> None:  # fmt: skip
        """``make_api``: eBird's API with the stored key, or None without one (tests give
        a recorded one)."""
        super().__init__()
        self._app = app
        self._make_api = make_api or _stored_api
        self._dispatcher = Dispatcher()
        self._answers: queue.Queue[Any] = queue.Queue()
        self._stage = "idle"
        self._file_name = ""
        self._format_name = ""
        self._error = ""
        self._details: dict[str, Any] = {}
        self._names: list[tuple[str, TbdTaxon]] = []
        self._chosen: dict[str, SightingTaxon] = {}
        self._name_index = 0
        self._several_taxonomies = False
        self._run: ImportRun | None = None
        self._matches: list[Any] = []
        self.matches_model = DictListModel(["name", "scientific"])
        self._columns: ColumnPage | None = None
        self._unplaced: UnplacedLocations | None = None
        self._place_matches: list[Location] = []
        self.place_matches_model = DictListModel(["label", "distance"])
        self._failed_rows: list[list[str]] = []
        self._observer_ids: list[str] = []
        self._observer_choices: list[str] = []
        self.observer_matches_model = DictListModel(["xmlId", "label", "detail"])
        self._header: list[str] | None = None
        self._source: Path | None = None
        self.transport: downloads.Transport = downloads.http_transport  # tests give a fake

    # ------------------------------------------------------------ state for QML

    @Property(str, notify=changed)
    def stage(self) -> str:
        """idle, reading, columns, taxonomies (download those the file needs?), downloading, dates,
        allDates, names, places, observers, duplicates, locationsDiffer, observersDiffer, review,
        storing, failed, done."""
        return self._stage

    @Property(str, notify=changed)
    def fileName(self) -> str:
        return self._file_name

    @Property(str, notify=changed)
    def formatName(self) -> str:
        """The file's kind ("eBird My Data", "Scythebill CSV", ...), once it's read."""
        return self._format_name

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._error

    @Property("QVariantMap", notify=changed)
    def details(self) -> dict[str, Any]:
        return self._details

    @Property(int, notify=changed)
    def nameIndex(self) -> int:
        return self._name_index

    @Property(int, notify=changed)
    def nameCount(self) -> int:
        return len(self._names)

    @Property("QVariantMap", notify=changed)
    def currentName(self) -> dict[str, Any]:
        if not 0 <= self._name_index < len(self._names):
            return {}
        key, name = self._names[self._name_index]
        chosen = self._chosen.get(key)
        return {
            "common": name.common_name or "", "scientific": name.scientific_name or "",
            "subspecies": name.subspecies or "", "places": self._place_names(name),
            "chosen": self._chosen_label(name, chosen) if chosen is not None else "",
            # its taxonomy, when the names are in more than one
            "taxonomy": self._name_taxonomy(name) if self._several_taxonomies else "",
        }  # fmt: skip

    @Property(QObject, notify=matchesChanged)
    def matches(self) -> DictListModel:
        return self.matches_model

    # ------------------------------------------------------------ starting

    @Slot(QUrl)
    def start(self, url: QUrl) -> None:
        database = self._app.database
        taxa = self._app.entry_taxa
        clements, avilist = self._app.taxa.get("clements"), self._app.taxa.get("avilist")
        pack = self._app.pack
        if (database is None or taxa is None or clements is None or avilist is None
                or pack is None or self._stage not in ("idle", "done", "failed")):  # fmt: skip
            return
        if database.read_only:
            self._app.message.emit(f"{database.path.name} is open read-only")
            return
        source = Path(url.toLocalFile())
        job = _Job(
            source,
            Path(database.path),
            pack.path,
            taxa.display,
            clements.display,
            avilist.display,
            self._app.backups_root,
            bool(self._app.settings.ebird_online),
        )
        self._answers = queue.Queue()
        self._source = source
        self._file_name = source.name
        self._error = ""
        self._format_name = ""
        self._details = {}
        self._names = []
        self._chosen = {}
        self._name_index = 0
        self._columns = None
        self._unplaced = None
        self._failed_rows = []
        self._set_stage("reading")
        run_in_thread("import", lambda: self._work(job))

    def _set_stage(self, stage: str, **details: Any) -> None:
        self._stage = stage
        if details:
            self._details = details
        self.changed.emit()

    def _post(self, stage: str, **details: Any) -> None:
        self._dispatcher.post(lambda: self._set_stage(stage, **details))

    def _wait(self) -> Any:
        return self._answers.get()

    # ------------------------------------------------------------ the worker

    def _work(self, job: _Job) -> None:
        try:
            self._import(job)
        except (ImportRefusedError, MissingHeaderError, UnsupportedFileError, ImportStoreError,
                OSError, ValueError,
                sqlite3.Error) as error:  # fmt: skip
            log.warning("import of %s failed: %s", job.source.name, error)
            message = str(error)
            self._dispatcher.post(lambda: self._fail(message))

    def _fail(self, message: str) -> None:
        self._error = message
        self._run = None
        self._set_stage("failed")

    def _import(self, job: _Job) -> None:
        connection = sqlite3.connect(f"file:{job.list_path}?mode=ro", uri=True)
        try:
            with DataPack(job.pack_path) as pack:
                report = load_report(connection)
                before = {location.id for location in report.iter_locations()}
                headers = header_names(pack.location_rows("ebird-checklist-headers.csv"))
                source: ImportSource | None
                places = None
                if detect(job.source, headers) == SPREADSHEET:
                    places = Places.of(report, pack)
                    source = self._match_columns(job.source, places, pack)
                    if source is None:
                        return self._cancelled()
                else:
                    source = open_source(job.source, checklist_headers=headers)
                prepare = getattr(source, "prepare", None)
                if prepare is not None:  # a checklist download: ask eBird, if allowed
                    prepare(self._make_api() if job.ebird_online else None)
                name = source.format_name
                self._dispatcher.post(lambda: self._set_format(name))
                needed = self._world_taxonomies_needed(job, report, source)
                if needed:
                    answer = self._offer_taxonomies(needed)
                    if answer == _CANCEL:
                        return self._cancelled()
                    if answer == "download":
                        self._download_taxonomies(needed)
                        report, places = load_report(connection), None  # with them
                        before = {location.id for location in report.iter_locations()}
                checklists = ListSession(connection, pack).checklists()
                assert checklists is not None
                run = ImportRun(report, source, taxonomy=job.display, clements=job.clements,
                                avilist=job.avilist, pack=pack, places=places,
                                checklists=checklists)  # fmt: skip
                self._run = run
                self._header = source.header
                self._post("reading")
                outcome = ImportDriver(run, _DialogQuestions(self, connection)).drive()
                if outcome is None:
                    return self._cancelled()
                self._failed_rows = list(run.counts.failed_rows)
                self._post("review", **self._review(run, outcome, before))
                if self._wait() != "store":
                    return self._cancelled()
                self._post("storing")
                with ListDatabase.open(job.list_path) as database:
                    backup.snapshot(database.connection, job.list_path, job.backups_root,
                                    "import")  # fmt: skip
                    store(database, run, outcome, f"Import {job.source.name}")
                added = len(outcome.added)
                resolve = bool(outcome.sp_to_resolve)
                self._dispatcher.post(lambda: self._stored(added, resolve))
        finally:
            connection.close()
        return None

    # ------------------------------------------------------------ a spreadsheet's columns

    def _match_columns(self, path: Path, places: Places,
                       pack: DataPack) -> SpreadsheetFile | None:  # fmt: skip
        """The spreadsheet as the column page's answers read it; None if cancelled. (On the
        worker's thread: a large sheet takes a while to read.)"""
        page = ColumnPage(path, places, LocationHeaders(places, pack))
        self._dispatcher.post(lambda: self._set_format(SpreadsheetFile.format_name))
        while True:
            self._dispatcher.post(lambda: self._ask_columns(page))
            answer = self._wait()
            if answer == _CANCEL:
                return None
            if not isinstance(answer, _ChooseSheet):
                return page.source()
            try:
                page.choose_sheet(answer.name)
            except SpreadsheetError as error:
                self._dispatcher.post(functools.partial(self._app.message.emit, str(error)))

    def _ask_columns(self, page: ColumnPage) -> None:
        self._columns = page
        self._set_stage("columns")
        self.columnsShown.emit()

    @Property("QVariantMap", notify=columnsShown)
    def columnPage(self) -> dict[str, Any]:
        """The sheet's columns, and what each can be imported as (their labels and groups):
        what stays the same while the page is answered."""
        page = self._columns
        if page is None:
            return {}
        return {
            "sheets": page.sheets, "sheet": page.sheets.index(page.sheet) if page.sheet else -1,
            "choices": [{"label": target_label(target),
                         "group": "" if target is None else target.field.group}
                        for target in page.choices],
            "columns": [{"letter": column.letter, "header": column.header,
                         "examples": " · ".join(column.examples), "section": column.section}
                        for column in page.columns],
        }  # fmt: skip

    @Property("QVariantMap", notify=changed)
    def columnAnswers(self) -> dict[str, Any]:
        """Each column's choice, as an index into the page's ``choices``, whether another
        column has the same one, whether it's a location seen (``seen``) and which one
        (``seenAt``, "" until it's picked), whether it's a new location seen (``isNew``), its
        name and what it's inside (``newName`` and ``newInside``, "" until given) and whether
        that already has one of the name (``newIsThere``), and the page's ``problem``
        ("duplicates", "species" or "")."""
        page = self._columns
        if page is None:
            return {}
        duplicates = page.duplicates()
        new = [page.new_location_of(column.index) for column in page.columns]
        return {
            "problem": page.problem,
            "chosen": [page.choices.index(page.choice_of(column.index))
                       for column in page.columns],
            "duplicate": [column.index in duplicates for column in page.columns],
            "seen": [page.is_location_seen(column.index) for column in page.columns],
            "seenAt": [_label(page.location_of(column.index)) for column in page.columns],
            "isNew": [location is not None for location in new],
            "newName": ["" if location is None else location.name for location in new],
            "newInside": [_label(page.parent_of_new(column.index)) for column in page.columns],
            "newIsThere": [page.already_there(column.index) is not None
                           for column in page.columns],
        }  # fmt: skip

    @Slot(int, int)
    def chooseColumn(self, row: int, choice: int) -> None:
        """What the page's ``row`` is imported as: one of its ``choices``."""
        page = self._columns
        if (self._stage == "columns" and page is not None and 0 <= row < len(page.columns)
                and 0 <= choice < len(page.choices)):  # fmt: skip
            page.choose(page.columns[row].index, page.choices[choice])
            self.changed.emit()

    @Slot(str)
    def searchSeenAt(self, text: str) -> None:
        """Which location is a column of ticks for, or a new one inside? Offers matches
        (``placeMatches``)."""
        page = self._columns
        if self._stage == "columns" and page is not None:
            self._offer_places(page.find_locations(text)[:_SHOWN_MATCHES])

    @Slot(int, int)
    def pickSeenAt(self, row: int, index: int) -> None:
        """The match found is the location the page's ``row`` has ticks for."""
        if 0 <= index < len(self._place_matches):
            self._choose_seen_at(row, self._place_matches[index])
            self._offer_places([])

    @Slot(int)
    def unpickSeenAt(self, row: int) -> None:
        """The location picked is being typed over."""
        self._choose_seen_at(row, None)

    def _choose_seen_at(self, row: int, location: Location | None) -> None:
        page = self._columns
        if self._stage == "columns" and page is not None and 0 <= row < len(page.columns):
            page.choose_location(page.columns[row].index, location)
            self.changed.emit()

    @Slot(int, str)
    def nameNewSeen(self, row: int, name: str) -> None:
        """What the new location the page's ``row`` has ticks for is called."""
        page = self._columns
        if self._stage == "columns" and page is not None and 0 <= row < len(page.columns):
            page.name_new_location(page.columns[row].index, name)
            self.changed.emit()

    @Slot(int, int)
    def pickNewInside(self, row: int, index: int) -> None:
        """The match found is what the ``row``'s new location is inside."""
        if 0 <= index < len(self._place_matches):
            self._put_new_in(row, self._place_matches[index])
            self._offer_places([])

    @Slot(int)
    def unpickNewInside(self, row: int) -> None:
        """What the new location is inside is being typed over."""
        self._put_new_in(row, None)

    def _put_new_in(self, row: int, parent: Location | None) -> None:
        page = self._columns
        if self._stage == "columns" and page is not None and 0 <= row < len(page.columns):
            page.put_new_location_in(page.columns[row].index, parent)
            self.changed.emit()

    @Slot(int)
    def chooseSheet(self, index: int) -> None:
        page = self._columns
        if (self._stage == "columns" and page is not None and 0 <= index < len(page.sheets)
                and page.sheets[index] != page.sheet):  # fmt: skip
            self._set_stage("reading")
            self._answers.put(_ChooseSheet(page.sheets[index]))

    @Slot()
    def acceptColumns(self) -> None:
        if self._stage == "columns" and self._columns is not None and not self._columns.problem:
            self._set_stage("reading")
            self._answers.put("columns")

    # ------------------------------------------------------------ world taxonomies

    @staticmethod
    def _world_taxonomies_needed(job: _Job, report: ReportSet,
                                 source: Any) -> list[downloads.WorldTaxonomy]:  # fmt: skip
        """``MissingTaxonomyDownloads``: the world taxonomies a Scythebill CSV names that the
        list doesn't have (its rows in them wouldn't be imported)."""
        values: list[str] = getattr(source, "taxonomy_values", [])
        if not values:
            return []
        missing = missing_taxonomy_values(values, import_taxonomy=job.display,
                                          clements=job.clements, avilist=job.avilist,
                                          extended=report.extended_taxonomies)  # fmt: skip
        return [world for world in downloads.WORLD_TAXONOMIES if world.id in missing]

    def _offer_taxonomies(self, needed: list[downloads.WorldTaxonomy]) -> Any:
        """Download them first? "download", "skip" (import without them) or cancel."""
        self._post("taxonomies", names=[world.name for world in needed])
        return self._wait()

    def _download_taxonomies(self, needed: list[downloads.WorldTaxonomy]) -> None:
        """Each in turn, added to the list (an undo step each, as from Taxonomies); one that
        can't be downloaded is reported, and its rows aren't imported."""
        for world in needed:
            self._post("downloading", name=world.name)
            try:
                read, _warnings = read_btxm(downloads.download(world, self.transport))
            except (downloads.DownloadError, BtxmError) as error:
                message = f"Could not download {world.name}: {error}"
                self._dispatcher.post(functools.partial(self._app.message.emit, message))
                continue
            done: queue.Queue[None] = queue.Queue()
            self._dispatcher.post(functools.partial(self._install, read, done))
            done.get()

    def _install(self, taxonomy: Taxonomy, done: queue.Queue[None]) -> None:
        try:
            self._app.edits.apply(f"Add {taxonomy.name}",
                                  lambda connection: install_taxonomy(connection, taxonomy),
                                  done=f"{taxonomy.name} was downloaded and installed")  # fmt: skip
        finally:
            done.put(None)

    @Slot(str)
    def answerTaxonomies(self, answer: str) -> None:
        """Download the taxonomies the file needs ("download"), or import without them
        ("skip")."""
        if self._stage == "taxonomies" and answer in ("download", "skip"):
            self._set_stage("reading")
            self._answers.put(answer)

    def _set_format(self, name: str) -> None:
        self._format_name = name
        self.changed.emit()

    def _cancelled(self) -> None:
        self._dispatcher.post(lambda: self._set_stage("idle"))

    def _stored(self, added: int, resolve: bool = False) -> None:
        """Stored; with sp. to resolve, on to Resolve splits (``ImportController`` navigates
        to "resolveTaxa")."""
        self._run = None
        self._set_stage("done")
        self._app.changed()
        self._app.message.emit(f"Imported {added} sightings from {self._file_name}")
        if resolve:
            self.showResolve.emit()

    def _review(self, run: ImportRun, outcome: ImportOutcome,
                before: set[str]) -> dict[str, Any]:  # fmt: skip
        new_places = [location for location in run.places.walk() if location.id not in before]
        updated = [location for location in run.place_builder.changed if location.id in before]
        counts = run.counts
        by_taxonomy = run.counts_by_taxonomy(outcome.added)
        return {
            "added": len(outcome.added), "removed": len(outcome.removed),
            "newPlaces": len(new_places),
            "places": [_path(location) for location in new_places
                       if not is_built_in(location)][:_SHOWN_PLACES],
            "updatedPlaces": len(updated),
            "visitsAdded": outcome.visits_added, "visitsReplaced": outcome.visits_replaced,
            "failed": counts.failed, "spuhsDropped": counts.spuhs_dropped,
            "merged": counts.merged, "spToResolve": len(outcome.sp_to_resolve),
            # with several taxonomies, how many sightings went into each
            "byTaxonomy": [{"name": name, "count": count} for name, count in by_taxonomy]
                          if len(by_taxonomy) > 1 else [],
            "inMissingTaxonomies": counts.in_missing_taxonomies,
            "missingTaxonomies": ", ".join(run.missing_taxonomy_ids),
        }  # fmt: skip

    # ------------------------------------------------------------ answers

    @Slot(bool)
    def answerDates(self, only_new: bool) -> None:
        if self._stage == "dates":
            self._set_stage("reading")
            self._answers.put(only_new)

    @Slot()
    def importAnyway(self) -> None:
        if self._stage == "allDates":
            self._set_stage("reading")
            self._answers.put(True)

    @Slot(str)
    def answerDuplicates(self, choice: str) -> None:
        if self._stage == "duplicates" and choice in ("importAll", "drop", "overwrite"):
            self._set_stage("reading")
            self._answers.put(choice)

    @Slot(str)
    def answerLocations(self, choice: str) -> None:
        """The answer: separate or merge."""
        if self._stage == "locationsDiffer" and choice in ("separate", "merge"):
            self._set_stage("reading")
            self._answers.put(choice)

    @Slot(str)
    def answerObservers(self, choice: str) -> None:
        """Other observers' sightings: "mergeObservers", "preferImport", "preferExisting"."""
        if self._stage == "observersDiffer" and choice in ("mergeObservers", "preferImport",
                                                           "preferExisting"):  # fmt: skip
            self._set_stage("reading")
            self._answers.put(choice)

    @Slot()
    def confirm(self) -> None:
        if self._stage == "review":
            self._answers.put("store")

    @Slot()
    def cancel(self) -> None:
        if self._stage in (
            "columns",
            "taxonomies",
            "dates",
            "allDates",
            "names",
            "places",
            "observers",
            "duplicates",
            "locationsDiffer",
            "observersDiffer",
            "review",
        ):
            self._answers.put(_CANCEL)
            self._set_stage("idle")
        elif self._stage in ("failed", "done"):
            self._set_stage("idle")

    # ------------------------------------------------------------ observers

    def _ask_observers(self, chosen: list[str]) -> None:
        """``ImportChooseUsersPanel``: who saw them, starting from the list's chosen
        observers (Enter sightings' Who)."""
        run = self._run
        known = set() if run is None else {user.id for user in run.report.users}
        self._observer_ids = [xml_id for xml_id in chosen if xml_id in known]
        self.observer_matches_model.replace_all([])
        self._set_stage("observers", total=0 if run is None else len(run.imports))

    def _observers_now(self) -> list[Observer]:
        run = self._run
        users = [] if run is None else run.report.users
        return [Observer(user.id, user.name, user.abbreviation) for user in users]

    @Property("QVariantList", notify=changed)
    def chosenObservers(self) -> list[dict[str, str]]:
        """The observers chosen for the import, as chips ({xmlId, label})."""
        by_id = {observer.xml_id: observer for observer in self._observers_now()}
        return [{"xmlId": xml_id, "label": by_id[xml_id].label}
                for xml_id in self._observer_ids if xml_id in by_id]  # fmt: skip

    @Property(QObject, constant=True)
    def observerMatches(self) -> DictListModel:
        return self.observer_matches_model

    @Slot(str)
    def findObserver(self, query: str) -> None:
        found = matching_observers(self._observers_now(), query, set(self._observer_ids))
        self._observer_choices = [observer.xml_id for observer in found]
        self.observer_matches_model.replace_all(observer_choices(found))

    @Slot(int)
    def addObserver(self, index: int) -> None:
        if self._stage == "observers" and 0 <= index < len(self._observer_choices):
            self._observer_ids.append(self._observer_choices[index])
            self.observer_matches_model.replace_all([])
            self.changed.emit()

    @Slot(str)
    def removeObserver(self, xml_id: str) -> None:
        if self._stage == "observers" and xml_id in self._observer_ids:
            self._observer_ids.remove(xml_id)
            self.changed.emit()

    @Slot(str, result=str)
    def suggestAbbreviation(self, name: str) -> str:
        """A new observer's abbreviation while the name is typed (and it isn't)."""
        return suggest_abbreviation(self._observers_now(), name)

    @Slot(str, str, result=str)
    def newObserver(self, name: str, abbreviation: str) -> str:
        """New observer...: added with the import, and chosen; why not, else ""."""
        run = self._run
        if self._stage != "observers" or run is None:
            return ""
        try:
            self._observer_ids.append(run.add_observer(name, abbreviation.strip()))
        except ObserverError as error:
            return str(error)
        self.changed.emit()
        return ""

    @Slot()
    def chooseObservers(self) -> None:
        """OK: at least one observer (Scythebill's OK does nothing without one)."""
        if self._stage == "observers" and self._observer_ids:
            self._set_stage("reading")
            self._answers.put(list(self._observer_ids))

    # ------------------------------------------------------------ names

    def _ask_names(self, names: list[tuple[str, TbdTaxon]]) -> None:
        """Each name is resolved in its own taxonomy (the import's names come first)."""
        self._names = names
        self._several_taxonomies = len({id(name.taxonomy) for _, name in names}) > 1
        self._chosen = {}
        self._name_index = 0
        self._set_stage("names", count=len(names))

    def _name_taxonomy(self, name: TbdTaxon) -> str:
        run = self._run
        if run is None or name.taxonomy is None:
            return ""
        return run.taxonomy_name(name.taxonomy)

    def _taxa_of(self, name: TbdTaxon) -> EntryTaxa | None:
        """The taxa to search for a name: those of its taxonomy (the list's own, or the
        other bird taxonomy, when the file names it)."""
        if name.taxonomy is None:
            return cast(EntryTaxa | None, self._app.entry_taxa)
        return cast(EntryTaxa | None, self._app.taxa_for_row(name.taxonomy.id))

    @Slot(str)
    def searchSpecies(self, text: str) -> None:
        taxa = (self._taxa_of(self._names[self._name_index][1])
                if 0 <= self._name_index < len(self._names) else None)  # fmt: skip
        self._matches = [] if taxa is None or not text.strip() else taxa.search(text, limit=20)
        self.matches_model.replace_all([
            {"name": match.common_name, "scientific": match.scientific_name}
            for match in self._matches
        ])  # fmt: skip
        self.matchesChanged.emit()

    @Slot(int)
    def pickMatch(self, index: int) -> None:
        """The species searched for is what the current name means; on to the next."""
        if self._run is None or not 0 <= index < len(self._matches):
            return
        key, name = self._names[self._name_index]
        try:
            self._chosen[key] = self._run.chosen_taxon(self._matches[index].taxon_id, name)
        except (KeyError, ValueError) as error:
            self._app.message.emit(str(error))
            return
        self.searchSpecies("")
        self._next_name()

    @Slot()
    def leaveOut(self) -> None:
        """Leave the current name's sightings out of the import."""
        if 0 <= self._name_index < len(self._names):
            self._chosen.pop(self._names[self._name_index][0], None)
            self._next_name()

    @Slot()
    def previousName(self) -> None:
        if self._stage == "names" and self._name_index > 0:
            self._name_index -= 1
            self.changed.emit()

    def _next_name(self) -> None:
        self._name_index += 1
        if self._name_index >= len(self._names):
            self._set_stage("reading")
            self._answers.put(dict(self._chosen))
            return
        self.changed.emit()

    # ------------------------------------------------------------ unplaced locations

    def _ask_places(self, pages: UnplacedLocations) -> None:
        self._unplaced = pages
        self._set_stage("places", count=len(pages))
        self._show_place()

    def _show_place(self) -> None:
        self._offer_places([])
        self.changed.emit()
        self.placeShown.emit()

    @Property(int, notify=changed)
    def placeIndex(self) -> int:
        return 0 if self._unplaced is None else self._unplaced.index

    @Property(int, notify=changed)
    def placeCount(self) -> int:
        return 0 if self._unplaced is None else len(self._unplaced)

    @Property("QVariantMap", notify=changed)
    def currentPlace(self) -> dict[str, Any]:
        """The unplaced location asked about: the text as written, its sightings by date, and
        its answer so far (``chosen``, one of the places there are, if ``existing``; else a
        new one's ``name`` and ``parent``). With coordinates, also those, how far from them
        ``chosen`` is, and whether there are places near them to offer (``nearby``: only
        without a name to search for)."""
        pages, run = self._unplaced, self._run
        if pages is None or run is None:
            return {}
        rows = run.rows_at(pages.current.key)
        by_date: dict[str, list[str]] = {}
        for row in rows:
            date = "" if row.date is None else format_partial_date(row.date)
            by_date.setdefault(date, []).append(row.species)
        lat_long = pages.current.lat_long
        return {
            "text": pages.current.original_text, "existing": pages.existing,
            "coordinates": "" if lat_long is None else
            f"{_without_end_zeros(lat_long.latitude)}, {_without_end_zeros(lat_long.longitude)}",
            "distance": self._distance(pages.chosen),
            "nearby": pages.nameless and bool(pages.nearest()),
            "chosen": _label(pages.chosen), "name": pages.name, "parent": _label(pages.parent),
            "ready": pages.ready, "sightings": len(rows),
            "dates": [{"date": date, "species": ", ".join(species)}
                      for date, species in by_date.items()],
        }  # fmt: skip

    @Property(QObject, constant=True)
    def placeMatches(self) -> DictListModel:
        return self.place_matches_model

    @Slot(str)
    def searchPlaces(self, text: str) -> None:
        """Search the places there are, and the new ones answered on other pages. With
        nothing typed for a location without a name, the nearest ones."""
        found = [] if self._unplaced is None else self._unplaced.offers(text)
        self._offer_places(found[:_SHOWN_MATCHES])

    def _offer_places(self, found: list[Location]) -> None:
        existing = self._unplaced is not None and self._unplaced.existing
        self._place_matches = found
        self.place_matches_model.replace_all([
            {"label": _label(location), "distance": self._distance(location) if existing else ""}
            for location in found
        ])  # fmt: skip

    def _distance(self, location: Location | None) -> str:
        """How far a place is from the unplaced location's coordinates, "" if not known."""
        if self._unplaced is None or location is None:
            return ""
        kilometers = self._unplaced.distance_km(location)
        return "" if kilometers is None else distance_text(kilometers)

    def _answer_place(self, **answer: Any) -> None:
        """Part of the page's answer, as ``UnplacedLocations`` names it."""
        if self._stage == "places" and self._unplaced is not None:
            for part, value in answer.items():
                setattr(self._unplaced, part, value)
            self.changed.emit()

    @Slot(bool)
    def setPlaceExisting(self, existing: bool) -> None:
        """One of the places there are, or a new one?"""
        self._offer_places([])
        self._answer_place(existing=existing)

    @Slot(int)
    def pickPlace(self, index: int) -> None:
        """The place found is where it was, or (for a new one) what it's inside."""
        if self._unplaced is None or not 0 <= index < len(self._place_matches):
            return
        found = self._place_matches[index]
        self._offer_places([])
        if self._unplaced.existing:
            self._answer_place(chosen=found)
        else:
            self._answer_place(parent=found)

    @Slot()
    def unpickPlace(self) -> None:
        """The place picked is being typed over."""
        if self._unplaced is not None:
            self._answer_place(**{"chosen" if self._unplaced.existing else "parent": None})

    @Slot(str)
    def setPlaceName(self, name: str) -> None:
        self._answer_place(name=name)

    @Slot()
    def nextPlace(self) -> None:
        """The page's answer is given: on to the next location, or the import goes on."""
        pages = self._unplaced
        if self._stage != "places" or pages is None or not pages.ready:
            return
        if pages.next():
            self._show_place()
            return
        self._set_stage("reading")
        self._answers.put(pages.answers)

    @Slot()
    def previousPlace(self) -> None:
        if self._stage == "places" and self._unplaced is not None and self._unplaced.index > 0:
            self._unplaced.back()
            self._show_place()

    # ------------------------------------------------------------ rows left out

    @Slot(result=str)
    def saveFailedRows(self) -> str:
        """``writeFailedLines``: the rows not imported, with the header, next to the file
        as "<name>-failed.csv" (or -1-failed, -2-failed... if taken). Returns the path."""
        if self._source is None or not self._failed_rows:
            return ""
        stem = self._source.stem
        for index in range(50):
            suffix = "-failed.csv" if index == 0 else f"-{index}-failed.csv"
            target = self._source.with_name(stem + suffix)
            if not target.exists():
                break
        else:
            return ""
        with target.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file, lineterminator="\n")
            if self._header is not None:  # Record Format files have none
                writer.writerow(self._header)
            writer.writerows(self._failed_rows)
        self._app.message.emit(f"Saved the rows not imported as {target.name}")
        return str(target)

    # ------------------------------------------------------------ helpers

    def _place_names(self, name: TbdTaxon) -> str:
        run = self._run
        if run is None:
            return ""
        shown = [_path(run.places.by_id[location_id]) for location_id in name.location_ids
                 if location_id in run.places.by_id][:3]  # fmt: skip
        more = len(name.location_ids) - len(shown)
        return "; ".join(shown) + (f" and {more} more" if more > 0 else "")

    def _chosen_label(self, name: TbdTaxon, taxon: SightingTaxon) -> str:
        run = self._run
        if run is None:
            return ""
        # chosen as a base taxon: AviList's are eBird/Clements ones
        taxonomy = name.taxonomy
        lookup = run.base if taxonomy is None or isinstance(taxonomy, MappedTaxonomy) else taxonomy
        found = lookup.get(taxon.ids[0])
        return (found.common_name or found.name) if found is not None else taxon.ids[0]


class _DialogQuestions:
    """``Questions`` answered on the import dialog's screens: from the worker thread, each
    question is posted as a stage for QML and its answer awaited."""

    def __init__(self, backend: ImportsBackend, connection: sqlite3.Connection) -> None:
        self._backend = backend
        self._connection = connection

    def _ask(self, stage: str, **details: Any) -> Any:
        self._backend._post(stage, **details)
        return self._answer()

    def _answer(self) -> Any:
        answer = self._backend._wait()
        if answer == _CANCEL:
            raise ImportCancelled
        return answer

    def only_new_dates(self, dates: NewDates) -> bool:
        return bool(self._ask("dates", new=len(dates.new), inFile=dates.in_file,
                              first=format_partial_date(dates.new[0]),
                              last=format_partial_date(dates.new[-1])))  # fmt: skip

    def all_dates_known(self, in_file: int) -> None:
        self._ask("allDates", inFile=in_file)

    def names(self, names: dict[str, TbdTaxon]) -> dict[str, SightingTaxon]:
        backend, items = self._backend, list(names.items())
        backend._dispatcher.post(lambda: backend._ask_names(items))
        return cast(dict[str, SightingTaxon], self._answer())

    def places(self, unplaced: list[Unresolved]) -> dict[str, Location]:
        backend, run = self._backend, self._backend._run
        assert run is not None
        # Made here: the coordinates are looked up in this thread's data pack
        pages = UnplacedLocations(run.place_builder, unplaced)
        backend._dispatcher.post(lambda: backend._ask_places(pages))
        return cast(dict[str, Location], self._answer())

    def observers(self) -> list[str]:
        backend, chosen = self._backend, chosen_observers(self._connection)
        backend._dispatcher.post(lambda: backend._ask_observers(chosen))
        return cast(list[str], self._answer())

    def duplicates(self, duplicates: int, total: int) -> str:
        return cast(str, self._ask("duplicates", duplicates=duplicates, total=total,
                                   all=duplicates == total))  # fmt: skip

    def separate_locations(self, share: str) -> bool:
        return bool(self._ask("locationsDiffer", share=share) == "separate")

    def observers_differ(self) -> str:
        return cast(str, self._ask("observersDiffer"))


def _stored_api() -> api.EBirdApi | None:
    key = api.stored_key()
    return api.EBirdApi(key) if key else None


def _without_end_zeros(coordinate: str) -> str:
    """A coordinate as stored, "48.8635000", without the zeros at its end."""
    return coordinate.rstrip("0").rstrip(".")


def _label(location: Location | None) -> str:
    return "" if location is None else location_label(location).text


def _path(location: Location) -> str:
    """A place and what it's in, up to its country: "Madrona Marsh, Los Angeles, California"."""
    names = []
    current: Location | None = location
    while current is not None and current.type != "region":
        names.append(current.name)
        if current.type == "country":
            break
        current = current.parent
    return ", ".join(names)
