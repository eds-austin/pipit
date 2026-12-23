"""Two more ways to start a place's checklist, with Scythebill's rules: from text you paste
(``CreateChecklistFromTextPanel`` with its ``FindSpeciesInText``), and from the species eBird
lists for the place (``EBirdSpeciesListApi``). Either gives the entries the checklist editor
opens with, unsaved, as ``checklist_from_sightings`` does.

From text (``ChecklistFromText``): each "Find species" looks for exact names in the text
(common and scientific, in the display taxonomy), removes what it finds and leaves the rest
to read; pressed again on the same text it tries alternate names, common ("Gray Jay") then
scientific ("Puffinus gravis"), as Scythebill's Try harder does. A name several taxa share is
not found. When a place the new checklist's place is inside has a checklist (its own or a
built-in one), only that checklist's species are looked for, and each found species takes its
status there (an endemic one is native here). Otherwise every species is native.

From eBird (``checklist_from_ebird``): eBird's species codes for the place (its hotspot or
its region) matched to Clements taxa, kept only if the nearest built-in checklist has them,
with its status (endemic included); everything native if there is none.

``SpeciesInText`` ports the parts of ``FindSpeciesInText`` these use: its word scanning
(up to five words at a time, longest first, with plurals: "Mallards"), sp. and hybrids
("Snow Goose x Ross's Goose"), and the exact and alternate-name searches. The fuzzy search
(``tertiarySearch``) isn't used here.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from pipit.query.checklists import Checklist, Checklists
from pipit.storage.checklist_ops import ChecklistEntry
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType, full_name
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

# ------------------------------------------------------------------ characters

#: Guava's ``CharMatcher.whitespace()``.
_WHITESPACE = frozenset(
    "\t\n\u000b\u000c\r \u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
    "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
)
_NOT_IN_WORD = (
    _WHITESPACE | frozenset("0123456789") | frozenset('-\u2010_,{}*\\|!@#$%^&";:.<>?=+`~')
)
_PLURAL_ENDINGS = frozenset("sxnerSXNER")
_REMOVED = frozenset("_- \"'\u2019\u2010()[]")
_MAX_BUFFER = 5


def normalize(text: str) -> str:
    """``toLowerCaseAndMore``: no spaces, hyphens, quotes or brackets, lower case, and a
    few spellings made one ("gray" is "grey", "geese" is "goose")."""
    text = "".join(char for char in text if char not in _REMOVED).lower()
    for old, new in (("gray", "grey"), ("colour", "color"), ("racquet", "racket"),
                     ("geese", "goose"), ("\u00f6", "oe"), ("\u00fc", "ue"),
                     ("\u00b4", "'")):  # fmt: skip
        text = text.replace(old, new)
    return text


def _trim_suffixes(alternate: str) -> str:
    """ "Mew Gull - in part" -> "Mew Gull"."""
    index = alternate.find(" -")
    return alternate[:index] if index > 0 else alternate


def _index_in(text: str, start: int, in_word: bool) -> int:
    for index in range(max(start, 0), len(text)):
        if (text[index] not in _NOT_IN_WORD) == in_word:
            return index
    return -1


def _trim_leading(text: str) -> str:
    """Leading whitespace other than newlines, removed."""
    index = 0
    while index < len(text) and text[index] in _WHITESPACE and text[index] != "\n":
        index += 1
    return text[index:]


def _append_trimming(builder: list[str], text: str) -> None:
    """``appendTrimmingWhitespace``: no more whitespace after whitespace (but newlines)."""
    last = next((chunk[-1] for chunk in reversed(builder) if chunk), None)
    if last is not None and last in _WHITESPACE and last != "\n":
        builder.append(_trim_leading(text))
    else:
        builder.append(text)


def _without_empty_lines(text: str) -> str:
    return "\n".join(line for line in text.split("\n") if not all(c in _WHITESPACE for c in line))


# ------------------------------------------------------------------ finding species


@dataclass(frozen=True, slots=True)
class Found:
    """One taxon found (``Resolved``): its display taxa, and "single", "sp" or "hybrid"."""

    ids: tuple[str, ...]
    kind: str = "single"

    @property
    def row_id(self) -> str:
        """As the checklist editor's rows name it: "a/b" a sp., "a+b" a hybrid."""
        return {"sp": "/", "hybrid": "+"}.get(self.kind, "").join(self.ids)


