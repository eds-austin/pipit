"""Common names that are variants of another: misspelled, or with other endings, plurals or
spacing, but not another bird's name ("Australian Crane" isn't Australian Crake).

Ported from Scythebill ``ui/.../util/NearCommonNames.java``. Names are compared word by word,
as ``near_key`` writes them.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable

from pipit.imports.edit_distance import allowed_edits, edits_between, is_one_swap

#: Endings a word may add, as one edit ("Great", "Greater"; "Gold", "Golden").
_SUFFIXES = ("er", "en", "an", "ed")
_IGNORED = str.maketrans("", "", "'\u2019.[]")
#: Guava ``CharMatcher.whitespace()``.
_WHITESPACE = re.compile(
    "[\t\n\x0b\x0c\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+"
)
_BETWEEN_WORDS = re.compile("[ ()]+")


def near_key(normalized_name: str) -> str:
    """The form names are compared in: a normalized common name, also without accents,
    apostrophes, periods or brackets ("mrs. moreau's warbler" is "mrs moreaus warbler")."""
    letters = "".join(
        char
        for char in unicodedata.normalize("NFD", normalized_name)
        if not unicodedata.category(char).startswith("M")
    )
    return _WHITESPACE.sub(" ", letters.translate(_IGNORED)).strip(" ")


def words_of(key: str) -> list[str]:
    """The words of a current name's key, for the set of real words."""
    return [word for word in _BETWEEN_WORDS.split(key) if word]


def _words(key: str) -> list[str]:
    return [word for word in key.split(" ") if word]


def _initials(key: str) -> str:
    return "".join(word[0] for word in _words(key))


def _spaceless(key: str) -> str:
    return key.replace(" ", "")


class NearNameIndex[T]:
    """Names to find near matches of, by what a near match shares with its name: its words'
    first letters, or all its letters without the spaces."""

    def __init__(self) -> None:
        self._by_initials: defaultdict[str, list[tuple[str, T]]] = defaultdict(list)
        self._by_spaceless: defaultdict[str, list[tuple[str, T]]] = defaultdict(list)

    def add(self, key: str, value: T) -> None:
        """Adds a name, as its ``near_key``."""
        self._by_initials[_initials(key)].append((key, value))
        self._by_spaceless[_spaceless(key)].append((key, value))

    def candidates(self, key: str) -> list[tuple[str, T]]:
        return [
            *self._by_initials.get(_initials(key), ()),
            *self._by_spaceless.get(_spaceless(key), ()),
        ]


class NearCommonNames:
    """Which names are variants of others, given every word of the current common names."""

    def __init__(self, real_words: Iterable[str]) -> None:
        self._real_words = frozenset(real_words)

    def near_matches[T](
        self, index: NearNameIndex[T], imported_key: str, maximum_edits: int
    ) -> list[T]:
        """The values of the names ``imported_key`` is a variant of, each once."""
        return list(
            dict.fromkeys(
                value
                for key, value in index.candidates(imported_key)
                if self.matches(imported_key, key, maximum_edits)
            )
        )

    def matches(self, imported_key: str, name_key: str, maximum_edits: int) -> bool:
        """Whether ``imported_key`` is a variant of ``name_key``, within ``maximum_edits``."""
        if imported_key == name_key:
            return True
        imported_words = _words(imported_key)
        name_words = _words(name_key)
        if len(imported_words) != len(name_words):
            # Words run together or apart, but otherwise the same
            return _spaceless(imported_key) == _spaceless(name_key)
        edits = 0
        last = len(imported_words) - 1
        for i, (imported, name) in enumerate(zip(imported_words, name_words, strict=True)):
            if imported in (name, name + "s") or name == imported + "s":
                continue
            if _adds_suffix(imported, name):
                edits += 1
            else:
                # The last word says what kind of bird it is: another real one is another bird
                if i == last and imported in self._real_words and name in self._real_words:
                    return False
                if imported[0] != name[0]:
                    return False
                distance = edits_between(imported, name)
                if distance > allowed_edits(max(len(imported), len(name))) and not is_one_swap(
                    imported, name
                ):
                    return False
                edits += distance
            if edits > maximum_edits:
                return False
        return True


def _adds_suffix(first: str, second: str) -> bool:
    """Whether one word is the other with one of ``_SUFFIXES``."""
    shorter, longer = (first, second) if len(first) < len(second) else (second, first)
    return len(shorter) >= 4 and longer.startswith(shorter) and longer[len(shorter) :] in _SUFFIXES
