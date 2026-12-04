"""Observers named in an imported file (Scythebill's ``UserFieldMapper``): each row's
"Observers" (abbreviations, split on commas, slashes and spaces) and "Observer Names" (one
per line), matched to the list's observers or added to it.

With abbreviations, each is the observer who has it, else a new one with it (and the name
at the same place in the names, if there is one). With names alone, each is the observer of
that name (as last written in the file, spacing and all; the last of the list's observers
with it), else a new one with an abbreviation of its own. A new observer's abbreviation
can't hold a line break: such a row fails, as in Scythebill. Rows with the same two texts
get the same observers; a row without either gets none.
"""

from __future__ import annotations

from pipit.domain.report import ReportSet, Sighting, User
from pipit.storage.observer_ops import (
    ABBREVIATION_FORBIDDEN,
    GUAVA_WHITESPACE,
    Observer,
    collapse_name,
    new_observer_id,
    suggest_abbreviation,
)


def _split(text: str, separators: str) -> list[str]:
    """Guava's ``Splitter.on(anyOf(separators)).trimResults(whitespace()).omitEmptyStrings()``."""
    parts = [""]
    for char in text:
        if char in separators:
            parts.append("")
        else:
            parts[-1] += char
    whitespace = "".join(GUAVA_WHITESPACE)
    trimmed = (part.strip(whitespace) for part in parts)
    return [part for part in trimmed if part]


class ObserverMapper:
    """One import's ``UserFieldMapper``: new observers go at the end of ``report.users``."""

    def __init__(self, report: ReportSet) -> None:
        self.report = report
        self._cache: dict[str, list[str]] = {}
        self._by_name: dict[str, User] | None = None

    def map(self, observers: str | None, names: str | None, sighting: Sighting) -> None:
        observers = observers or ""
        names = names or ""
        if not observers and not names:
            return
        key = f"{observers}/{names}"
        found = self._cache.get(key)
        if found is None:
            found = self._users(_split(observers, ",/ "), _split(names, "\n\r"))
            self._cache[key] = found
        if found:
            sighting.users = list(found)

    def _users(self, abbreviations: list[str], names: list[str]) -> list[str]:
        found: dict[str, None] = {}
        if not abbreviations:
            if self._by_name is None:
                self._by_name = {user.name: user for user in self.report.users if user.name}
            for name in names:
                user = self._by_name.get(name)
                if user is None:
                    taken = [Observer(u.id, u.name, u.abbreviation) for u in self.report.users]
                    user = self._add(collapse_name(name), suggest_abbreviation(taken, name) or None)
                    self._by_name[name] = user
                found[user.id] = None
            return list(found)
        for index, abbreviation in enumerate(abbreviations):
            user = next((u for u in self.report.users if u.abbreviation == abbreviation), None)
            if user is None:
                given: str | None = None
                if index < len(names):
                    given = collapse_name(names[index])
                    self._by_name = None
                if any(char in ABBREVIATION_FORBIDDEN for char in abbreviation):
                    raise ValueError(
                        f"an abbreviation can't hold any of {ABBREVIATION_FORBIDDEN!r}"
                    )
                user = self._add(given, abbreviation)
            found[user.id] = None
        return list(found)

    def _add(self, name: str | None, abbreviation: str | None) -> User:
        """``UserSet.addUser``."""
        xml_id = new_observer_id(name, abbreviation, {user.id for user in self.report.users})
        user = User(xml_id, name, abbreviation)
        self.report.users.append(user)
        return user
