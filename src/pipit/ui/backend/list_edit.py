"""Every change a screen makes to the list, made one way: as an undoable action, with one
answer to each way it can go wrong, then every view refreshed and the change named in the
status bar.

``ListEditor`` doesn't use Qt: ``AppController`` hands it the open database, its status-bar
message and its refresh (``app.edits``).
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from pipit.storage.database import ListDatabase, ReadOnlyError
from pipit.storage.errors import EditRefusedError

log = logging.getLogger(__name__)

READ_ONLY = "This list is read-only"
UNDO_HINT = " · Ctrl+Z undoes"

#: One undoable step: its label (named in Undo) and the change, given the connection.
Step = tuple[str, Callable[[sqlite3.Connection], Any]]


@dataclass(frozen=True)
class Saved[T]:
    """An edit that was saved, with what its change returned (which may be None)."""

    value: T


class ListEditor:
    def __init__(
        self,
        database: Callable[[], ListDatabase | None],
        message: Callable[[str], object],
        changed: Callable[[], object],
    ) -> None:
        self._database = database
        self._message = message
        self._changed = changed

    def apply[T](self, label: str, change: Callable[[sqlite3.Connection], T], *,
              done: str | Callable[[T], str] | None = None) -> Saved[T] | None:  # fmt: skip
        """``change`` as one undoable action named ``label``. On success, every view
        refreshes and the status bar says ``done`` (by default the label) and that Ctrl+Z
        undoes it. None: nothing was saved, and the status bar said why (unless no list is
        open)."""
        text = done if done is None or isinstance(done, str) else _first(done)
        saved = self.apply_steps([(label, change)], done=text)
        return None if saved is None else Saved(saved.value[0])

    def apply_steps(self, steps: Sequence[Step], *,
                    done: str | Callable[[list[Any]], str] | None = None
                    ) -> Saved[list[Any]] | None:  # fmt: skip
        """Each step as its own undoable action, in order; then one refresh and one message
        (by default the last step's label). If a step fails, the ones before it stay saved
        (each can be undone), the views refresh, and the status bar says why."""
        database = self._database()
        if database is None or not steps:
            return None
        if database.read_only:
            self._message(READ_ONLY)
            return None
        values: list[Any] = []
        failure: str | None = None
        for label, change in steps:
            try:
                with database.action(label) as connection:
                    value = change(connection)
            except EditRefusedError as error:
                failure = str(error)
            except ReadOnlyError:
                failure = READ_ONLY
            except sqlite3.Error as error:
                log.exception("%s failed", label)
                failure = f"Could not save: {error}"
            if failure is not None:
                break
            values.append(value)
        if values:
            self._changed()
        if failure is not None:
            self._message(failure)
            return None
        if done is None:
            text = steps[-1][0]
        elif isinstance(done, str):
            text = done
        else:
            text = done(values)
        self._message(text + UNDO_HINT)
        return Saved(values)


def _first(done: Callable[[Any], str]) -> Callable[[list[Any]], str]:
    return lambda values: done(values[0])
