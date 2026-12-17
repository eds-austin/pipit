"""Taxa for entry: the display taxonomy (AviList by default, or Clements), search ranked for
the place being entered, and how a chosen taxon is stored.

Sightings are always stored with base (Clements) IDs. A taxon chosen in AviList is stored
as its base mapping (``MappedTaxonomy.getMapping``): one taxon, a sp., or a base species
plus an AviList subspecies name - exactly what Scythebill stores.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from pipit.entry.commit import StoredTaxon
from pipit_taxonomy.search.normalize import index_words, normalize, query_text, split_words
from pipit_taxonomy.search.taxon_index import IndexKind, TaxonIndex
from pipit_taxonomy.search.word_separator import MAX_LENGTH_TO_SPLIT, boundaries
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType, full_name, parent_of_type, visit
from pipit_taxonomy.taxa.sighting_taxon import Resolved, SightingTaxon, SightingTaxonType

#: Checklist statuses that mean "expected here" (ranked first).
_EXPECTED = frozenset({"", "endemic", "introduced"})


@dataclass(frozen=True, slots=True)
class Match:
    taxon_id: str
    common_name: str
    scientific_name: str
    rank: str  # "species", "group", "subspecies"
    matched_name: str | None  # an alternate name that matched, if that was the match
    checklist_status: str | None  # None: not on the checklist (or no checklist)
    seen: bool  # the species is on the life list


class EntryTaxa:
    """One display taxonomy, ready for typing."""

    def __init__(self, base: Taxonomy, display: Taxonomy, index: TaxonIndex | None = None,
                 *, extended: str | None = None) -> None:  # fmt: skip
        self.base = base
        self.display = display
        #: One of the list's own taxonomies (mammals, say): its ID, under which its sightings
        #: are stored (``display`` is it). None for the birds.
        self.extended = extended
        self.index = index or TaxonIndex(display)
        self._order = {taxon.id: position for position, taxon in enumerate(display.walk())}
        self._codes = {
            taxon.account_id.lower(): taxon.id
            for taxon in display.walk()
            if taxon.account_id and not taxon.disabled
        }
        self._banding: dict[str, frozenset[str]] | None = None

    # ------------------------------------------------------------ storing

    def stored(self, taxon_id: str) -> StoredTaxon | None:
        """How a row is stored. Rows of several taxa ("a/b" a sp., "a+b" a hybrid) are
        stored as Scythebill stores them (``MappedTaxonomy.getMapping(SightingTaxon)``)."""
        for separator, factory in (("/", SightingTaxon.sp), ("+", SightingTaxon.hybrid)):
            if separator in taxon_id:
                parts = taxon_id.split(separator)
                if any(self.display.get(part) is None for part in parts):
                    return None
                chosen = factory(parts)
                if isinstance(self.display, MappedTaxonomy):
                    base = self.display.mapping_of(chosen)
                    if base is None:
                        return None
                else:
                    base = chosen
                positions = tuple(self._order[part] for part in parts)
                return StoredTaxon(base, self.extended, min(positions), positions,
                                   "sp" if separator == "/" else "hybrid")  # fmt: skip
        taxon = self.display.get(taxon_id)
        if taxon is None:
            return None
        if isinstance(self.display, MappedTaxonomy):
            mapping = self.display.mapping(taxon)
            if mapping is None:
                return None
            base_taxon = mapping
        else:
            base_taxon = SightingTaxon.single(taxon_id)
        return StoredTaxon(
            base_taxon, self.extended, self._order[taxon_id], (self._order[taxon_id],), "single"
        )

    def banding_species(self, query: str) -> frozenset[str]:
        """The species (never a subspecies or group) whose four-letter banding code, worked
        out from the common name (``alpha_code``), is ``query`` ("spno": Spotted Nothura).
        Several species can share one."""
        if self._banding is None:
            codes: dict[str, set[str]] = {}
            for taxon in self.display.walk():
                if taxon.type is TaxonType.SPECIES and taxon.common_name and not taxon.disabled:
                    code = alpha_code(taxon.common_name)
                    if code:
                        codes.setdefault(code, set()).add(taxon.id)
            self._banding = {code: frozenset(ids) for code, ids in codes.items()}
        return self._banding.get(query.strip().lower(), frozenset())

    def is_exact(self, query: str, taxon_id: str) -> bool:
        """Whether ``query`` names the taxon outright: a species' four-letter banding code
        ("mall", "amro", "bbwd"), its eBird code ("mallar3"), or its whole common or
        scientific name."""
        wanted = query.strip().lower()
        if not wanted:
            return False
        if self._codes.get(wanted) == taxon_id:
            return True
        taxon = self.display.get(taxon_id)
        if taxon is None:
            return False
        if taxon_id in self.banding_species(wanted):
            return True
        names = (taxon.common_name or "", full_name(taxon))
        return any(normalize(name) == normalize(wanted) for name in names if name)

    def order(self, taxon_id: str) -> int:
        parts = taxon_id.replace("+", "/").split("/")
        return min(self._order.get(part, len(self._order)) for part in parts)

    def row_id(self, stored: SightingTaxon) -> str | None:
        """The row ID in this display taxonomy for a stored (base) sighting taxon: one
        taxon's ID, "a/b" for a sp., "a+b" for a hybrid (the reverse of ``stored``,
        ``SightingTaxon.resolve`` in Scythebill). None if it can't be shown."""
        display = self.display
        resolved: Resolved | None
        try:
            if isinstance(display, MappedTaxonomy):
                resolved = display.resolve_into(stored)
            else:
                resolved = stored.resolve_internal(display)
        except (KeyError, ValueError):
            return None
        if resolved is None:
            return None
        if resolved.type is SightingTaxonType.SINGLE:
            return resolved.taxon.id
        separator = "+" if resolved.type is SightingTaxonType.HYBRID else "/"
        return separator.join(taxon.id for taxon in resolved.taxa)

    def subspecies_choices(self, taxon_id: str) -> list[str]:
        """What a row of one taxon can be made instead, as Scythebill's subspecies column
        offers it (``buildSubspeciesModel``): its species, then the species' groups and
        subspecies in taxonomic order, leaving out disabled ones. Empty for a sp., a hybrid,
        or a species without any."""
        taxon = self.display.get(taxon_id)
        if taxon is None or "/" in taxon_id or "+" in taxon_id:
            return []
        species = _species_of(taxon)
        if species.type is not TaxonType.SPECIES:
            return []
        choices: list[str] = []

        def add(visited: Taxon) -> bool:
            if visited is species or not visited.disabled:
                choices.append(visited.id)
            return True

        visit(species, add)
        return choices if len(choices) > 1 else []

    def subspecies_label(self, taxon_id: str) -> str:
        """A choice as Scythebill's ``SubspeciesToString`` shows it: "(Unspecified)" for the
        species; a group or subspecies by its common name less the species' ("Mexican"),
        after its own name unless they're the same; else "A.p.conboschas", indented under a
        group."""
        taxon = self.display.get(taxon_id)
        if taxon is None or taxon.type is TaxonType.SPECIES:
            return "(Unspecified)"
        species = _species_of(taxon)
        if taxon.common_name:
            name = taxon.common_name
            if species.common_name and name.startswith(species.common_name):
                name = name[len(species.common_name) :].strip()
            return name if name == taxon.name else f"{taxon.name} {name}"
        under_group = (
            taxon.type is TaxonType.SUBSPECIES
            and taxon.parent is not None
            and taxon.parent.type is TaxonType.GROUP
        )
        genus = parent_of_type(taxon, TaxonType.GENUS)
        return f"{'    ' if under_group else ''}{genus.name[0]}.{species.name[0]}.{taxon.name}"

    def status_after_swap(self, old_id: str, new_id: str, status: str) -> str:
        """A sighting's status once its taxon changes from ``old_id`` to ``new_id``
        (``updateSubspeciesOfCurrentItem``): a feral form makes it introduced, a domestic
        one domestic; leaving such a form clears either of those."""
        new, old = self.display.get(new_id), self.display.get(old_id)
        if new is not None and new.status == "IN":
            return "intro"
        if new is not None and new.status == "DO":
            return "domestic"
        if old is not None and old.status in ("IN", "DO") and status in ("intro", "domestic"):
            return "none"
        return status

    def names(self, taxon_id: str) -> tuple[str, str]:
        """(common, scientific) for a row: one taxon, a sp. ("a/b") or a hybrid ("a x b",
        with the multiplication sign)."""
        separator = "/" if "/" in taxon_id else " \u00d7 " if "+" in taxon_id else ""
        parts = taxon_id.replace("+", "/").split("/")
        taxa = [self.display.get(part) for part in parts]
        if any(taxon is None for taxon in taxa):
            return taxon_id, ""
        common = [t.common_name or full_name(t) for t in taxa if t is not None]
        scientific = [full_name(t) for t in taxa if t is not None]
        if not separator:
            return common[0], scientific[0]
        return separator.join(common), separator.join(scientific)

    # ------------------------------------------------------------ search

    def search(
        self,
        query: str,
        checklist: Mapping[str, str] | None = None,
        seen_species: frozenset[str] = frozenset(),
        limit: int = 50,
        *,
        scores: Mapping[str, int] | None = None,
        mix: bool = True,
        keep: Callable[[str], bool] | None = None,
    ) -> list[Match]:
        """Every taxon whose names match ``query`` (Scythebill's word-prefix rules), best
        first: exact names, eBird codes and species' banding codes (``banding_species``;
        with a checklist, only of species on it), then the closest fits to what was typed. Among
        those, with ``scores`` (pipit.entry.scorer), the highest score first, and the top
        species' best-scoring subspecies or group just after it (Scythebill's mixer,
        unless not ``mix``).
        Without, birds on the place's checklist (expected before rarities), then species
        already on the life list. Then species before groups and subspecies, then
        taxonomic order. With ``keep``, only the taxon ids it accepts, before ``limit``."""
        if not query.strip():
            return []
        found: dict[str, str | None] = {}
        for kind in IndexKind:
            alternate = kind in (IndexKind.ALTERNATE_COMMON, IndexKind.ALTERNATE_SCIENTIFIC)
            for entry in self.index.find(kind, query):
                if entry.taxon_id not in found or (
                    found[entry.taxon_id] is not None and not alternate
                ):
                    found[entry.taxon_id] = entry.name if alternate else None
        code_match = self._codes.get(query.strip().lower())
        if code_match is not None:
            found.setdefault(code_match, None)
        banded = self.banding_species(query)
        for taxon_id in banded:
            found.setdefault(taxon_id, None)
        wanted = normalize(query.strip())

        def score(taxon_id: str) -> tuple[int, ...]:
            taxon = self.display[taxon_id]
            species = _species_of(taxon)
            common = taxon.common_name or ""
            others = [full_name(taxon), found[taxon_id] or ""]
            # Only a bird's own common name (or, for species, any name or its eBird code)
            # makes an exact match: a subspecies listed under an old species name must not
            # beat the species ("bushtit").
            candidates = (common, *others) if taxon.type is TaxonType.SPECIES else (common,)
            # A banding code is exact for a species on the place's checklist (when there is
            # one): in California, "rock" is Rock Pigeon's start, not Australia's Rockwarbler.
            coded = taxon_id in banded and (checklist is None or taxon_id in checklist)
            exact = (
                taxon_id == code_match
                or coded
                or any(normalize(name) == wanted for name in candidates if name)
            )
            primary = match_quality(query, common) if common else _NO_MATCH
            other = min((match_quality(query, name) for name in others if name), default=_NO_MATCH)
            skips, split = min(primary, other)
            # A subspecies or group found only through another name comes after species.
            borrowed = taxon.type is not TaxonType.SPECIES and primary[0] != skips
            own = 0 if primary[0] == skips else 1  # the bird's own name beats other names
            kind = 0 if taxon.type is TaxonType.SPECIES or exact else 1
            first = (0 if exact else 1, 1 if borrowed else 0)
            last = (kind, split, self._order[taxon_id])
            if scores is not None:
                # From the start of a name, or not; then the score, as Scythebill ranks.
                return (*first, 0 if skips == 0 else 1, own, -scores.get(taxon_id, 0), skips,
                        *last)  # fmt: skip
            status = checklist.get(species.id) if checklist is not None else ""
            bucket = 0 if status in _EXPECTED else 1 if status is not None else 2
            seen = 0 if species.id in seen_species else 1
            return (*first, skips, own, bucket, seen, *last)

        ranked = sorted(found, key=score)
        if scores is not None and mix:
            ranked = self._mix(ranked, scores)
        if keep is not None:
            ranked = [taxon_id for taxon_id in ranked if keep(taxon_id)]
        ranked = ranked[:limit]
        return [
            self._match(taxon_id, found.get(taxon_id), checklist, seen_species)
            for taxon_id in ranked
        ]

    def _mix(self, ranked: list[str], scores: Mapping[str, int]) -> list[str]:
        """``SingleLocationSpeciesListPanel``'s mixer: after the first match, its
        best-scoring subspecies or group; when it's the only match, up to three."""
        if not ranked:
            return ranked
        below: list[str] = []
        pending = [self.display[ranked[0]]]
        while pending:
            taxon = pending.pop()
            if taxon.type is not TaxonType.SPECIES:
                below.append(taxon.id)
            pending.extend(reversed(taxon.children))
        scoring = [taxon_id for taxon_id in sorted(below, key=lambda t: -scores.get(t, 0))
                   if scores.get(taxon_id, 0) > 0]  # fmt: skip
        mixed = [ranked[0], *scoring[: 3 if len(ranked) == 1 else 1], *ranked[1:]]
        return list(dict.fromkeys(mixed))

    def _match(
        self,
        taxon_id: str,
        alternate: str | None,
        checklist: Mapping[str, str] | None,
        seen_species: frozenset[str],
    ) -> Match:
        taxon = self.display[taxon_id]
        species = _species_of(taxon)
        return Match(
            taxon_id=taxon_id,
            common_name=taxon.common_name or full_name(taxon),
            scientific_name=full_name(taxon),
            rank=taxon.type.xml_name,
            matched_name=alternate,
            checklist_status=None if checklist is None else checklist.get(species.id),
            seen=species.id in seen_species,
        )


