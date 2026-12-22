"""An import's steps in order: an ``ImportRun`` from ``check`` to ``finish``, asking the
user's questions through a port (``Questions``). The import dialog answers them with its
screens; the Scythebill oracle test answers them with each case's choices made in advance.
Opening the file, offering world taxonomies, the review and storing are the app's business
and happen around it."""

from __future__ import annotations

from typing import Protocol

from pipit.domain.report import Location
from pipit.imports.freeform import Unresolved
from pipit.imports.session import ImportOutcome, ImportRun, NewDates
from pipit.imports.taxa import TbdTaxon
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon


class ImportCancelled(Exception):  # noqa: N818 (a choice, not an error)
    """Raised from a ``Questions`` answer: the user cancelled, so the import stops."""


class Questions(Protocol):
    """What an import asks, in the order it may ask it. Any answer may raise
    ``ImportCancelled`` instead."""

    def only_new_dates(self, dates: NewDates) -> bool:
        """A mass export with some dates the list has (``dates.new``, of ``dates.in_file``,
        is neither none nor all): import only the new dates?"""

    def all_dates_known(self, in_file: int) -> None:
        """A mass export whose every date the list has: returning imports it anyway."""

    def names(self, names: dict[str, TbdTaxon]) -> dict[str, SightingTaxon]:
        """The names the import couldn't place, by key: each one's species. Those left out
        aren't imported."""

    def places(self, unplaced: list[Unresolved]) -> dict[str, Location]:
        """The unplaced locations, in the file's order: where each is, by key. One of the
        run's places, or a new one (``Places.new_location``) with its parent."""

    def observers(self) -> list[str]:
        """A list with observers and a file without them: who saw these (observers' ids)?"""

    def duplicates(self, duplicates: int, total: int) -> str:
        """Sightings the list already has (``duplicates`` of ``total``): "importAll", "drop"
        or "overwrite"."""

    def separate_locations(self, share: str) -> bool:
        """Some duplicates are at other places (``share``: "all", "aFew", "many", "most" or
        "nearlyAll"): keep sightings at other places apart?"""

    def observers_differ(self) -> str:
        """Duplicates with other observers: "mergeObservers", "preferImport" or
        "preferExisting"."""


class ImportDriver:
    """Runs one import's steps; what it found along the way stays readable afterwards, even
    if a step refused the file."""

    def __init__(self, run: ImportRun, questions: Questions) -> None:
        self.run = run
        self.questions = questions
        #: A mass export's dates, once read.
        self.dates: NewDates | None = None
        #: How many imported sightings the list already has, once they're read.
        self.duplicates: int | None = None
        #: The duplicate step reached: "plain", "none", "dropByLocation" or "observers".
        self.duplicates_step: str | None = None

    def drive(self) -> ImportOutcome | None:
        """The import, ready to review and store, or None if cancelled. A refusal
        (``ImportRefusedError``) propagates."""
        try:
            return self._drive()
        except ImportCancelled:
            return None

    def _drive(self) -> ImportOutcome:
        run = self.run
        run.check()
        if run.source.mass_export:
            self._ask_dates()
        names = run.read_places_and_taxa()
        if names:
            run.resolve(self.questions.names(names))
        if run.unplaced:
            run.place_unplaced(self.questions.places(run.unplaced))
        self.duplicates = run.read_sightings()
        if run.needs_observers:
            run.choose_observers(self.questions.observers())
        choice, by_location = self._ask_duplicates(self.duplicates)
        return run.finish(choice, by_location=by_location)

    def _ask_dates(self) -> None:
        """Only the dates new to the list? (where the format can narrow it), or, if the list
        has every date, import anyway?"""
        run = self.run
        dates = self.dates = run.dates()
        if run.source.filters_dates and 0 < len(dates.new) < dates.in_file:
            if self.questions.only_new_dates(dates):
                run.only_dates(dates.new)
        elif not dates.new:
            self.questions.all_dates_known(dates.in_file)

    def _ask_duplicates(self, duplicates: int) -> tuple[str, bool]:
        """Scythebill's question (``checkDuplicatesWithoutUsers``), or with observers
        ``checkDuplicatesWithUsers``'s: other places (kept apart?), then other observers.
        The answer for ``finish``, and whether places count."""
        run = self.run
        first = run.observer_duplicates(duplicates)
        step = self.duplicates_step = first.step
        if step == "none":
            return "importAll", False
        if step == "plain":
            if not run.asks_about_duplicates(duplicates):
                return "importAll", False
            return self.questions.duplicates(duplicates, len(run.imports)), False
        by_location = False
        if first.locations is not None:
            by_location = self.questions.separate_locations(first.locations)
            step = self.duplicates_step = run.after_locations(by_location)
        if step == "none":
            return "importAll", False
        if step == "dropByLocation":
            return "dropByLocation", False
        return self.questions.observers_differ(), by_location
