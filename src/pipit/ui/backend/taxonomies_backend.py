"""The Taxonomies screen for QML (Scythebill's Manage taxonomies, and its choice of the current
taxonomy): the two bird taxonomies (AviList, eBird/Clements: a view of the same sightings) and
the list's own taxonomies (mammals, say), each with what's in it; choosing one to browse on the
Species and Locations screens; deleting one of the list's own (with its sightings, one undo
step); adding one from a ``.btxm`` file, replacing one with a newer version (its sightings
mapped by name; for any that aren't, a species of the new version is asked for, or they're
left out; after a snapshot, one undo step), and saving one as a ``.btxm``; reading and
saving one as a CSV file too (``taxonomy_csv``); downloading Scythebill's world taxonomies
(``pipit_taxonomy.taxa.downloads``), only when asked. Resolve splits, after a taxonomy
upgrade, is in ``UpgradeBackend``.
"""

from __future__ import annotations

import functools
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from pipit.browse.dates import display_date
from pipit.browse.species import place_labels
from pipit.bsxm.btxm import BtxmError, read_btxm, write_btxm
from pipit.bsxm.taxonomy_csv import TaxonomyCsvError, read_taxonomy_csv, write_taxonomy_csv
from pipit.entry.taxa import EntryTaxa
from pipit.output.names import resolved_common_name, resolved_full_name
from pipit.storage import backup
from pipit.storage.taxonomy_ops import (
    Replacement,
    delete_taxonomy,
    extended_taxonomy,
    install_taxonomy,
    list_taxonomies,
    plan_replacement,
    replace_taxonomy,
)
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.dispatch import Dispatcher, run_in_thread
from pipit.ui.backend.list_edit import READ_ONLY
from pipit.ui.backend.list_model import DictListModel
from pipit_taxonomy.taxa import downloads
from pipit_taxonomy.taxa.model import Taxonomy
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.taxon_rows import joined

log = logging.getLogger(__name__)

_BIRDS = (
    ("avilist", "AviList",
     "The AviList checklist's species, groups and names. Your sightings are kept in "
     "eBird/Clements, so switching changes only how they're shown."),
    ("clements", "eBird/Clements",
     "The taxonomy eBird uses, and the one your sightings are kept in."),
)  # fmt: skip


