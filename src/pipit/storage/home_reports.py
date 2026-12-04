"""Which saved reports Home shows: all of them unless taken off ("Show on Home" in Reports).

Pipit's own setting, kept in the list database (``meta``, key ``home_hidden_reports``: the
names taken off, as a JSON array) and not in the ``.bsxm``, so the file Scythebill reads is
unchanged. Changed inside the caller's action, so taking a report off Home is undone like
any other change; renaming a report keeps its setting, and deleting one forgets it.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable

_KEY = "home_hidden_reports"


def hidden_on_home(connection: sqlite3.Connection) -> set[str]:
    """The saved reports' names taken off Home."""
    row = connection.execute("SELECT value FROM meta WHERE key = ?", (_KEY,)).fetchone()
    if row is None:
        return set()
    try:
        names = json.loads(row[0])
    except ValueError:
        return set()
    return {name for name in names if isinstance(name, str)} if isinstance(names, list) else set()


def set_hidden_on_home(connection: sqlite3.Connection, names: Iterable[str]) -> None:
    """Take these reports off Home (and show the rest): none, and the key goes."""
    hidden = sorted(set(names))
    if not hidden:
        connection.execute("DELETE FROM meta WHERE key = ?", (_KEY,))
        return
    connection.execute(
        "INSERT INTO meta VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_KEY, json.dumps(hidden, ensure_ascii=False)),
    )


def show_on_home(connection: sqlite3.Connection, name: str, shown: bool) -> None:
    hidden = hidden_on_home(connection)
    if shown:
        hidden.discard(name)
    else:
        hidden.add(name)
    set_hidden_on_home(connection, hidden)


def follow_saved_reports(connection: sqlite3.Connection, names: Iterable[str],
                         renamed: tuple[str, str] | None = None) -> None:  # fmt: skip
    """After the saved reports change (``names``, as they are now): a renamed one keeps its
    setting; one no longer saved is forgotten."""
    hidden = hidden_on_home(connection)
    if not hidden:
        return
    if renamed is not None and renamed[0] in hidden:
        hidden = (hidden - {renamed[0]}) | {renamed[1]}
    kept = hidden & set(names)
    if kept != hidden_on_home(connection):
        set_hidden_on_home(connection, kept)
