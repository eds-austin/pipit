"""The timeline (Scythebill's ``TimelinePanel`` and ``TimelineChart``): the life list's growth,
zoomable, with the years or days as bars; the list of years or days in the zoomed span; and
the chosen one's species, visits and trips, as Scythebill's species browser shows them. QML:
``special.timeline``."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.browse.dates import display_date
from pipit.domain.partial_date import PartialDate, PartialField
from pipit.query.fields_simple import visit_key
from pipit.query.model import QSighting
from pipit.query.session import QueryRun
from pipit.special.timeline import SORTS as TIMELINE_SORTS
from pipit.special.timeline import (
    Period,
    Timeline,
    decade_of,
    first_possible_day,
    in_period,
    is_lifer_sighting,
    timeline_with_sightings,
)
from pipit.special.timeline_chart import (
    BAR_SHARE,
    DAYS_PER_YEAR,
    TickUnit,
    bar_axis,
    biggest_between,
    full_span,
    is_skyline,
    latest_lifers,
    life_list_axis,
    life_list_steps,
    skyline,
    tick_center,
    tick_label,
    tick_spacing,
    ticks,
    zoom,
)
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.sighting_rows import sighting_row
from pipit.ui.backend.special_reports.base import SpecialReport

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class _Run:
    timeline: Timeline
    sightings: list[tuple[QSighting, str]]


def _day_text(day: date) -> str:
    return display_date(day.year, day.month, day.day)


def _partial_text(when: PartialDate) -> str:
    return display_date(when.get(PartialField.YEAR), when.get(PartialField.MONTH),
                        when.get(PartialField.DAY))  # fmt: skip


def _period_text(period: Period) -> str:
    return _partial_text(period.when)


class TimelineReportBackend(SpecialReport):
    updated = Signal()
    selectionChanged = Signal()
    viewChanged = Signal()
    browserChanged = Signal()

    key = "timeline"
    label = "timeline"

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._timeline: Timeline | None = None
        self._sightings: list[tuple[QSighting, str]] = []
        self._mode = "YEARS"
        self._sort = "MOST_SPECIES"
        self._lifers_only = False
        self._shown: list[Period | None] = []  # None: a decade's heading
        self._chosen: Period | None = None
        self._names: dict[str, str] = {}
        self._place_names: dict[str, str] = {}
        self.today: Callable[[], date] = date.today
        self._full = full_span(None, self.today())
        self._view = self._full
        self.rows_model = DictListModel(["heading", "label", "place", "count", "lifers",
                                         "fraction"])  # fmt: skip
        self.period_species_model = DictListModel(["name", "lifer", "sightings"])
        self._period_species: list[str] = []
        self._species_index = -1
        self.species_sightings_model = DictListModel(["date", "time", "place", "count",
                                                      "details"])  # fmt: skip
        self.visits_model = DictListModel(["date", "start", "place", "species", "placeId",
                                           "dateRaw"])  # fmt: skip
        self.trips_model = DictListModel(["name", "dates", "xmlId"])

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._timeline = None
        self._sightings = []

    def compute(self, run: QueryRun) -> _Run:
        found, sightings = timeline_with_sightings(run.context, run.query)
        return _Run(found, sightings)

    def show(self, found: _Run | None) -> None:
        context = self.shown_context
        if found is not None and context is not None:
            self._timeline = found.timeline
            self._sightings = found.sightings
            taxonomy = context.taxonomy
            self._names = {}
            for _sighting, species in found.sightings:
                if species not in self._names:
                    taxon = taxonomy.get(species)
                    self._names[species] = (species if taxon is None
                                            else taxon.common_name or taxon.name)  # fmt: skip
            places = self.place_names()
            self._place_names = {
                xml_id: places.name(place) for xml_id, place in places.places.items()
            }
        full = full_span(self._timeline, self.today())
        if full != self._full:  # new data: zoomed all the way out
            self._full = self._view = full
            self.viewChanged.emit()
        self._chosen = None
        self._show_periods()
        self.updated.emit()

    def _periods(self) -> list[Period]:
        found = self._timeline
        if found is None:
            return []
        return list(found.days if self._mode == "DAYS" else found.years)

    def _show_periods(self) -> None:
        """``rebuildList``: the zoomed span's years or days, sorted (ties newest first), with
        decades between years when newest come first; the chosen one stays chosen."""
        found = self._timeline
        periods = [p for p in self._periods() if self._view.overlaps(p)]
        if self._lifers_only:
            periods = [p for p in periods if p.lifers > 0]
        periods.sort(key=lambda p: p.first_day, reverse=True)  # newest first, then stably:
        if self._sort == "MOST_SPECIES":
            periods.sort(key=lambda p: -p.count)
        elif self._sort == "MOST_NEW":
            periods.sort(key=lambda p: (-p.lifers, -p.count))
        # Sorted by most new, the meters show only the new species
        new_only = self._sort == "MOST_NEW"
        most = max([1] + [p.lifers if new_only else p.count for p in periods])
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
            rows.append({
                "heading": False,
                "label": _period_text(period),
                "place": self._place_names.get(period.place or "", "") if period.is_day else "",
                "count": period.count,
                "lifers": period.lifers,
                "fraction": (period.lifers if new_only else period.count) / most,
            })  # fmt: skip
        self._shown = shown
        self.rows_model.replace_all(rows)
        if self._chosen not in shown:
            self._chosen = None
        self._show_browser()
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
                f"{_day_text(first)} to {_day_text(last)}")  # fmt: skip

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

    @Property(bool, notify=updated)
    def hasMilestones(self) -> bool:
        return self._timeline is not None and bool(self._timeline.milestones())

    # ------------------------------------------------------------ the chart

    @Property(bool, notify=viewChanged)
    def zoomed(self) -> bool:
        return self._view != self._full

    @Property(str, notify=viewChanged)
    def viewText(self) -> str:
        """``updateHeader``: the zoomed span, or a hint that the chart can be zoomed."""
        if self._view == self._full:
            found = self._timeline
            return "" if found is None or not found.lifers else "Drag across the chart to zoom in"
        start, end = date.fromordinal(self._view.start), date.fromordinal(self._view.end)
        return f"Showing {_day_text(start)} \u2013 {_day_text(end)}"

    def _day_at(self, fraction: float) -> int:
        """``dayAt``: the day at a fraction of the plot's width, inside the view."""
        view = self._view
        day = view.start + math.floor(fraction * view.days)
        return max(view.start, min(view.end, day))

    @Slot(float, float)
    def zoomTo(self, start: float, end: float) -> None:
        """A drag across the plot, as fractions of its width."""
        self._view = zoom(self._full, self._day_at(min(start, end)),
                          self._day_at(max(start, end)))  # fmt: skip
        self.viewChanged.emit()
        self._show_periods()

    @Slot()
    def resetZoom(self) -> None:
        if self._view != self._full:
            self._view = self._full
            self.viewChanged.emit()
            self._show_periods()

    @Slot("QVariantMap", result="QVariantMap")
    def chart(self, size: dict[str, Any]) -> dict[str, Any]:
        """What to draw at this size: ``width`` and ``height`` of the plot, ``gridline`` (the
        pixels per gridline, Scythebill's 40), ``dayLabel``, ``monthLabel`` and ``yearLabel``
        (the widths of ``SAMPLE_DAY``'s labels) and ``labelGap``. Days are given from the
        view's start, so x = width * day / days."""
        found = self._timeline
        view = self._view
        width = max(1.0, float(size.get("width", 1)))
        height = max(1.0, float(size.get("height", 1)))
        gridline = max(1.0, float(size.get("gridline", 40)))
        drawn: dict[str, Any] = {"days": view.days, "line": [], "milestones": [], "bars": [],
                                 "skyline": [], "ticks": [], "end": None, "selected": None,
                                 "axis": [0, 1, 1], "barAxis": None}  # fmt: skip
        pixels_per_day = width / view.days
        widths = {TickUnit.DAY: float(size.get("dayLabel", 30)),
                  TickUnit.MONTH: float(size.get("monthLabel", 50)),
                  TickUnit.YEAR: float(size.get("yearLabel", 28))}  # fmt: skip
        spacing = tick_spacing(pixels_per_day, widths, float(size.get("labelGap", 16)))
        drawn["ticks"] = [[tick_center(spacing, tick) - view.start, tick_label(spacing.unit, tick)]
                          for tick in ticks(spacing, date.fromordinal(view.start),
                                            date.fromordinal(view.end))]  # fmt: skip
        if found is None or not found.lifers:
            return drawn
        axis = life_list_axis(found, view, int(height // gridline))
        drawn["axis"] = [axis.low, axis.high, axis.step]
        drawn["line"] = [[day - view.start, count] for day, count in life_list_steps(found, view)]
        drawn["milestones"] = [[m.lifer.day.toordinal() - view.start, m.number]
                               for m in found.milestones()
                               if view.start <= m.lifer.day.toordinal() <= view.end]  # fmt: skip
        latest = found.latest_day
        if latest is not None and latest.toordinal() <= view.end:
            drawn["end"] = [latest.toordinal() + 1 - view.start, found.life_list_total]
        periods = self._periods()
        bars = bar_axis(periods, view, int(height * BAR_SHARE // gridline))
        if bars is not None:
            drawn["barAxis"] = [bars.high, bars.step]
            if is_skyline(periods, pixels_per_day):
                columns = skyline(periods, view, int(width))
                drawn["skyline"] = [[column, p.count, p.lifers] for column, p in columns]
            else:
                drawn["bars"] = [[p.first_day.toordinal() - view.start,
                                  p.last_day.toordinal() + 1 - view.start, p.count, p.lifers,
                                  p == self._chosen]
                                 for p in periods if view.overlaps(p)]  # fmt: skip
        chosen = self._chosen
        if chosen is not None:
            first, last = chosen.first_day.toordinal(), chosen.last_day.toordinal()
            middle = (first + last + 1) / 2
            if view.start <= middle <= view.end + 1:
                drawn["selected"] = {"middle": middle - view.start,
                                     "start": first - view.start, "end": last + 1 - view.start,
                                     "count": chosen.count, "lifers": chosen.lifers}  # fmt: skip
        return drawn

    def _period_at(self, fraction: float, slop: float) -> Period | None:
        """``periodAt``: the biggest year or day in the pointer's pixel column (``slop``: a
        pixel and a few, as fractions of the width), or else within a few pixels of it."""
        if not 0 <= fraction <= 1:
            return None
        periods = self._periods()
        pixel = slop / 4
        found = biggest_between(periods, self._day_at(fraction),
                                self._day_at(fraction + pixel) - 1)  # fmt: skip
        if found is None:
            found = biggest_between(periods, self._day_at(fraction - slop),
                                    self._day_at(fraction + slop + pixel) - 1)  # fmt: skip
        return found

    @Slot(float, float, int, result=str)
    def pointText(self, fraction: float, slop: float, milestone: int) -> str:
        """``getToolTipText``: the day (or month, zoomed out past three years), the milestone
        pointed at, the life list, the year or day there, and the latest lifers."""
        found = self._timeline
        if found is None or not found.lifers or not 0 <= fraction <= 1:
            return ""
        day = date.fromordinal(self._day_at(fraction))
        full_date = self._view.days - 1 < 3 * DAYS_PER_YEAR
        lines = [_day_text(day) if full_date else f"{_MONTHS[day.month - 1]} {day.year}"]
        if 0 < milestone <= len(found.lifers):
            lifer = found.lifers[milestone - 1]
            lines.append(f"Species #{milestone:,}: "
                         f"{self._names.get(lifer.species_id, lifer.species_id)}, "
                         f"{_day_text(lifer.day)}")  # fmt: skip
        lines.append(f"Life list: {found.life_list_on(day):,}")
        period = self._period_at(fraction, slop)
        if period is not None:
            lines.append(f"{_period_text(period)}: {period.count:,} species, "
                         f"{period.lifers:,} new")  # fmt: skip
        latest = latest_lifers(found, day)
        if latest:
            lines.append("")
            lines.append("Latest lifers:")
            lines += [f"{self._names.get(lifer.species_id, lifer.species_id)}, "
                      f"{_day_text(lifer.day)}" for lifer in latest]  # fmt: skip
        return "\n".join(lines)

    @Slot(float, float, int)
    def clickAt(self, fraction: float, slop: float, milestone: int) -> None:
        """A click without a drag: the milestone's day (switching to days), or the year or
        day under the pointer."""
        found = self._timeline
        if found is None:
            return
        if 0 < milestone <= len(found.lifers):
            self._choose_day(found.lifers[milestone - 1].day)
            return
        period = self._period_at(fraction, slop)
        if period is not None:
            self._choose(period)

    def _choose_day(self, day: date) -> None:
        """``selectMilestone``: the day a species was seen, in the days list; failing that
        (seen over a date range), the year or day around it."""
        found = self._timeline
        assert found is not None
        for period in found.days:
            if period.first_day == day:
                if self._mode != "DAYS":
                    self._mode = "DAYS"
                    self._show_periods()
                self._choose(period)
                return
        for period in self._periods():
            if period.first_day <= day <= period.last_day:
                self._choose(period)
                return

    def _choose(self, period: Period) -> None:
        if period in self._shown:
            self.select(self._shown.index(period))

    # ------------------------------------------------------------ the list

    @Property(str, notify=selectionChanged)
    def mode(self) -> str:
        return self._mode

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode in ("YEARS", "DAYS") and mode != self._mode:
            self._mode = mode
            self._chosen = None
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
            self._shown_browser_for = None
            self._show_periods()

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Property(int, notify=selectionChanged)
    def selected(self) -> int:
        return -1 if self._chosen is None else self._shown.index(self._chosen)

    @Property(str, notify=selectionChanged)
    def selectedLabel(self) -> str:
        return "" if self._chosen is None else _period_text(self._chosen)

    @Slot(int)
    def select(self, index: int) -> None:
        if not 0 <= index < len(self._shown) or self._shown[index] is None:
            return
        self._chosen = self._shown[index]
        self._show_browser()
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

    # ------------------------------------------------------------ the species browser

    _shown_browser_for: Period | None = None

    def _period_sightings(self) -> list[tuple[QSighting, str]]:
        """``showSelectedPeriod``: the chosen period's sightings; with "Lifers only", only
        the sightings that put a species on the life list."""
        found, period = self._timeline, self._chosen
        if found is None or period is None:
            return []
        within = [(s, species) for s, species in self._sightings
                  if in_period(period, s.start_date, s.end_date)]  # fmt: skip
        if self._lifers_only:
            within = [
                (s, species)
                for s, species in within
                if is_lifer_sighting(found, period, species, s.start_date, s.end_date)
            ]
        return within

    def _show_browser(self) -> None:
        """The chosen period's species (lifers first), visits and trips."""
        period = self._chosen
        if period is self._shown_browser_for and period is not None:
            return  # a re-sort or a zoom: nothing to reload
        self._shown_browser_for = period
        found = self._timeline
        sightings = self._period_sightings()
        counts: dict[str, int] = {}
        for _sighting, species in sightings:
            counts[species] = counts.get(species, 0) + 1
        rows = []
        if found is not None and period is not None:
            for species in period.species:
                if species not in counts:
                    continue
                day = found.life_list_days.get(species)
                lifer = day is not None and period.first_day <= day <= period.last_day
                rows.append({"name": self._names.get(species, species), "lifer": lifer,
                             "sightings": counts[species], "id": species})  # fmt: skip
        rows.sort(key=lambda row: not row["lifer"])
        self._period_species = [str(row.pop("id")) for row in rows]
        self.period_species_model.replace_all(rows)
        self._species_index = -1
        self.species_sightings_model.replace_all([])
        self._show_visits(sightings)
        self._show_trips()
        self.browserChanged.emit()

    def _show_visits(self, sightings: list[tuple[QSighting, str]]) -> None:
        """The visits (place, date and start time) of the period's sightings, newest first,
        with their species."""
        species: dict[tuple[str, str, str], set[str]] = {}
        dated: dict[tuple[str, str, str], QSighting] = {}
        for sighting, taxon in sightings:
            key = visit_key(sighting)
            if key is not None:
                species.setdefault(key, set()).add(taxon)
                dated.setdefault(key, sighting)
        keys = sorted(species, key=lambda key: (dated[key].recency, key[2]), reverse=True)
        self.visits_model.replace_all([
            {"date": sighting_row(dated[key], self._place_names)["date"], "start": key[2],
             "place": self._place_names.get(key[0], ""), "species": len(species[key]),
             "placeId": key[0], "dateRaw": key[1]}
            for key in keys
        ])  # fmt: skip

    def _show_trips(self) -> None:
        """The trips within the period (and within its place, for a day), as Scythebill's
        browser lists them."""
        period, context = self._chosen, self.shown_context
        if period is None or context is None:
            self.trips_model.replace_all([])
            return
        query_list = context.query_list
        within: set[str] | None = None
        if period.place is not None:
            within = {xml_id for xml_id in query_list.places
                      if self._contains(period.place, xml_id, query_list.parent)}  # fmt: skip
        rows = []
        for trip in sorted(query_list.trips.values(), key=lambda t: first_possible_day(t.start)):
            if within is not None and trip.location_xml_id not in within:
                continue
            if not (in_period(period, trip.start, trip.start)
                    and in_period(period, trip.end, trip.end)):  # fmt: skip
                continue
            start, end = trip.start, trip.end
            dates = _partial_text(start)
            if end != start:
                dates += f" \u2013 {_partial_text(end)}"
            rows.append({"name": trip.name or "Trip", "dates": dates, "xmlId": trip.xml_id})
        self.trips_model.replace_all(rows)

    @staticmethod
    def _contains(ancestor: str, xml_id: str, parents: Mapping[str, str | None]) -> bool:
        current: str | None = xml_id
        while current is not None:
            if current == ancestor:
                return True
            current = parents.get(current)
        return False

    @Property(QObject, constant=True)
    def periodSpecies(self) -> DictListModel:
        return self.period_species_model

    @Property(int, notify=browserChanged)
    def speciesIndex(self) -> int:
        return self._species_index

    @Slot(int)
    def selectSpecies(self, index: int) -> None:
        """A species' sightings in the chosen period, newest first."""
        if not 0 <= index < len(self._period_species):
            return
        self._species_index = index
        chosen = self._period_species[index]
        found = sorted((s for s, species in self._period_sightings() if species == chosen),
                       key=lambda s: s.recency, reverse=True)  # fmt: skip
        self.species_sightings_model.replace_all(
            [sighting_row(s, self._place_names) for s in found]
        )
        self.browserChanged.emit()

    @Property(QObject, constant=True)
    def speciesSightings(self) -> DictListModel:
        return self.species_sightings_model

    @Property(QObject, constant=True)
    def visits(self) -> DictListModel:
        return self.visits_model

    @Property(QObject, constant=True)
    def trips(self) -> DictListModel:
        return self.trips_model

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
