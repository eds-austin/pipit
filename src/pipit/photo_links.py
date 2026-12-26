"""Changing a list's photo links from outside Pipit: the call another app (Wingbeat) uses.

``save_photo_links`` adds, changes and removes links on sightings, visits and trips in one
transaction, whether or not Pipit has the list open. The changes stay out of Pipit's undo
history. docs/LIST_READER.md is the guide, and ``list_reader.INTERFACE_VERSION`` covers this
module too: the tests pin every field.
"""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pipit.domain.values import is_valid_uri, normalize_file_localhost
from pipit.list_reader import ListNotFoundError, ListReader, check_list, file_id
from pipit.storage.database import ListDatabase, connect

# ------------------------------------------------------------------ errors


class PhotoLinksError(Exception):
    """The links weren't saved, and the list is as it was. Its message is fit to show; the
    subclasses say why. (A list that can't be read raises a ``ListReadError`` instead.)"""


class InvalidLinkError(PhotoLinksError):
    """A URI that Pipit and Scythebill wouldn't keep, or a link named by two changes."""


class WrongListError(PhotoLinksError):
    """The list at the path has another id."""


class ListBusyError(PhotoLinksError):
    """Pipit went on saving for longer than the call waits (5 seconds). Try again."""


class ListNotSavedError(PhotoLinksError):
    """The list can't be written: it's read-only, say, or the disk is full."""


# ------------------------------------------------------------------ values


@dataclass(frozen=True, slots=True)
class SightingTarget:
    id: str


@dataclass(frozen=True, slots=True)
class VisitTarget:
    location_id: str
    date: str  # as ``ReadVisit`` has it
    start_time: str | None  # "HH:mm"


@dataclass(frozen=True, slots=True)
class TripTarget:
    id: str


Target = SightingTarget | VisitTarget | TripTarget


@dataclass(frozen=True, slots=True)
class AddLink:
    """A new link, after the target's others. Nothing to do if it has one with this URI."""

    target: Target
    uri: str


@dataclass(frozen=True, slots=True)
class ChangeLink:
    """Another URI for the link that has ``uri`` now. Its place, name and favourite stay."""

    target: Target
    uri: str
    new_uri: str


@dataclass(frozen=True, slots=True)
class RemoveLink:
    target: Target
    uri: str


LinkChange = AddLink | ChangeLink | RemoveLink


@dataclass(frozen=True, slots=True)
class NotFound:
    """A change that was skipped, as what it names isn't in the list."""

    change: LinkChange
    missing: str  # "target" (the sighting, visit or trip) or "link"


@dataclass(frozen=True, slots=True)
class SavedLinks:
    not_found: tuple[NotFound, ...]  # in the order given


# ------------------------------------------------------------------ saving


def save_photo_links(path: Path, list_id: str, changes: Iterable[LinkChange]) -> SavedLinks:
    """Make the changes in the list at ``path``, which must have the id ``list_id``.

    All of them are saved or, if this raises, none. A change whose target or link is gone is
    skipped, and the result names it. Every change names links as they were before the call,
    so links can swap URIs in one call."""
    wanted = [_checked(change) for change in changes]
    _refuse_conflicts(wanted)
    with ListReader(path) as reader:  # refuses other files before anything opens them to write
        _check_id(path, reader.info().id, list_id)
    try:
        return _save(path, list_id, wanted)
    except FileNotFoundError as error:
        raise ListNotFoundError(f"There's no list at {path}") from error
    except (sqlite3.Error, OSError) as error:
        # The low byte is the primary code.
        if getattr(error, "sqlite_errorcode", 0) & 0xFF in (
            sqlite3.SQLITE_BUSY,
            sqlite3.SQLITE_LOCKED,
        ):
            raise ListBusyError(f"{path.name} is busy: Pipit is saving to it") from error
        raise ListNotSavedError(f"{path.name} can't be saved to: {error}") from error


class _NothingToSaveError(Exception):
    """Ends the transaction without a write, so readers don't see a change."""


def _save(path: Path, list_id: str, changes: list[LinkChange]) -> SavedLinks:
    file = file_id(path)
    missing: dict[int, str] = {}  # by position in ``changes``
    with (
        ListDatabase(path, connect(path, must_exist=True), read_only=False) as database,
        contextlib.suppress(_NothingToSaveError),
        database.bulk("Photo links from another app") as connection,
    ):
        # Again, now that nothing else can write: it may have been replaced or upgraded.
        check_list(connection, path.name)
        _check_id(path, database.meta("list_id"), list_id)
        if file_id(path) != file:
            raise ListNotSavedError(f"{path.name} was replaced meanwhile. Try again")
        before = connection.total_changes
        by_target: dict[Target, list[int]] = {}
        for position, change in enumerate(changes):
            by_target.setdefault(change.target, []).append(position)
        for target, positions in by_target.items():
            found = _find(connection, target)
            if found is None:
                missing.update(dict.fromkeys(positions, "target"))
            else:
                mine = {position: changes[position] for position in positions}
                gone = _change_links(connection, *found, mine)
                missing.update(dict.fromkeys(gone, "link"))
        if connection.total_changes == before:
            raise _NothingToSaveError
    return SavedLinks(tuple(NotFound(changes[i], missing[i]) for i in sorted(missing)))


