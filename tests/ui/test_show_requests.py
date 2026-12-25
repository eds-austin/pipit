"""Starting Pipit at a sighting, a visit or a trip (#86): in a new window, and in one already
running, asked by a second ``pipit`` started as another app would start it. Every process here
has its own ``XDG_*`` folders, so none can reach a Pipit in use."""

from __future__ import annotations

import os
import signal
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import Running, ctrl, key, type_text, wait_focus
from test_places_notice import _stored
from test_special_screen import _find_item

from pipit.config import paths
from pipit.domain.locations import predefined_locations
from pipit.list_reader import ListReader
from pipit.show_request import SightingTarget, Target, TripTarget, VisitTarget, listen_in
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
VISITS = Path(__file__).parents[1] / "fixtures" / "bsxm" / "visits_mammals.bsxm"

# Sightings of visits_mammals.bsxm
RUDDY_DUCK = "taxon_id = 'spOxyurjam'"
A_SP = "kind = 'sp' AND taxonomy_id IS NULL"  # Mallard/American Black Duck
LION = "taxon_id = 'spPanleo' AND location_xml_id = 'muiwoo'"

type Start = Callable[..., Running]
type Pipit = Callable[..., subprocess.Popen[str]]


@pytest.fixture(autouse=True)
def own_folders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                tmp_path_factory: pytest.TempPathFactory) -> None:  # fmt: skip
    for name in ("config", "data", "cache"):
        monkeypatch.setenv(f"XDG_{name.upper()}_HOME", str(tmp_path / name))
    # Short, as a socket's path can't pass 107 bytes
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path_factory.mktemp("r")))
    monkeypatch.delenv("XDG_ACTIVATION_TOKEN", raising=False)


