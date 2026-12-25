"""The Trips screen for QML: trips newest first, the species seen on the chosen trip, and
the trip itself to edit (name, dates, place, notes) or delete, each one undo step with
Scythebill's rules (``pipit.storage.trip_ops``). Ctrl+V files the cut sightings into a trip
(#38, ``pipit.storage.move_sightings``).

The trips inferred from the sightings are listed among them (#126, ``InferredTrips``), each
with a negative row. The first change to one saves it: an edit, a paste or a merge. "Not a
trip" hides its days, and the hidden trips can be shown again.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Sequence
from datetime import date
from functools import partial
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.dates import display_date
from pipit.browse.locations import SpeciesRollup, species_at
from pipit.browse.species import place_label_parts
from pipit.browse.trips import TripRow, inferred_row, trip_rows, trip_sighting_ids
from pipit.domain.place_labels import PlaceLabel
from pipit.inference.settings import set_hidden
from pipit.inference.trips import HiddenTrip, InferredTrip
from pipit.storage import trip_ops, visit_trips
from pipit.storage.move_sightings import (
    Pasted,
    already_in_trip,
    in_inferred_trip,
    paste_onto_inferred_trip,
    paste_onto_trip,
)
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.inferred_trips import InferredTrips
from pipit.ui.backend.list_edit import READ_ONLY
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.sighting_cut import pasted_text, sightings_text

log = logging.getLogger(__name__)
CHOICE_LIMIT = 60
DATE_RANGE = " \u2013 "  # an en dash between two dates
NO_NAME = "(No name)"


def _dates(trip: TripRow) -> str:
    return trip.start_text if trip.start_text == trip.end_text else (
        f"{trip.start_text}{DATE_RANGE}{trip.end_text}"
    )  # fmt: skip


def _paste_onto_saved(
    connection: sqlite3.Connection, *, row: int, xml_id: str, cut: Sequence[int]
) -> tuple[int, Pasted]:
    """``paste_onto_trip``, returning the trip's row too, as for an inferred one."""
    return row, paste_onto_trip(connection, cut, xml_id)


def _hidden_dates(hidden: HiddenTrip) -> str:
    """The span of a hidden trip's hidden days."""
    first, last = (display_date(day.year, day.month, day.day)
                   for day in (hidden.days[0], hidden.days[-1]))  # fmt: skip
    return first if first == last else f"{first}{DATE_RANGE}{last}"


