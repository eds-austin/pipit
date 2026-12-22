"""The import's steps in order (``ImportDriver``), on a stand-in ``ImportRun`` that reports
what's asked of it, answered by scripted ``Questions``: the date and duplicate branches, and
cancelling at each question."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, cast

import pytest

from pipit.domain.partial_date import PartialDate
from pipit.domain.report import Location
from pipit.imports.driver import ImportCancelled, ImportDriver
from pipit.imports.freeform import Unresolved
from pipit.imports.session import (
    ImportOutcome,
    ImportRun,
    NewDates,
    ObserverDuplicates,
)
from pipit.imports.taxa import TbdTaxon
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

JAN, FEB = PartialDate.of(2024, 1, 1), PartialDate.of(2024, 2, 1)
OUTCOME = ImportOutcome([], [], [], 0, 0)
DUCK = TbdTaxon("Duck", None, None)
MOTEL = Unresolved("motel", "Motel", "Motel", None)


@dataclass
class Source:
    mass_export: bool = False
    filters_dates: bool = True


@dataclass
class FakeRun:
    """An ``ImportRun`` that records the steps taken; ``duplicates`` and ``first`` decide
    the duplicate branch, ``after`` what ``after_locations`` gives."""

    source: Source = field(default_factory=Source)
    new_dates: NewDates = field(default_factory=lambda: NewDates(2, [FEB]))
    names: dict[str, TbdTaxon] = field(default_factory=dict)
    needs_observers: bool = False
    duplicates: int = 0
    asks: bool = True
    first: ObserverDuplicates = field(default_factory=lambda: ObserverDuplicates("plain"))
    after: str = "observers"
    imports: list[object] = field(default_factory=lambda: [object(), object()])
    unplaced: list[Unresolved] = field(default_factory=list)
    steps: list[Any] = field(default_factory=list)

    def check(self) -> None:
        self.steps.append("check")

    def dates(self) -> NewDates:
        return self.new_dates

    def only_dates(self, dates: list[PartialDate]) -> None:
        self.steps.append(("only_dates", dates))

    def read_places_and_taxa(self) -> dict[str, TbdTaxon]:
        return self.names

    def resolve(self, chosen: dict[str, SightingTaxon]) -> None:
        self.steps.append(("resolve", chosen))

    def place_unplaced(self, chosen: dict[str, Location]) -> None:
        self.steps.append(("place_unplaced", chosen))

    def read_sightings(self) -> int:
        self.steps.append("read_sightings")
        return self.duplicates

    def choose_observers(self, ids: list[str]) -> None:
        self.steps.append(("observers", ids))

    def observer_duplicates(self, count: int) -> ObserverDuplicates:
        return self.first

    def asks_about_duplicates(self, count: int) -> bool:
        return self.asks and count > 0

    def after_locations(self, separate: bool) -> str:
        return self.after

    def finish(self, duplicates: str = "importAll", *, by_location: bool = False) -> ImportOutcome:
        self.steps.append(("finish", duplicates, by_location))
        return OUTCOME


class Script:
    """``Questions`` with set answers; ``cancel_at`` names the question to cancel at.
    ``asked``: the questions asked, in order."""

    def __init__(self, cancel_at: str | None = None, **answers: Any) -> None:
        self.cancel_at = cancel_at
        self.answers = answers
        self.asked: list[str] = []

    def _answer(self, question: str, default: Any = None) -> Any:
        self.asked.append(question)
        if question == self.cancel_at:
            raise ImportCancelled
        return self.answers.get(question, default)

    def only_new_dates(self, dates: NewDates) -> bool:
        return bool(self._answer("only_new_dates", True))

    def all_dates_known(self, in_file: int) -> None:
        self._answer("all_dates_known")

    def names(self, names: dict[str, TbdTaxon]) -> dict[str, SightingTaxon]:
        return cast(dict[str, SightingTaxon], self._answer("names", {}))

    def places(self, unplaced: list[Unresolved]) -> dict[str, Location]:
        return cast(dict[str, Location], self._answer("places", {}))

    def observers(self) -> list[str]:
        return cast(list[str], self._answer("observers", ["me"]))

    def duplicates(self, duplicates: int, total: int) -> str:
        return cast(str, self._answer("duplicates", "drop"))

    def separate_locations(self, share: str) -> bool:
        return bool(self._answer("separate_locations", True))

    def observers_differ(self) -> str:
        return cast(str, self._answer("observers_differ", "mergeObservers"))


def drive(run: FakeRun, script: Script) -> tuple[ImportDriver, ImportOutcome | None]:
    driver = ImportDriver(cast(ImportRun, run), script)
    return driver, driver.drive()


# ---------------------------------------------------------------- dates


def test_a_file_that_is_not_a_mass_export_is_not_asked_about_dates() -> None:
    run, script = FakeRun(), Script()
    driver, outcome = drive(run, script)
    assert (outcome, script.asked, driver.dates) == (OUTCOME, [], None)
    assert run.steps == ["check", "read_sightings", ("finish", "importAll", False)]


@pytest.mark.parametrize(("only_new", "narrowed"), [(True, True), (False, False)])
def test_some_new_dates_asks_whether_to_import_only_those(only_new: bool, narrowed: bool) -> None:
    run = FakeRun(Source(mass_export=True))
    script = Script(only_new_dates=only_new)
    driver, _ = drive(run, script)
    assert script.asked == ["only_new_dates"]
    assert driver.dates == run.new_dates
    assert (("only_dates", [FEB]) in run.steps) is narrowed


def test_a_format_that_cannot_narrow_the_dates_is_not_asked() -> None:
    run, script = FakeRun(Source(mass_export=True, filters_dates=False)), Script()
    driver, _ = drive(run, script)
    assert script.asked == []
    assert driver.dates == run.new_dates  # still read, for whoever wants them


def test_every_date_new_is_not_asked() -> None:
    run, script = FakeRun(Source(mass_export=True), NewDates(2, [JAN, FEB])), Script()
    drive(run, script)
    assert script.asked == []


def test_no_new_date_asks_whether_to_import_anyway() -> None:
    run, script = FakeRun(Source(mass_export=True), NewDates(2, [])), Script()
    _, outcome = drive(run, script)
    assert (outcome, script.asked) == (OUTCOME, ["all_dates_known"])


# ---------------------------------------------------------------- names and observers


def test_names_it_could_not_place_are_resolved_with_the_answer() -> None:
    chosen = {"duck": cast(SightingTaxon, "the duck")}
    run, script = FakeRun(names={"duck": DUCK}), Script(names=chosen)
    drive(run, script)
    assert ("resolve", chosen) in run.steps


def test_without_names_to_place_nothing_is_asked_or_resolved() -> None:
    run, script = FakeRun(), Script()
    drive(run, script)
    assert script.asked == []
    assert not any(step[0] == "resolve" for step in run.steps if isinstance(step, tuple))


def test_a_list_with_observers_asks_who_saw_them() -> None:
    run, script = FakeRun(needs_observers=True), Script(observers=["ab", "cd"])
    drive(run, script)
    assert ("observers", ["ab", "cd"]) in run.steps


def test_unplaced_locations_are_asked_about_after_the_names_and_before_the_sightings() -> None:
    chosen = {"motel": Location("loc1", "Motel", None)}
    run = FakeRun(names={"duck": DUCK}, unplaced=[MOTEL])
    script = Script(places=chosen)
    drive(run, script)
    assert script.asked == ["names", "places"]
    assert run.steps[1:4] == [("resolve", {}), ("place_unplaced", chosen), "read_sightings"]


# ---------------------------------------------------------------- duplicates


def test_the_plain_question_is_asked_when_enough_are_duplicates() -> None:
    run, script = FakeRun(duplicates=2), Script(duplicates="overwrite")
    driver, _ = drive(run, script)
    assert script.asked == ["duplicates"]
    assert (driver.duplicates, driver.duplicates_step) == (2, "plain")
    assert run.steps[-1] == ("finish", "overwrite", False)


def test_the_plain_question_is_not_asked_for_a_few_duplicates() -> None:
    run, script = FakeRun(duplicates=1, asks=False), Script()
    driver, _ = drive(run, script)
    assert script.asked == []
    assert driver.duplicates_step == "plain"
    assert run.steps[-1] == ("finish", "importAll", False)


def test_no_duplicates_with_observers_imports_all() -> None:
    run, script = FakeRun(first=ObserverDuplicates("none")), Script()
    driver, _ = drive(run, script)
    assert (script.asked, driver.duplicates_step) == ([], "none")
    assert run.steps[-1] == ("finish", "importAll", False)


def test_other_observers_at_the_same_places_asks_only_about_observers() -> None:
    run = FakeRun(first=ObserverDuplicates("observers"))
    script = Script(observers_differ="preferExisting")
    drive(run, script)
    assert script.asked == ["observers_differ"]
    assert run.steps[-1] == ("finish", "preferExisting", False)


@pytest.mark.parametrize(
    ("separate", "after", "asked", "finish"),
    [
        (True, "observers", ["separate_locations", "observers_differ"],
         ("finish", "mergeObservers", True)),
        (False, "observers", ["separate_locations", "observers_differ"],
         ("finish", "mergeObservers", False)),
        (True, "dropByLocation", ["separate_locations"], ("finish", "dropByLocation", False)),
        (True, "none", ["separate_locations"], ("finish", "importAll", False)),
    ],
)  # fmt: skip
def test_duplicates_at_other_places_ask_whether_to_keep_them_apart(
    separate: bool, after: str, asked: list[str], finish: tuple[str, str, bool]
) -> None:
    run = FakeRun(first=ObserverDuplicates("observers", "many"), after=after)
    script = Script(separate_locations=separate)
    driver, _ = drive(run, script)
    assert script.asked == asked
    assert driver.duplicates_step == after
    assert run.steps[-1] == finish


# ---------------------------------------------------------------- cancelling


@pytest.mark.parametrize(
    ("question", "run"),
    [
        ("only_new_dates", FakeRun(Source(mass_export=True))),
        ("all_dates_known", FakeRun(Source(mass_export=True), NewDates(2, []))),
        ("names", FakeRun(names={"duck": DUCK})),
        ("places", FakeRun(unplaced=[MOTEL])),
        ("observers", FakeRun(needs_observers=True)),
        ("duplicates", FakeRun(duplicates=2)),
        ("separate_locations", FakeRun(first=ObserverDuplicates("observers", "many"))),
        ("observers_differ", FakeRun(first=ObserverDuplicates("observers"))),
    ],
)
def test_cancelling_at_any_question_stops_before_finishing(question: str, run: FakeRun) -> None:
    script = Script(cancel_at=question)
    _, outcome = drive(run, script)
    assert outcome is None
    assert script.asked[-1] == question
    assert not any(isinstance(step, tuple) and step[0] == "finish" for step in run.steps)