Search = Callable[[str], Found | None]


def _possibly(kind: str, ids: Iterable[str]) -> Found:
    """``newPossiblySpResolved`` / ``newPossiblyHybridResolved``: one taxon is itself."""
    unique = tuple(dict.fromkeys(ids))
    return Found(unique) if len(unique) == 1 else Found(unique, kind)


class SpeciesInText:
    """``FindSpeciesInText`` for one display taxonomy, its index limited to the species of
    ``checklist`` when one is given (``buildIndicesForTaxonomyFromChecklist``)."""

    def __init__(self, taxonomy: Taxonomy, checklist: Checklist | None = None) -> None:
        self.taxonomy = taxonomy
        self._common: defaultdict[str, set[str]] = defaultdict(set)
        self._scientific: defaultdict[str, set[str]] = defaultdict(set)
        self._alternate: defaultdict[str, set[str]] = defaultdict(set)
        self._alternate_scientific: defaultdict[str, set[str]] = defaultdict(set)
        if checklist is None:
            for taxon in taxonomy.walk():
                self._add(taxon)
        else:
            visited: set[str] = set()
            for sighting_taxon in checklist.statuses:
                for taxon_id in sighting_taxon.ids:
                    listed = taxonomy.get(taxon_id)
                    if listed is None:
                        continue
                    species = listed if listed.type is TaxonType.SPECIES else _species_of(listed)
                    if species.id not in visited:
                        visited.add(species.id)
                        self._add(species)

    def _add(self, taxon: Taxon) -> None:
        """``IndexBuilder.visitTaxon`` (genera, only for the fuzzy search, left out)."""
        if taxon.type not in (TaxonType.SPECIES, TaxonType.GROUP, TaxonType.SUBSPECIES):
            return
        if taxon.type is TaxonType.SPECIES:
            self._scientific[normalize(full_name(taxon))].add(taxon.id)
        if taxon.common_name is not None:
            self._common[normalize(taxon.common_name)].add(taxon.id)
        for alternate in taxon.alternate_common_names:
            # Single-word alternates ("Wren") cause trouble with family names: left out.
            trimmed = _trim_suffixes(alternate).strip()
            if " " in trimmed:
                self._alternate[normalize(trimmed)].add(taxon.id)
        for alternate in taxon.alternate_names:
            self._alternate_scientific[normalize(alternate)].add(taxon.id)

    # ------------------------------------------------------------ searches

    def primary_search(self) -> Search:
        """``primarySearch(onlySingletonMatches=true)``: exact common or scientific names
        one taxon has."""

        def search(possibility: str) -> Found | None:
            key = normalize(possibility)
            for names in (self._common, self._scientific):
                found = names.get(key, ())
                if len(found) == 1:
                    return Found((next(iter(found)),))
            return None

        return self._hybrids_and_sp(search)

    def secondary_search(self) -> Search:
        """``secondarySearch(onlySingletonMatches=true)``: alternate common names one taxon
        has, or if no taxon has it, alternate scientific names one taxon has."""

        def search(possibility: str) -> Found | None:
            key = normalize(possibility)
            found = self._alternate.get(key) or self._alternate_scientific.get(key, set())
            return Found((next(iter(found)),)) if len(found) == 1 else None

        return self._hybrids_and_sp(search)

    @staticmethod
    def _hybrids_and_sp(base: Search) -> Search:
        """``HandleHybridsAndSpTaxonSearch``: "a/b" a sp., "a x b" a hybrid, each part
        found by ``base`` back to front (common names: "Greater/Lesser Scaup") or front to
        back (scientific: "Bubulcus ibis/coromandus")."""

        def appending(parts: list[str]) -> list[str] | None:
            last = parts[-1]
            found = base(last)
            if found is None:
                return None
            ids = list(found.ids)
            for part in parts[:-1]:
                one = base(part)
                if one is None:
                    # Scythebill tries the last word of the last part appended ("Greater"
                    # + " Scaup"); its loop then ends (it looks for the whole name again).
                    space = last.rfind(" ")
                    one = base(part + last[space:]) if space > 0 else None
                if one is None:
                    return None
                ids.extend(one.ids)
            return ids

        def prepending(parts: list[str]) -> list[str] | None:
            first = parts[0]
            found = base(first)
            if found is None:
                return None
            ids = list(found.ids)
            for part in parts[1:]:
                name = part if " " in part else first[: first.find(" ") + 1] + part
                one = base(name)
                if one is None:
                    return None
                ids.extend(one.ids)
            return ids

        def strip(part: str) -> str:
            return part.strip("".join(_WHITESPACE))

        def search(possibility: str) -> Found | None:
            if possibility.find("/") > 0:
                parts = [strip(part) for part in possibility.split("/")]
                ids = appending(parts) or prepending(parts)
                return None if ids is None else _possibly("sp", ids)
            if " x " in possibility:
                parts = [strip(part) for part in possibility.split(" x ")]
                for found_ids in (appending(parts), prepending(parts)):
                    # Each side one taxon
                    if found_ids is not None and len(set(found_ids)) == len(parts):
                        return _possibly("hybrid", found_ids)
                return None
            return base(possibility)

        return search

    # ------------------------------------------------------------ the text

    def search(self, text: str, search: Search) -> tuple[list[Found], str]:
        """``search``: what ``search`` finds in ``text`` (each once), and the text left,
        without empty lines."""
        found: dict[Found, None] = {}
        unused: list[str] = []
        flushed = 0
        buffer: list[tuple[int, int]] = []

        def flush() -> None:
            nonlocal flushed
            size = len(buffer)
            start = buffer[0]
            for i in range(len(buffer) - 1, -1, -1):
                end = buffer[i]
                possibility = text[start[0] : end[1]]
                result = search(possibility)
                # Plurals: drop one, then two letters a plural can end in
                for _ in range(2):
                    if result is not None or len(possibility) <= 2:
                        break
                    if possibility[-1] not in _PLURAL_ENDINGS:
                        break
                    possibility = possibility[:-1]
                    result = search(possibility)
                if result is not None:
                    found[result] = None
                    del buffer[: i + 1]
                    _append_trimming(unused, text[flushed : start[0]])
                    flushed = end[1]
                    break  # not the shorter names inside it
            if len(buffer) == size:
                buffer.pop(0)

        word_start = _index_in(text, 0, in_word=True)
        while 0 <= word_start < len(text):
            word_end = _index_in(text, word_start, in_word=False)
            if word_end < 0:
                word_end = len(text)
            if word_end - word_start == 1 and text[word_start] != "x":
                while buffer:  # a trivial word ends the names
                    flush()
                word_start = _index_in(text, word_end, in_word=True)
                continue
            buffer.append((word_start, word_end))
            word_start = _index_in(text, word_end, in_word=True)
            if len(buffer) == _MAX_BUFFER:
                flush()
        while buffer:
            flush()
        _append_trimming(unused, text[flushed:])
        return list(found), _without_empty_lines("".join(unused))


