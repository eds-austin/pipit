"""Observers of a list (Scythebill's users), with Scythebill's exact rules. Each change runs
inside the caller's ``ListDatabase.action``, so it is one undo step.

A list has observers once it has one (Scythebill's ``UserSet``; there is no separate switch).
Ported from Scythebill:
- ``PreferencesPanel.enableMultipleUsers`` (``turn_on``): the first observer; on a list with
  sightings, optionally added to every sighting. The list's preferences get the observer as
  the default one (``UserPreferences.PerReportSet``'s ``userId``) and, when it was added to
  every sighting or there are none, as the observers last chosen for entry (``ChosenUsers``).
- ``UserSetPanel.addUser`` and ``editUser`` through ``UserDialog`` (``add_observer``,
  ``edit_observer``): the name with its whitespace collapsed, the abbreviation as typed,
  either empty for none, not both. An abbreviation can't hold a comma, slash, space or line
  break, nor be another observer's. A new observer's ID comes from its name
  (``UserSet.addUser``); an edited one keeps its ID and its place in the list.
- ``UserSetAbbreviations.computeDefaultAbbreviation`` (``suggest_abbreviation``): the
  abbreviation the dialog fills in from the name until one is typed.
- ``UserSetPanel.deleteUser`` (``delete_observer``, with ``observer_usage`` for its
  question): the observer taken off every sighting, and optionally the sightings that were
  only theirs dropped. The list's preferences are left as they are, as in Scythebill.
- ``PreferencesPanel.disableMultipleUsers`` (``turn_off``, Scythebill's ``clearUserSet``):
  every observer and every sighting's observers gone; no default observer and none chosen.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from pipit.domain import gson
from pipit.storage.errors import EditRefusedError
from pipit.storage.sighting_ops import remove_sightings

#: ``User.NOT_ELIGIBLE_ABBREVIATION_CHARS``
ABBREVIATION_FORBIDDEN = ",/ \n"
#: ``UserSet.NOT_ELIGIBLE_ID_CHARS``
_ID_FORBIDDEN = ",/ "
#: Guava's ``CharMatcher.whitespace()``
GUAVA_WHITESPACE = frozenset(
    chr(code)
    for code in (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x20, 0x85, 0xA0, 0x1680, *range(0x2000, 0x200B),
                 0x2028, 0x2029, 0x202F, 0x205F, 0x3000)
)  # fmt: skip
#: Java's ``\s``: ASCII whitespace only
_JAVA_SPACES = re.compile(r"[ \t\n\x0b\x0c\r]+")
_DEFAULT_USER = "com.scythebill.birdlist.ui.events.UserPreferences.PerReportSet"
_CHOSEN_USERS = "com.scythebill.birdlist.model.sighting.edits.ChosenUsers"

ALREADY_TAKEN = "There is already an observer with that abbreviation."
FORBIDDEN_CHARACTER = "Commas, slashes, and spaces may not be used in abbreviations."
NAME_OR_ABBREVIATION = "Give the observer a name or an abbreviation."


class ObserverError(EditRefusedError):
    pass


@dataclass(frozen=True, slots=True)
class Observer:
    xml_id: str
    name: str | None
    abbreviation: str | None

    @property
    def label(self) -> str:
        """``UserChipsUi``'s chip text: the name, else the abbreviation."""
        return self.name or self.abbreviation or ""


def observers(connection: sqlite3.Connection) -> list[Observer]:
    """The list's observers in its own order (the order Scythebill writes them)."""
    return [
        Observer(xml_id, name, abbreviation)
        for xml_id, name, abbreviation in connection.execute(
            "SELECT xml_id, name, abbreviation FROM users ORDER BY ord"
        )
    ]


def sorted_observers(found: Iterable[Observer]) -> list[Observer]:
    """``User.comparator``: by name, then abbreviation (a missing one as "")."""
    return sorted(
        found, key=lambda o: (_java_order(o.name or ""), _java_order(o.abbreviation or ""))
    )