class TaxonomiesBackend(QObject):
    changed = Signal()
    downloadChanged = Signal()
    replaceChanged = Signal()  # the replacement being reviewed

    def __init__(self, app: AppController) -> None:
        super().__init__()
        self._app = app
        self._rows: list[dict[str, Any]] = []
        self._resolve_requested = False
        self._plan: Replacement | None = None
        self._new_taxa: EntryTaxa | None = None
        self._groups: list[dict[str, Any]] = []  # the unmapped taxa, each with its sightings
        self._group_index = 0
        self._chosen: dict[str, str | None] = {}  # group key -> taxon id, or None: leave out
        self._stage = "idle"  # "names" (one unmapped taxon at a time), "review", "idle"
        # Downloading world taxonomies: "idle", "checking" (asking for the versions),
        # "choosing", "downloading", "done" (what happened, in ``_download_lines``).
        self._download_stage = "idle"
        self._offers: list[dict[str, Any]] = []
        self._download_status = ""
        self._download_progress = 0.0
        self._download_lines: list[str] = []
        self._all_up_to_date = False
        self.transport: downloads.Transport = downloads.http_transport  # tests give a fake
        self._run = run_in_thread
        self._dispatcher = Dispatcher()
        self.matches_model = DictListModel(["taxon", "name", "scientific"])
        self.rows_model = DictListModel(
            ["key", "kind", "name", "detail", "species", "sightings", "credits", "current"]
        )
        app.listChanged.connect(self._reload)
        app.dataChanged.connect(self._reload)
        app.taxaReadyChanged.connect(self._reload)
        self._reload()

    @Slot()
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
        if database is None or row.get("kind") != "list":
            return
        saved = self._app.edits.apply(
            f"Delete {row['name']}",
            lambda connection: delete_taxonomy(connection, key),
            done=lambda removed: (f"Deleted {row['name']} and its {removed} "
                                  f"{'sighting' if removed == 1 else 'sightings'}"),
        )  # fmt: skip
        if saved is None:
            return
        if self._app.browse_extended == key:
            self._app.setBrowseTaxonomy(self._app.settings.display_taxonomy)
        self._app.forget_extended()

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

    # ------------------------------------------------------------ .btxm files

    @Slot(QUrl)
    def importTaxonomy(self, url: QUrl) -> None:
        """Add a taxonomy from a .btxm or .csv file (Scythebill's ``ExtendedTaxonomyCsvImporter``
        reads a .csv), or start replacing the list's own version."""
        database = self._app.database
        if database is None:
            return
        if database.read_only:
            self._app.message.emit(READ_ONLY)
            return
        path = Path(url.toLocalFile())
        try:
            data = path.read_bytes()
            if path.suffix.lower() == ".csv":
                taxonomy = read_taxonomy_csv(data)
            else:
                taxonomy, _warnings = read_btxm(data)
        except (OSError, BtxmError, TaxonomyCsvError) as error:
            self._app.message.emit(f"Could not read {path.name}: {error}")
            return
        self._add(taxonomy)

    def _add(self, taxonomy: Taxonomy) -> bool:
        """``ExtendedTaxonomyAdder.addTaxonomy``: a taxonomy the list doesn't have is added (one
        undo step; True); one it has starts the replacement (False: asked, then reviewed)."""
        database = self._app.database
        assert database is not None
        if extended_taxonomy(database.connection, taxonomy.id) is None:
            self._app.edits.apply(
                f"Add {taxonomy.name}", lambda connection: install_taxonomy(connection, taxonomy)
            )
            return True
        self._plan = plan_replacement(database.connection, taxonomy)
        self._new_taxa = EntryTaxa(taxonomy, taxonomy)
        old = self._plan.old
        places = place_labels(database.connection)
        groups: dict[str, dict[str, Any]] = {}
        for sighting in self._plan.failed:
            key = joined(sighting.taxon)
            group = groups.get(key)
            if group is None:
                resolved = sighting.taxon.resolve_internal(old)
                group = groups[key] = {"key": key, "common": resolved_common_name(resolved),
                                       "scientific": resolved_full_name(resolved),
                                       "rows": [], "where": []}  # fmt: skip
            group["rows"].append(sighting.row)
            date = sighting.date
            when = display_date(date.year, date.month, date.day) if date else "undated"
            place = places.get(sighting.location_xml_id or "", "No place")
            group["where"].append(f"{place}, {when}")
        self._groups = list(groups.values())
        self._group_index = 0
        self._chosen = {}
        self._stage = "names" if self._groups else "review"
        self.matches_model.reset([])
        self.replaceChanged.emit()
        return False

    @Property(str, notify=replaceChanged)
    def replaceStage(self) -> str:
        return self._stage

    @Property("QVariantMap", notify=replaceChanged)
    def replacement(self) -> dict[str, Any]:
        plan = self._plan
        if plan is None:
            return {}
        group = self._groups[self._group_index] if self._groups and self._stage == "names" else {}
        chosen = [g for g in self._groups if self._chosen.get(g["key"])]
        return {
            "from": plan.old.name, "to": plan.new.name, "sightings": plan.sightings,
            "mapped": len(plan.upgraded), "unmapped": len(plan.failed),
            "taxa": len(self._groups), "index": self._group_index,
            "common": group.get("common", ""), "scientific": group.get("scientific", ""),
            "where": group.get("where", []),
            "chosen": sum(len(g["rows"]) for g in chosen),
            "leftOut": len(plan.failed) - sum(len(g["rows"]) for g in chosen),
        }  # fmt: skip

    @Property(QObject, notify=replaceChanged)
    def matches(self) -> DictListModel:
        return self.matches_model

    @Slot(str)
    def searchNew(self, text: str) -> None:
        taxa = self._new_taxa
        found = [] if taxa is None else taxa.search(text, limit=30)
        self.matches_model.reset([{"taxon": m.taxon_id, "name": m.common_name or m.scientific_name,
                                   "scientific": m.scientific_name} for m in found])  # fmt: skip

    def _answer(self, taxon_id: str | None) -> None:
        if self._stage != "names" or not self._groups:
            return
        self._chosen[self._groups[self._group_index]["key"]] = taxon_id
        self.matches_model.reset([])
        if self._group_index + 1 < len(self._groups):
            self._group_index += 1
        else:
            self._stage = "review"
        self.replaceChanged.emit()

    @Slot(int)
    def pickMatch(self, index: int) -> None:
        rows = self.matches_model.rows()
        if 0 <= index < len(rows):
            self._answer(str(rows[index]["taxon"]))

    @Slot()
    def leaveOut(self) -> None:
        self._answer(None)

    @Slot()
    def previousName(self) -> None:
        if self._stage == "review" and self._groups:
            self._stage = "names"
        elif self._group_index > 0:
            self._group_index -= 1
        self.replaceChanged.emit()

    @Slot()
    def cancelReplace(self) -> None:
        self._plan = None
        self._new_taxa = None
        self._groups = []
        self._stage = "idle"
        self.replaceChanged.emit()

    @Slot()
    def confirmReplace(self) -> None:
        """Replace, after a snapshot, as one undo step."""
        database = self._app.database
        plan = self._plan
        if database is None or plan is None or self._stage != "review":
            return
        chosen: dict[int, SightingTaxon] = {}
        for group in self._groups:
            taxon_id = self._chosen.get(group["key"])
            if taxon_id is not None:
                chosen.update((row, SightingTaxon.single(taxon_id)) for row in group["rows"])
        if database.read_only:
            self.cancelReplace()
            self._app.message.emit(READ_ONLY)
            return
        try:
            backup.snapshot(database.connection, database.path, self._app.backups_root,
                            "taxonomy-replace")  # fmt: skip
        except OSError as error:
            log.exception("the snapshot before replacing a taxonomy failed")
            self.cancelReplace()
            self._app.message.emit(f"Could not replace {plan.old.name}: {error}")
            return
        self.cancelReplace()
        name = f"Replace {plan.old.name} with {plan.new.name}"
        saved = self._app.edits.apply(
            name,
            lambda connection: replace_taxonomy(connection, plan, chosen),
            done=lambda removed: (f"Replaced {plan.old.name} with {plan.new.name}"
                                  + (f", {removed} left out" if removed else "")),
        )  # fmt: skip
        if saved is not None:
            self._app.forget_extended()

    # ------------------------------------------------------------ world taxonomies

    @Property(str, notify=downloadChanged)
    def downloadStage(self) -> str:
        return self._download_stage

    @Property("QVariantList", notify=downloadChanged)
    def downloadOffers(self) -> list[dict[str, Any]]:
        """Each world taxonomy: id, name, status ("Not installed", "Already up to date",
        "Updated version available: ..."), whether it can be chosen, and whether it is."""
        return self._offers

    @Property(str, notify=downloadChanged)
    def downloadMessage(self) -> str:
        if self._all_up_to_date:
            return "All of your installed world taxonomies are up to date."
        return "Select the world taxonomies you'd like to add."

    @Property(str, notify=downloadChanged)
    def downloadStatus(self) -> str:
        return self._download_status

    @Property(float, notify=downloadChanged)
    def downloadProgress(self) -> float:
        return self._download_progress

    @Property("QVariantList", notify=downloadChanged)
    def downloadLines(self) -> list[str]:
        return self._download_lines

    def _set_download(self, stage: str) -> None:
        self._download_stage = stage
        self.downloadChanged.emit()

    @Slot()
    def startDownload(self) -> None:
        """Download world taxonomies: ask releases.scythebill.com which versions are current
        (only now, when asked), then offer each."""
        database = self._app.database
        if database is None or self._download_stage not in ("idle", "done"):
            return
        if database.read_only:
            self._app.message.emit(READ_ONLY)
            return
        self._offers = []
        self._download_lines = []
        self._set_download("checking")
        transport = self.transport

        def work() -> None:
            versions = downloads.fetch_versions(transport)
            self._dispatcher.post(lambda: self._versions_known(versions))

        self._run("taxonomy-versions", work)

    def _installed(self) -> dict[str, str]:
        database = self._app.database
        if database is None:
            return {}
        rows = database.connection.execute("SELECT taxonomy_id, name FROM ext_taxonomies")
        return {str(taxonomy_id): str(name) for taxonomy_id, name in rows}

    def _versions_known(self, versions: dict[str, str]) -> None:
        if self._download_stage != "checking":
            return  # cancelled
        found = downloads.offers(versions, self._installed(), checked=True)
        self._offers = [{"id": offer.taxonomy.id, "name": offer.taxonomy.name,
                         "status": offer.status, "enabled": offer.enabled, "chosen": False}
                        for offer in found]  # fmt: skip
        self._all_up_to_date = not any(offer.enabled for offer in found)
        self._set_download("choosing")

    @Slot(int)
    def toggleDownload(self, index: int) -> None:
        if self._download_stage != "choosing" or not 0 <= index < len(self._offers):
            return
        offer = self._offers[index]
        if offer["enabled"]:
            self._offers = [dict(o) for o in self._offers]
            self._offers[index]["chosen"] = not offer["chosen"]
            self.downloadChanged.emit()

    @Slot()
    def cancelDownload(self) -> None:
        """Cancel (not while downloading, as in Scythebill), or close the result."""
        if self._download_stage != "downloading":
            self._set_download("idle")

    @Slot()
    def downloadChosen(self) -> None:
        """``downloadAndInstall``: each chosen taxonomy in turn, added to the list; the first
        one the list already has stops there, for its replacement to be asked and reviewed."""
        if self._download_stage != "choosing":
            return
        chosen = [taxonomy for taxonomy in downloads.WORLD_TAXONOMIES
                  if any(o["id"] == taxonomy.id and o["chosen"] for o in self._offers)]  # fmt: skip
        if not chosen:
            self._set_download("idle")
            return
        installed = set(self._installed())
        transport = self.transport
        self._download_progress = 0.0
        self._download_status = f"Downloading {chosen[0].name}..."
        self._set_download("downloading")

        def work() -> None:
            results: list[tuple[downloads.WorldTaxonomy, Taxonomy | None, str]] = []
            for number, taxonomy in enumerate(chosen):
                status = f"Downloading {taxonomy.name}..."
                self._dispatcher.post(functools.partial(self._downloading, status, number,
                                                        len(chosen)))  # fmt: skip
                try:
                    read, _warnings = read_btxm(downloads.download(taxonomy, transport))
                    results.append((taxonomy, read, ""))
                except (downloads.DownloadError, BtxmError) as error:
                    results.append((taxonomy, None, str(error)))
                    continue
                if taxonomy.id in installed:
                    break  # a newer version: asked about before anything else
            self._dispatcher.post(lambda: self._downloaded(results))

        self._run("taxonomy-download", work)

    def _downloading(self, status: str, number: int, count: int) -> None:
        self._download_status = status
        self._download_progress = number / count
        self.downloadChanged.emit()

    def _downloaded(self, results: list[tuple[downloads.WorldTaxonomy, Taxonomy | None, str]]
                    ) -> None:  # fmt: skip
        successes: list[str] = []
        failures: list[str] = []
        replacing = False
        for world, taxonomy, error in results:
            if taxonomy is None:
                failures.append(f"Could not download {world.name}: {error}")
            elif self._app.database is None:
                failures.append(f"Could not download {world.name}: the list was closed")
            elif self._add(taxonomy):
                successes.append(f"{taxonomy.name} was downloaded and installed.")
            else:
                replacing = True
        lines = []
        if not replacing and not failures and successes:
            lines.append("All selected taxonomies were installed successfully.")
        self._download_lines = lines + successes + failures
        self._download_progress = 1.0
        self._set_download("done" if self._download_lines else "idle")

    @Slot(str, QUrl)
    def exportTaxonomy(self, key: str, url: QUrl) -> None:
        """Save one of the list's own taxonomies as a .btxm file."""
        self._export(key, url, ".btxm")

    @Slot(str, QUrl)
    def exportTaxonomyCsv(self, key: str, url: QUrl) -> None:
        """Save one as a CSV file (``ExtendedTaxonomyCsvExporter``), to edit in a spreadsheet
        and add again."""
        self._export(key, url, ".csv")

    def _export(self, key: str, url: QUrl, suffix: str) -> None:
        database = self._app.database
        taxonomy = None if database is None else extended_taxonomy(database.connection, key)
        if taxonomy is None:
            return
        path = Path(url.toLocalFile())
        if path.suffix != suffix:
            path = path.with_suffix(suffix)
        try:
            path.write_bytes(write_btxm(taxonomy) if suffix == ".btxm"
                             else write_taxonomy_csv(taxonomy))  # fmt: skip
        except OSError as error:
            self._app.message.emit(f"Could not save {path.name}: {error}")
            return
        self._app.message.emit(f"Saved {taxonomy.name} as {path.name}")
