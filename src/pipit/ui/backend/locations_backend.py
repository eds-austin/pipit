"""The Locations screen for QML: the place tree, what was seen in the selected place, its
visits, trips (saved and inferred, #127) and details, and the changes (new, rename, edit,
move, merge, delete).

Each change is one undoable action (``ListDatabase.action``) using Scythebill's rules from
``pipit.storage.location_ops``. The species pane refreshes shortly after the selection
settles, so holding an arrow key through the tree stays smooth.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from pipit.browse.locations import (
    PlaceNode,
    SpeciesRollup,
    extended_species_counts,
    location_tree,
    place_details,
    species_at,
    species_counts,
    visits_at,
)
from pipit.browse.trips import trips_at
from pipit.domain.report import LOCATION_TYPES
from pipit.ebird.hotspots import Placement
from pipit.entry.taxa import EntryTaxa
from pipit.storage import location_ops, visit_trips
from pipit.storage.location_ops import LocationError
from pipit.storage.move_sightings import already_at, paste_onto_location
from pipit.storage.visit_trips import Visit, all_visits
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.hotspot_offer import HotspotOffer
from pipit.ui.backend.inferred_trips import InferredTrips
from pipit.ui.backend.list_edit import READ_ONLY
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.sighting_cut import pasted_text, sightings_text
from pipit.ui.backend.trip_list import TripList, paste_cut_onto

log = logging.getLogger(__name__)

SPECIES_DELAY_MS = 120
CHOICE_LIMIT = 60
PATH_SEPARATOR = " \u203a "  # a single right-pointing angle quote between ancestors


class LocationsBackend(QObject):
    treeChanged = Signal()
    selectionChanged = Signal()
    speciesChanged = Signal()
    filterChanged = Signal()
    hotspotsChanged = Signal()

    def __init__(self, app: AppController, inferred: InferredTrips) -> None:
        super().__init__()
        self._app = app
        self._inferred = inferred
        self._trips = TripList(inferred, self)
        inferred.tripsChanged.connect(self._show_trips)
        self._nodes: list[PlaceNode] = []
        self._by_row: dict[int, PlaceNode] = {}
        self._expanded: set[int] = set()
        self._filter = ""
        # eBird hotspots matching the name typed in the New location dialog
        self._hotspots = HotspotOffer(app, self.hotspotsChanged.emit)
        self._selected: int | None = None
        self._details: dict[str, Any] = {}
        self._rollup: SpeciesRollup | None = None
        self._rollup_taxa: EntryTaxa | None = None
        self._species_count = 0
        self._species_for: int | None = None
        self._species_counts: dict[int, int] | None = None  # None: not counted yet
        self.tree_model = DictListModel([
            "row", "name", "depth", "hasChildren", "expanded", "sightings", "species", "kind",
            "builtIn", "code", "matched",
        ])  # fmt: skip
        self.species_model = DictListModel(
            ["key", "common", "scientific", "sightings", "first", "last", "heardOnly", "places"]
        )
        self.visits_model = DictListModel(
            ["visitId", "date", "start", "protocol", "duration", "distance", "party",
             "complete", "comments", "sightings", "dateRaw", "hasDetails", "marked"]
        )  # fmt: skip
        self._visits: list[Visit] = []  # the visits shown, as the model's rows
        self._marked: list[Visit] = []  # visits marked for a trip (any place), in order
        self.choices_model = DictListModel(["row", "name", "path"])
        self._species_timer = QTimer(self)
        self._species_timer.setSingleShot(True)
        self._species_timer.setInterval(SPECIES_DELAY_MS)
        self._species_timer.timeout.connect(self._refresh_species)
        self._counts_timer = QTimer(self)
        self._counts_timer.setSingleShot(True)
        self._counts_timer.setInterval(SPECIES_DELAY_MS)
        self._counts_timer.timeout.connect(self._refresh_counts)
        app.taxaReadyChanged.connect(self._counts_timer.start)
        app.listChanged.connect(self._list_changed)
        app.dataChanged.connect(self._data_changed)
        app.taxaReadyChanged.connect(self._schedule_species)
        self._list_changed()

    # ------------------------------------------------------------ loading

    @property
    def _connection(self) -> sqlite3.Connection | None:
        database = self._app.database
        return None if database is None else database.connection

    @Slot()
    def _list_changed(self) -> None:
        self._marked = []
        self._expanded = set()
        self._selected = None
        self._filter = ""
        self._reload_tree()
        roots = [node for node in self._nodes if node.depth == 0]  # all folded
        first = next((node for node in roots if node.sightings), roots[0] if roots else None)
        self._rebuild_rows()
        self.filterChanged.emit()
        self._set_selected(None if first is None else first.row)

    @Slot()
    def _data_changed(self) -> None:
        connection = self._connection
        if connection is not None and self._marked:  # an undo can take marked visits away
            still = set(all_visits(connection))
            self._marked = [visit for visit in self._marked if visit in still]
        before = self._selected
        old_node = None if before is None else self._by_row.get(before)
        self._reload_tree()
        selected = before
        if selected is not None and selected not in self._by_row:
            # Deleted or merged away: fall back to its old parent, then to a root.
            selected = old_node.parent if old_node is not None else None
            if selected not in self._by_row:
                selected = self._nodes[0].row if self._nodes else None
        self._expanded &= set(self._by_row)
        self._reveal(selected)
        self._rebuild_rows()
        self._selected = None  # force a refresh of the panes
        self._set_selected(selected)

    def _reload_tree(self) -> None:
        connection = self._connection
        self._nodes = [] if connection is None else location_tree(connection)
        self._by_row = {node.row: node for node in self._nodes}
        self._counts_timer.start()  # the species totals follow (they need the taxonomy)

    @Slot()
    def _refresh_counts(self) -> None:
        """Each location's species, as the Reports screen counts them."""
        connection = self._connection
        taxa = self._app.browse_taxa
        counts = None
        if connection is not None and taxa is not None:
            extended = self._app.browse_extended
            if extended is None:
                context = self._app.browse_context()
                assert context is not None  # a list and the taxa
                counts = species_counts(context, connection)
            else:
                counts = extended_species_counts(connection, taxa, extended)
        if counts != self._species_counts:
            self._species_counts = counts
            self._rebuild_rows()
            self.speciesChanged.emit()

    def refresh_counts_now(self) -> None:
        """Tests: count without the delay."""
        self._counts_timer.stop()
        self._refresh_counts()

    def _ancestors(self, row: int) -> list[int]:
        found = []
        node = self._by_row.get(row)
        while node is not None and node.parent is not None:
            found.append(node.parent)
            node = self._by_row.get(node.parent)
        return found

    def _reveal(self, row: int | None) -> None:
        if row is not None:
            self._expanded.update(self._ancestors(row))

    def _choose_changed(self, row: int) -> None:
        """Choose the place a change ended at, in view: the filter stays unless it hides the
        place (#102)."""
        self._reveal(row)
        self._rebuild_rows()
        if self._filter and self.indexOfRow(row) < 0:
            self._filter = ""
            self.filterChanged.emit()
            self._rebuild_rows()
        self._set_selected(row)

    # ------------------------------------------------------------ tree rows

    def _visible(self) -> list[tuple[PlaceNode, bool]]:
        """(node, matched) for the rows on screen. With a filter: the matches and their
        ancestors, all open."""
        if self._filter:
            needle = self._filter.casefold()
            matched = {node.row for node in self._nodes if needle in node.name.casefold()}
            shown = set(matched)
            for row in matched:
                shown.update(self._ancestors(row))
            return [(node, node.row in matched) for node in self._nodes if node.row in shown]
        visible = []
        hidden_below: int | None = None
        for node in self._nodes:
            if hidden_below is not None:
                if node.depth > hidden_below:
                    continue
                hidden_below = None
            visible.append((node, False))
            if node.child_count and node.row not in self._expanded:
                hidden_below = node.depth
        return visible

    def _rebuild_rows(self) -> None:
        filtering = bool(self._filter)
        counts = self._species_counts
        self.tree_model.reset([
            {"row": node.row, "name": node.name, "depth": node.depth,
             "hasChildren": node.child_count > 0,
             "expanded": filtering or node.row in self._expanded,
             "sightings": node.sightings,
             "species": -1 if counts is None else counts.get(node.row, 0),
             "kind": node.type or "", "builtIn": node.built_in,
             "code": node.ebird_code or "", "matched": matched}
            for node, matched in self._visible()
        ])  # fmt: skip
        self.treeChanged.emit()
        self.selectionChanged.emit()  # the selected row's index may have moved

    @Slot(int, result=int)
    def indexOfRow(self, row: int) -> int:
        for index, item in enumerate(self.tree_model.rows()):
            if item["row"] == row:
                return int(index)
        return -1

    @Property(int, notify=selectionChanged)
    def currentIndex(self) -> int:
        return -1 if self._selected is None else self.indexOfRow(self._selected)

    @Slot(int)
    def selectIndex(self, index: int) -> None:
        rows = self.tree_model.rows()
        if rows:
            self._set_selected(rows[max(0, min(index, len(rows) - 1))]["row"])

    @Slot()
    def expandOrEnter(self) -> None:
        """Right: open the place; if it is open, go to the first place inside."""
        node = None if self._selected is None else self._by_row.get(self._selected)
        if node is None or not node.child_count:
            return
        if self._filter or node.row in self._expanded:
            self.selectIndex(self.currentIndex + 1)
        else:
            self.toggle(node.row)

    @Slot()
    def collapseOrLeave(self) -> None:
        """Left: close the place; if it is closed, go to the place it is in."""
        node = None if self._selected is None else self._by_row.get(self._selected)
        if node is None:
            return
        if node.child_count and node.row in self._expanded and not self._filter:
            self.toggle(node.row)
        elif node.parent is not None:
            self._set_selected(node.parent)

    @Slot(int)
    def toggle(self, row: int) -> None:
        if row in self._expanded:
            self._expanded.discard(row)
        else:
            self._expanded.add(row)
        self._rebuild_rows()

    @Slot(int, bool)
    def setExpanded(self, row: int, expanded: bool) -> None:
        if expanded == (row in self._expanded):
            return
        self.toggle(row)

    @Slot(int, result=int)
    def parentOf(self, row: int) -> int:
        node = self._by_row.get(row)
        return -1 if node is None or node.parent is None else node.parent

    @Slot(str)
    def setFilter(self, text: str) -> None:
        self._filter = text.strip()
        self._rebuild_rows()
        self.filterChanged.emit()
        if self._filter:
            first = next((item for item in self.tree_model.rows() if item["matched"]), None)
            if first is not None:
                self._set_selected(first["row"])
        elif self._selected is not None:
            self._reveal(self._selected)
            self._rebuild_rows()

    @Property(str, notify=filterChanged)
    def filterText(self) -> str:
        return self._filter

    # ------------------------------------------------------------ selection

    @Slot(int)
    def select(self, row: int) -> None:
        self._set_selected(row)

    def has_place(self, xml_id: str) -> bool:
        return any(node.xml_id == xml_id for node in self._nodes)

    def show_visit(self, xml_id: str, date: str, start_time: str | None) -> int:
        """Choose a place (``has_place``), clearing a filter that hides it; the index of its
        visit then, or -1 if it isn't listed."""
        self._choose_changed(next(node.row for node in self._nodes if node.xml_id == xml_id))
        visit = Visit(xml_id, date, start_time)
        return self._visits.index(visit) if visit in self._visits else -1

    def _set_selected(self, row: int | None) -> None:
        if row == self._selected:
            return
        self._selected = row
        connection = self._connection
        details = None if row is None or connection is None else place_details(connection, row)
        node = None if row is None else self._by_row.get(row)
        if row is None or connection is None or details is None or node is None:
            self._details = {}
            self._visits = []
            self.visits_model.reset([])
        else:
            reason = location_ops.can_delete(connection, row)
            self._details = {
                "row": details.row, "xmlId": details.xml_id, "name": details.name,
                "kind": details.type or "",
                "path": PATH_SEPARATOR.join(details.path), "code": details.ebird_code or "",
                "hotspot": details.hotspot or "", "latitude": details.latitude or "",
                "longitude": details.longitude or "", "private": details.private,
                "description": details.description, "builtIn": node.built_in,
                "hasChecklist": details.has_checklist, "sightings": node.sightings,
                "children": node.child_count, "deleteBlocked": reason or "",
                "renameBlocked": "Built-in locations keep their names." if node.built_in else "",
            }  # fmt: skip
            rows = visits_at(connection, details.xml_id)
            self._visits = [Visit(details.xml_id, visit.date_raw, visit.start_time or None)
                            for visit in rows]  # fmt: skip
            self.visits_model.reset([
                {"visitId": -1 if visit.visit_id is None else visit.visit_id,
                 "date": visit.date_text, "start": visit.start_time,
                 "protocol": visit.protocol,
                 "duration": "" if visit.duration_minutes is None
                             else f"{visit.duration_minutes} min",
                 "distance": "" if visit.distance_km is None else f"{visit.distance_km} km",
                 "party": "" if visit.party_size is None else str(visit.party_size),
                 "complete": visit.complete, "comments": visit.comments,
                 "sightings": visit.sightings, "dateRaw": visit.date_raw,
                 "hasDetails": visit.visit_id is not None, "marked": key in self._marked}
                for visit, key in zip(rows, self._visits, strict=True)
            ])  # fmt: skip
        self._show_trips()
        self.selectionChanged.emit()
        self._schedule_species()

    @Property(int, notify=selectionChanged)
    def selectedRow(self) -> int:
        return -1 if self._selected is None else self._selected

    @Property("QVariantMap", notify=selectionChanged)
    def details(self) -> dict[str, Any]:
        return self._details

    # ------------------------------------------------------------ species

    @Slot()
    def _schedule_species(self) -> None:
        self._species_timer.start()

    def refresh_species_now(self) -> None:
        """Tests and screenshots: skip the settle delay."""
        self._species_timer.stop()
        self._refresh_species()

    @Slot()
    def _refresh_species(self) -> None:
        connection = self._connection
        taxa = self._app.browse_taxa
        if connection is None or taxa is None or self._selected is None:
            self.species_model.replace_all([])
            self._species_count = 0
            self._species_for = None
            self.speciesChanged.emit()
            return
        if self._rollup is None or self._rollup_taxa is not taxa:
            self._rollup = SpeciesRollup(taxa)
            self._rollup_taxa = taxa
        seen = species_at(
            connection, taxa, self._selected, self._rollup, taxonomy_id=self._app.browse_extended
        )
        self.species_model.replace_all([
            {"key": entry.key, "common": entry.common, "scientific": entry.scientific,
             "sightings": entry.sightings, "first": entry.first_text, "last": entry.last_text,
             "heardOnly": entry.heard_only == entry.sightings, "places": len(entry.places)}
            for entry in seen
        ])  # fmt: skip
        self._species_count = sum(1 for entry in seen if entry.is_species)
        self._species_for = self._selected
        self.speciesChanged.emit()

    @Property(int, notify=speciesChanged)
    def speciesCount(self) -> int:
        """The species seen, as the Reports screen counts them (the tree's number). Until
        that's counted: the rows that are one species."""
        counts = self._species_counts
        if counts is not None and self._selected is not None:
            return counts.get(self._selected, 0)
        return self._species_count

    @Property(bool, notify=speciesChanged)
    def speciesReady(self) -> bool:
        return self._species_for is not None and self._species_for == self._selected

    # ------------------------------------------------------------ choosing a place

    @Slot(str, int)
    def findPlaces(self, query: str, excluding: int) -> None:
        """Places for the move and merge pickers: names containing ``query``, leaving out
        ``excluding`` and everything inside it."""
        needle = query.strip().casefold()
        inside = {excluding}
        for node in self._nodes:
            if node.parent in inside:
                inside.add(node.row)
        found = []
        for node in self._nodes:
            if node.row in inside or (needle and needle not in node.name.casefold()):
                continue
            path = [self._by_row[row].name for row in reversed(self._ancestors(node.row))]
            found.append({"row": node.row, "name": node.name, "path": PATH_SEPARATOR.join(path)})
            if len(found) >= CHOICE_LIMIT:
                break
        self.choices_model.reset(found)

    @Slot(int, result=int)
    def choiceRow(self, index: int) -> int:
        rows = self.choices_model.rows()
        return int(rows[index]["row"]) if 0 <= index < len(rows) else -1

    # ------------------------------------------------------------ changes

    def _name(self, row: int) -> str:
        node = self._by_row.get(row)
        return node.name if node is not None else "location"

    @Slot(str)
    def showPlace(self, xml_id: str) -> None:
        """Choose a place by its ID, opening the places above it (other screens link here)."""
        connection = self._connection
        if connection is None:
            return
        try:
            row = location_ops.row_of(connection, xml_id)
        except LocationError:
            return
        self._filter = ""
        self.filterChanged.emit()
        self._reveal(row)
        self._rebuild_rows()
        self._set_selected(row)

    # ------------------------------------------------------------ eBird hotspots

    def _placement(self, parent: int) -> Placement | None:
        connection = self._connection
        context = self._app.context
        if connection is None or context is None:
            return None
        location = context.location(location_ops.row_of_id(connection, parent))
        return None if location is None else Placement(location)

    @Slot(int, str)
    def findHotspots(self, parent: int, name: str) -> None:
        """Ask eBird which hotspots in ``parent``'s region match ``name`` (the New location
        dialog, as Scythebill's ``NewLocationPanel`` does), when eBird is turned on."""
        self._hotspots.ask(self._placement(parent), name)

    @Property(str, notify=hotspotsChanged)
    def hotspotStatus(self) -> str:
        """ "Looking up eBird hotspots…", why eBird couldn't be asked, or ""."""
        return self._hotspots.status

    @Property(str, notify=hotspotsChanged)
    def hotspotName(self) -> str:
        return self._hotspots.name

    @Property("QVariantList", notify=hotspotsChanged)
    def hotspotMatches(self) -> list[dict[str, str]]:
        """{name, detail} for each match, the detail its county and coordinates."""
        return self._hotspots.rows()

    @Slot(int, str, str, result=bool)
    def addPlace(self, parent: int, name: str, kind: str) -> bool:
        return self._add_place(parent, name, kind, -1)

    @Slot(int, str, str, int, result=bool)
    def addPlaceAs(self, parent: int, name: str, kind: str, hotspot_index: int) -> bool:
        return self._add_place(parent, name, kind, hotspot_index)

    def _add_place(self, parent: int, name: str, kind: str, hotspot_index: int) -> bool:
        """Add a location; with ``hotspot_index``, as that eBird hotspot: its name,
        coordinates and ID, inside its county where that's a built-in location (created if
        need be, in the same undo step)."""
        picked = self._hotspots.pick(hotspot_index, self._placement(parent))
        if picked is None:
            saved = self._app.edits.apply(
                f"Add {name.strip()}",
                lambda c: location_ops.add_location(c, parent, name, kind or None),
            )
        else:
            hotspot, where = picked

            def change(c: sqlite3.Connection) -> str:
                row = location_ops.row_of(c, where.parent.id)
                for built_in in where.create:
                    row = location_ops.add_built_in(c, row, built_in)
                return location_ops.add_location(
                    c, row, hotspot.name, kind or None, latitude=hotspot.latitude,
                    longitude=hotspot.longitude, hotspot=hotspot.location_id,
                )  # fmt: skip

            saved = self._app.edits.apply(f"Add {hotspot.name}", change)
        if saved is None:
            return False
        connection = self._connection
        if connection is not None:
            row = location_ops.row_of(connection, str(saved.value))
            self._choose_changed(row)
        return True

    @Slot(int, str, str, str, str, bool, str, result=bool)
    def updatePlace(  # noqa: PLR0917 (QML calls slots with positional arguments)
        self, row: int, name: str, latitude: str, longitude: str, description: str,
        private: bool, hotspot: str,
    ) -> bool:  # fmt: skip
        """The edit dialog: a new name (custom places only) and the other fields, saved as
        one undoable change."""
        old = self._name(row)
        renamed = name.strip() != old

        def change(connection: sqlite3.Connection) -> None:
            if renamed:
                location_ops.rename_location(connection, row, name)
            location_ops.edit_location(
                connection, row, latitude=latitude, longitude=longitude,
                description=description, private=private, hotspot=hotspot,
            )  # fmt: skip

        label = f"Rename {old} to {name.strip()}" if renamed else f"Edit {old}"
        done = self._app.edits.apply(label, change) is not None
        if done:
            self._choose_changed(row)
        return done

    @Slot(int, int, result=bool)
    def movePlace(self, row: int, new_parent: int) -> bool:
        done = (
            self._app.edits.apply(
                f"Move {self._name(row)} into {self._name(new_parent)}",
                lambda c: location_ops.move_location(c, row, new_parent),
            )
            is not None
        )
        if done:
            self._reveal(row)
            self._rebuild_rows()
        return done

    @Slot(int, int, result=bool)
    def mergePlace(self, row: int, into: int) -> bool:
        done = (
            self._app.edits.apply(
                f"Merge {self._name(row)} into {self._name(into)}",
                lambda c: location_ops.merge_location(c, row, into),
            )
            is not None
        )
        if done:
            self._choose_changed(into)
        return done

    @Slot(int, result=bool)
    def deletePlace(self, row: int) -> bool:
        done = (
            self._app.edits.apply(
                f"Delete {self._name(row)}", lambda c: location_ops.delete_location(c, row)
            )
            is not None
        )
        if done and self._selected is not None:  # now the place it was in
            self._choose_changed(self._selected)
        return done

    # ------------------------------------------------------------ paste (#38)

    @Slot(int, result=bool)
    def pasteOnto(self, row: int) -> bool:
        """Ctrl+V on the location ``row``: the cut sightings move there, one undo step;
        those already there stay. False (and the status bar says why) if nothing changed."""
        cut = self._app.cut.sighting_ids
        connection = self._connection
        node = self._by_row.get(row)
        if not cut:
            return self._refuse("Nothing cut: Ctrl+X on a sighting cuts it")
        if self._app.readOnly:
            return self._refuse(READ_ONLY)
        if node is None or connection is None:
            return self._refuse("Choose a location to paste onto")
        xml_id, name = node.xml_id, node.name
        moving = len(cut) - len(already_at(connection, cut, xml_id))
        if not moving:
            return self._refuse(f"Already at {name}: nothing to move")
        saved = self._app.edits.apply(
            f"Move {sightings_text(moving)} to {name}",
            lambda c: paste_onto_location(c, cut, xml_id),
            done=lambda pasted: pasted_text(pasted, name),
        )
        if saved is None:
            return False
        self._app.cut.pasted()
        return True

    def _refuse(self, message: str) -> bool:
        self._app.message.emit(message)
        return False

    # ------------------------------------------------------------ trips here (#127)

    @Slot(bool)
    def setActive(self, active: bool) -> None:
        """Whether the screen is showing: inferred trips are only worked out while one is."""
        self._inferred.set_active("locations", active)

    @Slot()
    def _show_trips(self) -> None:
        """The trips at the chosen place or inside it, saved and inferred."""
        connection = self._connection
        node = None if self._selected is None else self._by_row.get(self._selected)
        if connection is None or node is None:
            self._trips.show([], str)
            return
        names = {place.xml_id: place.name for place in self._nodes}
        self._trips.show(trips_at(connection, node.xml_id, self._inferred.trips),
                         lambda xml_id: names.get(xml_id, ""))  # fmt: skip

    @Property(QObject, constant=True)
    def trips(self) -> TripList:
        return self._trips

    @Slot(result=bool)
    def pasteOntoTrip(self) -> bool:
        """Ctrl+V on the chosen trip: the cut sightings are filed into it, as on Trips."""
        pasted = paste_cut_onto(self._app, self._inferred, self._trips.chosen)
        if pasted is None:
            return False
        self._trips.choose(pasted)
        return True

    # ------------------------------------------------------------ models

    @Property("QStringList", constant=True)
    def locationTypes(self) -> list[str]:
        return ["", *LOCATION_TYPES]

    @Property(QObject, constant=True)
    def tree(self) -> DictListModel:
        return self.tree_model

    @Property(QObject, constant=True)
    def species(self) -> DictListModel:
        return self.species_model

    @Property(QObject, constant=True)
    def visits(self) -> DictListModel:
        return self.visits_model

    # ------------------------------------------------------------ trips from visits

    @Property(int, notify=selectionChanged)
    def markedVisits(self) -> int:
        return len(self._marked)

    @Slot(int)
    def toggleVisitMark(self, index: int) -> None:
        """Mark a visit for a trip, or take the mark off (Space). Marks stay while other
        places are chosen, so a trip can take in visits at several."""
        if not 0 <= index < len(self._visits):
            return
        visit = self._visits[index]
        if visit in self._marked:
            self._marked.remove(visit)
        else:
            self._marked.append(visit)
        self.visits_model.set_value(index, "marked", visit in self._marked)
        self.selectionChanged.emit()

    @Slot()
    def clearVisitMarks(self) -> None:
        self._marked = []
        for index in range(len(self._visits)):
            self.visits_model.set_value(index, "marked", False)
        self.selectionChanged.emit()

    def _trip_visits(self, index: int) -> list[Visit]:
        """The visits a trip is made from: those marked, else the one at ``index``."""
        if self._marked:
            return list(self._marked)
        return [self._visits[index]] if 0 <= index < len(self._visits) else []

    @Slot(int, result="QVariantMap")
    def tripFromVisits(self, index: int) -> dict[str, Any]:
        """What making a trip would do, for the dialog: "convert" (one visit, its sightings
        moved into the trip) or "group" (several, a trip over them), and whether converting
        loses a visit's details (Scythebill warns then)."""
        connection = self._connection
        visits = self._trip_visits(index)
        if connection is None or not visits:
            return {}
        if len(visits) == 1:
            visit = visits[0]
            sightings = connection.execute(
                "SELECT count(*) FROM sightings WHERE location_xml_id = ? AND date = ? "
                "AND time IS ?",
                (visit.location_xml_id, visit.date, visit.start_time),
            ).fetchone()[0]
            return {"mode": "convert", "visits": 1, "sightings": sightings,
                    "losesDetails": visit_trips.loses_details(connection, visit)}  # fmt: skip
        return {"mode": "group", "visits": len(visits), "sightings": 0, "losesDetails": False}

    @Slot(int, result=bool)
    def makeTripFromVisits(self, index: int) -> bool:
        """Convert the visit to a trip, or make a trip over the marked visits: one undo step."""
        visits = self._trip_visits(index)
        pack = self._app.pack
        bundle = {} if pack is None else pack.location_display_names()
        if not visits:
            return False
        if len(visits) == 1:
            label = "Convert visit to a trip"

            def change(connection: sqlite3.Connection) -> int:
                return visit_trips.convert_visit(connection, visits[0], bundle)
        else:
            label = f"Make a trip from {len(visits)} visits"

            def change(connection: sqlite3.Connection) -> int:
                return visit_trips.group_visits(connection, visits, bundle)

        def done(row: int) -> str:
            connection = self._connection
            found = None if connection is None else connection.execute(
                "SELECT name FROM trips WHERE id = ?", (row,)).fetchone()  # fmt: skip
            return f"Made trip “{found[0] if found else ''}” (see Trips)"

        if self._app.edits.apply(label, change, done=done) is None:
            return False
        self._marked = []
        self.selectionChanged.emit()
        return True

    @Property(QObject, constant=True)
    def choices(self) -> DictListModel:
        return self.choices_model
