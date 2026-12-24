"""After an upgrade, for QML: the notice (Scythebill's ``TaxonomyUpgradeNotice`` and its offer
to resolve with checklists, and what became of the list's locations), and Resolve splits on
the Taxonomies screen (``ResolveTaxaPanel``): each sp. the upgrade left, its sightings, and a
choice of one of its species for one or more of them. Each resolution is one undo step.

Unlike Scythebill, which forgets them when the window closes, the sp. to resolve are kept
with the list until the user says they're done. Everything here is in eBird/Clements, as in
Scythebill's notice.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.dates import display_date
from pipit.browse.species import place_labels
from pipit.output.names import resolved_common_name, resolved_full_name
from pipit.query.checklists import Checklists
from pipit.query.model import QSighting, load_query_list
from pipit.storage.sighting_ops import (
    change_taxa,
    set_sps_to_resolve,
    sps_to_resolve,
)
from pipit.ui.backend.app_controller import AppController, ListUpgrade
from pipit.ui.backend.list_edit import Step
from pipit.ui.backend.list_model import DictListModel
from pipit.upgrade.resolution import (
    ChecklistPlan,
    choices_of,
    nearest_checklist,
    plan_checklist_resolution,
    resolve_groups,
    sightings_to_resolve,
    still_sp,
    to_base,
    to_resolve,
)
from pipit.upgrade.taxonomy import UpgradeTracker
from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.taxa.model import Taxonomy
from pipit_taxonomy.taxa.sighting_taxon import Resolved, SightingTaxon
from pipit_taxonomy.taxa.taxon_rows import joined
from pipit_taxonomy.upgrade.mapping import taxonomy_label

log = logging.getLogger(__name__)

#: Long sp. names are cut, as the notice does.
_LONGEST = 120


def _cut(text: str) -> str:
    return text if len(text) <= _LONGEST else text[:_LONGEST] + "…"


class UpgradeBackend(QObject):
    noticeChanged = Signal()
    resolveChanged = Signal()  # the sp. still to resolve
    selectionChanged = Signal()
    showResolve = Signal()  # go to Resolve splits

    def __init__(self, app: AppController) -> None:
        super().__init__()
        self._app = app
        self._notice: dict[str, Any] = {}
        self._pending: frozenset[SightingTaxon] = frozenset()
        self._new_pending: frozenset[SightingTaxon] = frozenset()
        self._plan: ChecklistPlan | None = None
        self._groups: list[tuple[Resolved, list[QSighting]]] = []
        self._selected: SightingTaxon | None = None
        self._choices: list[Resolved] = []
        self.groups_model = DictListModel(["key", "common", "scientific", "sightings"])
        self.sightings_model = DictListModel(["sightingId", "date", "place", "count", "notes"])
        app.listUpgraded.connect(self._upgraded)
        app.listChanged.connect(self._reload)
        app.dataChanged.connect(self._reload)
        app.taxaReadyChanged.connect(self._reload)
        self._reload()
        if app.unannounced_upgrade is not None:  # the list was upgraded at startup
            self._upgraded(app.unannounced_upgrade)

    @property
    def _base(self) -> Taxonomy | None:
        taxa = self._app.taxa.get("clements")
        return None if taxa is None else taxa.base

    @property
    def _display(self) -> Taxonomy:
        """Resolve splits' taxonomy: the bird taxonomy you prefer, as Scythebill switches to it
        (``ResolveTaxaPanel.forceResolveTaxonomy``). The notice stays in eBird/Clements."""
        taxa = self._app.entry_taxa
        base = self._base
        assert base is not None
        return base if taxa is None else taxa.display

    # ------------------------------------------------------------ the notice

    @Slot(object)
    def _upgraded(self, upgrade: ListUpgrade) -> None:
        self._app.unannounced_upgrade = None
        database = self._app.database
        pack = self._app.pack
        if database is None or pack is None:
            return
        places = upgrade.places
        self._plan = None
        self._new_pending = frozenset()
        self._notice = {
            "snapshot": upgrade.snapshot,
            "taxonomy": upgrade.tracker is not None,
            "renamed": [{"before": old, "after": new} for old, new in places.renamed],
            "nowCustom": places.now_custom,
            "nowBuiltIn": places.now_built_in,
        }
        if upgrade.tracker is not None:
            self._notice |= self._taxonomy_notice(database.connection, pack, upgrade.tracker)
        self.noticeChanged.emit()

    def _taxonomy_notice(self, connection: sqlite3.Connection, pack: DataPack,
                         tracker: UpgradeTracker) -> dict[str, Any]:  # fmt: skip
        base = tracker.base
        self._new_pending = to_resolve(base, tracker.sps)
        query_list = load_query_list(connection)
        nearest = nearest_checklist(Checklists(pack, connection, query_list), base.id)
        self._plan = plan_checklist_resolution(
            base, query_list.sightings, self._new_pending, nearest
        )
        plan = self._plan
        return {
            "from": taxonomy_label(tracker.previous_taxonomy_id),
            "to": base.name,
            "warnings": [
                _cut(f"{resolved_common_name(r)} ({resolved_full_name(r)})")
                for r in still_sp(base, tracker.warnings)
            ],
            "sps": [_cut(resolved_common_name(r)) for r in still_sp(base, tracker.sps)],
            "sightings": len(sightings_to_resolve(query_list.sightings, self._new_pending)),
            "checklists": plan is not None,
            "considered": 0 if plan is None else plan.considered,
            "resolved": 0 if plan is None else plan.resolved,
            "narrowed": 0 if plan is None else plan.still_sp,
            "unchanged": 0 if plan is None else plan.unchanged,
            "becomes": []
            if plan is None
            else [
                {
                    "before": _species(line.before),
                    "after": " or ".join(_species(a) for a in line.after),
                }
                for line in plan.becomes
            ],
        }

    @Property("QVariant", notify=noticeChanged)
    def notice(self) -> dict[str, Any]:
        return self._notice

    @Property(bool, notify=noticeChanged)
    def noticeOpen(self) -> bool:
        return bool(self._notice)

    @Slot(bool)
    def finishNotice(self, use_checklists: bool) -> None:
        """Close the notice, resolving with checklists first if asked; the sp. left are
        kept for Resolve splits."""
        database = self._app.database
        if not self._notice or database is None:
            return
        if not self._notice["taxonomy"]:  # only locations changed: nothing to keep or resolve
            self._notice = {}
            self.noticeChanged.emit()
            return
        plan = self._plan if use_checklists else None
        pending = self._new_pending
        # Two undo steps, so undoing the checklists leaves every sp. to resolve by hand.
        steps: list[Step] = [
            ("Keep sp. to resolve", lambda connection: set_sps_to_resolve(connection, pending))
        ]
        done = "Kept sp. to resolve"
        if plan is not None:

            def with_checklists(connection: sqlite3.Connection) -> None:
                change_taxa(connection, list(plan.changes))
                set_sps_to_resolve(connection, plan.remaining)

            steps.append(("Resolve sp. with checklists", with_checklists))
            done = f"Resolved {len(plan.changes)} sightings with checklists"
        # The notice closes whatever happens; the status bar says if nothing was saved.
        self._notice = {}
        self._plan = None
        self.noticeChanged.emit()
        self._app.edits.apply_steps(steps, done=done)
        if self._groups:
            self.showResolve.emit()

    # ------------------------------------------------------------ Resolve splits

    @Slot()
    def _reload(self) -> None:
        database = self._app.database
        base = self._base
        self._groups = []
        if database is not None and base is not None:
            connection = database.connection
            self._pending = sps_to_resolve(connection)
            if self._pending:
                self._groups = resolve_groups(
                    self._display, base, load_query_list(connection).sightings, self._pending
                )
        else:
            self._pending = frozenset()
        self.groups_model.reset(
            [
                {
                    "key": joined(resolved.sighting_taxon),
                    "common": _cut(resolved_common_name(resolved)),
                    "scientific": _cut(resolved_full_name(resolved)),
                    "sightings": len(sightings),
                }
                for resolved, sightings in self._groups
            ]
        )
        keys = [resolved.sighting_taxon for resolved, _ in self._groups]
        if self._selected not in keys:
            self._selected = keys[0] if keys else None
        self._show_selected()
        self.resolveChanged.emit()

    def _show_selected(self) -> None:
        sightings = self._selected_sightings()
        database = self._app.database
        places = place_labels(database.connection) if sightings and database else {}
        self.sightings_model.reset(
            [
                {
                    "sightingId": s.row,
                    "date": display_date(
                        *(s.date.year, s.date.month, s.date.day) if s.date else (None, None, None)
                    ),
                    "place": places.get(s.location_xml_id, "No place")
                    if s.location_xml_id
                    else "No place",
                    "count": s.count or "",
                    "notes": s.description,
                }
                for s in sorted(sightings, key=lambda s: s.recency, reverse=True)  # newest first
            ]
        )
        group = self._selected_group()
        self._choices = [] if group is None else choices_of(group[0])
        self.selectionChanged.emit()

    @Property(int, notify=resolveChanged)
    def pendingSightings(self) -> int:
        return sum(len(sightings) for _, sightings in self._groups)

    @Property(bool, notify=resolveChanged)
    def hasPending(self) -> bool:
        return bool(self._pending)

    @Property(QObject, constant=True)
    def groups(self) -> DictListModel:
        return self.groups_model

    @Property(QObject, constant=True)
    def sightings(self) -> DictListModel:
        return self.sightings_model

    @Property("QVariantList", notify=resolveChanged)
    def groupKeys(self) -> list[str]:
        return [joined(resolved.sighting_taxon) for resolved, _ in self._groups]

    @Property("QVariantList", notify=selectionChanged)
    def sightingIds(self) -> list[int]:
        return [row["sightingId"] for row in self.sightings_model.rows()]

    @Property(str, notify=selectionChanged)
    def selectedKey(self) -> str:
        return "" if self._selected is None else joined(self._selected)

    @Property("QVariantList", notify=selectionChanged)
    def choices(self) -> list[dict[str, str]]:
        return [
            {"common": resolved_common_name(r), "scientific": resolved_full_name(r)}
            for r in self._choices
        ]

    @Slot(str)
    def select(self, key: str) -> None:
        for resolved, _ in self._groups:
            if joined(resolved.sighting_taxon) == key:
                self._selected = resolved.sighting_taxon
                self._show_selected()
                return

    @Slot("QVariantList", int)
    def resolve(self, sighting_ids: list[Any], choice: int) -> None:
        """Make the sightings (in list order) the ``choice``-th species of their sp."""
        database = self._app.database
        if database is None or not 0 <= choice < len(self._choices) or not sighting_ids:
            return
        chosen = self._choices[choice]
        stored = to_base(self._display, chosen)  # an AviList choice, as eBird/Clements
        wanted = {int(i) for i in sighting_ids}
        rows = [s.row for s in self._selected_sightings() if s.row in wanted]  # list order
        name = resolved_common_name(chosen)
        self._app.edits.apply(
            f"Resolve as {name}",
            lambda connection: change_taxa(connection, [(row, stored) for row in rows]),
            done=f"{len(rows)} {'sighting' if len(rows) == 1 else 'sightings'} now {name}",
        )  # fmt: skip

    def _selected_group(self) -> tuple[Resolved, list[QSighting]] | None:
        return next((g for g in self._groups if g[0].sighting_taxon == self._selected), None)

    def _selected_sightings(self) -> list[QSighting]:
        group = self._selected_group()
        return [] if group is None else group[1]

    @Slot()
    def finish(self) -> None:
        """Done resolving: forget the sp. left (they stay as sp.)."""
        database = self._app.database
        if database is None or not self._pending:
            return
        self._app.edits.apply(
            "Finish resolving splits",
            lambda connection: set_sps_to_resolve(connection, frozenset()),
        )


def _species(resolved: Resolved) -> str:
    return f"{resolved_common_name(resolved)} ({resolved_full_name(resolved)})"
