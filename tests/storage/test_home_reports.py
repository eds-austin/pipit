"""Saved reports taken off Home: kept in the list database, never in the .bsxm; renaming
keeps the setting, deleting forgets it, and undo brings it back."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES

from pipit.domain.locations import predefined_locations
from pipit.query import stored
from pipit.storage.database import ListDatabase
from pipit.storage.home_reports import (
    follow_saved_reports,
    hidden_on_home,
    set_hidden_on_home,
    show_on_home,
)
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.stored_query_ops import stored_queries, write_stored_queries

pytestmark = pytest.mark.scythebill  # every test opens the data pack built from the checkout


def _open(pack: Any, tmp_path: Path) -> ListDatabase:
    result = import_bsxm(FIXTURES / "stored_queries.bsxm", tmp_path / "s.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    return ListDatabase.open(result.list_path)


def test_shown_unless_taken_off_and_undone(pack: Any, tmp_path: Path) -> None:
    with _open(pack, tmp_path) as database:
        names = [query.name for query in stored_queries(database.connection)]
        assert len(names) >= 2
        assert hidden_on_home(database.connection) == set()
        export_bsxm(database, tmp_path / "before.bsxm")
        with database.action("Off Home") as connection:
            show_on_home(connection, names[0], False)
            show_on_home(connection, names[1], False)
        assert hidden_on_home(database.connection) == {names[0], names[1]}
        with database.action("On Home") as connection:
            show_on_home(connection, names[1], True)
        assert hidden_on_home(database.connection) == {names[0]}
        export_bsxm(database, tmp_path / "after.bsxm")
        assert (tmp_path / "after.bsxm").read_bytes() == (tmp_path / "before.bsxm").read_bytes()
        database.undo()
        assert hidden_on_home(database.connection) == {names[0], names[1]}
        database.undo()
        assert hidden_on_home(database.connection) == set()
        assert database.connection.execute(
            "SELECT 1 FROM meta WHERE key = 'home_hidden_reports'").fetchone() is None  # fmt: skip


def test_renaming_keeps_it_and_deleting_forgets_it(pack: Any, tmp_path: Path) -> None:
    with _open(pack, tmp_path) as database:
        queries = stored_queries(database.connection)
        first, second = queries[0].name, queries[1].name
        with database.action("Off Home") as connection:
            set_hidden_on_home(connection, [first, second])
        renamed = stored.rename(queries, first, "Renamed")
        with database.action("Rename") as connection:
            write_stored_queries(connection, renamed)
            follow_saved_reports(connection, [q.name for q in renamed], (first, "Renamed"))
        assert hidden_on_home(database.connection) == {"Renamed", second}
        removed = stored.remove(renamed, second)
        with database.action("Delete") as connection:
            write_stored_queries(connection, removed)
            follow_saved_reports(connection, [q.name for q in removed])
        assert hidden_on_home(database.connection) == {"Renamed"}
        database.undo()
        assert hidden_on_home(database.connection) == {"Renamed", second}


def test_unreadable_setting_shows_everything(pack: Any, tmp_path: Path) -> None:
    with _open(pack, tmp_path) as database:
        with database.action("Bad") as connection:
            connection.execute("INSERT INTO meta VALUES ('home_hidden_reports', 'not json')")
        assert hidden_on_home(database.connection) == set()
