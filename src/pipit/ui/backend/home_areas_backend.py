"""The home areas dialog for QML (#125): the user's home areas and the suggested ones, one row
each, and the local distance. Nothing changes until ``save``, which is one undo step.

The rows' rules are in ``pipit.inference.home_area_rows``; what's saved, and how, in
``pipit.inference.settings``.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.species import place_label_parts
from pipit.domain.place_labels import PlaceLabel
from pipit.inference.home_area_rows import (
    AreaRow,
    Problem,
    area_rows,
    areas_to_save,
    first_problem,
)
from pipit.inference.home_areas import effective_home_areas
from pipit.inference.settings import (
    HomeArea,
    local_distance,
    read_settings,
    save_settings,
    shown_distance,
)
from pipit.inference.sighting_days import SightingDays
from pipit.output.export_jobs import uses_miles
from pipit.storage.list_preferences import preferences_text
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.units import system_country

CHOICE_LIMIT = 60
#: ``HomeAreasStrip``'s choices.
KILOMETER_CHOICES = (25, 50, 100, 150, 200, 300, 500)
MILE_CHOICES = (15, 30, 60, 100, 125, 200, 300)


class HomeAreasBackend(QObject):
    changed = Signal()
    problemChanged = Signal()

    def __init__(self, app: AppController, today: date | None = None) -> None:
        super().__init__()
        self._app = app
        self._fixed_today = today
        self._places: dict[str, PlaceLabel] = {}
        self._days: SightingDays | None = None
        self._rows: list[AreaRow] = []
        self._opened_with: list[HomeArea] = []  # what saving the rows as opened would keep
        self._miles = False
        self._distances: list[int] = []
        self._distance = self._opened_distance = 0
        self._problem: Problem | None = None
        self.rows_model = DictListModel(["place", "path", "start", "end", "suggested", "removable"])
        self.choices_model = DictListModel(["xmlId", "label", "where"])

    @property
    def _today(self) -> date:
        return self._fixed_today or date.today()

    # ------------------------------------------------------------ opening

    @Slot(result=bool)
    def start(self) -> bool:
        """Read the list's home areas and distance afresh, and work out the suggestions."""
        database = self._app.database
        if database is None:
            return False
        connection = database.connection
        self._miles = uses_miles(self._app.settings.distance_unit, system_country())
        settings = read_settings(preferences_text(connection), miles=self._miles)
        self._places = place_label_parts(connection)
        # Home areas don't depend on where places are, so no outlines are needed.
        self._days = SightingDays.from_database(connection, lambda _code: None)
        self._rows = area_rows(effective_home_areas(self._days, settings.home_areas),
                               self._places, self._today)  # fmt: skip
        self._opened_with = areas_to_save(self._rows, self._today)
        self._distance = shown_distance(settings.local_distance_km, miles=self._miles)
        self._opened_distance = self._distance
        choices = MILE_CHOICES if self._miles else KILOMETER_CHOICES
        self._distances = sorted({*choices, self._distance})
        self._show_rows()
        return True

    def _show_rows(self) -> None:
        self._set_problem(None)
        self.choices_model.replace_all([])
        self.rows_model.replace_all([self._shown(row) for row in self._rows])
        self.changed.emit()

    def _shown(self, row: AreaRow) -> dict[str, Any]:
        label = self._places.get(row.location_id or "")
        return {"place": row.typed if label is None else label.name,
                "path": "" if label is None else label.where,
                "start": row.start, "end": row.end, "suggested": row.is_suggested(self._today),
                "removable": row.removable}  # fmt: skip

    def _edited(self, index: int) -> None:
        """A row changed: show it, and take back the last problem (Save looks again)."""
        for name, value in self._shown(self._rows[index]).items():
            self.rows_model.set_value(index, name, value)
        self._set_problem(None)
        self.changed.emit()

    # ------------------------------------------------------------ the rows

    @Slot(result=int)
    def add(self) -> int:
        """A new row at the end, from this month to the present; its index."""
        self._rows.append(AreaRow.new(self._today))
        self.rows_model.reset([self._shown(row) for row in self._rows])
        self._set_problem(None)
        self.changed.emit()
        return len(self._rows) - 1

    @Slot(int)
    def remove(self, index: int) -> None:
        if 0 <= index < len(self._rows) and self._rows[index].removable:
            del self._rows[index]
            self._show_rows()

    @Slot()
    def resetToSuggested(self) -> None:
        """Only the suggestions, as if the user had no home areas (saved by ``save``)."""
        if self._days is not None:
            self._rows = area_rows(effective_home_areas(self._days, ()), self._places,
                                   self._today)  # fmt: skip
            self._show_rows()

    @Property(bool, notify=changed)
    def canReset(self) -> bool:
        return any(not row.is_blank() and not row.is_suggested(self._today) for row in self._rows)

    @Slot(int, str)
    def typePlace(self, index: int, text: str) -> None:
        """Text typed in a row's place: no place until one is chosen; the choices for it."""
        if not 0 <= index < len(self._rows):
            return
        row = self._rows[index]
        row.location_id, row.typed = None, text
        needle = text.strip().casefold()
        found = [(xml_id, label) for xml_id, label in self._places.items()
                 if needle and needle in label.name.casefold()]  # fmt: skip
        found.sort(key=lambda item: (not item[1].name.casefold().startswith(needle),
                                     item[1].name.casefold(), item[1].where))  # fmt: skip
        self.choices_model.replace_all([
            {"xmlId": xml_id, "label": label.name, "where": label.where}
            for xml_id, label in found[:CHOICE_LIMIT]
        ])  # fmt: skip
        self._edited(index)

    @Slot(int, int, result=str)
    def choosePlace(self, index: int, choice: int) -> str:
        """The place chosen for a row; its name."""
        choices = self.choices_model.rows()
        if not (0 <= index < len(self._rows) and 0 <= choice < len(choices)):
            return ""
        row, chosen = self._rows[index], choices[choice]
        row.location_id, row.typed = chosen["xmlId"], ""
        self.forgetChoices()
        self._edited(index)
        return str(chosen["label"])

    @Slot()
    def forgetChoices(self) -> None:
        """No places offered: they were for another row, or one has been chosen."""
        self.choices_model.replace_all([])

    @Slot(int, str, str)
    def setMonth(self, index: int, field: str, text: str) -> None:
        if 0 <= index < len(self._rows):
            setattr(self._rows[index], "start" if field == "start" else "end", text)
            self._edited(index)

    @Slot(int, str, int, result=str)
    def stepMonth(self, index: int, field: str, months: int) -> str:
        """The month moved by ``months``; its text."""
        if not 0 <= index < len(self._rows):
            return ""
        text = self._rows[index].stepped(field, months, self._today)
        self.setMonth(index, field, text)
        return text

    # ------------------------------------------------------------ the local distance

    @Property(bool, notify=changed)
    def miles(self) -> bool:
        return self._miles

    @Property("QVariantList", notify=changed)
    def distances(self) -> list[str]:
        return [str(distance) for distance in self._distances]

    @Property(int, notify=changed)
    def distanceIndex(self) -> int:
        return self._distances.index(self._distance) if self._distance in self._distances else -1

    @Slot(int)
    def setDistance(self, index: int) -> None:
        if 0 <= index < len(self._distances):
            self._distance = self._distances[index]
            self.changed.emit()

    # ------------------------------------------------------------ saving

    @Property("QVariantMap", notify=problemChanged)
    def problem(self) -> dict[str, Any]:
        """What kept ``save`` from saving: the row, its field and why; empty if nothing did."""
        found = self._problem
        return {} if found is None else {"row": found.row, "field": found.field, "text": found.text}

    def _set_problem(self, problem: Problem | None) -> None:
        if problem != self._problem:
            self._problem = problem
            self.problemChanged.emit()

    @Slot(result=bool)
    def save(self) -> bool:
        """Save what changed, as one undo step. False if a row isn't complete (``problem``
        says which) or it couldn't be saved; with nothing changed, nothing is saved."""
        self._set_problem(first_problem(self._rows, self._today))
        if self._problem is not None:
            return False
        areas = areas_to_save(self._rows, self._today)
        new_areas = areas if areas != self._opened_with else None
        new_distance = (local_distance(self._distance, miles=self._miles)
                        if self._distance != self._opened_distance else None)  # fmt: skip
        if new_areas is None and new_distance is None:
            return True
        label = "Change local distance" if new_areas is None else "Change home areas"
        return self._app.edits.apply(
            label,
            lambda c: save_settings(c, home_areas=new_areas, local_distance_km=new_distance),
        ) is not None  # fmt: skip

    # ------------------------------------------------------------ models

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Property(QObject, constant=True)
    def choices(self) -> DictListModel:
        return self.choices_model