@pytest.fixture
def list_path(pack: Any, tmp_path: Path) -> Path:
    path = tmp_path / "visits.pipit"
    import_bsxm(VISITS, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    return path


@pytest.fixture
def start(qapp: object, built_pack: Path, tmp_path: Path) -> Iterator[Start]:
    """A Pipit in this process: ``start(list, target)`` as a new window, listening as the app
    does. Any QML warning fails the test."""
    from pipit.ui.assembly import AppOptions, build, load
    from pipit.ui.backend.show_requests import open_at_start

    started: list[Running] = []

    def run(path: Path, target: Target | None = None, **changes: Any) -> Running:
        options = AppOptions.sandboxed(pack_path=built_pack, backups_root=tmp_path / "backups",
                                       today=date(2026, 11, 24))  # fmt: skip
        options = replace(options, listener=listen_in(paths.running_dir()), **changes)
        backends = build(options)
        after_load = open_at_start(backends.app, backends.requests, path, target)
        running = load(backends, version="test", maximized=False, size=(1600, 1000))
        started.append(running)
        after_load()
        running.window.requestActivate()
        wait_until(running.window.isActive)
        return running

    yield run
    # Free each app here, on the main thread (conftest's _collect_qt_garbage): with a worker still
    # running, or pytest still holding the app through ``run``, a later test's worker thread
    # would free it instead, and crash.
    while started:
        running = started.pop()
        wait_until(lambda r=running: r.app.taxaReady or not r.app.hasList, timeout=60)
        wait_until(lambda r=running: not r.locations.trips.workingOut, timeout=60)
        running.close()
        assert not running.errors, "\n".join(running.errors)


@pytest.fixture
def pipit(built_pack: Path) -> Iterator[Pipit]:
    """Start ``pipit`` in a process of its own."""
    processes: list[subprocess.Popen[str]] = []

    def run(*arguments: str | Path, **environment: str) -> subprocess.Popen[str]:
        process = subprocess.Popen(
            [sys.executable, "-m", "pipit", "--pack", built_pack, *arguments],
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen", **environment},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )  # fmt: skip
        processes.append(process)
        return process

    yield run
    for process in processes:
        process.kill()
        process.communicate()


def sockets() -> set[Path]:
    return set(paths.running_dir().glob("*.sock"))


def uuid_of(running: Running, where: str) -> str:
    found = running.app.database.connection.execute(
        f"SELECT uuid FROM sightings WHERE {where}"
    ).fetchall()
    assert len(found) == 1
    return str(found[0][0])


def finished(process: subprocess.Popen[str]) -> int:
    """Its exit code, once this process's window has answered it."""
    wait_until(lambda: process.poll() is not None, timeout=30)
    return int(process.returncode)


def item(running: Running, name: str) -> Any:
    found = _find_item(running.window.contentItem(), name)
    assert found is not None, name
    return found


def status(running: Running) -> str:
    return str(item(running, "statusMessage").property("text"))


# ------------------------------------------------------------------ a sighting


def test_a_bird_is_shown_selected_on_species(start: Start, list_path: Path) -> None:
    running = start(list_path)
    running.requests.show(list_path, SightingTarget(uuid_of(running, RUDDY_DUCK)))
    assert running.shell.currentKey == "species"
    assert running.species.entry["common"] == "Ruddy Duck"
    assert running.species.sighting["count"] == "12"  # not the Andean Duck listed with it
    wait_focus(running, "sightingList")  # selected, not opened for editing


def test_a_sp_is_shown(start: Start, list_path: Path) -> None:
    running = start(list_path)
    running.requests.show(list_path, SightingTarget(uuid_of(running, A_SP)))
    assert running.species.entry["common"] == "Mallard/American Black Duck"
    assert running.species.sighting["sightingId"] == 14


def test_a_sighting_in_the_lists_own_taxonomy_then_a_bird(start: Start, list_path: Path) -> None:
    """The screen changes to the taxonomy the sighting is in, and back."""
    running = start(list_path)
    running.requests.show(list_path, SightingTarget(uuid_of(running, LION)))
    assert running.app.browseTaxonomy == "test-mammals"
    assert running.species.sighting["sightingId"] == 29
    running.requests.show(list_path, SightingTarget(uuid_of(running, RUDDY_DUCK)))
    assert running.app.browseTaxonomy == "avilist"
    assert running.species.entry["common"] == "Ruddy Duck"


def test_a_filter_that_hides_the_sighting_is_cleared(start: Start, list_path: Path) -> None:
    running = start(list_path)
    ctrl(running.window, "Key_3")
    wait_focus(running, "taxonList")
    type_text(running.window, "egret")
    wait_until(lambda: running.species.filterText == "egret")
    great = "taxon_id = 'spArdeaalb' AND location_xml_id = 'lighth'"
    running.requests.show(list_path, SightingTarget(uuid_of(running, great)))
    assert running.species.filterText == "egret"  # it doesn't hide this one
    running.requests.show(list_path, SightingTarget(uuid_of(running, RUDDY_DUCK)))
    assert running.species.filterText == ""
    assert item(running, "speciesFilter").property("text") == ""
    assert running.species.entry["common"] == "Ruddy Duck"


def test_the_taxonomies_can_still_be_loading(start: Start, list_path: Path) -> None:
    """The app loads them in the background, so at startup the sighting waits for them."""
    running = start(list_path, load_in_background=True)
    running.requests.show(list_path, SightingTarget(uuid_of(running, RUDDY_DUCK)))
    assert running.shell.currentKey == "species"
    assert not running.app.taxaReady
    wait_until(lambda: running.app.taxaReady, timeout=60)
    assert running.species.entry["common"] == "Ruddy Duck"
    wait_focus(running, "sightingList")


def test_a_sighting_species_cannot_show(start: Start, list_path: Path) -> None:
    """One in a taxonomy the list no longer has."""
    running = start(list_path)
    lion = uuid_of(running, LION)
    connection = running.app.database.connection
    connection.execute("PRAGMA foreign_keys = OFF")
    connection.execute("UPDATE sightings SET taxonomy_id = 'gone' WHERE uuid = ?", (lion,))
    running.app.changed()
    running.requests.show(list_path, SightingTarget(lion))
    assert status(running) == "Species can't show that sighting"


# ------------------------------------------------------------------ a visit or a trip


@pytest.mark.parametrize(
    ("target", "place", "row"),
    [(VisitTarget("lakmer", "2026-08-08", "08:00"), "Lake Merritt", ("2026-08-08", "08:00")),
     (VisitTarget("muiwoo", "2026-09-09", None), "Muir Woods", ("2026-09-09", ""))],
    ids=["timed", "untimed"],
)  # fmt: skip
def test_a_visit_is_shown_on_locations(
    start: Start, list_path: Path, target: VisitTarget, place: str, row: tuple[str, str]
) -> None:
    running = start(list_path, target)
    assert running.shell.currentKey == "locations"
    assert running.locations.details["name"].startswith(place)
    wait_focus(running, "visitList")  # the visit under the cursor, not opened in Enter
    index = item(running, "visitList").property("currentIndex")
    shown = running.locations.visits_model.rows()[index]
    assert (shown["dateRaw"], shown["start"]) == row
    assert running.shell.currentKey == "locations"


def test_a_visit_hidden_by_a_filter_or_the_trips_tab(start: Start, list_path: Path) -> None:
    running = start(list_path, VisitTarget("lakmer", "2026-01-01", "08:00"))
    wait_focus(running, "visitList")
    key(running.window, "Key_Right")  # the trips tab
    running.locations.setFilter("yaquina")
    running.requests.show(list_path, VisitTarget("lakmer", "2026-08-08", "17:00"))
    wait_focus(running, "visitList")
    assert running.locations.filterText == ""
    index = item(running, "visitList").property("currentIndex")
    assert running.locations.visits_model.rows()[index]["start"] == "17:00"


def test_a_trip_is_shown_on_trips(start: Start, list_path: Path) -> None:
    running = start(list_path, TripTarget("coast"))
    assert running.shell.currentKey == "trips"
    assert running.trips.trip["name"] == "Coast week"
    wait_focus(running, "tripList")


def test_a_trip_hidden_by_a_filter(start: Start, list_path: Path) -> None:
    running = start(list_path, TripTarget("coast"))
    wait_focus(running, "tripList")
    type_text(running.window, "zz")
    wait_until(lambda: running.trips.filterText == "zz")
    running.requests.show(list_path, TripTarget("coast"))
    assert running.trips.trip["name"] == "Coast week"
    assert item(running, "tripFilter").property("text") == ""


@pytest.mark.parametrize(
    ("target", "message"),
    [(SightingTarget("no-such-id"), "That sighting isn't in visits"),
     (TripTarget("no-such-trip"), "That trip isn't in visits"),
     (VisitTarget("lakmer", "2026-08-08", None), "That visit isn't in visits"),
     (VisitTarget("no-such-place", "2026-08-08", None), "That visit isn't in visits")],
    ids=["sighting", "trip", "visit", "place"],
)  # fmt: skip
def test_an_unknown_target_gives_a_message(
    start: Start, list_path: Path, target: Target, message: str
) -> None:
    running = start(list_path, target)
    assert status(running) == message
    assert running.app.hasList
    assert running.shell.currentKey == "home"


def test_a_visit_without_sightings(start: Start, list_path: Path) -> None:
    """Scythebill can keep a visit's details with no sighting on it. Wingbeat can tie media to
    one, but Locations lists only visits with sightings."""
    running = start(list_path)
    running.app.database.connection.execute(
        "DELETE FROM sightings WHERE location_xml_id = 'bayare' AND time = '08:00'"
    )
    running.app.changed()
    running.requests.show(list_path, VisitTarget("bayare", "2026-01-01", "08:00"))
    assert running.shell.currentKey == "locations"
    assert running.locations.details["xmlId"] == "bayare"
    assert status(running) == "That visit has no sightings, so it isn't listed at its location"


# ------------------------------------------------------------------ a Pipit already running


def test_a_second_start_uses_the_window_with_the_list(
    start: Start, pipit: Pipit, list_path: Path, tmp_path: Path
) -> None:
    """Each kind of target, the list given through a symlink, an unsaved entry kept."""
    running = start(list_path)
    ctrl(running.window, "Key_2")
    ctrl(running.window, "Key_J")
    wait_focus(running, "speciesField")
    type_text(running.window, "mallard 3")
    key(running.window, "Key_Return")
    link = tmp_path / "link.pipit"
    link.symlink_to(list_path)

    assert finished(pipit("--list", link, "--sighting", uuid_of(running, RUDDY_DUCK))) == 0
    assert running.shell.currentKey == "species"
    assert running.species.entry["common"] == "Ruddy Duck"
    assert finished(pipit("--list", list_path, "--trip", "coast")) == 0
    assert running.shell.currentKey == "trips"
    assert running.trips.trip["name"] == "Coast week"
    assert finished(pipit("--list", list_path, "--visit", "lakmer", "2026-08-08", "08:00")) == 0
    wait_focus(running, "visitList")
    assert finished(pipit(list_path, "--visit", "muiwoo", "2026-09-09", "")) == 0
    assert running.locations.details["name"].startswith("Muir Woods")
    assert finished(pipit("--list", list_path, "--sighting", "no-such-id")) == 0
    assert status(running) == "That sighting isn't in visits"

    assert len(running.entry.session.rows) == 1
    ctrl(running.window, "Key_2")
    assert str(running.entry.session.rows[0].seen["A"].count) == "3"


def test_an_unsaved_entry_gets_its_taxonomy_back(start: Start, list_path: Path) -> None:
    """Species changes to the lion's taxonomy, and Enter sightings searches the one browsed: back
    on Enter, the entry goes on with birds."""
    running = start(list_path)
    ctrl(running.window, "Key_2")
    ctrl(running.window, "Key_J")
    wait_focus(running, "speciesField")
    type_text(running.window, "mallard 3")
    key(running.window, "Key_Return")
    running.requests.show(list_path, SightingTarget(uuid_of(running, LION)))
    assert running.species.sighting["sightingId"] == 29
    ctrl(running.window, "Key_2")
    ctrl(running.window, "Key_J")
    wait_focus(running, "speciesField")
    type_text(running.window, "gadwall 2")
    key(running.window, "Key_Return")
    assert [str(row.seen["A"].count) for row in running.entry.session.rows] == ["3", "2"]


def test_two_quick_starts_open_one_window(pipit: Pipit, list_path: Path) -> None:
    """A double click: the first is still starting when the second asks."""
    first = pipit("--list", list_path, "--trip", "coast")
    wait_until(lambda: len(sockets()) == 1, timeout=60)
    second = pipit("--list", list_path, "--trip", "coast")
    assert finished(second) == 0
    assert first.poll() is None
    assert len(sockets()) == 1


def test_an_open_dialog_keeps_the_keys(start: Start, pipit: Pipit, list_path: Path) -> None:
    """Another screen would take the focus from it (#113), so the target waits."""
    running = start(list_path)
    key(running.window, "Key_F1")
    wait_until(lambda: running.requests.dialogOpen)
    assert finished(pipit("--list", list_path, "--trip", "coast")) == 0
    assert running.shell.currentKey == "home"
    assert status(running) == "Close this to see the trip"
    key(running.window, "Key_Escape")
    wait_until(lambda: running.shell.currentKey == "trips")
    wait_focus(running, "tripList")


def test_a_second_start_with_another_list_opens_a_window(
    start: Start, pipit: Pipit, list_path: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other.pipit"
    other.write_bytes(list_path.read_bytes())
    running = start(list_path)
    second = pipit("--list", other, "--trip", "coast")
    wait_until(lambda: len(sockets()) == 2, timeout=60)  # it's up, listening too
    assert second.poll() is None
    assert running.shell.currentKey == "home"  # left alone

    # And now the second one has that list: a third start goes to it.
    assert finished(pipit("--list", other, "--trip", "coast")) == 0


def test_a_start_after_a_crash(pipit: Pipit, list_path: Path) -> None:
    crashed = pipit("--list", list_path)
    wait_until(lambda: len(sockets()) == 1, timeout=60)
    left = sockets()
    crashed.send_signal(signal.SIGKILL)
    crashed.wait()
    assert sockets() == left  # nothing tidied it away

    again = pipit("--list", list_path, "--trip", "coast")
    wait_until(lambda: bool(sockets()) and not sockets() & left, timeout=60)
    assert again.poll() is None  # a window as usual, and only its socket


def test_without_a_target_a_second_start_opens_a_window(
    start: Start, pipit: Pipit, list_path: Path
) -> None:
    start(list_path)
    second = pipit("--list", list_path)
    wait_until(lambda: len(sockets()) == 2, timeout=60)
    assert second.poll() is None


def test_the_window_comes_forward_with_the_launchers_token(
    start: Start, pipit: Pipit, list_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Qt's Wayland plugin takes the token from the environment as the window is activated."""
    running = start(list_path)
    tokens: list[str | None] = []
    monkeypatch.setattr(running.requests, "activate",
                        lambda: tokens.append(os.environ.get("XDG_ACTIVATION_TOKEN")))  # fmt: skip
    trip = ("--list", list_path, "--trip", "coast")
    assert finished(pipit(*trip, XDG_ACTIVATION_TOKEN="from-wingbeat")) == 0
    assert finished(pipit(*trip)) == 0
    assert tokens == ["from-wingbeat", None]
    assert "XDG_ACTIVATION_TOKEN" not in os.environ  # used once


def test_quitting_leaves_nothing_behind(start: Start, list_path: Path) -> None:
    running = start(list_path)
    assert len(sockets()) == 1
    running.requests.close()
    assert not sockets()


def test_a_sandboxed_run_never_listens(built_pack: Path, qapp: object) -> None:
    from pipit.ui.assembly import AppOptions

    assert AppOptions.sandboxed(pack_path=built_pack).listener is None


# ------------------------------------------------------------------ at startup


@pytest.mark.parametrize(
    ("target", "screen", "focused"),
    [(SightingTarget(""), "species", "sightingList"),
     (VisitTarget("lakmer", "2026-08-08", "08:00"), "locations", "visitList"),
     (TripTarget("coast"), "trips", "tripList")],
    ids=["sighting", "visit", "trip"],
)  # fmt: skip
def test_the_app_starts_at_the_target(
    start: Start, list_path: Path, target: Target, screen: str, focused: str
) -> None:
    """As ``pipit.app`` starts it, the taxonomies loading in the background."""
    if isinstance(target, SightingTarget):
        with ListReader(list_path) as reader:
            target = SightingTarget(reader.read().sightings[0].id)
    running = start(list_path, target, load_in_background=True)
    assert running.shell.currentKey == screen
    wait_until(lambda: running.app.taxaReady, timeout=60)
    wait_focus(running, focused)


def test_the_upgrade_notice_comes_first(start: Start, tmp_path: Path) -> None:
    """Opening an older list at startup says what changed; the visit is shown after that."""
    path = tmp_path / "older.pipit"
    _stored(path)
    with closing(sqlite3.connect(path)) as connection:
        place, day, time = connection.execute(
            "SELECT location_xml_id, date, time FROM sightings WHERE date IS NOT NULL"
        ).fetchone()
    running = start(path, VisitTarget(place, day, time))
    wait_until(lambda: running.upgrade.noticeOpen)
    assert running.shell.currentKey == "home"
    wait_focus(running, "upgradeContinue")
    key(running.window, "Key_Return")
    wait_focus(running, "visitList")


# ------------------------------------------------------------------ the command


def test_a_new_pipit_opens_at_the_target(
    start: Start, pipit: Pipit, list_path: Path, tmp_path: Path
) -> None:
    """The command itself, by what it draws: the same as Trips chosen by hand, not Home."""
    shots = {}
    for name, target in {"home": (), "trip": ("--trip", "coast")}.items():
        shots[name] = tmp_path / f"{name}.png"
        process = pipit("--list", list_path, *target, "--size", "1600x900",
                        "--screenshot", shots[name])  # fmt: skip
        _out, errors = process.communicate(timeout=90)
        assert process.returncode == 0, errors
        assert ".qml:" not in errors
    assert shots["home"].read_bytes() != shots["trip"].read_bytes()


@pytest.mark.parametrize("content", [None, b"not a list at all"], ids=["missing", "unreadable"])
def test_a_list_that_cannot_be_opened(
    qapp: object, built_pack: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    content: bytes | None,
) -> None:  # fmt: skip
    """The window opens and its status bar says why, though the list was tried before there was
    a window."""
    from pipit.ui.assembly import AppOptions, build, load
    from pipit.ui.backend.show_requests import open_at_start

    path = tmp_path / "bad.pipit"
    if content is not None:
        path.write_bytes(content)
    backends = build(AppOptions.sandboxed(pack_path=built_pack, backups_root=tmp_path / "b"))
    after_load = open_at_start(backends.app, backends.requests, path, TripTarget("coast"))
    running = load(backends, version="test", maximized=False, size=(1600, 1000))
    after_load()
    assert status(running).startswith("Could not open bad.pipit: ")
    assert not running.app.hasList
    running.close()
    assert not running.errors
