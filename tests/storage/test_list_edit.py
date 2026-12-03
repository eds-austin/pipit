"""ListEditor: every screen's edits, made one way (no Qt needed)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from pipit.storage.database import ListDatabase
from pipit.storage.errors import EditRefusedError
from pipit.ui.backend.list_edit import READ_ONLY, UNDO_HINT, ListEditor, Saved


class Screen:
    """What the editor tells the app: status-bar messages and refreshes."""

    def __init__(self, database: ListDatabase | None) -> None:
        self.database = database
        self.messages: list[str] = []
        self.refreshes = 0
        self.editor = ListEditor(lambda: self.database, self.messages.append, self._refresh)

    def _refresh(self) -> None:
        self.refreshes += 1


@pytest.fixture
def screen(tmp_path: Path) -> Screen:
    return Screen(ListDatabase.create(tmp_path / "list.pipit"))


def put(key: str, value: str = "v"):  # type: ignore[no-untyped-def]
    def change(connection: sqlite3.Connection) -> str:
        connection.execute("INSERT INTO meta VALUES (?, ?)", (key, value))
        return key

    return change


def has(screen: Screen, key: str) -> bool:
    assert screen.database is not None
    query = "SELECT 1 FROM meta WHERE key = ?"
    return screen.database.connection.execute(query, (key,)).fetchone() is not None


def refuse(connection: sqlite3.Connection) -> None:
    put("half")(connection)
    raise EditRefusedError("That location still has sightings")


def test_a_saved_edit_refreshes_names_itself_and_can_be_undone(screen: Screen) -> None:
    assert screen.editor.apply("Add a", put("a")) == Saved("a")
    assert has(screen, "a")
    assert screen.refreshes == 1
    assert screen.messages == ["Add a" + UNDO_HINT]
    assert screen.database is not None and screen.database.undo() == "Add a"
    assert not has(screen, "a")


def test_the_message_can_be_text_or_made_from_the_result(screen: Screen) -> None:
    screen.editor.apply("Add a", put("a"), done="Added it")
    screen.editor.apply("Add b", put("b"), done=lambda key: f"Added {key}")
    assert screen.messages == ["Added it" + UNDO_HINT, "Added b" + UNDO_HINT]


def test_a_refused_edit_changes_nothing_and_says_why(screen: Screen) -> None:
    assert screen.editor.apply("Delete", refuse) is None
    assert not has(screen, "half")
    assert screen.refreshes == 0
    assert screen.messages == ["That location still has sightings"]
    assert screen.database is not None and screen.database.undo_label() is None


def test_a_database_error_is_reported_not_raised(screen: Screen) -> None:
    screen.editor.apply("Add a", put("a"))
    assert screen.editor.apply("Add a again", put("a")) is None  # the key is taken
    assert screen.messages[-1].startswith("Could not save: ")
    assert screen.refreshes == 1


def test_a_read_only_list_says_so(tmp_path: Path) -> None:
    ListDatabase.create(tmp_path / "list.pipit").close()
    screen = Screen(ListDatabase.open(tmp_path / "list.pipit", read_only=True))
    assert screen.editor.apply("Add a", put("a")) is None
    assert screen.messages == [READ_ONLY]
    assert screen.refreshes == 0


def test_with_no_list_open_nothing_happens() -> None:
    screen = Screen(None)
    assert screen.editor.apply("Add a", put("a")) is None
    assert screen.messages == [] and screen.refreshes == 0


def test_steps_are_separate_undo_steps_with_one_refresh_and_message(screen: Screen) -> None:
    saved = screen.editor.apply_steps([("Add a", put("a")), ("Add b", put("b"))])
    assert saved == Saved(["a", "b"])
    assert screen.refreshes == 1
    assert screen.messages == ["Add b" + UNDO_HINT]
    assert screen.database is not None and screen.database.undo() == "Add b"
    assert has(screen, "a") and not has(screen, "b")


def test_a_failed_step_keeps_the_ones_before_it(screen: Screen) -> None:
    saved = screen.editor.apply_steps(
        [("Add a", put("a")), ("Delete", refuse), ("Add c", put("c"))], done="Never shown"
    )
    assert saved is None
    assert has(screen, "a") and not has(screen, "half") and not has(screen, "c")
    assert screen.refreshes == 1  # "Add a" was saved, so the views catch up
    assert screen.messages == ["That location still has sightings"]
    assert screen.database is not None and screen.database.undo_label() == "Add a"
