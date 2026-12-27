"""The Locations screen driven by the keyboard in the real window (offscreen): filter the
tree, read what was seen, add, delete and merge places, and undo with Ctrl+Z."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import (
    Running,
    _start,
    _stop,
    ctrl,
    database_rows,
    fake_ebird,
    key,
    type_text,
    wait_focus,
)

from pipit.storage import integrity
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
LOCATIONS = Path(__file__).parents[1] / "fixtures" / "bsxm" / "locations.bsxm"
VISITS = LOCATIONS.with_name("visits_mammals.bsxm")


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "places.pipit"
    import_bsxm(LOCATIONS, path, pack.base_taxonomy_id, pack.base_taxon_ids())
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def place(running: Running) -> str:
    return str(running.locations.details.get("name", ""))


def species_ready(running: Running) -> None:
    wait_until(lambda: running.locations.speciesReady)


def filter_to(running: Running, text: str) -> None:
    ctrl(running.window, "Key_F")
    wait_focus(running, "placeFilter")
    type_text(running.window, text)
    key(running.window, "Key_Return")
    wait_focus(running, "placeTree")


def test_browse_and_change_places_by_keyboard(running: Running) -> None:  # noqa: PLR0915
    window = running.window
    locations = running.locations
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")

    # Filter by typing: the first match is chosen, with what was seen there.
    filter_to(running, "lake")
    assert place(running) == "Lake Merritt"
    species_ready(running)
    assert locations.speciesCount == 2  # Mallard and American Black Duck
    assert locations.visits_model.rowCount() == 1

    # Left goes up to the place it is in (its sightings include Lake Merritt's).
    key(window, "Key_Escape")  # nothing to leave in the tree; stays put
    ctrl(window, "Key_F")
    key(window, "Key_Escape")  # clears the filter, back to the tree
    wait_focus(running, "placeTree")
    assert locations.filterText == ""
    key(window, "Key_Left")
    assert place(running) == "Bay Area"
    species_ready(running)
    assert locations.details["sightings"] == 4

    # Enter goes into the species list; Esc comes back.
    key(window, "Key_Return")
    wait_focus(running, "speciesTable")
    key(window, "Key_Escape")
    wait_focus(running, "placeTree")

    # Insert: a new place inside Bay Area.
    key(window, "Key_Insert")
    wait_focus(running, "newPlaceName")
    type_text(window, "Boathouse")
    key(window, "Key_Return")
    wait_until(lambda: place(running) == "Boathouse")
    wait_focus(running, "placeTree")
    assert database_rows(
        running,
        "SELECT p.xml_id FROM locations l JOIN locations p ON p.id = l.parent_id "
        "WHERE l.name = 'Boathouse'",
    ) == [("bayare",)]

    # Delete it again (Enter confirms).
    key(window, "Key_Delete")
    wait_focus(running, "confirmDelete")
    key(window, "Key_Return")
    wait_until(lambda: place(running) == "Bay Area")
    assert database_rows(running, "SELECT 1 FROM locations WHERE name = 'Boathouse'") == []

    # A place with places inside can't be deleted: the dialog doesn't open.
    key(window, "Key_Delete")
    assert locations.details["deleteBlocked"]
    assert place(running) == "Bay Area"

    # Merge Point Reyes into Oregon's Coast: both have a Lighthouse, merged as well.
    sightings = database_rows(running, "SELECT count(*) FROM sightings")
    filter_to(running, "point")
    assert place(running) == "Point Reyes"
    from PySide6.QtCore import Qt

    key(window, "Key_M", Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    wait_focus(running, "pickFilter")
    type_text(window, "coast")
    key(window, "Key_Return")
    wait_until(lambda: place(running) == "Coast")
    wait_focus(running, "placeTree")
    assert database_rows(running, "SELECT 1 FROM locations WHERE xml_id = 'poirey'") == []
    assert database_rows(running, "SELECT count(*) FROM sightings") == sightings
    assert integrity.check(running.app.database.connection) == []
    assert locations.details["sightings"] == 3  # its own 2, plus Point Reyes' Lighthouse

    # One Ctrl+Z undoes the whole merge.
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, "SELECT 1 FROM locations WHERE xml_id = 'poirey'"))
    assert integrity.check(running.app.database.connection) == []
    assert locations.details["sightings"] == 2


def test_new_location_as_an_ebird_hotspot(running: Running) -> None:
    """With eBird on, the New location dialog lists the hotspots matching the name typed;
    Down and Enter add the location as one, inside its county (made too, one undo)."""
    window = running.window
    locations = running.locations
    asked = fake_ebird(running)
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    filter_to(running, "california")
    assert place(running) == "California"
    key(window, "Key_Insert")
    wait_focus(running, "newPlaceName")
    type_text(window, "merritt")
    wait_until(lambda: len(locations.property("hotspotMatches")) == 2)
    assert asked == ["https://api.ebird.org/v2/ref/hotspot/US-CA?fmt=csv"]
    key(window, "Key_Down")
    wait_focus(running, "newPlaceHotspots")
    key(window, "Key_Down")  # the second: Merritt College
    key(window, "Key_Return")
    wait_until(lambda: place(running) == "Merritt College")
    assert database_rows(
        running,
        "SELECT p.name, p.ebird_code, l.latitude, l.longitude, l.ebird_hotspot_id "
        "FROM locations l JOIN locations p ON p.id = l.parent_id WHERE l.name = 'Merritt College'",
    ) == [("Alameda", "US-CA-001", "37.7000000", "-122.2000000", "L125")]
    assert integrity.check(running.app.database.connection) == []

    # One undo takes away both the hotspot and the county made for it.
    ctrl(window, "Key_Z")
    wait_until(
        lambda: database_rows(running, "SELECT 1 FROM locations WHERE name = 'Alameda'") == []
    )
    assert database_rows(running, "SELECT 1 FROM locations WHERE name = 'Merritt College'") == []


def test_tree_opens_folded_and_the_filter_clears_with_a_click(running: Running) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from test_special_screen import _find_item

    window = running.window
    locations = running.locations
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")

    # Only the top-level places show, every one of them folded.
    rows = locations.tree_model.rows()
    assert rows
    assert all(row["depth"] == 0 and not row["expanded"] for row in rows)

    filter_to(running, "lake")
    assert place(running) == "Lake Merritt"
    clear = _find_item(window.contentItem(), "placeFilterClear")
    assert clear is not None
    wait_until(lambda: clear.property("visible"))

    # The x empties the filter, keeps the typing in the box and goes away.
    centre = clear.mapToScene(QPointF(clear.width() / 2, clear.height() / 2)).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, centre)
    wait_until(lambda: locations.filterText == "")
    wait_focus(running, "placeFilter")
    assert not clear.property("visible")
    # The chosen place stays chosen and in view.
    assert place(running) == "Lake Merritt"
    assert locations.currentIndex >= 0


@pytest.mark.parametrize(
    ("name", "kept"), [("Boathouse", False), ("Lakeside", True)], ids=["hidden", "matches"]
)
def test_an_added_place_shows_under_a_filter(running: Running, name: str, kept: bool) -> None:
    """#102: the filter clears when it would hide the new place, and stays otherwise. Here
    it's started by typing in the tree."""
    window = running.window
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    type_text(window, "lake")
    wait_focus(running, "placeFilter")
    key(window, "Key_Return")
    wait_focus(running, "placeTree")
    assert place(running) == "Lake Merritt"

    key(window, "Key_Insert")
    wait_focus(running, "newPlaceName")
    type_text(window, name)
    key(window, "Key_Return")
    wait_until(lambda: place(running) == name)
    wait_focus(running, "placeTree")
    assert_chosen_in_tree(running, name, "lake" if kept else "")