def in_chip_order(connection: sqlite3.Connection, ids: Iterable[str]) -> list[str]:
    """These observers as the Who field holds them (Scythebill's chips: ``User.comparator``),
    without any the list doesn't have."""
    wanted = set(ids)
    return [o.xml_id for o in sorted_observers(observers(connection)) if o.xml_id in wanted]


def _java_order(text: str) -> list[int]:
    """``String.compareTo`` compares UTF-16 code units."""
    return list(text.encode("utf-16-be"))


# ------------------------------------------------------------ Scythebill's text rules


def matching_observers(found: Iterable[Observer], query: str,
                       chosen: set[str]) -> list[Observer]:  # fmt: skip
    """Observers not ``chosen`` whose name or abbreviation matches (``UserChipsUi``'s
    indexer: the start of a word of the name, or of the abbreviation), in chip order."""
    needle = query.strip().casefold()
    matches = []
    for observer in sorted_observers(found):
        if observer.xml_id in chosen:
            continue
        words = (observer.name or "").casefold().split()
        abbreviation = (observer.abbreviation or "").casefold()
        if needle and not (
            abbreviation.startswith(needle)
            or any(word.startswith(needle) for word in words)
            or (observer.name or "").casefold().startswith(needle)
        ):
            continue
        matches.append(observer)
    return matches


def observer_choices(found: Iterable[Observer]) -> list[dict[str, str]]:
    """Observers offered by a Who field: the label, and the abbreviation beside a name."""
    return [{"xmlId": o.xml_id, "label": o.label,
             "detail": o.abbreviation if o.name and o.abbreviation else ""}
            for o in found]  # fmt: skip


def collapse_name(text: str) -> str:
    """``User.Builder.setName``: trimmed (Kotlin's ``trim``), runs of whitespace as one
    space."""
    return _JAVA_SPACES.sub(" ", text.strip())


def suggest_abbreviation(found: Iterable[Observer], name: str, editing: str | None = None) -> str:
    """``computeDefaultAbbreviation``: an abbreviation for ``name`` no other observer has
    (``editing``'s own is free); "" if the name gives none."""
    taken = {o.abbreviation for o in found if o.abbreviation and o.xml_id != editing}
    return _abbreviate(name, taken.__contains__) or ""


def _abbreviate(name: str, reserved: Callable[[str], bool]) -> str | None:
    """``Abbreviations.abbreviate`` with the users' config: up to 5 words (the 5th keeps the
    rest of the name), up to 3 letters each, the fewest letters that are free, else a
    number added."""
    if not name:
        return None
    parts = _split(name, 5)
    if not parts:
        return None
    abbreviation = ""
    count = len(parts)
    for letters in range(count, count * 3 + 1):
        each, leftover = divmod(letters, count)
        abbreviation = "".join(
            part[: each + 1 if index < leftover else each] for index, part in enumerate(parts)
        )
        if not reserved(abbreviation) and abbreviation:
            break
    extra = 1
    while True:
        candidate = abbreviation if extra == 1 else f"{abbreviation}{extra}"
        if not reserved(candidate):
            return candidate
        extra += 1


def _split(text: str, limit: int) -> list[str]:
    """Guava's ``Splitter.on(separators).omitEmptyStrings().limit(limit)``, separated by
    whitespace and the characters an abbreviation can't hold."""

    def separator(char: str) -> bool:
        return char in GUAVA_WHITESPACE or char in ABBREVIATION_FORBIDDEN

    parts: list[str] = []
    offset = 0
    while offset != -1:
        start = offset
        position = next((i for i in range(offset, len(text)) if separator(text[i])), -1)
        if position == -1:
            end, offset = len(text), -1
        else:
            end, offset = position, position + 1
        if start == end:
            continue
        if len(parts) == limit - 1:
            end, offset = len(text), -1
        parts.append(text[start:end])
    return parts


def new_observer_id(name: str | None, abbreviation: str | None, taken: set[str]) -> str:
    """``UserSet.addUser``: the first two letters of each word of the name, lower case (or
    the abbreviation), without commas, slashes or spaces; "u" if nothing is left; a number
    added while it's taken."""
    if name:
        base = "".join(word[:2].lower() for word in _JAVA_SPACES.split(name.strip()) if word)
    else:
        base = (abbreviation or "").lower()
    base = "".join(char for char in base if char not in _ID_FORBIDDEN) or "u"
    suffix = 0
    while (candidate := base if suffix == 0 else f"{base}{suffix}") in taken:
        suffix += 1
    return candidate


