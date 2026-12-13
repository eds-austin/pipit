"""The Trips screen for QML: trips newest first, the species seen on the chosen trip, and
the trip itself to edit (name, dates, place, notes) or delete, each one undo step with
Scythebill's rules (``pipit.storage.trip_ops``). Ctrl+V files the cut sightings into a trip
(#38, ``pipit.storage.move_sightings``).
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.locations import SpeciesRollup, species_at
from pipit.browse.species import place_label_parts
from pipit.browse.trips import TripRow, trip_rows, trip_sighting_ids
from pipit.domain.place_labels import PlaceLabel
from pipit.storage import trip_ops, visit_trips
from pipit.storage.move_sightings import already_in_trip, paste_onto_trip
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.list_edit import READ_ONLY
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.sighting_cut import pasted_text, sightings_text

log = logging.getLogger(__name__)
CHOICE_LIMIT = 60
DATE_RANGE = " \u2013 "  # an en dash between two dates


def _dates(trip: TripRow) -> str:
    return trip.start_text if trip.start_text == trip.end_text else (
        f"{trip.start_text}{DATE_RANGE}{trip.end_text}"
    )  # fmt: skip


class TripsBackend(QObject):
    listChanged = Signal()
    selectionChanged = Signal()
    filterChanged = Signal()
    automaticChanged = Signal()
    marksChanged = Signal()

    def __init__(self, app: AppController) -> None:
        super().__init__()
        self._app = app
        self._trips: list[TripRow] = []
        self._places: dict[str, PlaceLabel] = {}
        self._filter = ""
        self._selected: int | None = None
        self._details: dict[str, Any] = {}
        self._sightings = 0
        self._species = 0
        self.trips_model = DictListModel(["row", "name", "dates", "place", "notes", "marked"])
        self._marked: list[int] = []  # trips marked to merge (Space), in the order marked
        self.species_model = DictListModel(
            ["key", "common", "scientific", "sightings", "first", "last", "heardOnly", "places"]
        )
        self.choices_model = DictListModel(["xmlId", "name", "path"])
        self._choices: list[str | None] = []
        self._excluded: list[str] = []  # places Automatically create trips leaves out
        self._automatic = 0  # how many trips it would make
        app.listChanged.connect(self._reload)
        app.dataChanged.connect(self._reload)
        app.taxaReadyChanged.connect(self._reload)
        self._reload()

    def _place_text(self, xml_id: str | None) -> str:
        label = self._places.get(xml_id or "")
        return "" if label is None else label.text

    @property
    def _connection(self) -> sqlite3.Connection | None:
        database = self._app.database
        return None if database is None else database.connection

    # ------------------------------------------------------------ the trip list

    @Slot()
    def _reload(self) -> None:
        connection = self._connection
        self._places = {} if connection is None else place_label_parts(connection)
        self._trips = [] if connection is None else trip_rows(connection, self._filter)
        if connection is None:
            self._marked = []
        elif self._marked:  # a merge, a delete or an undo can take marked trips away
            still = {row for (row,) in connection.execute("SELECT id FROM trips")}
            self._marked = [row for row in self._marked if row in still]
        self.trips_model.replace_all([
            {"row": trip.row, "name": trip.name or "(No name)", "dates": _dates(trip),
             "place": self._place_text(trip.location_xml_id), "notes": trip.notes,
             "marked": trip.row in self._marked}
            for trip in self._trips
        ])  # fmt: skip
        self.marksChanged.emit()
        self.listChanged.emit()
        selected = self._selected
        if selected is None or not any(trip.row == selected for trip in self._trips):
            selected = self._trips[0].row if self._trips else None
        self._selected = None
        self._select(selected)

    @Property(int, notify=listChanged)
    def tripCount(self) -> int:
        connection = self._connection
        if connection is None:
            return 0
        return int(connection.execute("SELECT count(*) FROM trips").fetchone()[0])

    @Property(str, notify=filterChanged)
    def filterText(self) -> str:
        return self._filter

    @Slot(str)
    def setFilter(self, text: str) -> None:
        self._filter = text.strip()
        self.filterChanged.emit()
        self._reload()

    # ------------------------------------------------------------ choosing a trip

    @Property(int, notify=selectionChanged)
    def currentIndex(self) -> int:
        return next((i for i, trip in enumerate(self._trips) if trip.row == self._selected), -1)

    @Slot(int)
    def selectIndex(self, index: int) -> None:
        if self._trips:
            self._select(self._trips[max(0, min(index, len(self._trips) - 1))].row)

    @Slot(int)
    def select(self, row: int) -> None:
        self._select(row)

    def _select(self, row: int | None) -> None:
        if row == self._selected:
            return
        self._selected = row
        trip = next((trip for trip in self._trips if trip.row == row), None)
        connection = self._connection
        taxa = self._app.entry_taxa
        if trip is None or connection is None:
            self._details = {}
            self.species_model.replace_all([])
            self._sightings = self._species = 0
        else:
            ids = trip_sighting_ids(connection, trip)
            seen = [] if taxa is None else species_at(
                connection, taxa, None, SpeciesRollup(taxa), sighting_ids=ids
            )  # fmt: skip
            self.species_model.replace_all([
                {"key": entry.key, "common": entry.common, "scientific": entry.scientific,
                 "sightings": entry.sightings, "first": entry.first_text,
                 "last": entry.last_text, "heardOnly": entry.heard_only == entry.sightings,
                 "places": len(entry.places)}
                for entry in seen
            ])  # fmt: skip
            self._sightings = len(ids)
            self._species = sum(
                1 for entry in seen if entry.is_species and not entry.key.startswith("ext:")
            )
            self._details = {
                "row": trip.row, "xmlId": trip.xml_id, "name": trip.name, "start": str(trip.start),
                "end": str(trip.end), "dates": _dates(trip), "startTime": trip.start_time,
                "placeXmlId": trip.location_xml_id or "",
                "place": self._place_text(trip.location_xml_id),
                "notes": trip.notes, "links": trip.links, "photos": trip.photos,
            }  # fmt: skip
        self.selectionChanged.emit()

    @Property("QVariantMap", notify=selectionChanged)
    def trip(self) -> dict[str, Any]:
        return self._details

    @Property(int, notify=selectionChanged)
    def sightingCount(self) -> int:
        return self._sightings

    @Property(int, notify=selectionChanged)
    def speciesCount(self) -> int:
        return self._species

    # ------------------------------------------------------------ choosing a place

    @Slot(str)
    def findPlaces(self, query: str) -> None:
        """Places for the trip's place (and "no place"), by name."""
        connection = self._connection
        needle = query.strip().casefold()
        found: list[dict[str, Any]] = []
        self._choices = []
        if not needle or needle in "no location":
            found.append({"xmlId": "", "name": "No location", "path": "The trip is anywhere"})
            self._choices.append(None)
        if connection is not None:
            for xml_id, name in connection.execute(
                "SELECT xml_id, name FROM locations ORDER BY name"
            ):
                if needle and needle not in name.casefold():
                    continue
                label = self._places.get(xml_id)
                found.append({"xmlId": xml_id, "name": name,
                              "path": "" if label is None else label.where})  # fmt: skip
                self._choices.append(xml_id)
                if len(found) >= CHOICE_LIMIT:
                    break
        self.choices_model.replace_all(found)

    @Slot(int, result=str)
    def choiceLabel(self, index: int) -> str:
        rows = self.choices_model.rows()
        if not 0 <= index < len(rows):
            return ""
        row = rows[index]
        return f"{row['name']} · {row['path']}" if row["path"] else str(row["name"])

    @Slot(int, result=str)
    def choiceXmlId(self, index: int) -> str:
        if 0 <= index < len(self._choices):
            return self._choices[index] or ""
        return "?"

    # ------------------------------------------------------------ changes

    @Slot(int, str, str, str, str, str, result=bool)
    def saveTrip(  # noqa: PLR0917 (QML calls slots with positional arguments)
        self, row: int, name: str, start: str, end: str, place_xml_id: str, notes: str
    ) -> bool:
        trip = next((trip for trip in self._trips if trip.row == row), None)
        label = f"Edit trip {trip.name if trip else ''}".rstrip()
        return self._app.edits.apply(
            label,
            lambda c: trip_ops.update_trip(c, row, name=name, start=start, end=end,
                                           location_xml_id=place_xml_id or None, notes=notes),
        ) is not None  # fmt: skip

    @Slot(str, str, str, str, str, result=bool)
    def newTrip(self, name: str, start: str, end: str, place_xml_id: str, notes: str) -> bool:
        """A new trip (one undo step), then chosen; the filter is cleared if it hides it."""
        saved = self._app.edits.apply(
            f"New trip {name.strip()}".rstrip(),
            lambda c: trip_ops.create_trip(c, name=name, start=start, end=end,
                                           location_xml_id=place_xml_id or None, notes=notes),
        )  # fmt: skip
        if saved is None:
            return False
        if not any(trip.row == saved.value for trip in self._trips):
            self.setFilter("")
        self._select(saved.value)
        return True

    @Slot(int, result=bool)
    def deleteTrip(self, row: int) -> bool:
        trip = next((trip for trip in self._trips if trip.row == row), None)
        return (
            self._app.edits.apply(
                f"Delete trip {trip.name if trip else ''}".rstrip(),
                lambda c: trip_ops.delete_trip(c, row),
            )
            is not None
        )

    # ------------------------------------------------------------ paste (#38)

    @Slot(int, result=bool)
    def pasteOnto(self, row: int) -> bool:
        """Ctrl+V on the trip ``row``: the cut sightings are filed into it, one undo step;
        those already part of it stay. False (and the status bar says why) if nothing changed."""
        cut = self._app.cut.sighting_ids
        connection = self._connection
        trip = next((trip for trip in self._trips if trip.row == row), None)
        if not cut:
            return self._refuse("Nothing cut: Ctrl+X on a sighting cuts it")
        if self._app.readOnly:
            return self._refuse(READ_ONLY)
        if trip is None or connection is None:
            return self._refuse("Choose a trip to paste onto")
        xml_id, name = trip.xml_id, f"trip {trip.name or '(No name)'}"
        moving = len(cut) - len(already_in_trip(connection, cut, xml_id))
        if not moving:
            return self._refuse(f"Already on {name}: nothing to move")
        saved = self._app.edits.apply(
            f"Move {sightings_text(moving)} to {name}",
            lambda c: paste_onto_trip(c, cut, xml_id),
            done=lambda pasted: pasted_text(pasted, name),
        )
        if saved is None:
            return False
        self._app.cut.pasted()
        return True

    def _refuse(self, message: str) -> bool:
        self._app.message.emit(message)
        return False

    # ------------------------------------------------------------ merging trips

    @Property(int, notify=marksChanged)
    def markedTrips(self) -> int:
        return len(self._marked)

    @Slot(int)
    def toggleMark(self, index: int) -> None:
        """Mark a trip to merge, or take the mark off (Space). Marks stay while filtering."""
        if not 0 <= index < len(self._trips):
            return
        row = self._trips[index].row
        if row in self._marked:
            self._marked.remove(row)
        else:
            self._marked.append(row)
        self.trips_model.set_value(index, "marked", row in self._marked)
        self.marksChanged.emit()

    @Slot()
    def clearMarks(self) -> None:
        self._marked = []
        for index in range(len(self._trips)):
            self.trips_model.set_value(index, "marked", False)
        self.marksChanged.emit()

    @Property("QVariantMap", notify=marksChanged)
    def mergePreview(self) -> dict[str, Any]:
        """The trip a merge of the marked trips would make (worked out, then undone)."""
        connection = self._connection
        if connection is None or len(self._marked) < 2:
            return {}
        connection.execute("SAVEPOINT merge_preview")
        try:
            row = trip_ops.merge_trips(connection, list(self._marked))
            found = connection.execute(
                "SELECT name, start_date, end_date, location_xml_id FROM trips WHERE id = ?",
                (row,),
            ).fetchone()
            merged = next(trip for trip in trip_rows(connection, "") if trip.row == row)
            dates = _dates(merged)
            moving = connection.execute(
                "SELECT count(*) FROM sightings s JOIN trips t ON t.xml_id = s.trip_xml_id "
                "WHERE t.id = ?", (row,)
            ).fetchone()[0]  # fmt: skip
        finally:
            connection.execute("ROLLBACK TO merge_preview")
            connection.execute("RELEASE merge_preview")
        listed = {trip.row: trip for trip in trip_rows(connection, "")}
        names = {row: trip.name for row, trip in listed.items()}
        return {
            "name": found[0] or "", "dates": dates,
            "place": self._place_text(found[3]), "sightings": moving,
            "names": [names.get(row) or "(No name)" for row in self._marked],
        }  # fmt: skip

    @Slot(result=bool)
    def mergeMarked(self) -> bool:
        """Merge the marked trips into a new one, deleting them (one undo step)."""
        rows = list(self._marked)
        if len(rows) < 2:
            return False
        merged = self._app.edits.apply(
            f"Merge {len(rows)} trips", lambda c: trip_ops.merge_trips(c, rows)
        )
        if merged is None:
            return False
        self._marked = []
        self.setFilter("")
        self._select(merged.value)
        return True

    # ------------------------------------------------------------ automatic trips

    def _count_automatic(self) -> None:
        connection = self._connection
        self._excluded = [xml_id for xml_id in self._excluded if xml_id in self._places]
        self._automatic = (
            0
            if connection is None
            else len(visit_trips.automatic_trips(connection, self._excluded))
        )
        self.automaticChanged.emit()

    @Slot()
    def startAutomaticTrips(self) -> None:
        """Scythebill's Automatically create trips: no places left out yet, and the count."""
        self._excluded = []
        self._count_automatic()

    @Property(int, notify=automaticChanged)
    def automaticTripCount(self) -> int:
        return self._automatic

    @Property("QVariantList", notify=automaticChanged)
    def excludedPlaces(self) -> list[dict[str, str]]:
        return [{"xmlId": xml_id, "name": self._places[xml_id].name if xml_id in self._places
                 else xml_id} for xml_id in self._excluded]  # fmt: skip

    @Slot(int)
    def excludeChoice(self, index: int) -> None:
        """Leave out the place chosen in ``findPlaces`` (and every place inside it)."""
        xml_id = self.choiceXmlId(index)
        if xml_id not in ("", "?") and xml_id not in self._excluded:
            self._excluded.append(xml_id)
            self._count_automatic()

    @Slot(str)
    def includePlace(self, xml_id: str) -> None:
        if xml_id in self._excluded:
            self._excluded.remove(xml_id)
            self._count_automatic()

    @Slot(result=bool)
    def createAutomaticTrips(self) -> bool:
        """Make them: one undo step."""
        pack = self._app.pack
        bundle = {} if pack is None else pack.location_display_names()
        excluded = list(self._excluded)
        return self._app.edits.apply(
            "Create trips automatically",
            lambda c: visit_trips.create_automatic_trips(c, excluded, bundle),
            done=lambda made: "Made 1 trip" if made == 1 else f"Made {made} trips",
        ) is not None  # fmt: skip

    # ------------------------------------------------------------ models

    @Property(QObject, constant=True)
    def trips(self) -> DictListModel:
        return self.trips_model

    @Property(QObject, constant=True)
    def species(self) -> DictListModel:
        return self.species_model

    @Property(QObject, constant=True)
    def choices(self) -> DictListModel:
        return self.choices_model
