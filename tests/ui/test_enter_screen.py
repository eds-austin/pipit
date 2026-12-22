"""Enter Sightings driven only by the keyboard, in the real window (offscreen).

The M3 acceptance test: a two-location day (41 species, one sp., one new place) entered
without the mouse, saved with Ctrl+Enter as two visits, undone with one Ctrl+Z; and an
unsaved session that survives closing the app.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until

from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
EBIRD = Path(__file__).parents[1] / "fixtures" / "ebird"
NEW_LIST = Path(__file__).parents[1] / "fixtures" / "bsxm" / "new_list.scythebill.bsxm"

SPECIES = [
    "mallard 12", "gadwall a3 b2", "american wigeon", "northern shoveler a6",
    "bufflehead b4", "ruddy duck", "pied-billed grebe", "eared grebe a2",
    "double-crested cormorant", "brown pelican b7", "great blue heron a1 b1", "great egret",
    "snowy egret", "turkey vulture", "osprey b1", "red-tailed hawk", "red-shouldered hawk",
    "american kestrel", "american coot a40", "killdeer", "black-necked stilt",
    "american avocet ~30", "willet", "marbled godwit", "long-billed curlew",
    "least sandpiper", "western sandpiper", "ring-billed gull", "california gull",
    "western gull b9", "forster's tern", "rock pigeon", "mourning dove",
    "anna's hummingbird a2 b3", "belted kingfisher", "black phoebe", "american crow",
    "common raven", "bushtit b8", "california towhee", "western grebe/clark's grebe b2",
]  # fmt: skip


#: The running app, a ``pipit.ui.assembly.Ui``: the window and every backend, by the names
#: QML knows them by. Untyped here, as tests reach into the backends freely.
type Running = Any


def _start(list_path: Path, pack_path: Path, backups: Path) -> Running:
    """The app as ``pipit.app`` starts it (``pipit.ui.assembly``), sandboxed, on this list."""
    from pipit.ui.assembly import AppOptions, build, load

    backends = build(AppOptions.sandboxed(pack_path=pack_path, backups_root=backups,
                                          today=date(2026, 11, 24)))  # fmt: skip
    assert backends.app.open_path(list_path)
    running = load(backends, version="test", maximized=False, size=(1600, 1000))
    running.window.requestActivate()
    wait_until(running.window.isActive)
    return running


def _stop(running: Running) -> None:
    running.close()
    assert not running.errors, "\n".join(running.errors)


@pytest.fixture
def list_path(pack: Any, tmp_path: Path) -> Path:
    path = tmp_path / "day.pipit"
    import_bsxm(NEW_LIST, path, pack.base_taxonomy_id, pack.base_taxon_ids())
    return path


@pytest.fixture
def running(qapp: object, list_path: Path, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    started = _start(list_path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


# ------------------------------------------------------------------ keyboard helpers

_SPECIAL = {" ": "Key_Space", "/": "Key_Slash", "'": "Key_Apostrophe", "~": "Key_AsciiTilde",
            "-": "Key_Minus", ".": "Key_Period", "+": "Key_Plus", ",": "Key_Comma",
            ";": "Key_Semicolon"}  # fmt: skip


def key(window: Any, name: str, modifiers: Any = None, text: str = "") -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QGuiApplication, QKeyEvent

    code = getattr(Qt.Key, name)
    mods = modifiers or Qt.KeyboardModifier.NoModifier
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QGuiApplication.sendEvent(window, QKeyEvent(kind, code, mods, text))
    QGuiApplication.processEvents()


def type_text(window: Any, text: str) -> None:
    for character in text:
        if character in _SPECIAL:
            key(window, _SPECIAL[character], text=character)
        elif character.isdigit():
            key(window, f"Key_{character}", text=character)
        else:
            key(window, f"Key_{character.upper()}", text=character)


def ctrl(window: Any, name: str) -> None:
    from PySide6.QtCore import Qt

    key(window, name, Qt.KeyboardModifier.ControlModifier)


def alt(window: Any, name: str) -> None:
    from PySide6.QtCore import Qt

    key(window, name, Qt.KeyboardModifier.AltModifier)


def focused(running: Running) -> str:
    item = running.window.activeFocusItem()
    while item is not None and not item.objectName():
        item = item.parentItem()
    return "" if item is None else item.objectName()


def wait_focus(running: Running, name: str) -> None:
    try:
        wait_until(lambda: focused(running) == name, timeout=5)
    except AssertionError:
        raise AssertionError(f"expected focus on {name}, got {focused(running)!r}") from None


def fake_ebird(running: Running, csv: bytes | None = None) -> list[str]:
    """eBird turned on, answering hotspot lists from tests/fixtures/ebird/hotspots.csv (or
    ``csv``) with no network; returns the URLs asked for."""
    from pipit.ebird.api import EBirdApi
    from pipit.ui.backend.hotspot_lookup import HotspotLookup

    body = csv if csv is not None else (EBIRD / "hotspots.csv").read_bytes()
    asked: list[str] = []

    def transport(url: str, _headers: dict[str, str]) -> bytes:
        asked.append(url)
        return body

    running.app.hotspots = HotspotLookup(
        running.app._dispatcher, lambda: True,
        make_api=lambda: EBirdApi("key", transport=transport), run=lambda _name, fn: fn(),
    )  # fmt: skip
    return asked


def database_rows(
    running: Running, sql: str, params: tuple[Any, ...] = ()
) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = running.app.database.connection.execute(sql, params).fetchall()
    return rows


# ------------------------------------------------------------------ the test


def test_two_location_day_by_keyboard_only(running: Running) -> None:  # noqa: PLR0915

    window = running.window
    ctrl(window, "Key_2")
    wait_until(lambda: running.shell.property("currentKey") == "enter")
    wait_focus(running, "dateField")

    ctrl(window, "Key_A")
    type_text(window, "2026-11-20")
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")
    assert running.entry.property("dateText") == "2026-11-20"

    # Location A: a built-in county not yet in the list; choosing it goes on to the species
    # field, and Alt+V to its visit details: traveling, with effort. Traveling needs a start
    # time, so T goes to Start, and the time makes it Traveling.
    type_text(window, "alameda")
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    alt(window, "Key_V")
    wait_focus(running, "protocolField_A")
    type_text(window, "t")
    wait_focus(running, "startTimeField_A")
    type_text(window, "0730")
    for field, value in (("durationField_A", "90"), ("distanceField_A", "3.2"),
                         ("partyField_A", "2")):  # fmt: skip
        key(window, "Key_Tab")
        wait_focus(running, field)
        type_text(window, value)
    key(window, "Key_Tab")
    wait_focus(running, "completeBox_A")
    key(window, "Key_Space")
    key(window, "Key_Tab")
    wait_focus(running, "commentsField_A")
    type_text(window, "lake loop")
    key(window, "Key_Tab")
    wait_focus(running, "speciesField")

    # Location B: a new place inside California, incidental.
    alt(window, "Key_2")
    wait_focus(running, "placeField_B")
    type_text(window, "lake merritt")
    ctrl(window, "Key_Return")
    type_text(window, "california")
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    alt(window, "Key_V")
    wait_focus(running, "protocolField_B")
    type_text(window, "i")

    ctrl(window, "Key_J")
    wait_focus(running, "speciesField")
    for text in SPECIES:
        before = len(running.entry.session.rows)
        type_text(window, text)
        try:
            # Suggestions, or (a code or whole name then Space: "mallard 12") the species
            # already recorded and its count being typed
            wait_until(lambda before=before: running.entry.matches.rowCount() > 0
                       or len(running.entry.session.rows) > before, timeout=5)  # fmt: skip
        except AssertionError:
            raise AssertionError(
                f"no suggestions for {text!r}; focus {focused(running)!r}, "
                f"rows so far {len(running.entry.session.rows)}"
            ) from None
        key(window, "Key_Return")
    session = running.entry.session
    assert len(session.rows) == len(SPECIES)
    assert any("/" in row.taxon_id for row in session.rows)
    slot_a, slot_b = session.slots
    assert slot_a.location.code == "US-CA-001" and slot_a.start_time.hour == 7
    assert slot_a.duration_minutes == 90 and slot_a.party_size == 2 and slot_a.complete
    assert slot_b.location.kind.value == "new" and slot_b.location.name == "lake merritt"

    # Adjust one count in the list (Down from the species field lands on the species just
    # entered): type, Enter.
    key(window, "Key_Down")
    wait_focus(running, "entryList")
    active = running.entry.property("activeSlot")
    type_text(window, "5")
    key(window, "Key_Return")
    wait_focus(running, "entryList")
    sp_row = session.rows[-1]
    assert "/" in sp_row.taxon_id and str(sp_row.seen[active].count) == "5"
    # Some AviList species are lumps stored as a Clements sp., so count by storage.
    taxa = running.app.entry_taxa
    sp_sightings = sum(
        len(row.seen) for row in session.rows
        if taxa.stored(row.taxon_id).taxon.type.value == "sp"
    )  # fmt: skip

    expected = sum(len(row.seen) for row in session.rows)
    ctrl(window, "Key_Return")
    wait_until(lambda: running.entry.session is not None and not running.entry.session.rows)
    visits = database_rows(
        running,
        "SELECT location_xml_id, observation_type, start_time, duration_minutes, party_size, "
        "complete FROM visits",
    )
    assert sorted(visits) == sorted([
        ("_scyco_US-CA-001", "traveling", "07:30", 90, 2, 1),
        ("lakmer", "incidental", "", None, None, 0),
    ])  # fmt: skip
    assert database_rows(running, "SELECT count(*) FROM sightings")[0][0] == expected
    sp_count = database_rows(running, "SELECT count(*) FROM sightings WHERE kind = 'sp'")[0][0]
    assert sp_count == sp_sightings
    place = database_rows(running, "SELECT l.name, p.name FROM locations l JOIN locations p "
                                   "ON p.id = l.parent_id WHERE l.xml_id = 'lakmer'")  # fmt: skip
    assert place == [("lake merritt", "California")]

    # One Ctrl+Z takes back the whole day.
    key(window, "Key_Escape")
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, "SELECT count(*) FROM sightings")[0][0] == 0)
    assert database_rows(running, "SELECT count(*) FROM visits")[0][0] == 0
    assert not database_rows(running, "SELECT 1 FROM locations WHERE xml_id = 'lakmer'")


def test_typing_an_unknown_location_asks_what_it_is_inside(running: Running) -> None:
    """A name that matches no location ends the suggestions with "Add … as a new location";
    choosing it asks for the location it is inside, which may be a built-in county not yet
    in the list. Saving creates the county, then the new location inside it."""
    window = running.window
    ctrl(window, "Key_2")
    wait_until(lambda: running.shell.property("currentKey") == "enter")
    wait_focus(running, "dateField")
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")

    entry = running.entry
    type_text(window, "lake chabot")
    wait_until(lambda: entry.places_model.rowCount() > 0)
    last = entry.places_model.rowCount() - 1
    assert entry.newPlaceNameAt(last) == "lake chabot"
    assert all(entry.newPlaceNameAt(row) == "" for row in range(last))
    for _ in range(last):
        key(window, "Key_Down")
    key(window, "Key_Return")

    # Still in the location field, now asking what "lake chabot" is inside: no offer to add
    # the parent as a new location too.
    wait_focus(running, "placeField_A")
    field = window.activeFocusItem()
    while field.objectName() != "placeField_A":
        field = field.parentItem()
    assert "lake chabot" in field.property("placeholderText")
    type_text(window, "alameda")
    wait_until(lambda: entry.places_model.rowCount() > 0)
    assert entry.newPlaceNameAt(entry.places_model.rowCount() - 1) == ""
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    location = entry.session.slots[0].location
    assert location.kind.value == "new" and location.name == "lake chabot"
    assert location.label == "lake chabot · Alameda, California, United States (new)"
    assert location.inside is not None and location.inside.code == "US-CA-001"
    assert "Alameda" in location.label

    type_text(window, "mallard 3")
    wait_until(lambda: entry.matches.rowCount() > 0 or entry.session.rows)
    key(window, "Key_Return")
    wait_until(lambda: len(entry.session.rows) == 1)
    ctrl(window, "Key_Return")
    wait_until(lambda: entry.session is not None and not entry.session.rows)
    assert database_rows(
        running,
        "SELECT l.name, p.name, p.ebird_code FROM locations l "
        "JOIN locations p ON p.id = l.parent_id WHERE l.xml_id = 'lakcha'",
    ) == [("lake chabot", "Alameda", "US-CA-001")]
    assert database_rows(running, "SELECT location_xml_id, count FROM sightings") == [
        ("lakcha", "3")
    ]


def test_a_trip_by_keyboard_only(running: Running) -> None:  # noqa: PLR0915
    """Alt+T makes the entry a trip: start and end dates, one location, the suggested name
    (typed over with Alt+V), a start time, notes and birds; Ctrl+Enter saves the trip with undated
    sightings on it, and one Ctrl+Z takes it back."""
    window = running.window
    entry = running.entry
    ctrl(window, "Key_2")
    wait_until(lambda: running.shell.property("currentKey") == "enter")
    wait_focus(running, "dateField")
    ctrl(window, "Key_A")
    type_text(window, "2026-07-01")
    alt(window, "Key_T")
    wait_focus(running, "endDateField")
    assert entry.property("isTrip")
    assert entry.property("dateText") == "2026-07-01"
    type_text(window, "2026-07-08")
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")
    type_text(window, "california")
    wait_until(lambda: entry.places_model.rowCount() > 0)
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    assert entry.property("tripName") == "California, 7/2026"
    assert entry.property("tripNameSuggested")

    alt(window, "Key_V")
    wait_focus(running, "tripNameField")
    type_text(window, "summer coast")
    key(window, "Key_Tab")
    wait_focus(running, "tripStartField")
    type_text(window, "0645")
    key(window, "Key_Tab")
    wait_focus(running, "tripNotesField")
    type_text(window, "hot")
    key(window, "Key_Tab")
    wait_focus(running, "speciesField")
    assert entry.property("tripName") == "summer coast"
    assert entry.property("tripNotes") == "hot"
    assert entry.property("tripStartTime") == "06:45"
    alt(window, "Key_2")  # a trip has one location
    assert entry.property("slotCount") == 1

    for text in ("mallard 3", "gadwall"):
        before = len(entry.session.rows)
        type_text(window, text)
        wait_until(lambda before=before: entry.matches.rowCount() > 0
                   or len(entry.session.rows) > before)  # fmt: skip
        key(window, "Key_Return")
    wait_until(lambda: len(entry.session.rows) == 2)
    ctrl(window, "Key_Return")
    wait_until(lambda: entry.session is not None and not entry.session.rows)
    assert not entry.property("isTrip")  # the next entry is a day
    trips = database_rows(
        running,
        "SELECT xml_id, location_xml_id, start_date, end_date, start_time, name, notes FROM trips",
    )
    assert len(trips) == 1
    trip_id, location, start, end, start_time, name, notes = trips[0]
    assert (start, end, start_time, name, notes) == (
        "2026-07-01",
        "2026-07-08",
        "06:45",
        "summer coast",
        "hot",
    )
    assert database_rows(
        running, "SELECT DISTINCT location_xml_id, date, time, trip_xml_id FROM sightings"
    ) == [(location, None, None, trip_id)]
    assert database_rows(running, "SELECT count(*) FROM sightings")[0][0] == 2
    assert database_rows(running, "SELECT count(*) FROM visits")[0][0] == 0

    key(window, "Key_Escape")
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, "SELECT count(*) FROM trips")[0][0] == 0)
    assert database_rows(running, "SELECT count(*) FROM sightings")[0][0] == 0


def test_unsaved_session_survives_closing(
    qapp: object, list_path: Path, built_pack: Path, tmp_path: Path
) -> None:
    first = _start(list_path, built_pack, tmp_path / "backups")
    ctrl(first.window, "Key_2")
    ctrl(first.window, "Key_J")
    wait_focus(first, "speciesField")
    type_text(first.window, "mallard 3")
    key(first.window, "Key_Return")
    end = time.monotonic() + 2  # the draft is written half a second after the change
    from PySide6.QtCore import QCoreApplication

    while time.monotonic() < end and (first.app.load_draft() or "").count("taxon_id") == 0:
        QCoreApplication.processEvents()
        time.sleep(0.02)
    _stop(first)

    second = _start(list_path, built_pack, tmp_path / "backups")
    session = second.entry.session
    assert session is not None and len(session.rows) == 1
    assert str(session.rows[0].seen["A"].count) == "3"
    _stop(second)


def test_checklist_first_entry(running: Running) -> None:  # noqa: PLR0915
    """The workflow: Ctrl+2 opens a blank entry with the date focused; Tab to the location;
    choosing it fills the list with its checklist and goes to the species field, where
    Space records a code ("mall"); Down into the list, Space ticks and unticks, Enter opens
    the species' details; the entry survives switching screens until it's saved or
    discarded; a location and date already recorded aren't loaded, and saving adds to them."""
    from PySide6.QtCore import Qt

    window = running.window
    entry = running.entry
    ctrl(window, "Key_2")
    wait_until(lambda: running.shell.property("currentKey") == "enter")
    wait_focus(running, "dateField")
    assert entry.property("dateText") == "2026-11-24"  # today (the test's)
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")
    type_text(window, "alameda")
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    assert entry.list_model.rowCount() > 100  # the checklist, before anything is entered
    assert not any(row["ticked"] for row in entry.list_model.rows())
    assert not any("RARITY" in row["badges"] or "ESCAPED" in row["badges"]
                   for row in entry.list_model.rows())  # fmt: skip

    # Space records a four-letter code, and only that: "black " keeps typing
    type_text(window, "mall")
    wait_until(lambda: entry.property("spaceRecords"))
    key(window, "Key_Space", text=" ")
    wait_until(lambda: len(entry.session.rows) == 1)
    session = entry.session
    assert entry.taxa_name(session.rows[0].taxon_id) == "Mallard"
    assert "A" in session.rows[0].seen
    wait_focus(running, "speciesField")
    type_text(window, "black ")
    assert len(entry.session.rows) == 1
    key(window, "Key_Escape")
    key(window, "Key_Escape")

    # Down into the list (on Mallard); Down again and Space ticks, Space again unticks
    key(window, "Key_Down")
    wait_focus(running, "entryList")
    key(window, "Key_Down")
    key(window, "Key_Space", text=" ")
    wait_until(lambda: sum(1 for row in entry.list_model.rows() if row["ticked"]) == 2)
    key(window, "Key_Space", text=" ")
    wait_until(lambda: sum(1 for row in entry.list_model.rows() if row["ticked"]) == 1)
    key(window, "Key_Space", text=" ")
    wait_until(lambda: sum(1 for row in entry.list_model.rows() if row["ticked"]) == 2)
    assert entry.tally_model.rowCount() == 2

    # Enter: the details, with the count focused; heard only by Alt+H in the list
    key(window, "Key_Return")
    wait_focus(running, "detailsCount")
    ctrl(window, "Key_A")
    type_text(window, "7")
    key(window, "Key_Return")
    wait_focus(running, "entryList")
    key(window, "Key_H", Qt.KeyboardModifier.AltModifier)
    ticked = [row for row in entry.session.rows if row.seen]
    second = next(row for row in ticked if entry.taxa_name(row.taxon_id) != "Mallard")
    assert str(second.seen["A"].count) == "7" and second.seen["A"].heard_only

    # Switching screens keeps the entry in progress
    ctrl(window, "Key_1")
    wait_until(lambda: running.shell.property("currentKey") == "home")
    ctrl(window, "Key_2")
    wait_focus(running, "dateField")
    assert len(entry.session.rows) == 2

    # Save; the next entry is blank. The same location and date aren't loaded: a note says
    # they're recorded, and saving adds to them.
    ctrl(window, "Key_Return")
    wait_until(lambda: not entry.session.rows)
    saved = database_rows(running, "SELECT count(*) FROM sightings")[0][0]
    assert saved == 2
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")
    type_text(window, "alameda")
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    assert not entry.session.rows
    assert any("already recorded" in problem for problem in entry.property("problems"))
    type_text(window, "amro")
    wait_until(lambda: entry.property("spaceRecords"))
    key(window, "Key_Space", text=" ")
    wait_until(lambda: len(entry.session.rows) == 1)
    ctrl(window, "Key_Return")
    wait_until(lambda: not entry.session.rows)
    assert database_rows(running, "SELECT count(*) FROM sightings")[0][0] == 3
    assert database_rows(running, "SELECT count(*) FROM visits")[0][0] <= 1

    # Discard (Ctrl+Shift+D, then Enter) throws the entry away
    type_text(window, "y")
    key(window, "Key_Tab")
    type_text(window, "alameda")
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    type_text(window, "mall")
    key(window, "Key_Return")
    wait_until(lambda: len(entry.session.rows) == 1)
    key(window, "Key_D", Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    wait_focus(running, "confirmDiscard")
    key(window, "Key_Return")
    wait_until(lambda: not entry.session.rows)
    assert entry.session.slots[0].location is None
    assert entry.property("dateText") == "2026-11-24"
    assert database_rows(running, "SELECT count(*) FROM sightings")[0][0] == 3


def test_picking_a_subspecies(running: Running) -> None:
    """Ctrl+Shift+S in the list opens the details with the Subspecies box open; choosing
    one moves the bird (with its count) to that subspecies, and a domestic form makes it
    domestic."""
    from PySide6.QtCore import Qt

    window = running.window
    entry = running.entry
    shift_ctrl = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    ctrl(window, "Key_2")
    wait_focus(running, "dateField")
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")
    type_text(window, "alameda")
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    type_text(window, "mallard")
    key(window, "Key_Return")
    wait_until(lambda: len(entry.session.rows) == 1)
    key(window, "Key_Escape")
    key(window, "Key_Down")
    wait_focus(running, "entryList")
    row = entry.session.rows[0]
    assert entry.taxa_name(row.taxon_id) == "Mallard"
    assert entry.session.set_count(0, "A", "3")

    # In AviList: (Unspecified), f. domestica (Domestic type), A.p.platyrhynchos,
    # A.p.conboschas. Down twice.
    key(window, "Key_S", shift_ctrl)
    wait_focus(running, "detailsSubspecies")
    key(window, "Key_Down")
    key(window, "Key_Down")
    key(window, "Key_Return")
    wait_until(lambda: [r.taxon_id for r in entry.session.rows] == ["sspAnasplapla"])
    sighting = entry.session.rows[0].seen["A"]
    assert str(sighting.count) == "3" and sighting.status == "none"

    # Up to the domestic form: the status follows
    key(window, "Key_Escape")
    wait_focus(running, "entryList")
    key(window, "Key_S", shift_ctrl)
    wait_focus(running, "detailsSubspecies")
    key(window, "Key_Up")
    key(window, "Key_Return")
    wait_until(lambda: [r.taxon_id for r in entry.session.rows] == ["sspAnasplaf."])
    assert entry.session.rows[0].seen["A"].status == "domestic"
    key(window, "Key_Escape")
    wait_focus(running, "entryList")


def test_a_new_location_can_be_an_ebird_hotspot(running: Running) -> None:
    """With eBird on, a new location's name is looked up among the hotspots of what it is
    inside: picking the match gives it the hotspot's name, coordinates and ID, inside the
    hotspot's county (made on saving). Esc keeps a new location as typed."""
    window = running.window
    entry = running.entry
    asked = fake_ebird(running)
    ctrl(window, "Key_2")
    wait_focus(running, "dateField")
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")
    type_text(window, "lake merritt")
    ctrl(window, "Key_Return")  # add it as a new location; then what it is inside
    type_text(window, "california")
    wait_until(lambda: entry.places_model.rowCount() > 0)
    key(window, "Key_Return")
    wait_focus(running, "hotspotList")
    assert asked == ["https://api.ebird.org/v2/ref/hotspot/US-CA?fmt=csv"]
    assert [m["name"] for m in entry.property("hotspotMatches")] == ["Lake Merritt (Lakeside Park)"]
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    location = entry.session.slots[0].location
    assert (location.name, location.latitude, location.longitude, location.hotspot) == (
        "Lake Merritt (Lakeside Park)", "37.81", "-122.25", "L124"
    )  # fmt: skip
    assert location.inside is not None and location.inside.code == "US-CA-001"

    type_text(window, "mallard 3")
    wait_until(lambda: entry.matches.rowCount() > 0 or entry.session.rows)
    key(window, "Key_Return")
    wait_until(lambda: len(entry.session.rows) == 1)
    ctrl(window, "Key_Return")
    wait_until(lambda: entry.session is not None and not entry.session.rows)
    assert database_rows(
        running,
        "SELECT l.name, p.name, l.latitude, l.longitude, l.ebird_hotspot_id FROM locations l "
        "JOIN locations p ON p.id = l.parent_id WHERE l.ebird_hotspot_id IS NOT NULL",
    ) == [("Lake Merritt (Lakeside Park)", "Alameda", "37.8100000", "-122.2500000", "L124")]

    # Esc keeps the name as typed; the region isn't asked for again (an hour's cache).
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")
    type_text(window, "merritt")
    ctrl(window, "Key_Return")
    type_text(window, "california")
    wait_until(lambda: entry.places_model.rowCount() > 0)
    key(window, "Key_Return")
    wait_focus(running, "hotspotList")
    key(window, "Key_Escape")
    wait_focus(running, "speciesField")
    location = entry.session.slots[0].location
    assert (location.name, location.hotspot) == ("merritt", None)
    assert location.inside is None  # still inside California
    assert len(asked) == 1


def test_checklist_type_menu_follows_the_start_time(running: Running) -> None:  # noqa: PLR0915
    """The checklist type is a menu: Historical and Incidental until there is a start time,
    then every type. The first start time brings Traveling; a Stationary visit saved makes
    Stationary the next visit's type."""
    from PySide6.QtCore import Qt
    from test_special_screen import _find_item

    window = running.window
    entry = running.entry

    def choices() -> list[str]:
        ids = [choice["id"] for choice in entry.slots_model.rows()[0]["protocolChoices"]]
        menu = _find_item(window.contentItem(), "protocolField_A")
        assert menu is not None and menu.property("count") == len(ids)  # what the menu shows
        return ids

    def protocol() -> str:
        return str(entry.slots_model.rows()[0]["protocol"])

    def a_visit(start: str) -> None:
        key(window, "Key_Tab")
        wait_focus(running, "placeField_A")
        type_text(window, "alameda")
        key(window, "Key_Return")
        wait_focus(running, "speciesField")
        alt(window, "Key_V")
        wait_focus(running, "protocolField_A")
        assert choices() == ["incidental", "historical"]
        assert protocol() == "historical"
        key(window, "Key_Tab")
        wait_focus(running, "startTimeField_A")
        type_text(window, start)
        key(window, "Key_Tab")
        wait_until(lambda: len(choices()) == 10)

    ctrl(window, "Key_2")
    wait_focus(running, "dateField")
    a_visit("0700")
    assert protocol() == "traveling"

    # Back on the menu: Space opens it, Down and Enter pick Stationary (after Traveling).
    key(window, "Key_Tab", Qt.KeyboardModifier.ShiftModifier)
    key(window, "Key_Tab", Qt.KeyboardModifier.ShiftModifier)
    wait_focus(running, "protocolField_A")
    key(window, "Key_Space")
    key(window, "Key_Down")
    key(window, "Key_Return")
    wait_until(lambda: protocol() == "stationary")
    # A letter works too.
    type_text(window, "t")
    wait_until(lambda: protocol() == "traveling")
    type_text(window, "s")
    wait_until(lambda: protocol() == "stationary")
    assert entry.setField("A", "duration", "60")
    assert entry.setField("A", "party", "1")
    ctrl(window, "Key_J")
    wait_focus(running, "speciesField")
    type_text(window, "mallard 3")
    wait_until(lambda: entry.matches.rowCount() > 0 or entry.session.rows)
    key(window, "Key_Return")
    wait_until(lambda: len(entry.session.rows) == 1)
    ctrl(window, "Key_Return")
    wait_until(lambda: entry.session is not None and not entry.session.rows)
    assert running.app.settings.entry_timed_protocol == "stationary"

    # The next visit's start time brings Stationary.
    a_visit("0900")
    assert protocol() == "stationary"


@pytest.mark.parametrize(("typed", "notice"), [
    ("xyzzy/mallard", "No species matches “xyzzy”"),
    ("xyzzy+mallard", "No species matches “xyzzy”"),
    ("mallard/xyzzy", "No species matches “xyzzy”"),
    ("mallard/xyzzy/gadwall", "No species matches “xyzzy”"),
    ("xyzzy/mallard 3", "No species matches “xyzzy”"),
    ("/mallard", "Type a species on each side of “/”"),
    ("mallard++gadwall", "Type a species on each side of “+”"),
])  # fmt: skip
def test_a_sp_or_hybrid_needs_every_part(running: Running, typed: str, notice: str) -> None:
    """A part that is empty or matches no species is named in place of the suggestions, and
    nothing is recorded, by Enter or Space, until it is put right (#103)."""
    window, entry = running.window, running.entry
    ctrl(window, "Key_2")
    wait_until(lambda: running.shell.property("currentKey") == "enter")
    wait_focus(running, "dateField")
    ctrl(window, "Key_J")
    wait_focus(running, "speciesField")
    field = window.activeFocusItem()
    while field.objectName() != "speciesField":
        field = field.parentItem()

    type_text(window, typed)
    assert entry.matches.rowCount() == 0
    assert field.property("open") and field.property("notice") == notice
    key(window, "Key_Return")
    key(window, "Key_Space", text=" ")
    assert not entry.session.rows
    assert field.property("text").strip() == typed  # still there to put right

    # Enter says it again after Esc has closed the line.
    key(window, "Key_Escape")
    wait_until(lambda: not field.property("open"))
    key(window, "Key_Return")
    wait_until(lambda: field.property("open"))
    assert not entry.session.rows

    # Esc again clears the field, and Enter in the empty field says nothing.
    key(window, "Key_Escape")
    key(window, "Key_Escape")
    assert field.property("text") == ""
    key(window, "Key_Return")
    assert not field.property("open")

    type_text(window, "mallard/gadwall")
    assert field.property("notice") == ""
    key(window, "Key_Return")
    (row,) = entry.session.rows
    assert set(entry.taxa_name(row.taxon_id).split("/")) == {"Mallard", "Gadwall"}