class TripsBackend(QObject):
    listChanged = Signal()
    selectionChanged = Signal()
    filterChanged = Signal()
    automaticChanged = Signal()
    marksChanged = Signal()
    indexChanged = Signal()
    workingOutChanged = Signal()
    #: Another trip was chosen, or the list changed; not when inferred trips arrive.
    chosen = Signal()

    def __init__(self, app: AppController, inferred: InferredTrips) -> None:
        super().__init__()
        self._app = app
        self._inferred = inferred
        self._shown_trip: TripRow | None = None  # as ``trip`` has it
        self._untouched = True  # nothing chosen or typed since the list was opened
        self._wanted: date | None = None  # choose the inferred trip with this day, once it's there
        self._trips: list[TripRow] = []
        self._places: dict[str, PlaceLabel] = {}
        self._filter = ""
        self._selected: int | None = None
        self._details: dict[str, Any] = {}
        self._sightings = 0
        self._species = 0
        self.trips_model = DictListModel(
            ["row", "name", "dates", "place", "notes", "marked", "inferred"]
        )
        self._marked: list[int] = []  # trips marked to merge (Space), in the order marked
        self.species_model = DictListModel(
            ["key", "common", "scientific", "sightings", "first", "last", "heardOnly", "places"]
        )
        self.choices_model = DictListModel(["xmlId", "name", "path"])
        self.hidden_model = DictListModel(["name", "dates", "place", "days"])
        self._choices: list[str | None] = []
        self._excluded: list[str] = []  # places Automatically create trips leaves out
        self._automatic = 0  # how many trips it would make
        app.listChanged.connect(self._another_list)
        app.dataChanged.connect(self._reload)
        app.taxaReadyChanged.connect(self._reload)
        inferred.changed.connect(self._inferred_arrived)
        self._reload()

    def _place_text(self, xml_id: str | None) -> str:
        label = self._places.get(xml_id or "")
        return "" if label is None else label.text

    @property
    def _connection(self) -> sqlite3.Connection | None:
        database = self._app.database
        return None if database is None else database.connection

    # ------------------------------------------------------------ the trip list

    @Slot(bool)
    def setActive(self, active: bool) -> None:
        """Whether the screen is showing: inferred trips are only worked out while it is."""
        self._inferred.set_active(active)
        self.workingOutChanged.emit()

    @Slot()
    def keepChosen(self) -> None:
        """The user is on the chosen trip: stay there when inferred trips arrive."""
        self._untouched = False
        self._wanted = None

    @Slot()
    def _another_list(self) -> None:
        self._untouched = True
        self._wanted = None
        self._reload()

    @Slot()
    def _reload(self) -> None:
        """The list, its taxonomies or the filter changed: everything again."""
        index = self._show_rows()
        self._shown_trip = None
        self._select(self._still_there(index))

    @Slot()
    def _inferred_arrived(self) -> None:
        """New inferred trips: the same trip stays chosen, and if it's as it was, an edit
        being typed isn't disturbed. Until the user does something, that's the newest."""
        index = self._show_rows()
        wanted, self._wanted = self._wanted, None
        found = next((trip.row for trip in self._trips
                      if wanted is not None and trip.inferred and wanted in trip.inferred.days),
                     None)  # fmt: skip
        if found is None and self._untouched and self._trips:
            found = self._trips[0].row
        if found is not None:
            self._select(found)
        else:
            self._select(self._still_there(index), chosen=False)

    def _still_there(self, index: int) -> int | None:
        """The chosen trip's row; if it's gone, that of the trip now in its place in the list,
        ``index``."""
        if any(trip.row == self._selected for trip in self._trips):
            return self._selected
        return self._trips[min(max(index, 0), len(self._trips) - 1)].row if self._trips else None

    def _show_rows(self) -> int:
        """List the trips; returns where the chosen one was until now (-1: nowhere)."""
        index = self._index()
        connection = self._connection
        self._places = {} if connection is None else place_label_parts(connection)
        self._trips = (
            [] if connection is None else trip_rows(connection, self._filter, self._inferred.trips)
        )
        if connection is None:
            self._marked = []
        elif self._marked:  # a merge, a delete or an undo can take marked trips away
            still = {row for (row,) in connection.execute("SELECT id FROM trips")}
            still.update(inferred_row(trip) for trip in self._inferred.trips)
            self._marked = [row for row in self._marked if row in still]
        self.trips_model.replace_all([
            {"row": trip.row, "name": trip.name or NO_NAME, "dates": _dates(trip),
             "place": self._place_text(trip.location_xml_id), "notes": trip.notes,
             "marked": trip.row in self._marked, "inferred": trip.inferred is not None}
            for trip in self._trips
        ])  # fmt: skip
        self.hidden_model.replace_all([
            {"name": hidden.trip.name or NO_NAME, "days": len(hidden.days),
             "dates": _hidden_dates(hidden),
             "place": self._place_text(hidden.trip.location_id)}
            for hidden in self._inferred.hidden
        ])  # fmt: skip
        self.marksChanged.emit()
        self.listChanged.emit()
        self.workingOutChanged.emit()
        return index

    @Property(bool, notify=listChanged)
    def hasTrips(self) -> bool:
        """Whether there are trips to list, filtered out or not."""
        return bool(self._inferred.trips) or self.tripCount > 0

    @Property(bool, notify=workingOutChanged)
    def workingOut(self) -> bool:
        """Whether inferred trips are being worked out."""
        return self._inferred.working_out

    @Property(int, notify=listChanged)
    def tripCount(self) -> int:
        """The saved ones."""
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

    @Property(int, notify=indexChanged)
    def currentIndex(self) -> int:
        return self._index()

    def _index(self) -> int:
        return next((i for i, trip in enumerate(self._trips) if trip.row == self._selected), -1)

    @Slot(int)
    def selectIndex(self, index: int) -> None:
        if self._trips:
            self.keepChosen()
            self._select(self._trips[max(0, min(index, len(self._trips) - 1))].row)

    @Slot(int)
    def select(self, row: int) -> None:
        self.keepChosen()
        self._select(row)

    def _find(self, row: int | None) -> TripRow | None:
        return next((trip for trip in self._trips if trip.row == row), None)

    def _select(self, row: int | None, *, chosen: bool = True) -> None:
        trip = self._find(row)
        same = trip is not None and trip == self._shown_trip
        self._selected, self._shown_trip = row, trip
        self.indexChanged.emit()
        if same:
            return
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
                "inferred": trip.inferred is not None,
                "mayComeBack": len(trip.start.fields) == 3 and len(trip.end.fields) == 3,
            }  # fmt: skip
        self.selectionChanged.emit()
        if chosen:
            self.chosen.emit()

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
        """Save the trip's edits, one undo step; an inferred trip is saved with them."""
        trip = self._find(row)
        if trip is not None and trip.inferred is not None:
            inferred = trip.inferred
            return self._change_inferred(
                f"Save trip {trip.name}".rstrip(),
                lambda c: trip_ops.update_inferred_trip(
                    c, inferred, name=name, start=start, end=end,
                    location_xml_id=place_xml_id or None, notes=notes),
                [inferred],
            ) is not None  # fmt: skip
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
        self._choose_saved(saved.value)
        return True

    def _choose_saved(self, row: int) -> None:
        """Choose a trip just saved, clearing the filter if it hides it."""
        if self._find(row) is None:
            self.setFilter("")
        self.keepChosen()
        self._select(row)

    @Slot(int, result=bool)
    def deleteTrip(self, row: int) -> bool:
        trip = self._find(row)
        return (
            self._app.edits.apply(
                f"Delete trip {trip.name if trip else ''}".rstrip(),
                lambda c: trip_ops.delete_trip(c, row),
            )
            is not None
        )

    # ------------------------------------------------------------ inferred trips (#126)

    def _change_inferred(
        self, label: str, change: Callable[[sqlite3.Connection], int],
        trips: Sequence[InferredTrip],
    ) -> int | None:  # fmt: skip
        """A change that saves inferred trips: one undo step, then the trip whose row it
        returns is chosen. None, and the status bar says why, if nothing was saved."""
        if trips and not self._up_to_date():
            return None
        saved = self._app.edits.apply(label, change)
        if saved is None:
            return None
        self._inferred.leave_out(trips)
        self._reload()
        self._choose_saved(saved.value)
        return saved.value

    def _up_to_date(self) -> bool:
        """Whether the inferred trips are as the list now has them. An old one, from before a
        change that hasn't been worked through yet, must not be saved or hidden."""
        return self._inferred.current or self._refuse(
            "Still working out trips from your last change: try again in a moment"
        )

    @Slot(int, result=bool)
    def hideTrip(self, row: int) -> bool:
        """ "Not a trip": hide the inferred trip's days, which are local from then on."""
        trip = self._find(row)
        if trip is None or trip.inferred is None or not self._up_to_date():
            return False
        inferred = trip.inferred
        name = trip.name or NO_NAME
        if self._app.edits.apply(
            f"Hide trip {name}", lambda c: set_hidden(c, inferred.days, hidden=True)
        ) is None:  # fmt: skip
            return False
        self._inferred.leave_out([inferred])
        self._reload()
        return True

    @Property(int, notify=listChanged)
    def hiddenTripCount(self) -> int:
        return len(self._inferred.hidden)

    @Slot(int, result=bool)
    def showAgain(self, index: int) -> bool:
        """Show a hidden trip's days again: the trip is back, and chosen, once worked out."""
        if not 0 <= index < len(self._inferred.hidden) or not self._up_to_date():
            return False
        hidden = self._inferred.hidden[index]
        if self._app.edits.apply(
            f"Show trip {hidden.trip.name or NO_NAME} again",
            lambda c: set_hidden(c, hidden.days, hidden=False),
        ) is None:  # fmt: skip
            return False
        self._wanted = hidden.days[0]
        self.setFilter("")
        return True

    # ------------------------------------------------------------ paste (#38)

    @Slot(int, result=bool)
    def pasteOnto(self, row: int) -> bool:
        """Ctrl+V on the trip ``row``: the cut sightings are filed into it, one undo step;
        those already part of it stay. False (and the status bar says why) if nothing changed."""
        cut = self._app.cut.sighting_ids
        connection = self._connection
        trip = self._find(row)
        if not cut:
            return self._refuse("Nothing cut: Ctrl+X on a sighting cuts it")
        if self._app.readOnly:
            return self._refuse(READ_ONLY)
        if trip is None or connection is None:
            return self._refuse("Choose a trip to paste onto")
        xml_id, name = trip.xml_id, f"trip {trip.name or NO_NAME}"
        inferred = trip.inferred
        if inferred is not None and not self._up_to_date():
            return False
        if inferred is None:
            already = already_in_trip(connection, cut, xml_id)
            paste = partial(_paste_onto_saved, row=row, xml_id=xml_id, cut=cut)
        else:
            already = in_inferred_trip(connection, cut, inferred)
            paste = partial(paste_onto_inferred_trip, sighting_ids=cut, trip=inferred)
        moving = len(cut) - len(already)
        if not moving:
            return self._refuse(f"Already on {name}: nothing to move")
        saved = self._app.edits.apply(
            f"Move {sightings_text(moving)} to {name}",
            paste,
            done=lambda pasted: pasted_text(pasted[1], name),
        )
        if saved is None:
            return False
        if inferred is not None:
            self._inferred.leave_out([inferred])
            self._reload()
            self._choose_saved(saved.value[0])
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

    def _marked_trips(self) -> list[int | InferredTrip]:
        """The marked trips, in the order marked: saved ones by row."""
        inferred = {inferred_row(trip): trip for trip in self._inferred.trips}
        return [inferred.get(row, row) for row in self._marked]

    @Property("QVariantMap", notify=marksChanged)
    def mergePreview(self) -> dict[str, Any]:
        """The trip a merge of the marked trips would make (worked out, then undone)."""
        connection = self._connection
        if connection is None or len(self._marked) < 2:
            return {}
        trips = self._marked_trips()
        saved = sum(1 for trip in trips if not isinstance(trip, InferredTrip))
        connection.execute("SAVEPOINT merge_preview")
        try:
            row = trip_ops.merge_trips(connection, trips)
            found = connection.execute(
                "SELECT name, start_date, end_date, location_xml_id FROM trips WHERE id = ?",
                (row,),
            ).fetchone()
            merged = next(trip for trip in trip_rows(connection, "") if trip.row == row)
            dates = _dates(merged)
            if saved == len(trips):
                sightings = connection.execute(
                    "SELECT count(*) FROM sightings s JOIN trips t ON t.xml_id = s.trip_xml_id "
                    "WHERE t.id = ?", (row,)
                ).fetchone()[0]  # fmt: skip
            else:  # an inferred trip's aren't attached to it, so none move: those it will have
                sightings = len(trip_sighting_ids(connection, merged))
        finally:
            connection.execute("ROLLBACK TO merge_preview")
            connection.execute("RELEASE merge_preview")
        listed = trip_rows(connection, "", self._inferred.trips)
        names = {trip.row: trip.name for trip in listed}
        return {
            "name": found[0] or "", "dates": dates,
            "place": self._place_text(found[3]), "sightings": sightings,
            "names": [names.get(row) or NO_NAME for row in self._marked],
            "saved": saved,
        }  # fmt: skip

    @Slot(result=bool)
    def mergeMarked(self) -> bool:
        """Merge the marked trips into a new one, deleting the saved ones (one undo step)."""
        trips = self._marked_trips()
        if len(trips) < 2:
            return False
        inferred = [trip for trip in trips if isinstance(trip, InferredTrip)]
        merged = self._change_inferred(
            f"Merge {len(trips)} trips", lambda c: trip_ops.merge_trips(c, trips), inferred
        )
        if merged is None:
            return False
        self._marked = []
        self.setFilter("")  # the merged trip stays chosen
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
    def hiddenTrips(self) -> DictListModel:
        return self.hidden_model

    @Property(QObject, constant=True)
    def choices(self) -> DictListModel:
        return self.choices_model