def _species_of(taxon: Taxon) -> Taxon:
    current = taxon
    while current.type < TaxonType.SPECIES and current.parent is not None:
        current = current.parent
    return current


# ------------------------------------------------------------------ the checklist sources


def _nearest_above(checklists: Checklists, taxonomy: Taxonomy, xml_id: str) -> Checklist | None:
    """The checklist of the nearest place the place is inside (not its own)."""
    place = checklists.place(xml_id)
    parent = None if place is None else place.parent
    while parent is not None:
        found = checklists.checklist(taxonomy, parent)
        if found is not None:
            return found
        above = checklists.place(parent)
        parent = None if above is None else above.parent
    return None


def _entry_status(status: str | None) -> str | None:
    """A ``Checklist`` status ("RARITY_FROM_INTRODUCED") as an entry stores it."""
    if status is None or status == "NATIVE":
        return None
    return status.lower().replace("_", "-")


class ChecklistFromText:
    """``CreateChecklistFromTextPanel`` for one place: the species found so far, and which
    search the next "Find species" uses."""

    def __init__(self, taxonomy: Taxonomy, base: Taxonomy, checklists: Checklists,
                 xml_id: str, store: Callable[[str], SightingTaxon | None]) -> None:  # fmt: skip
        """``store``: a display row ("a", "a/b", "a+b") as its base taxon
        (``getSightingTaxonInBaseTaxonomy``; ``EntryTaxa.stored``)."""
        self.taxonomy = taxonomy
        self.base = base
        self.checklist = _nearest_above(checklists, taxonomy, xml_id)
        self._finder = SpeciesInText(taxonomy, self.checklist)
        self._store = store
        self.found: dict[SightingTaxon, None] = {}
        self.trying_harder = False  # the next search: alternate names (Try harder)

    def text_changed(self) -> None:
        """Typing more starts again with exact names (Add more)."""
        self.trying_harder = False

    def find(self, text: str) -> tuple[int, int, str]:
        """One "Find species" on ``text``: how many it found, how many of them are new,
        and the text left."""
        search = self._finder.secondary_search() if self.trying_harder else (
            self._finder.primary_search()
        )  # fmt: skip
        results, remaining = self._finder.search(text, search)
        before = len(self.found)
        for result in results:
            stored = self._store(result.row_id)
            if stored is not None:
                self.found[stored] = None
        self.trying_harder = True
        return len(results), len(self.found) - before, remaining

    def entries(self) -> list[ChecklistEntry]:
        """The checklist (OK): each found taxon with its status on the checklist above, or
        native (endemic there is native here)."""
        entries = []
        for taxon in self.found:
            status = None
            if self.checklist is not None:
                shown = _into(self.taxonomy, taxon)
                found = None if shown is None else self.checklist.status(shown)
                status = None if found == "ENDEMIC" else _entry_status(found)
            entries.append(ChecklistEntry(taxon, status))
        return entries


