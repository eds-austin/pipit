"""The Special screen's runner and the steps every report shares, with stand-ins for the app,
the Reports query and the list session (no QML)."""

from __future__ import annotations

from typing import Any

import pytest

from pipit.query.draft import QueryDraft
from pipit.query.session import Refused


class _Session:
    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.runs: list[str] = []

    def run(self, context: Any, query_json: str, compute: Any, label: str) -> Any:
        self.runs.append(label)
        return compute(self.answer) if not isinstance(self.answer, Refused) else self.answer


pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Signal  # noqa: E402

from pipit.ui.backend.special_reports.base import SpecialReport  # noqa: E402

# The stand-ins are made once, here, and every QObject made from them is kept until the
# session ends: QML's caches are keyed by where Qt objects live, and a class or object freed
# mid-session can leave a later screen test's object mistaken for it (a flaky "is not a
# function" in another test file).
_KEPT: list[Any] = []


class _App(QObject):
    listChanged = Signal()  # noqa: N815 (Qt's naming)
    dataChanged = Signal()  # noqa: N815 (Qt's naming)
    taxaReadyChanged = Signal()  # noqa: N815 (Qt's naming)

    def __init__(self, pack: object | None, answer: Any) -> None:
        super().__init__()
        self.pack = pack
        self.list_session = _Session(answer)
        self.map_geography = None

    def browse_context(self, depth: Any) -> str:
        return "context"


class _Inferred(QObject):
    tripsChanged = Signal()  # noqa: N815 (Qt's naming)
    workingOutChanged = Signal()  # noqa: N815 (Qt's naming)
    trips = ()
    working_out = False

    def set_active(self, screen: str, active: bool) -> None: ...


class _Reports(QObject):
    exportsChanged = Signal()  # noqa: N815 (Qt's naming)

    def __init__(self) -> None:
        super().__init__()
        self.draft = QueryDraft()
        self.inferred = _Inferred()


class _Probe(SpecialReport):
    key = "probe"
    label = "probe"

    def __init__(self, app: _App, reports: _Reports, reason: str | None) -> None:
        super().__init__(app, reports, reports.draft, self._scheduled)  # type: ignore[arg-type]
        self.reason = reason
        self.shown: list[Any] = []
        self.schedules = 0

    def _scheduled(self) -> None:
        self.schedules += 1

    def check(self, context: Any) -> str | None:
        return self.reason

    def compute(self, run: Any) -> Any:
        return f"{run} once"

    def show(self, found: Any) -> None:
        self.shown.append(found)


def _stand_ins(pack: object | None = object(), answer: Any = "counted") -> tuple[Any, Any]:
    made = _App(pack, answer), _Reports()
    _KEPT.extend(made)
    return made


def _report(app: Any, reports: Any, *, reason: str | None = None) -> Any:
    report = _Probe(app, reports, reason)
    _KEPT.append(report)
    return report


def test_a_run_shows_what_was_counted(qapp: object) -> None:
    app, reports = _stand_ins()
    report = _report(app, reports)
    errors: list[str] = []
    report.changed.connect(lambda: errors.append(report.error))
    report.run()
    assert report.shown == ["counted once"] and errors == [""]
    assert not report.stale and report.shown_context == "context"


def test_without_a_pack_nothing_is_shown(qapp: object) -> None:
    app, reports = _stand_ins(pack=None)
    report = _report(app, reports)
    report.run()
    assert report.shown == [None] and report.error == ""
    assert app.list_session.runs == []


def test_a_reason_not_to_run_is_the_error(qapp: object) -> None:
    app, reports = _stand_ins()
    report = _report(app, reports, reason="Splits and lumps are for the birds")
    report.run()
    assert report.shown == [None] and report.error == "Splits and lumps are for the birds"
    assert app.list_session.runs == []


def test_a_refused_query_is_the_error(qapp: object) -> None:
    app, reports = _stand_ins(answer=Refused("That query can't be counted"))
    report = _report(app, reports)
    report.run()
    assert report.shown == [None] and report.error == "That query can't be counted"


def test_an_error_clears_on_the_next_run(qapp: object) -> None:
    app, reports = _stand_ins(answer=Refused("No"))
    report = _report(app, reports)
    report.run()
    app.list_session.answer = "counted"
    report.run()
    assert report.error == "" and report.shown[-1] == "counted once"


def test_invalidate_marks_it_stale_and_asks_for_a_run(qapp: object) -> None:
    app, reports = _stand_ins()
    report = _report(app, reports)
    report.run()
    report.invalidate()
    assert report.stale and report.schedules == 1


@pytest.fixture
def runner(qapp: object) -> Any:
    from pipit.ui.backend.special_backend import SpecialBackend

    app, reports = _stand_ins()
    special = SpecialBackend(app, reports)
    _KEPT.append(special)
    runs: list[str] = []
    for key in ("family", "status", "splits", "years", "timeline", "ticks", "lifers"):
        report = getattr(special, key)
        report.run = lambda key=key: runs.append(key)
        report.stale = False
    special.runs = runs
    special.stand_ins = (app, reports)
    return special


def test_a_query_change_leaves_checklist_status_alone(runner: Any) -> None:
    _app, reports = runner.stand_ins
    reports.draft.add()
    stale = {key for key in ("family", "status", "splits", "years", "timeline", "ticks",
                             "lifers") if getattr(runner, key).stale}  # fmt: skip
    assert stale == {"family", "splits", "years", "timeline", "ticks", "lifers"}


def test_a_list_change_makes_every_report_stale(runner: Any) -> None:
    app, _reports = runner.stand_ins
    app.dataChanged.emit()
    assert all(getattr(runner, key).stale for key in ("family", "status", "lifers"))


def test_only_the_report_shown_runs(runner: Any) -> None:
    runner.setReport("ticks")
    runner.run_now()
    assert runner.runs == ["ticks"]
    assert runner.report == "ticks"
