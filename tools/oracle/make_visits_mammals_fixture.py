"""Write tests/fixtures/bsxm/visits_mammals.bsxm: the visits fixture plus the test mammals (from
edge_cases.bsxm) and mammal sightings, for checking Enter sightings in a list's own taxonomy
against Scythebill (tools/oracle/EditVisit.java with the mammals as its display):

- at Lake Merritt on 2026-08-08 08:00 (the visit the bird cases edit): a tiger, a lion, a
  jaguar, an Asiatic lion (a subspecies) and a lion/jaguar sp., out of taxonomic order;
- a visit of only mammals: Muir Woods on 2026-10-10 07:00, a cave lion and a lion.

    python -I tools/oracle/make_visits_mammals_fixture.py <out.bsxm>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"
MAMMALS = "".join(
    f'  <sighting taxonomy="test-mammals" {attributes}\n'
    for attributes in (
        'taxon="spPantig" loc="lakmer" date="2026-08-08" time="08:00" count="1"/>',
        'taxon="spPanleo" loc="lakmer" date="2026-08-08" time="08:00" count="2">Pride</sighting>',
        'taxon="spPanonc" loc="lakmer" date="2026-08-08" time="08:00"/>',
        'taxon="sspPanleoper" loc="lakmer" date="2026-08-08" time="08:00" count="1"/>',
        'sp="spPanleo,spPanonc" loc="lakmer" date="2026-08-08" time="08:00"/>',
        'taxon="spPanspe" loc="muiwoo" date="2026-10-10" time="07:00" count="1"/>',
        'taxon="spPanleo" loc="muiwoo" date="2026-10-10" time="07:00"/>',
    )
)


def main() -> int:
    visits = (BSXM / "visits.bsxm").read_text(encoding="utf-8")
    edge = (BSXM / "edge_cases.bsxm").read_text(encoding="utf-8")
    taxonomy = re.search(r"  <taxonomy .*?\n  </taxonomy>\n", edge, re.DOTALL)
    assert taxonomy is not None
    header_end = visits.index("\n", visits.index("<report-set")) + 1
    text = visits[:header_end] + taxonomy.group(0) + visits[header_end:]
    first_visit = text.index("  <visit-info ")
    text = text[:first_visit] + MAMMALS + text[first_visit:]
    Path(sys.argv[1]).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