@pytest.mark.parametrize(
    ("text", "kept"), [("point", False), ("o", True)], ids=["hidden", "matches"]
)
def test_a_merged_place_shows_under_a_filter(running: Running, text: str, kept: bool) -> None:
    """#102: the same for the place merged into."""
    from PySide6.QtCore import Qt

    window = running.window
    locations = running.locations
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    filter_to(running, text)
    rows = locations.tree_model.rows()
    source = next(index for index, row in enumerate(rows) if row["name"] == "Point Reyes")
    locations.selectIndex(source)
    assert place(running) == "Point Reyes"

    key(window, "Key_M", Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    wait_focus(running, "pickFilter")
    type_text(window, "coast")
    key(window, "Key_Return")
    wait_until(lambda: place(running) == "Coast")
    wait_focus(running, "placeTree")
    assert_chosen_in_tree(running, "Coast", text if kept else "")


@pytest.mark.parametrize(
    ("name", "kept"), [("Boathouse", False), ("Lakeside", True)], ids=["hidden", "matches"]
)
def test_a_renamed_place_shows_under_a_filter(running: Running, name: str, kept: bool) -> None:
    """#102: the same for a place whose new name may not match."""
    window = running.window
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    filter_to(running, "lake")
    assert place(running) == "Lake Merritt"

    key(window, "Key_F2")
    wait_focus(running, "editPlaceName")
    ctrl(window, "Key_A")
    type_text(window, name)
    key(window, "Key_Return")
    wait_until(lambda: place(running) == name)
    wait_focus(running, "placeTree")
    assert_chosen_in_tree(running, name, "lake" if kept else "")


@pytest.mark.parametrize(
    ("text", "kept"), [("boathouse", False), ("a", True)], ids=["hidden", "matches"]
)
def test_deleting_under_a_filter_shows_where_it_was(
    running: Running, text: str, kept: bool
) -> None:
    """#102: the same for the place chosen after a delete, the one the deleted place was in."""
    window = running.window
    locations = running.locations
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    filter_to(running, "bay area")
    key(window, "Key_Insert")
    wait_focus(running, "newPlaceName")
    type_text(window, "Boathouse")
    key(window, "Key_Return")
    wait_until(lambda: place(running) == "Boathouse")
    wait_focus(running, "placeTree")
    filter_to(running, text)
    rows = locations.tree_model.rows()
    locations.selectIndex(next(i for i, row in enumerate(rows) if row["name"] == "Boathouse"))

    key(window, "Key_Delete")
    wait_focus(running, "confirmDelete")
    key(window, "Key_Return")
    wait_until(lambda: place(running) == "Bay Area")
    wait_focus(running, "placeTree")
    assert_chosen_in_tree(running, "Bay Area", text if kept else "")


def assert_chosen_in_tree(running: Running, name: str, filter_text: str) -> None:
    """``name`` is the tree's chosen row, the filter (and its box) reads ``filter_text``, and
    the arrow keys carry on from that row."""
    from test_special_screen import _find_item

    locations = running.locations
    box = _find_item(running.window.contentItem(), "placeFilter")
    assert box is not None
    assert (locations.filterText, box.property("text")) == (filter_text, filter_text)
    index = locations.currentIndex
    rows = locations.tree_model.rows()
    assert index > 0
    assert rows[index]["name"] == name
    key(running.window, "Key_Up")
    assert locations.currentIndex == index - 1
    assert place(running) == rows[index - 1]["name"]


@pytest.fixture
def merritt(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    """Lake Merritt chosen: long coordinates, and a complete visit with a start time."""
    path = tmp_path / "visits.pipit"
    import_bsxm(VISITS, path, pack.base_taxonomy_id, pack.base_taxon_ids())
    started = _start(path, built_pack, tmp_path / "backups")
    ctrl(started.window, "Key_4")
    wait_focus(started, "placeTree")
    filter_to(started, "lake")
    assert place(started) == "Lake Merritt"
    yield started
    _stop(started)


def shown_items(item: Any) -> Iterator[Any]:
    for child in item.childItems():
        if child.isVisible():
            yield child
            yield from shown_items(child)


def shown_texts(item: Any) -> dict[str, Any]:
    return {str(shown.property("text")): shown for shown in shown_items(item)
            if shown.property("text")}  # fmt: skip


def past_right_edge(pane: Any) -> list[tuple[str, Any, float]]:
    """What is shown in the pane beyond its right edge: class, text and right side."""
    return [(item.metaObject().className(), item.property("text"), right)
            for item in shown_items(pane)
            if (right := item.mapToItem(pane, item.boundingRect().topRight()).x())
            > pane.width() + 0.5]  # fmt: skip


def drag_pane_narrow(running: Running, pane: Any) -> None:
    """Drag the split handle right until the pane is at its minimum width."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    card = pane.parentItem().parentItem()
    edge = card.mapToScene(card.boundingRect().topLeft()).toPoint()
    start = QPoint(edge.x() - 6, edge.y() + 300)
    left = Qt.MouseButton.LeftButton
    none = Qt.KeyboardModifier.NoModifier
    before = pane.width()
    QTest.mousePress(running.window, left, none, start)
    for step in (20, 60, 200):
        QTest.mouseMove(running.window, start + QPoint(step, 0))
        QTest.qWait(20)
    QTest.mouseRelease(running.window, left, none, start + QPoint(200, 0))
    wait_until(lambda: pane.width() < before)


@pytest.mark.parametrize("narrow", [False, True])
def test_the_place_pane_keeps_inside_its_padding(merritt: Running, narrow: bool) -> None:
    """#134: long coordinates widened the whole pane, and cut off the Complete badge."""
    from test_special_screen import _find_item

    visits = _find_item(merritt.window.contentItem(), "visitList")
    assert visits is not None
    pane = visits.parentItem()
    if narrow:
        drag_pane_narrow(merritt, pane)
    # The visits' rows are made when the next frame is laid out. After a fixed wait there may
    # not have been one yet: a single long pause can use up all of it (#160).
    with suppress(AssertionError):  # the assertions below say what is wrong
        wait_until(lambda: "Complete" in shown_texts(pane) and not past_right_edge(pane))
    folder = os.environ.get("PIPIT_SHOTS")
    if folder:
        merritt.window.grabWindow().save(str(Path(folder) / f"place-pane-{narrow}.png"))

    assert not past_right_edge(pane)
    texts = shown_texts(pane)
    for text in ("37.8000000, -122.2600000", "Complete"):
        assert text in texts
        assert not texts[text].property("truncated")
    starts = [text for text in texts if text.endswith("08:00")]
    assert starts
    assert not any(texts[text].property("truncated") for text in starts)


def test_the_filter_keeps_its_spaces(running: Running) -> None:
    """A space typed in the filter stays there, so two words of a name can be found (#136)."""
    window = running.window
    ctrl(window, "Key_4")
    wait_focus(running, "placeTree")
    ctrl(window, "Key_F")
    wait_focus(running, "placeFilter")
    type_text(window, "bay area")
    assert window.activeFocusItem().property("text") == "bay area"
    assert place(running) == "Bay Area"