_NO_MATCH = (99, 99999)


def match_quality(query: str, name: str) -> tuple[int, int]:
    """How well a query fits a name: (words skipped, split rank). (0, 0) is best: the query
    is a prefix of the first word, or its pieces are prefixes of consecutive words from the
    first ("amro" = AMerican RObin). Splits are tried in Scythebill's preferred order."""
    words = index_words(name, 5)
    entry = query_text(query)
    tokens = split_words(entry)
    splits = [tokens] if len(tokens) > 1 else []
    if len(tokens) <= 1 and entry:
        capped = entry[:MAX_LENGTH_TO_SPLIT]
        for split in boundaries(len(capped)):
            start = 0
            pieces = []
            for end in split:
                pieces.append(capped[start:end])
                start = end
            splits.append(pieces)
    best = _NO_MATCH
    for rank, pieces in enumerate(splits):
        position = 0
        skipped = 0
        for piece in pieces:
            while position < len(words) and not words[position].startswith(piece):
                position += 1
                skipped += 1
            if position == len(words):
                break
            position += 1
        else:
            best = min(best, (skipped, rank))
            if skipped == 0:
                break
    return best


def _species_of(taxon: Taxon) -> Taxon:
    current: Taxon | None = taxon
    while current is not None and current.type is not TaxonType.SPECIES:
        current = current.parent
    return current or taxon


def alpha_code(common_name: str) -> str:
    """The four-letter banding code birders use for a common name, by the usual rules: one
    word, its first four letters (Mallard: mall); two, two letters each (American Robin:
    amro); three, one, one and two (Red-tailed Hawk: rtha); four or more, the first letter
    of the first four (Black-bellied Whistling Duck: bbwd). Hyphens separate words;
    apostrophes and periods are dropped."""
    words = [w for w in re.split(r"[\s-]+", normalize(common_name).replace("'", "")) if w]
    letters = ["".join(ch for ch in word if ch.isalpha()) for word in words]
    letters = [word for word in letters if word]
    if not letters:
        return ""
    if len(letters) == 1:
        return letters[0][:4]
    if len(letters) == 2:
        return letters[0][:2] + letters[1][:2]
    if len(letters) == 3:
        return letters[0][:1] + letters[1][:1] + letters[2][:2]
    return "".join(word[0] for word in letters[:4])