def _check_id(path: Path, found: str | None, expected: str) -> None:
    if found != expected:
        raise WrongListError(f"{path.name} is not the list that was expected")


def _find(connection: sqlite3.Connection, target: Target) -> tuple[str, int] | None:
    """The column of ``photos`` for the target's kind, and its row."""
    match target:
        case SightingTarget(uuid):
            owner = "sighting_id"
            row = connection.execute("SELECT id FROM sightings WHERE uuid = ?", (uuid,))
        case VisitTarget(location_id, date, start_time):
            owner = "visit_id"
            row = connection.execute(
                "SELECT id FROM visits WHERE location_xml_id = ? AND date = ? AND start_time = ?",
                (location_id, date, start_time or ""),
            )
        case TripTarget(xml_id):
            owner = "trip_id"
            row = connection.execute("SELECT id FROM trips WHERE xml_id = ?", (xml_id,))
    found = row.fetchone()
    return None if found is None else (owner, found[0])


def _change_links(
    connection: sqlite3.Connection, owner: str, owner_row: int, changes: dict[int, LinkChange]
) -> list[int]:
    """Make one target's changes. Returns the positions of those whose link is gone."""
    stored = connection.execute(
        f"SELECT id, uri, name, favorite, ord FROM photos WHERE {owner} = ? ORDER BY ord, id",
        (owner_row,),
    ).fetchall()
    before: dict[int, str] = {row: uri for row, uri, *_ in stored}
    # Of two links with one URI, the one with no name or favourite is the other app's.
    named: dict[str, int] = {}
    for row, uri, _name, _favorite, _ord in sorted(
        stored, key=lambda link: link[2] is not None or bool(link[3])
    ):
        named.setdefault(uri, row)

    after = dict(before)
    gone = []
    for position, change in changes.items():
        if isinstance(change, AddLink):
            continue
        link = named.get(change.uri)
        if link is None:
            gone.append(position)
        elif isinstance(change, ChangeLink):
            after[link] = change.new_uri
        else:
            del after[link]
    for row, uri in list(after.items()):  # changed to one the target has: once is enough
        if uri != before[row] and list(after.values()).count(uri) > 1:
            del after[row]
    has = set(after.values())
    adding = dict.fromkeys(
        change.uri
        for change in changes.values()
        if isinstance(change, AddLink) and change.uri not in has
    )

    for row, uri in before.items():
        if row not in after:
            connection.execute("DELETE FROM photos WHERE id = ?", (row,))
        elif after[row] != uri:
            connection.execute("UPDATE photos SET uri = ? WHERE id = ?", (after[row], row))
    next_ord = max((link[4] for link in stored), default=-1) + 1
    connection.executemany(
        f"INSERT INTO photos({owner}, ord, uri) VALUES (?, ?, ?)",
        [(owner_row, order, uri) for order, uri in enumerate(adding, start=next_ord)],
    )
    return gone


# ------------------------------------------------------------------ checking


def _checked(change: LinkChange) -> LinkChange:
    """The change with its URIs as Pipit stores them. A new one must be one that's kept."""
    uri = normalize_file_localhost(change.uri)
    match change:
        case AddLink(target):
            return AddLink(target, _new(uri))
        case ChangeLink(target, _, new_uri):
            return ChangeLink(target, uri, _new(normalize_file_localhost(new_uri)))
        case RemoveLink(target):
            return RemoveLink(target, uri)


def _new(uri: str) -> str:
    # A .bsxm can't hold control characters, half of a surrogate pair, or U+FFFE and U+FFFF.
    if not is_valid_uri(uri) or any(
        c < " " or "\ud800" <= c <= "\udfff" or c in "\ufffe\uffff" for c in uri
    ):
        raise InvalidLinkError(f"Not a link that Pipit and Scythebill keep: {uri!r}")
    return uri


def _refuse_conflicts(changes: list[LinkChange]) -> None:
    seen = set()
    for change in changes:
        if isinstance(change, AddLink):
            continue
        link = (change.target, change.uri)
        if link in seen:
            raise InvalidLinkError(f"Two changes to one link: {change.uri}")
        seen.add(link)