def check_observer(
    found: Iterable[Observer], name: str, abbreviation: str, editing: str | None = None
) -> str | None:
    """Why ``UserDialog`` wouldn't take this observer, in its words; None if it would."""
    if abbreviation and any(o.abbreviation == abbreviation and o.xml_id != editing for o in found):
        return ALREADY_TAKEN
    if any(char in ABBREVIATION_FORBIDDEN for char in abbreviation):
        return FORBIDDEN_CHARACTER
    if not collapse_name(name) and not abbreviation:
        return NAME_OR_ABBREVIATION
    return None


# ------------------------------------------------------------ changes


def add_observer(connection: sqlite3.Connection, name: str, abbreviation: str) -> str:
    """A new observer at the end of the list (``UserSetPanel.addUser``); its ID."""
    found = observers(connection)
    problem = check_observer(found, name, abbreviation)
    if problem:
        raise ObserverError(problem)
    collapsed = collapse_name(name) or None
    xml_id = new_observer_id(collapsed, abbreviation or None, {o.xml_id for o in found})
    connection.execute(
        "INSERT INTO users(xml_id, name, abbreviation, ord) "
        "VALUES (?, ?, ?, (SELECT coalesce(max(ord), -1) + 1 FROM users))",
        (xml_id, collapsed, abbreviation or None),
    )
    return xml_id


def edit_observer(
    connection: sqlite3.Connection, xml_id: str, name: str, abbreviation: str
) -> None:
    """A new name and abbreviation (``UserSetPanel.editUser``); its ID and place stay."""
    found = observers(connection)
    if not any(o.xml_id == xml_id for o in found):
        raise ObserverError("That observer no longer exists.")
    problem = check_observer(found, name, abbreviation, editing=xml_id)
    if problem:
        raise ObserverError(problem)
    connection.execute(
        "UPDATE users SET name = ?, abbreviation = ? WHERE xml_id = ?",
        (collapse_name(name) or None, abbreviation or None, xml_id),
    )


def turn_on(
    connection: sqlite3.Connection, name: str, abbreviation: str, *, add_to_all: bool
) -> str:
    """Observers for a list without any: the first one, its ID (``enableMultipleUsers``).
    ``add_to_all`` (asked only when there are sightings) makes it every sighting's
    observer."""
    if connection.execute("SELECT 1 FROM users").fetchone():
        raise ObserverError("This list already has observers.")
    xml_id = add_observer(connection, name, abbreviation)
    _set_preference(connection, _DEFAULT_USER, {"userId": xml_id})
    has_sightings = connection.execute("SELECT 1 FROM sightings").fetchone() is not None
    if has_sightings and add_to_all:
        connection.execute(
            "INSERT INTO sighting_users(sighting_id, ord, user_xml_id) "
            "SELECT id, 0, ? FROM sightings ORDER BY id",
            (xml_id,),
        )
    if add_to_all or not has_sightings:
        set_chosen_observers(connection, [xml_id])
    return xml_id


@dataclass(frozen=True, slots=True)
class ObserverUsage:
    """What ``UserSetPanel.deleteUser`` looks at before asking."""

    sightings: int
    """Sightings this observer is on."""
    only_theirs: int
    """Sightings this observer is the only one on."""


def observer_usage(connection: sqlite3.Connection, xml_id: str) -> ObserverUsage:
    sightings, only_theirs = connection.execute(
        "SELECT count(*), coalesce(sum((SELECT count(*) FROM sighting_users AS other "
        "WHERE other.sighting_id = mine.sighting_id) = 1), 0) "
        "FROM sighting_users AS mine WHERE user_xml_id = ?",
        (xml_id,),
    ).fetchone()
    return ObserverUsage(sightings, only_theirs)


