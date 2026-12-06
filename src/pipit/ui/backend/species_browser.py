"""A report's species browser (Scythebill's ``ReportsBrowserPanel`` with visits shown): the
species of some sightings, one species' sightings, the visits they were on and, for the
timeline, the trips. Used by the timeline's chosen year or day and total ticks' chosen
place. QML: ``SpeciesBrowser.qml``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.query.fields_simple import visit_key
from pipit.query.model import QSighting
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.sighting_rows import sighting_row


class SpeciesBrowser(QObject):
    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._sightings: list[tuple[QSighting, str]] = []
        self._places: Mapping[str, str] = {}
        self._species: list[str] = []
        self._index = -1
        self._has_trips = False
        self.species_model = DictListModel(["name", "lifer", "sightings"])
        self.sightings_model = DictListModel(["date", "time", "place", "count", "details"])
        self.visits_model = DictListModel(["date", "start", "place", "species", "placeId",
                                           "dateRaw"])  # fmt: skip
        self.trips_model = DictListModel(["name", "dates", "xmlId"])

    def show(self, sightings: Sequence[tuple[QSighting, str]], order: Sequence[str],
             names: Mapping[str, str], places: Mapping[str, str], *,
             lifers: frozenset[str] = frozenset(),
             trips: Sequence[dict[str, str]] | None = None) -> None:  # fmt: skip
        """``sightings`` with their species; the species listed in ``order`` (those with a
        sighting), lifers first; ``names`` and ``places``: species' and places' names;
        ``trips``: rows (name, dates, xmlId), or None for a browser without trips."""
        self._sightings = list(sightings)
        self._places = places
        counts: dict[str, int] = {}
        for _sighting, species in self._sightings:
            counts[species] = counts.get(species, 0) + 1
        listed = [species for species in order if species in counts]
        listed.sort(key=lambda species: species not in lifers)  # stable: lifers first
        self._species = listed
        self.species_model.replace_all([
            {"name": names.get(species, species), "lifer": species in lifers,
             "sightings": counts[species]}
            for species in listed
        ])  # fmt: skip
        self._index = -1
        self.sightings_model.replace_all([])
        self._show_visits()
        self._has_trips = trips is not None
        self.trips_model.replace_all(list(trips or []))
        self.changed.emit()

    def clear(self) -> None:
        self.show([], [], {}, {})

    def _show_visits(self) -> None:
        """The visits (place, date and start time) of the sightings, newest first, with how
        many species each had."""
        species: dict[tuple[str, str, str], set[str]] = {}
        dated: dict[tuple[str, str, str], QSighting] = {}
        for sighting, taxon in self._sightings:
            key = visit_key(sighting)
            if key is not None:
                species.setdefault(key, set()).add(taxon)
                dated.setdefault(key, sighting)
        keys = sorted(species, key=lambda key: (dated[key].recency, key[2]), reverse=True)
        self.visits_model.replace_all([
            {"date": sighting_row(dated[key], self._places)["date"], "start": key[2],
             "place": self._places.get(key[0], ""), "species": len(species[key]),
             "placeId": key[0], "dateRaw": key[1]}
            for key in keys
        ])  # fmt: skip

    # ------------------------------------------------------------ for QML

    @Property(QObject, constant=True)
    def species(self) -> DictListModel:
        return self.species_model

    @Property(int, notify=changed)
    def speciesIndex(self) -> int:
        return self._index

    @Slot(int)
    def selectSpecies(self, index: int) -> None:
        """A species' sightings, newest first."""
        if not 0 <= index < len(self._species):
            return
        self._index = index
        chosen = self._species[index]
        found = sorted((s for s, species in self._sightings if species == chosen),
                       key=lambda s: s.recency, reverse=True)  # fmt: skip
        self.sightings_model.replace_all([sighting_row(s, self._places) for s in found])
        self.changed.emit()

    @Property(QObject, constant=True)
    def sightings(self) -> DictListModel:
        return self.sightings_model

    @Property(QObject, constant=True)
    def visits(self) -> DictListModel:
        return self.visits_model

    @Property(QObject, constant=True)
    def trips(self) -> DictListModel:
        return self.trips_model

    @Property(bool, notify=changed)
    def hasTrips(self) -> bool:
        return self._has_trips

    @Slot(int, result="QVariantMap")
    def visitKey(self, index: int) -> dict[str, Any]:
        """A listed visit's place, date and start, for Enter sightings to open."""
        rows = self.visits_model.rows()
        if not 0 <= index < len(rows):
            return {}
        row = rows[index]
        return {"placeId": row["placeId"], "dateRaw": row["dateRaw"], "start": row["start"]}

    @Slot(int, result=str)
    def tripId(self, index: int) -> str:
        rows = self.trips_model.rows()
        return str(rows[index]["xmlId"]) if 0 <= index < len(rows) else ""
