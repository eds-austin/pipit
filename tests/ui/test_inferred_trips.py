"""Working out inferred trips in the background: only while they're shown, again after each
change, and never keeping a result the list has changed under."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until

from pipit.config.settings import AppSettings, SettingsStore
from pipit.domain.locations import predefined_locations
from pipit.inference.settings import set_hidden
from pipit.storage.lists import import_bsxm
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.inferred_trips import InferredTrips

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
INFERENCE = Path(__file__).parents[1] / "fixtures" / "bsxm" / "inference.bsxm"
NEWEST = "~inferred-2019-12-09"
#: Kept for the session, as in test_hotspot_lookup.py.
_KEPT: list[Any] = []


class Held:
    """The inferred trips of an open list, each run held until ``finish``."""

    def __init__(self, app: AppController) -> None:
        self.app = app
        self.waiting: list[Callable[[], object]] = []
        self.inferred = InferredTrips(app, run=lambda _name, work: self.waiting.append(work))
        self.changes = 0
        self.inferred.changed.connect(self._count)

    def _count(self) -> None:
        self.changes += 1

    def finish(self) -> None:
        """Run the one waiting, and let its result arrive."""
        arrived = self.inferred.runs + 1
        self.waiting.pop(0)()
        wait_until(lambda: self.inferred.runs == arrived)

    def ids(self) -> list[str]:
        return [trip.id for trip in self.inferred.trips]

    def hide_newest(self) -> None:
        days = self.inferred.trips[0].days
        assert self.app.edits.apply("Hide", lambda c: set_hidden(c, days, hidden=True))


@pytest.fixture
def held(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Held]:
    path = tmp_path / "inferred.pipit"
    import_bsxm(INFERENCE, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    app = AppController(SettingsStore(AppSettings(distance_unit="km"), lambda _: None),
                        pack_path=built_pack, backups_root=tmp_path / "backups",
                        load_in_background=False)  # fmt: skip
    found = Held(app)
    _KEPT.append(found)
    assert app.open_path(path)
    yield found
    app.close_list()


def test_worked_out_once_shown_and_again_after_a_change(held: Held) -> None:
    assert held.waiting == [] and not held.inferred.current
    held.inferred.set_active("trips", True)
    assert len(held.waiting) == 1 and held.inferred.working_out
    held.finish()
    assert held.ids()[0] == NEWEST and held.inferred.current and not held.inferred.working_out

    # Hidden: the old ones stay until the new ones are ready, but aren't current.
    held.hide_newest()
    assert held.ids()[0] == NEWEST and not held.inferred.current
    held.finish()
    assert NEWEST not in held.ids() and held.inferred.current
    assert [hidden.trip.id for hidden in held.inferred.hidden] == [NEWEST]

    # Leaving and coming back works nothing out again; a change while away waits for that.
    held.inferred.set_active("trips", False)
    held.inferred.set_active("trips", True)
    assert held.waiting == []
    held.inferred.set_active("trips", False)
    held.app.undo()
    assert held.waiting == []
    held.inferred.set_active("trips", True)
    held.finish()
    assert held.ids()[0] == NEWEST and held.inferred.hidden == ()


def test_a_change_during_a_run_throws_its_result_away(held: Held) -> None:
    held.inferred.set_active("trips", True)
    held.finish()
    held.hide_newest()
    changes = held.changes
    first = held.waiting[0]
    held.app.undo()  # while it runs
    assert held.waiting == [first]  # one at a time
    held.finish()
    assert held.changes == changes and not held.inferred.current
    held.finish()
    assert held.ids()[0] == NEWEST and held.inferred.current


def test_another_list_starts_with_none(held: Held) -> None:
    held.inferred.set_active("trips", True)
    held.finish()
    held.app.close_list()
    assert held.ids() == [] and held.waiting == []


def test_the_distance_unit_changes_the_default_distance(held: Held) -> None:
    held.inferred.set_active("trips", True)
    held.finish()
    held.app.update_settings(distance_unit="mi")
    assert not held.inferred.current
    held.finish()  # without being asked
    assert held.inferred.current
    held.app.update_settings(ebird_online=not held.app.settings.ebird_online)
    assert held.waiting == []


def test_a_failed_run_says_so_and_is_not_repeated(held: Held, tmp_path: Path) -> None:
    messages: list[str] = []
    held.app.message.connect(messages.append)
    held.inferred.set_active("trips", True)
    work = held.waiting.pop()
    (tmp_path / "inferred.pipit").rename(tmp_path / "away.pipit")
    held.waiting.append(work)
    held.finish()
    assert held.ids() == [] and held.waiting == []
    assert messages == ["Couldn't work out trips from your sightings"]


def test_taken_trips_go_at_once(held: Held) -> None:
    held.inferred.set_active("trips", True)
    held.finish()
    taken = held.inferred.trips[0]
    assert held.inferred.find(taken.id) is taken
    held.inferred.leave_out([taken])
    assert held.inferred.find(taken.id) is None and NEWEST not in held.ids()
    assert taken.start == date(2019, 12, 9)


def test_two_screens_showing_them(held: Held) -> None:
    """The one shown next can ask for them before the last one lets go."""
    held.inferred.set_active("trips", True)
    held.finish()
    held.inferred.set_active("locations", True)
    held.inferred.set_active("trips", False)
    held.hide_newest()
    held.finish()
    assert held.inferred.current
    held.inferred.set_active("locations", False)
    held.app.undo()
    assert held.waiting == []