def delete_observer(
    connection: sqlite3.Connection, xml_id: str, *, drop_only_theirs: bool = False
) -> int:
    """The observer gone from the list and from every sighting, the others on a sighting
    kept in their order (``UserSetPanel.deleteUser``). With ``drop_only_theirs``, sightings
    with no other observer are deleted (Scythebill's "Drop sightings"); otherwise they stay
    without one ("Leave empty"). Returns how many sightings were dropped."""
    if connection.execute("SELECT 1 FROM users WHERE xml_id = ?", (xml_id,)).fetchone() is None:
        raise ObserverError("That observer no longer exists.")
    dropped = 0
    if drop_only_theirs:
        dropped = remove_sightings(
            connection,
            "id IN (SELECT sighting_id FROM sighting_users GROUP BY sighting_id "
            "HAVING count(*) = 1 AND max(user_xml_id) = ?)",
            (xml_id,),
        )
    connection.execute("DELETE FROM sighting_users WHERE user_xml_id = ?", (xml_id,))
    connection.execute("DELETE FROM users WHERE xml_id = ?", (xml_id,))
    return dropped


def turn_off(connection: sqlite3.Connection) -> None:
    """No observers any more (``disableMultipleUsers``): every observer and every sighting's
    observers deleted (``ReportSet.clearUserSet``), no default observer
    (``DefaultUserStore.setUser(null)``) and none chosen for entry."""
    if connection.execute("SELECT 1 FROM users").fetchone() is None:
        raise ObserverError("This list has no observers.")
    connection.execute("DELETE FROM sighting_users")
    connection.execute("DELETE FROM users")
    default = _preferences(connection).get(_DEFAULT_USER)
    kept = {k: v for k, v in default.items() if k != "userId"} if isinstance(default, dict) else {}
    _set_preference(connection, _DEFAULT_USER, kept)
    set_chosen_observers(connection, [])


# ------------------------------------------------------------ the list's preferences


def chosen_observers(connection: sqlite3.Connection) -> list[str]:
    """The observers last chosen for entry (``ChosenUsers.getUsers``): their IDs, in the
    order chosen, without any the list no longer has."""
    own = _preferences(connection).get(_CHOSEN_USERS)
    ids = own.get("userIds") if isinstance(own, dict) else None
    if not isinstance(ids, list):
        return []
    known = {o.xml_id for o in observers(connection)}
    return [xml_id for xml_id in dict.fromkeys(ids) if isinstance(xml_id, str) and xml_id in known]


def set_chosen_observers(connection: sqlite3.Connection, ids: Iterable[str]) -> None:
    """``ChosenUsers.setUsers``, saved into the list's preferences."""
    _set_preference(connection, _CHOSEN_USERS, {"userIds": list(dict.fromkeys(ids))})


def _preferences(connection: sqlite3.Connection) -> dict[str, Any]:
    row = connection.execute("SELECT json FROM report_prefs WHERE id = 1").fetchone()
    if not row or not row[0]:
        return {}
    try:
        parsed = gson.parse(row[0])
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _set_preference(connection: sqlite3.Connection, key: str, value: dict[str, Any]) -> None:
    """``ReportPreferencesManager.save`` for one preference: the others kept as they are,
    this one in its place (or added at the end), written by pretty Gson."""
    preferences = _preferences(connection)
    preferences[key] = value
    connection.execute(
        "INSERT INTO report_prefs (id, json) VALUES (1, ?) "
        "ON CONFLICT (id) DO UPDATE SET json = excluded.json",
        (gson.dumps(preferences, pretty=True),),
    )


def with_chosen_observers(preferences_json: str | None, ids: Iterable[str]) -> str:
    """The list's preferences (as stored) with ``ChosenUsers`` set, as ``_set_preference``
    writes them."""
    preferences: dict[str, Any] = {}
    if preferences_json:
        try:
            parsed = gson.parse(preferences_json)
        except ValueError:
            parsed = {}
        preferences = parsed if isinstance(parsed, dict) else {}
    preferences[_CHOSEN_USERS] = {"userIds": list(dict.fromkeys(ids))}
    return gson.dumps(preferences, pretty=True)
