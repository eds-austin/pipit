"""The timeline (Scythebill's ``TimelinePanel``): the life list's growth, and the species of
each year or day. QML: ``special.timeline``."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.dates import display_date
from pipit.domain.partial_date import PartialField
from pipit.query.session import QueryRun
from pipit.special.timeline import SORTS as TIMELINE_SORTS
from pipit.special.timeline import Period, Timeline, decade_of, timeline
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport


class TimelineReportBackend(SpecialReport):
    updated = Signal()
    selectionChanged = Signal()

    key = "timeline"
    label = "timeline"

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._timeline: Timeline | None = None
        self._mode = "YEARS"
        self._sort = "MOST_SPECIES"
        self._lifers_only = False
        self._shown: list[Period | None] = []  # None: a decade's heading
        self._selected = -1
        self._names: dict[str, str] = {}
        self._place_names: dict[str, str] = {}
        self.rows_model = DictListModel(["heading", "label", "place", "count", "lifers",
                                         "fraction"])  # fmt: skip
        self.period_species_model = DictListModel(["name", "lifer"])

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._timeline = None

    def compute(self, run: QueryRun) -> Timeline:
        return timeline(run.context, run.query)

    def show(self, found: Timeline | None) -> None:
        context = self.shown_context
        if found is not None and context is not None:
            self._timeline = found
            taxonomy = context.taxonomy
            self._names = {}
            for lifer in found.lifers:
                taxon = taxonomy.get(lifer.species_id)
                if taxon is not None:
                    self._names[lifer.species_id] = taxon.common_name or taxon.name
            places = self.place_names()
            self._place_names = {
                xml_id: places.name(place) for xml_id, place in places.places.items()
            }
        self._show_periods()
        self.updated.emit()

    def _show_periods(self) -> None:
        """The years or days, sorted, with decades between years when newest come first."""
        found = self._timeline
        periods: list[Period] = []
        if found is not None:
            periods = list(found.days if self._mode == "DAYS" else found.years)
        if self._lifers_only:
            periods = [p for p in periods if p.lifers > 0]
        if self._sort == "MOST_SPECIES":
            periods.sort(key=lambda p: (-p.count, -p.lifers))
        elif self._sort == "MOST_NEW":
            periods.sort(key=lambda p: (-p.lifers, -p.count))
        else:
            periods.reverse()
        most = max((p.count for p in periods), default=0)
        shown: list[Period | None] = []
        rows: list[dict[str, Any]] = []
        decades = found is not None and self._mode == "YEARS" and self._sort == "NEWEST_FIRST"
        current_decade: int | None = None
        for period in periods:
            if decades and found is not None:
                decade = decade_of(period.first_day.year)
                if decade != current_decade:
                    current_decade = decade
                    totals = found.decade(decade)
                    shown.append(None)
                    label = f"{decade}s · {totals.count:,} species · +{totals.lifers:,} new"
                    rows.append({"heading": True, "label": label, "place": "", "count": 0,
                                 "lifers": 0, "fraction": 0.0})  # fmt: skip
            shown.append(period)
            when = period.when
            rows.append({
                "heading": False,
                "label": display_date(when.get(PartialField.YEAR), when.get(PartialField.MONTH),
                                      when.get(PartialField.DAY)),
                "place": self._place_names.get(period.place or "", "") if period.is_day else "",
                "count": period.count,
                "lifers": period.lifers,
                "fraction": period.count / most if most else 0.0,
            })  # fmt: skip
        self._shown = shown
        self._selected = -1
        self.rows_model.replace_all(rows)
        self.period_species_model.replace_all([])
        self.selectionChanged.emit()

    # ------------------------------------------------------------ for QML

    @Property(str, notify=updated)
    def summary(self) -> str:
        found = self._timeline
        if found is None:
            return ""
        if not found.lifers:
            return "No dated sightings."
        first = found.lifers[0].day
        last = found.latest_day or first
        return (f"Life list: {found.life_list_total:,} species · "
                f"{display_date(first.year, first.month, first.day)} to "
                f"{display_date(last.year, last.month, last.day)}")  # fmt: skip

    @Property(str, notify=selectionChanged)
    def footnote(self) -> str:
        """Scythebill's footnotes: what isn't counted toward a year or day, or at all."""
        found = self._timeline
        if found is None:
            return ""
        notes = []
        if self._mode == "YEARS" and found.sightings_in_no_year:
            spanning = found.sightings_in_no_year
            notes.append(f"Sightings from trips that span two years ({spanning:,}) aren't "
                         "counted toward any year.")  # fmt: skip
        if self._mode == "DAYS" and found.sightings_on_no_day:
            notes.append(f"Sightings with a date range ({found.sightings_on_no_day:,}) aren't "
                         "counted toward any day.")  # fmt: skip
        if found.undated_species:
            notes.append(f"{found.undated_species:,} species seen only without a date aren't "
                         "on the timeline.")  # fmt: skip
        return " ".join(notes)

    @Property("QVariantList", notify=updated)
    def lifeListPoints(self) -> list[list[float]]:
        """The life list's growth: [days since the first lifer, life list] at each change."""
        found = self._timeline
        if found is None or not found.lifers:
            return []
        start = found.lifers[0].day.toordinal()
        points: list[list[float]] = []
        for count, lifer in enumerate(found.lifers, 1):
            x = float(lifer.day.toordinal() - start)
            if points and points[-1][0] == x:
                points[-1][1] = float(count)
            else:
                points.append([x, float(count)])
        last = found.latest_day
        if last is not None and last.toordinal() - start > points[-1][0]:
            points.append([float(last.toordinal() - start), points[-1][1]])
        return points

    @Property("QVariantList", notify=updated)
    def milestonePoints(self) -> list[list[Any]]:
        """[days since the first lifer, number, species, date] for each milestone."""
        found = self._timeline
        if found is None or not found.lifers:
            return []
        start = found.lifers[0].day.toordinal()
        return [[m.lifer.day.toordinal() - start, m.number,
                 self._names.get(m.lifer.species_id, m.lifer.species_id),
                 display_date(m.lifer.day.year, m.lifer.day.month, m.lifer.day.day)]
                for m in found.milestones()]  # fmt: skip

    @Property("QVariantList", notify=updated)
    def years(self) -> list[int]:
        """The first and last years on the chart."""
        found = self._timeline
        if found is None or not found.lifers:
            return []
        last = found.latest_day or found.lifers[0].day
        return [found.lifers[0].day.year, last.year]

    @Property(str, notify=selectionChanged)
    def mode(self) -> str:
        return self._mode

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode in ("YEARS", "DAYS") and mode != self._mode:
            self._mode = mode
            self._show_periods()

    @Property("QVariantList", constant=True)
    def sorts(self) -> list[list[str]]:
        return [list(sort) for sort in TIMELINE_SORTS]

    @Property(str, notify=selectionChanged)
    def sort(self) -> str:
        return self._sort

    @Slot(str)
    def setSort(self, sort: str) -> None:
        if sort != self._sort:
            self._sort = sort
            self._show_periods()

    @Property(bool, notify=selectionChanged)
    def lifersOnly(self) -> bool:
        return self._lifers_only

    @Slot(bool)
    def setLifersOnly(self, only: bool) -> None:
        if only != self._lifers_only:
            self._lifers_only = only
            self._show_periods()

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Property(QObject, constant=True)
    def periodSpecies(self) -> DictListModel:
        return self.period_species_model

    @Property(int, notify=selectionChanged)
    def selected(self) -> int:
        return self._selected

    @Property(str, notify=selectionChanged)
    def selectedLabel(self) -> str:
        if not 0 <= self._selected < len(self._shown):
            return ""
        return str(self.rows_model.rows()[self._selected]["label"])

    @Slot(int)
    def select(self, index: int) -> None:
        """A year's or day's species, lifers first, then in taxonomic order."""
        found = self._timeline
        if found is None or not 0 <= index < len(self._shown) or self._shown[index] is None:
            return
        period = self._shown[index]
        assert period is not None
        self._selected = index
        rows = []
        for species in period.species:
            day = found.life_list_days.get(species)
            lifer = day is not None and period.first_day <= day <= period.last_day
            rows.append({"name": self._names.get(species, species), "lifer": lifer})
        rows.sort(key=lambda row: not row["lifer"])
        self.period_species_model.replace_all(rows)
        self.selectionChanged.emit()

    @Slot(int, int)
    def step(self, index: int, step: int) -> None:
        """Choose the next period from ``index`` (headings skipped)."""
        target = index + step
        while 0 <= target < len(self._shown):
            if self._shown[target] is not None:
                self.select(target)
                return
            target += 1 if step > 0 else -1
