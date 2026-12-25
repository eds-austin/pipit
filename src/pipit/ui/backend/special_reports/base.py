"""What every report on the Special screen shares: the steps of a run, and what a report
needs from the app (the context, checklists, location names, the maps' geography), the
query being edited (the ``QueryDraft`` the Reports screen shares) and, for the reports that
save or export, the Reports backend.

A report runs only when ``SpecialBackend`` (the runner) says so: when it's the one shown and
it's stale. ``run`` does the shared steps: no data pack → nothing; the report's own ``check``
→ its reason in ``error``; ``count`` (by default the Reports query, counted by ``compute``)
refused → the refusal in ``error``; then ``show`` with the result, or None.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, Signal

from pipit.domain.locations import predefined_locations
from pipit.maps.geography import MapGeography
from pipit.output.names import PlaceNames
from pipit.query.checklists import Checklists
from pipit.query.draft import QueryDraft
from pipit.query.engine import EngineContext
from pipit.query.session import QueryRun, Refused
from pipit.special.lifers_map import MapCodes, multi_region_halves
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.reports_backend import ReportsBackend
from pipit_taxonomy.taxa.model import TaxonType


class SpecialReport(QObject):
    """A report. Its own results notify on a signal it declares (Qt ties a property's notify
    signal to the class that declares both), conventionally ``updated``; ``error`` notifies
    on ``changed``, emitted after every run."""

    changed = Signal()

    #: Its key on the Special screen ("family", "ticks", ...).
    key = ""
    #: What its query is called in the log.
    label = ""
    #: Counts the Reports screen's query, so changing it makes this stale.
    uses_query = True

    def __init__(self, app: AppController, reports: ReportsBackend, draft: QueryDraft,
                 schedule: Callable[[], None], parent: QObject | None = None) -> None:  # fmt: skip
        super().__init__(parent)
        self._app = app
        #: Only for what ticks and years save and export through it (its export runner, file
        #: names, ``saveTicks``, ``compareAt``); the query itself is ``_draft``.
        self._reports = reports
        self._draft = draft
        self._schedule = schedule
        self.stale = True
        self._error = ""
        #: The context of the last run (None without a data pack), for the names shown.
        self.shown_context: EngineContext | None = None
        self._codes: tuple[Checklists, MapCodes] | None = None

    # ------------------------------------------------------------ what a report needs

    def context(self) -> EngineContext | None:
        """The birds, or the list's own taxonomy being browsed, at species level (None
        without a data pack: every report here needs its checklists or location names)."""
        if self._app.pack is None:
            return None
        return self._app.browse_context(TaxonType.SPECIES)

    def context_at(self, context: EngineContext, depth: TaxonType) -> EngineContext:
        """``context``'s taxonomy at another depth (the lifers map of families)."""
        session = self._app.list_session
        assert session is not None  # there's a context
        return session.context(context.taxonomy, depth, extended=context.extended)

    def checklists(self) -> Checklists:
        session = self._app.list_session
        found = None if session is None else session.checklists()
        assert found is not None  # there's a pack whenever there's a context
        return found

    def place_names(self) -> PlaceNames:
        session = self._app.list_session
        found = None if session is None else session.place_names()
        assert found is not None  # there's a pack whenever there's a context
        return found

    @property
    def geography(self) -> MapGeography | None:
        return self._app.map_geography

    def map_codes(self, checklists: Checklists) -> MapCodes:
        """The maps' region codes, with Russia's and Indonesia's halves as the list has them
        (the lifers and range maps; needs a pack with a map)."""
        if self._codes is None or self._codes[0] is not checklists:
            pack = self._app.pack
            geography = self.geography
            assert pack is not None and geography is not None  # there's a pack
            halves = multi_region_halves(checklists, predefined_locations(pack))
            self._codes = (checklists, MapCodes(geography.tiers(), halves))
        return self._codes[1]

    def run_query(self, context: EngineContext, compute: Callable[[QueryRun], Any]) -> Any:
        """The Reports screen's query counted by ``compute``, or ``Refused``."""
        session = self._app.list_session
        assert session is not None  # there's a context
        return session.run(context, self._draft.to_json(), compute, self.label)

    def invalidate(self) -> None:
        """Count again (now, if this report is shown): one of its own options changed."""
        self.stale = True
        self._schedule()

    def set_shown(self, shown: bool) -> None:
        """Whether this report is the one on screen."""

    # ------------------------------------------------------------ a run

    def run(self) -> None:
        self.stale = False
        self._error = ""
        self.clear()
        context = self.shown_context = self.context()
        found = None
        if context is not None:
            reason = self.check(context)
            if reason is not None:
                self._error = reason
            else:
                found = self.count(context)
                if isinstance(found, Refused):
                    self._error = found.message
                    found = None
        self.show(found)
        self.changed.emit()

    def clear(self) -> None:
        """Forget the last result, before counting again."""

    def check(self, context: EngineContext) -> str | None:
        """Why the report can't run in ``context`` (None: it can)."""
        return None

    def count(self, context: EngineContext) -> Any:
        """The result, or ``Refused``: by default the Reports query counted by ``compute``."""
        return self.run_query(context, self.compute)

    def compute(self, run: QueryRun) -> Any:
        raise NotImplementedError

    def show(self, found: Any) -> None:
        """Show ``found`` (None: nothing to show; ``error`` may say why)."""
        raise NotImplementedError

    # ------------------------------------------------------------ for QML

    def _get_error(self) -> str:
        return self._error

    error = Property(str, _get_error, notify=changed)
