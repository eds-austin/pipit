"""Write tests/fixtures/bsxm/queries_mammals.bsxm: the queries fixture plus a list taxonomy of
made-up mammals and sightings of them, for checking queries and reports in a list's own
taxonomy against Scythebill. Seeded, so it is the same every time.

The taxonomy ("test-mammals-q") has 4 orders, 12 families, 36 genera and 150 species, a
quarter of them with two or three subspecies; IUCN statuses; and checklists of the places'
countries and states (some native, some introduced, rare or extinct). The sightings retarget
about 1,200 of the birds' sightings (so they share places, dates, visits, trips, observers,
flags, statuses and notes), plus a few sp. and hybrids.

    python -I tools/oracle/make_mammals_fixture.py <queries.bsxm> <out.bsxm>
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path

TAXONOMY_ID = "test-mammals-q"
ORDERS = ("Rodentia", "Carnivora", "Chiroptera", "Artiodactyla")
SYLLABLES = ("ba", "co", "da", "fe", "gi", "ka", "lo", "mi", "nu", "pa", "ri", "so", "ta", "vi")
KINDS = ("Shrew", "Mouse", "Vole", "Bat", "Fox", "Deer", "Squirrel", "Weasel", "Marten")
ADJECTIVES = ("Northern", "Western", "Pale", "Dusky", "Long-tailed", "Little", "Great",
              "Mountain", "Desert", "Forest", "Spotted", "Grey")  # fmt: skip
STATUSES = ("LC",) * 10 + ("NT", "VU", "EN", "CR", "EX", "DD")
PLACES = ("US", "US-WA", "US-OR", "US-ID", "US-MT", "CA", "MX")
SUFFIXES = ("",) * 6 + ("(I)", "(R)", "(E)", "(EX)", "(ES)")


def _word(generator: random.Random, parts: int) -> str:
    return "".join(generator.choice(SYLLABLES) for _ in range(parts))


def taxonomy(generator: random.Random) -> tuple[str, list[str], list[str]]:
    """The <taxonomy> XML, its species IDs and its subspecies IDs."""
    lines = [
        f'  <taxonomy xmlns="http://www.adamwiner.com/checklist/1.0" id="{TAXONOMY_ID}" '
        'name="Test Mammals Q" accountUrlFormat="https://example.org/m/{id}" '
        'accountLinkTitle="Example">',
        "    <additional-credit>Made up for query tests</additional-credit>",
        '    <class name="Mammalia" id="clMam">',
        "      <common-name>Mammals</common-name>",
    ]
    species_ids: list[str] = []
    subspecies_ids: list[str] = []
    used: set[str] = set()
    for o, order in enumerate(ORDERS):
        lines.append(f'      <order name="{order}" id="or{o}">')
        for f in range(3):
            family = _word(generator, 3).capitalize() + "idae"
            lines.append(f'        <family name="{family}" id="fa{o}{f}">')
            lines.append(f"          <common-name>{family[:-4]}s</common-name>")
            for g in range(3):
                genus = _word(generator, 3).capitalize()
                lines.append(f'          <genus name="{genus}" id="ge{o}{f}{g}">')
                for s in range(generator.choice((3, 4, 5))):
                    if len(species_ids) >= 150:
                        break
                    name = _word(generator, 3)
                    taxon_id = f"sp{o}{f}{g}{s}"
                    common = f"{generator.choice(ADJECTIVES)} {generator.choice(KINDS)}"
                    while common in used:
                        common = f"{generator.choice(ADJECTIVES)} {common}"
                    used.add(common)
                    species_ids.append(taxon_id)
                    lines.append(f'            <species name="{name}" id="{taxon_id}">')
                    lines.append(f"              <common-name>{common}</common-name>")
                    status = generator.choice(STATUSES)
                    if status != "LC":
                        lines.append("              <metadata>")
                        lines.append(f"                <status>{status}</status>")
                        lines.append("              </metadata>")
                    codes = generator.sample(PLACES, generator.randint(1, 4))
                    lines.append(
                        "              <checklists>"
                        + ",".join(code + generator.choice(SUFFIXES) for code in codes)
                        + "</checklists>"
                    )
                    if generator.random() < 0.25:
                        for k in range(generator.choice((2, 3))):
                            ssp_id = f"ssp{o}{f}{g}{s}{k}"
                            subspecies_ids.append(ssp_id)
                            lines.append(f'              <subspecies name="{_word(generator, 2)}'
                                         f'{k}" id="{ssp_id}"/>')  # fmt: skip
                    lines.append("            </species>")
                lines.append("          </genus>")
            lines.append("        </family>")
        lines.append("      </order>")
    lines += ["    </class>", "  </taxonomy>"]
    return "\n".join(lines) + "\n", species_ids, subspecies_ids


def main() -> int:
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    generator = random.Random(2027)
    text = source.read_text(encoding="utf-8")
    xml, species, subspecies = taxonomy(generator)
    birds = [
        line
        for line in re.findall(r"  <sighting taxon=\"[^\"]+\"[^\n]*\n", text)
        if line.endswith(("/>\n", "</sighting>\n"))
    ]  # one-line sightings only
    mammals: list[str] = []
    for line in generator.sample(birds, 1200):
        roll = generator.random()
        if roll < 0.03:
            parts = ",".join(sorted(generator.sample(species, 2)))
            taxon = f'sp="{parts}"'
        elif roll < 0.15 and subspecies:
            taxon = f'taxon="{generator.choice(subspecies)}"'
        else:
            taxon = f'taxon="{generator.choice(species[:120])}"'  # some species never seen
        mammals.append(re.sub(r'taxon="[^"]+"', f'taxonomy="{TAXONOMY_ID}" {taxon}', line, count=1))
    header_end = text.index("\n", text.index("<report-set")) + 1
    text = text[:header_end] + xml + text[header_end:]
    last = text.rindex("  <sighting ")
    after = text.index("\n", last) + 1
    if text[last:after].endswith("/>\n") or "</sighting>" in text[last:after]:
        text = text[:after] + "".join(mammals) + text[after:]
    else:
        raise SystemExit("unexpected sighting layout")
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
