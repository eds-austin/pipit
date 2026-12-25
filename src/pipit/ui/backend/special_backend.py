"""The Special screen's runner: which report is shown, which are stale, and when to count.

The reports are Scythebill's analytical ones, one QObject each in
``pipit.ui.backend.special_reports`` (shown to QML as ``special.family``, ``special.status``,
``special.splits``, ``special.years``, ``special.timeline``, ``special.ticks`` and
``special.lifers``). Each counts the Reports screen's query (checklist status aside) in the
browsed taxonomy. Only the report shown is counted, and only while the screen is shown, after
the query has settled: changing the query makes every report that uses it stale, and any change
to the list makes them all stale.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from pipit.query.draft import QueryDraft
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.reports_backend import ReportsBackend
from pipit.ui.backend.special_reports.base import SpecialReport
from pipit.ui.backend.special_reports.family import FamilyReportBackend
from pipit.ui.backend.special_reports.lifers import LifersReportBackend
from pipit.ui.backend.special_reports.splits import SplitsReportBackend
from pipit.ui.backend.special_reports.status import StatusReportBackend
from pipit.ui.backend.special_reports.ticks import TicksReportBackend
from pipit.ui.backend.special_reports.timeline import TimelineReportBackend
from pipit.ui.backend.special_reports.years import YearsReportBackend
from pipit.ui.map_view import register_types

RUN_DELAY_MS = 150
REPORTS = ("family", "status", "splits", "years", "timeline", "ticks", "lifers")


class SpecialBackend(QObject):
    reportChanged = Signal()

    def __init__(self, app: AppController, reports: ReportsBackend,
                 draft: QueryDraft | None = None) -> None:  # fmt: skip
        """``draft``: the query the reports count (by default the Reports backend's)."""
        super().__init__()
        draft = draft if draft is not None else reports.draft
        register_types()
        self._active = False
        self._current = "family"
        made = (FamilyReportBackend, StatusReportBackend, SplitsReportBackend,
                YearsReportBackend, TimelineReportBackend, TicksReportBackend,
                LifersReportBackend)  # fmt: skip
        self._reports: dict[str, SpecialReport] = {
            kind.key: kind(app, reports, draft, self._schedule, self) for kind in made
        }
        assert tuple(self._reports) == REPORTS
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(RUN_DELAY_MS)
        self._timer.timeout.connect(self.run)
        draft.subscribe(self._query_changed)
        app.listChanged.connect(self._data_changed)
        app.dataChanged.connect(self._data_changed)
        app.taxaReadyChanged.connect(self._data_changed)

    # ------------------------------------------------------------ running

    @Slot()
    def _query_changed(self) -> None:
        for report in self._reports.values():
            if report.uses_query:
                report.stale = True
        self._schedule()

    @Slot()
    def _data_changed(self) -> None:
        for report in self._reports.values():
            report.stale = True
        self._schedule()

    def _schedule(self) -> None:
        if self._active and self._reports[self._current].stale:
            self._timer.start()

    @Slot(bool)
    def setActive(self, active: bool) -> None:
        """Counts only while the screen is shown (the query may change many times on Reports)."""
        self._active = active
        self._reports[self._current].set_shown(active)
        self._schedule()

    @Property(str, notify=reportChanged)
    def report(self) -> str:
        return self._current

    @Slot(str)
    def setReport(self, report: str) -> None:
        if report == self._current or report not in REPORTS:
            return
        self._reports[self._current].set_shown(False)
        self._current = report
        self._reports[report].set_shown(self._active)
        self.reportChanged.emit()
        self._schedule()

    @Slot()
    def run(self) -> None:
        self._reports[self._current].run()

    def run_now(self) -> None:
        """Tests and screenshots: skip the settle delay."""
        self._timer.stop()
        self.run()

    # ------------------------------------------------------------ the reports

    @Property(QObject, constant=True)
    def family(self) -> FamilyReportBackend:
        return self._reports["family"]

    @Property(QObject, constant=True)
    def status(self) -> StatusReportBackend:
        return self._reports["status"]

    @Property(QObject, constant=True)
    def splits(self) -> SplitsReportBackend:
        return self._reports["splits"]

    @Property(QObject, constant=True)
    def years(self) -> YearsReportBackend:
        return self._reports["years"]

    @Property(QObject, constant=True)
    def timeline(self) -> TimelineReportBackend:
        return self._reports["timeline"]

    @Property(QObject, constant=True)
    def ticks(self) -> TicksReportBackend:
        return self._reports["ticks"]

    @Property(QObject, constant=True)
    def lifers(self) -> LifersReportBackend:
        return self._reports["lifers"]
