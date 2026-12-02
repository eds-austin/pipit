"""Runs export jobs (``pipit.output.export_jobs``) on worker threads, one of each kind at a
time: the busy flags QML disables its buttons by, one place that turns a failure into a
message, and the result handed back on the GUI thread."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from pipit.output.export_jobs import EXPORT_FAILURES, FAILURES, ExportJob, ExportKind, Outcome
from pipit.ui.backend.dispatch import Dispatcher, run_in_thread

log = logging.getLogger(__name__)

#: Called on the GUI thread once a job is done: its outcome, or None if it failed.
Done = Callable[[Outcome | None], object]


class ExportRunner(QObject):
    busyChanged = Signal()

    def __init__(self, message: Callable[[str], object]) -> None:
        super().__init__()
        self._message = message
        self._dispatcher = Dispatcher()
        self._busy: set[ExportKind] = set()
        self._last: dict[ExportKind, Path] = {}

    def busy(self, kind: ExportKind) -> bool:
        return kind in self._busy

    def last(self, kind: ExportKind) -> Path | None:
        """The file the last successful ``kind`` wrote (tests)."""
        return self._last.get(kind)

    def start(self, kind: ExportKind, job: ExportJob, done: Done | None = None) -> bool:
        """Run ``job`` on a worker thread (False: one of this kind is still running)."""
        if kind in self._busy:
            return False
        self._busy.add(kind)
        self.busyChanged.emit()
        run_in_thread(str(kind), lambda: self._run(kind, job, done))
        return True

    def _run(self, kind: ExportKind, job: ExportJob, done: Done | None) -> None:
        """On the worker thread."""
        try:
            outcome = job.run()
        except EXPORT_FAILURES as error:
            log.warning("%s failed: %s", kind, error)
            failed = f"{FAILURES[kind]}: {error}"
            self._dispatcher.post(lambda: self._finish(kind, None, failed, done))
            return
        self._dispatcher.post(lambda: self._finish(kind, outcome, outcome.message, done))

    def _finish(self, kind: ExportKind, outcome: Outcome | None, message: str,
                done: Done | None) -> None:  # fmt: skip
        self._busy.discard(kind)
        if outcome is not None and outcome.path is not None:
            self._last[kind] = outcome.path
        self.busyChanged.emit()
        if done is not None:
            done(outcome)
        self._message(message)
