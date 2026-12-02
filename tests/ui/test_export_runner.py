"""ExportRunner, with stand-in jobs (no QML): one busy flag per kind, failures turned into
the kind's message, and the outcome handed back on the GUI thread."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until

from pipit.output.export_jobs import ExportKind, Outcome


@dataclass
class _Job:
    """Runs until released; then returns ``outcome`` or raises ``error``."""

    outcome: Outcome = field(default_factory=lambda: Outcome("Done", Path("/tmp/x")))
    error: Exception | None = None
    release: threading.Event = field(default_factory=threading.Event)
    thread: str = ""

    def run(self) -> Outcome:
        self.thread = threading.current_thread().name
        self.release.wait(10)
        if self.error is not None:
            raise self.error
        return self.outcome


@pytest.fixture
def runner(qapp: object) -> Any:
    from pipit.ui.backend.export_runner import ExportRunner

    messages: list[str] = []
    made = ExportRunner(messages.append)
    made.messages = messages  # type: ignore[attr-defined]
    return made


def test_a_busy_kind_refuses_a_second_start_but_others_run(runner: Any) -> None:
    first, second, other = _Job(), _Job(), _Job()
    changes: list[bool] = []
    runner.busyChanged.connect(lambda: changes.append(runner.busy(ExportKind.EBIRD)))
    assert runner.start(ExportKind.EBIRD, first)
    assert runner.busy(ExportKind.EBIRD)
    assert not runner.start(ExportKind.EBIRD, second)
    assert runner.start(ExportKind.CSV, other)
    assert runner.busy(ExportKind.CSV)
    first.release.set()
    other.release.set()
    wait_until(lambda: not runner.busy(ExportKind.EBIRD) and not runner.busy(ExportKind.CSV))
    assert not second.release.is_set() and second.thread == ""  # never ran
    assert first.thread == "ebird" and other.thread == "scythebill-csv"
    assert changes[0] is True and changes[-1] is False


def test_success_records_the_file_and_hands_back_the_outcome(runner: Any) -> None:
    job = _Job(Outcome("Saved wa.csv", Path("/tmp/wa.csv"), payload="made"))
    job.release.set()
    done: list[Any] = []
    runner.start(ExportKind.CSV, job, done.append)
    wait_until(lambda: done)
    assert done == [job.outcome]
    assert runner.last(ExportKind.CSV) == Path("/tmp/wa.csv")
    assert runner.messages == ["Saved wa.csv"]


def test_a_failure_clears_the_flag_and_says_why(runner: Any) -> None:
    job = _Job(error=OSError("disk full"))
    job.release.set()
    done: list[Any] = []
    runner.start(ExportKind.PRINT, job, done.append)
    wait_until(lambda: done)
    assert done == [None]  # done still runs: QML waits for the flag to clear
    assert not runner.busy(ExportKind.PRINT)
    assert runner.last(ExportKind.PRINT) is None
    assert runner.messages == ["Could not print: disk full"]


def test_an_outcome_without_a_file_records_none(runner: Any) -> None:
    job = _Job(Outcome("No sightings to export"))
    job.release.set()
    runner.start(ExportKind.EBIRD, job)
    wait_until(lambda: runner.messages)
    assert runner.last(ExportKind.EBIRD) is None