def _into(taxonomy: Taxonomy, taxon: SightingTaxon) -> SightingTaxon | None:
    """``resolve(taxonomy).getSightingTaxon()``."""
    if isinstance(taxonomy, MappedTaxonomy):
        resolved = taxonomy.resolve_into(taxon)
        return None if resolved is None else resolved.sighting_taxon
    return taxon


def checklist_from_ebird(
    clements: Taxonomy, checklists: Checklists, xml_id: str, codes: Iterable[str], *,
    hotspot: bool,
) -> list[ChecklistEntry]:  # fmt: skip
    """``EBirdSpeciesListApi.fetch`` given eBird's answer (its species codes): a place
    with a checklist of its own (not a hotspot) gives that one; otherwise each Clements
    taxon with one of the codes, with its status on the nearest built-in checklist (and
    left out if not on it), or native if there is none."""
    own = None if hotspot else checklists.checklist(clements, xml_id)
    if own is not None:
        return [ChecklistEntry(taxon, _entry_status(status))
                for taxon, status in own.statuses.items()]  # fmt: skip
    wanted = set(codes)
    nearest = checklists.nearest_built_in(clements, xml_id)
    entries = []
    for taxon in clements.walk():
        if taxon.account_id is None or taxon.account_id not in wanted:
            continue
        single = SightingTaxon.single(taxon.id)
        if nearest is None:
            entries.append(ChecklistEntry(single))
        else:
            status = nearest.status(single)
            if status is not None:
                entries.append(ChecklistEntry(single, _entry_status(status)))
    return entries
