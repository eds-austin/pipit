"""Scientific names that are variants of another: with another Latin ending, or misspelled, but
not another taxon's epithet.

Ported from Scythebill ``ui/.../util/NearScientificNames.java``.
"""

from __future__ import annotations

from collections.abc import Callable

from pipit.imports.edit_distance import allowed_edits, edits_between
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType, visit


class NearScientificNames:
    """Finds taxa in a genus or species by epithet, knowing every epithet of a taxonomy."""

    def __init__(self, taxonomy: Taxonomy) -> None:
        #: Every taxon's epithets, and alternate scientific names' epithets, in lower case.
        self._real_epithets: set[str] = set()
        for taxon in taxonomy.walk():
            if taxon.type > TaxonType.SPECIES:
                continue
            # Groups' names may be several epithets ("tarapacensis/garleppi")
            self._real_epithets.update(part for part in taxon.name.lower().split("/") if part)
            for alternate in taxon.alternate_names:
                words = [word for word in alternate.lower().split(" ") if word]
                self._real_epithets.update(words[1:])

    def find_within(
        self, parent: Taxon, epithet: str, *, prefer_groups: bool, maximum_edits: int
    ) -> Taxon | None:
        """The one taxon within ``parent`` named ``epithet``, or a variant of it within
        ``maximum_edits``; None for none, or for several. With ``prefer_groups``, a subspecies
        of a group is its group: when species are lumped, a sighting only identified to species
        probably wasn't identified past the group."""
        # Each pass in turn, never two at once: Cinclodes albiventris and albidiventris are both
        # species, and a near match of one mustn't make the other ambiguous.
        epithet = epithet.lower()
        matches = _matches_within(parent, lambda taxon: taxon.name.lower() == epithet)
        if not matches:
            # Within a genus, another Latin ending is only a species': a subspecies' is too risky
            only_species = parent.type > TaxonType.SPECIES
            wanted = stem(epithet)
            matches = _matches_within(
                parent,
                lambda taxon: (
                    (not only_species or taxon.type is TaxonType.SPECIES)
                    and stem(taxon.name.lower()) == wanted
                ),
            )
        if not matches and maximum_edits > 0 and epithet not in self._real_epithets:
            matches = _matches_within(
                parent,
                lambda taxon: (
                    taxon.type is TaxonType.SPECIES
                    and _is_misspelling(epithet, taxon.name.lower(), maximum_edits)
                ),
            )
        if len(matches) != 1:
            return None
        match = matches[0]
        if (
            prefer_groups
            and match.type is TaxonType.SUBSPECIES
            and match.parent is not None
            and match.parent.type is TaxonType.GROUP
        ):
            match = match.parent
        return match


def _matches_within(parent: Taxon, matches: Callable[[Taxon], bool]) -> list[Taxon]:
    """The taxa within ``parent`` that match, not looking within a match."""
    found: list[Taxon] = []

    def visitor(taxon: Taxon) -> bool:
        if taxon is not parent and matches(taxon):
            found.append(taxon)
            return False
        return True

    visit(parent, visitor)
    return found


def _is_misspelling(epithet: str, name: str, maximum_edits: int) -> bool:
    if not epithet or not name or epithet[0] != name[0]:
        return False
    allowed = min(maximum_edits, allowed_edits(max(len(epithet), len(name))))
    return allowed > 0 and edits_between(epithet, name) <= allowed


def stem(epithet: str) -> str:
    """An epithet without its Latin ending, so that another gender ("galeata", "galeatus") or
    -i for -ii ("graellsi", "graellsii") is the same."""
    if len(epithet) <= 2:
        return epithet
    if len(epithet) > 4 and epithet.endswith(("orum", "arum")):
        return epithet[:-4]
    if epithet.endswith(("us", "um", "is", "or", "ii", "ae")):
        return epithet[:-2]
    if epithet[-1] in "eai":
        return epithet[:-1]
    return epithet
