"""The open list as the query engine sees it: one place that loads the list once, keeps its
engine contexts, checklists and place names until the list changes, and turns a query
Pipit can't run into a ``Refused`` rather than an exception.

The screens share one session (``AppController.list_session``), invalidated before every
change signal. Worker threads open their own with ``ListSession.open_readonly``, since a
SQLite connection and the ``Checklists`` holding it stay on the thread that made them.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from pipit.output.names import PlaceNames, display_names
from pipit.query.checklists import Checklists
from pipit.query.engine import EngineContext, StoredQuery, parse_query
from pipit.query.fields_place_time import UnsupportedQueryError
from pipit.query.fields_simple import QueryJsonError
from pipit.query.model import QueryList, load_query_list
from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType

log = logging.getLogger(__name__)

T = TypeVar("T")

#: What a query Pipit can't run raises, from parsing it to counting it.
REFUSALS = (QueryJsonError, UnsupportedQueryError, ValueError, KeyError)


@dataclass(frozen=True)
class Refused:
    """A query that wasn't run, and why (shown to the user as it is)."""

    message: str


@dataclass(frozen=True)
class QueryRun:
    """What a report's computation gets: the context, the parsed query and the list's
    checklists (None without a data pack)."""

    context: EngineContext
    query: StoredQuery
    checklists: Checklists | None


class ListSession:
    """The open list, loaded once until ``invalidate``. Not thread-safe: one per thread."""

    def __init__(self, connection: sqlite3.Connection, pack: DataPack | None = None) -> None:
        self._connection = connection
        self._pack = pack
        self.invalidate()

    @classmethod
    @contextmanager
    def open_readonly(cls, list_path: Path, pack_path: Path | None = None
                      ) -> Iterator[ListSession]:  # fmt: skip
        """A session of the list as last committed, on its own read-only connection (and
        its own pack, if given): for a worker thread. Both close on leaving."""
        connection = sqlite3.connect(f"file:{list_path}?mode=ro", uri=True)
        try:
            if pack_path is None:
                yield cls(connection)
            else:
                with DataPack(pack_path) as pack:
                    yield cls(connection, pack)
        finally:
            connection.close()

    def invalidate(self) -> None:
        """The list, its taxonomies or the taxonomy shown changed: load again when asked."""
        self._query_list: QueryList | None = None
        self._users: frozenset[str] | None = None
        self._user_names: dict[str, tuple[str | None, str | None]] | None = None
        self._contexts: dict[tuple[str, TaxonType, str | None], EngineContext] = {}
        self._checklists: Checklists | None = None
        self._place_names: PlaceNames | None = None

    # ------------------------------------------------------------ the list

    @property
    def connection(self) -> sqlite3.Connection:
        return self._connection

    @property
    def pack(self) -> DataPack | None:
        return self._pack

    @property
    def query_list(self) -> QueryList:
        if self._query_list is None:
            self._query_list = load_query_list(self._connection)
        return self._query_list

    @property
    def users(self) -> frozenset[str]:
        """The list's observers' IDs."""
        if self._users is None:
            rows = self._connection.execute("SELECT xml_id FROM users")
            self._users = frozenset(xml_id for (xml_id,) in rows)
        return self._users

    def user_names(self) -> dict[str, tuple[str | None, str | None]]:
        """The list's observers: ID -> (name, abbreviation), for reports that name them."""
        if self._user_names is None:
            rows = self._connection.execute("SELECT xml_id, name, abbreviation FROM users")
            self._user_names = {xml_id: (name, abbreviation) for xml_id, name, abbreviation in rows}
        return self._user_names

    def context(self, taxonomy: Taxonomy, depth: TaxonType = TaxonType.SPECIES, *,
                extended: str | None = None) -> EngineContext:  # fmt: skip
        """The engine context for ``taxonomy`` at ``depth`` (``extended``: the list's own
        taxonomy, which ``taxonomy`` then is), kept with its resolver's cache."""
        key = (taxonomy.id, depth, extended)
        context = self._contexts.get(key)
        if context is None or context.taxonomy is not taxonomy:
            context = self._contexts[key] = EngineContext(
                self.query_list, taxonomy, depth, users=self.users, extended=extended
            )
        return context

    def checklists(self) -> Checklists | None:
        """The list's checklists (built-in and custom), or None without a data pack."""
        if self._pack is None:
            return None
        if self._checklists is None:
            self._checklists = Checklists(self._pack, self._connection, self.query_list)
        return self._checklists

    def place_names(self) -> PlaceNames | None:
        """``LocationNames``: the list's places by their display names (None without a
        data pack, which holds the built-in places' names)."""
        if self._pack is None:
            return None
        if self._place_names is None:
            places = self.query_list.places
            bundle = self._pack.location_display_names()
            self._place_names = PlaceNames(places, display_names(places, bundle))
        return self._place_names

    # ------------------------------------------------------------ queries

    def parse(self, query_json: str | dict[str, Any]) -> StoredQuery | Refused:
        """The stored query against this list, or why it can't be run (not logged)."""
        try:
            return parse_query(query_json, self.query_list, self.users)
        except REFUSALS as error:
            return Refused(str(error))

    def run(self, context: EngineContext, query_json: str | dict[str, Any],
            compute: Callable[[QueryRun], T], label: str) -> T | Refused:  # fmt: skip
        """Parse the query and ``compute`` with it; a refusal from either (logged as
        ``label``) comes back as ``Refused``."""
        try:
            query = parse_query(query_json, context.query_list, context.users)
            return compute(QueryRun(context, query, self.checklists()))
        except REFUSALS as error:
            log.info("%s refused: %s", label, error)
            return Refused(str(error))
