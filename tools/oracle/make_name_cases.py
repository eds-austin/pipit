"""Write the imported names NameOracle.java and Pipit both look up.

    python -I tools/oracle/make_name_cases.py <pack.sqlite> <names.tsv> [names per kind]

Tab-separated: common name, scientific name, subspecies. Names picked by hand for each rule,
then misspellings, swaps, old names and changed Latin endings of names sampled from both
taxonomies (fixed seed). For a wider check that isn't kept, ask for thousands per kind.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType, full_name

BY_HAND = [
    # Misspelled, and swaps of two letters
    ("Malard", "", ""), ("Phillipine Collared-Dove", "", ""), ("Epaulette Oriole", "", ""),
    ("Yellow Warlber", "", ""), ("Mute Sawn", "", ""), ("Virginia Rali", "", ""),
    ("Mute Sanw", "", ""), ("", "Accipiter nusus", ""), ("", "Accipiter niuss", ""),
    ("", "Accipiter visus", ""), ("Swainsons Hawk", "", ""), ("Red-taled Hawk", "", ""),
    # Another bird's name, not a misspelling
    ("Australian Crane", "", ""), ("Little Thornbird", "", ""), ("", "Puffinus gravis", ""),
    ("", "Accipiter nanus", ""), ("", "Lanius excubitorius", ""),
    # An exact alternate name near another bird's
    ("Common Teal", "", ""), ("Common Teal", "Anas crecca", ""), ("Yellow Warbler", "", ""),
    ("Yellow Warbler", "Dendroica petechia", ""), ("Yellow Warbler", "Setophaga petechia", ""),
    # "- in part" names, hyphens and spaces
    ("Rufous Shrikethrush", "", ""), ("Rufous Shrike-thrush", "", ""),
    ("Rufous Shrike-thrush - in part", "", ""), ("Mountain Greenbul", "", ""),
    ("Black faced Cuckooshrike", "", ""), ("Cuzco Brush-Finch", "", ""),
    # Another Latin ending
    ("", "Struthio camelus", "massaica"), ("", "Rhea pennata", "pennatus"),
    ("", "Struthio molybdophanes", "massaica"), ("", "Larus fuscus", "graellsi"),
    ("", "Larus fuscus", "graellsii/fuscus"), ("", "Grus paradiseus", ""),
    # Old scientific names
    ("", "Colluricincla ferruginea", ""), ("", "Vanellus cayennensis", ""),
    ("", "Dendroica coronata", ""), ("", "Parus atricapillus", ""),
    # Good and doubtful pairs
    ("Greater Rhea", "Rheus nonexistens", ""), ("Greater Rhea", "Rhea pennata", ""),
    ("House Bunting", "Emberiza striolata", ""), ("Malard", "Anas platyrhynchos", ""),
    ("Mallrad", "Anas platyrynchos", ""), ("Gray Heron", "Ardea herodias", ""),
    # Forms, sp. and hybrids
    ("Rock Pigeon (Feral Pigeon)", "", ""), ("Rock Pigeon (Domestic type)", "", ""),
    ("Greater/Lesser Scaup", "", ""), ("Lesser x Greater Rhea (hybrid)", "", ""),
    ("Baltimore x Bullock's Oriole", "", ""), ("Baltimroe x Bullocks Oriole", "", ""),
    ("", "Bubulcus ibis/coromandus", ""), ("", "Anas platyrhynchos x rubripes", ""),
    ("Brewster's Warbler", "", ""), ("Lawrence's Warbler (hybrid)", "", ""),
    ("Sutton's Warbler (hybrid)", "", ""),
    # Accents, spellings and nothing much
    ("Apurímac Brushfinch", "", ""), ("Grey-headed Chickadee", "", ""),
    ("Mrs Moreaus Warbler", "", ""), ("Wren", "", ""), ("Rial", "", ""), ("Nosuch Bird", "", ""),
    ("", "Nosuchia", ""), ("", "Anas sp.", ""), ("", "Anas", ""),
]  # fmt: skip
LETTERS = "abcdefghijklmnopqrstuvwxyz"
ENDINGS = ("us", "a", "um", "is", "e", "i", "ii", "ae", "orum")


def _changed(rng: random.Random, text: str) -> str:
    """A letter other than the first dropped, added, changed or swapped with the next."""
    places = [i for i in range(1, len(text) - 1) if text[i].isalpha() and text[i + 1].isalpha()]
    if not places:
        return text
    i = rng.choice(places)
    match rng.randrange(4):
        case 0:
            return text[:i] + text[i + 1 :]
        case 1:
            return text[:i] + rng.choice(LETTERS) + text[i:]
        case 2:
            return text[:i] + rng.choice(LETTERS) + text[i + 1 :]
        case _:
            return text[:i] + text[i + 1] + text[i] + text[i + 2 :]


def _other_ending(rng: random.Random, epithet: str) -> str:
    for ending in ("us", "um", "is", "ii", "ae", "a", "e", "i"):
        if epithet.endswith(ending) and len(epithet) > len(ending) + 2:
            return epithet[: -len(ending)] + rng.choice(ENDINGS)
    return epithet + "us"


def _sampled(rng: random.Random, taxonomy: Taxonomy, size: int) -> list[tuple[str, str, str]]:
    taxa = [taxon for taxon in taxonomy.walk() if taxon.type <= TaxonType.SPECIES]
    species = [taxon for taxon in taxa if taxon.type is TaxonType.SPECIES]
    named = [taxon for taxon in species if taxon.common_name]
    subspecies = [taxon for taxon in taxa if taxon.type is TaxonType.SUBSPECIES]
    commons = sorted({name for taxon in taxa for name in taxon.alternate_common_names})
    scientifics = sorted({name for taxon in taxa for name in taxon.alternate_names})

    def some[T](items: list[T]) -> list[T]:
        return rng.sample(items, min(size, len(items)))

    def species_name(taxon: Taxon) -> str:
        while taxon.type < TaxonType.SPECIES and taxon.parent is not None:
            taxon = taxon.parent
        return full_name(taxon)

    rows: list[tuple[str, str, str]] = []
    for taxon in some(named):
        assert taxon.common_name is not None
        rows.append((_changed(rng, taxon.common_name), "", ""))
    for taxon in some(named):
        assert taxon.common_name is not None
        rows.append((_changed(rng, _changed(rng, taxon.common_name)), "", ""))
    for taxon in some(named):
        assert taxon.common_name is not None
        rows.append((_changed(rng, taxon.common_name), _changed(rng, full_name(taxon)), ""))
    for taxon in some(species):
        genus, epithet = full_name(taxon).split(" ", 1)
        rows.append(("", f"{genus} {_changed(rng, epithet)}", ""))
        rows.append(("", f"{genus} {_other_ending(rng, epithet)}", ""))
    rows += [(name, "", "") for name in some(commons)]
    rows += [(_changed(rng, name), "", "") for name in some(commons)]
    rows += [("", name, "") for name in some(scientifics)]
    rows += [("", _changed(rng, name), "") for name in some(scientifics)]
    for taxon in some(subspecies):
        rows.append(("", species_name(taxon), _other_ending(rng, taxon.name)))
        rows.append(("", species_name(taxon), _changed(rng, taxon.name)))
    return rows


def main() -> None:
    out = Path(sys.argv[2])
    size = int(sys.argv[3]) if len(sys.argv) > 3 else 25
    rng = random.Random(93)
    with DataPack(Path(sys.argv[1])) as pack:
        clements, avilist = pack.load_base_and_avilist()
    rows = [*BY_HAND, *_sampled(rng, clements, size), *_sampled(rng, avilist, size)]
    out.write_text("".join("\t".join(row) + "\n" for row in dict.fromkeys(rows)), encoding="utf-8")


if __name__ == "__main__":
    main()
