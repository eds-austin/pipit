"""Write tests/fixtures/bsxm/taxonomies.bsxm: the trips fixture plus the test mammal taxonomy
(from edge_cases.bsxm) and mammal sightings, for checking deleting a list's taxonomy against
Scythebill (tools/oracle/TaxonomyOps.java) and browsing it:

- a lion at Lake Merritt on 2026-01-01 08:00, a visit with birds and its own details;
- a cave lion at Kent on 2026-09-09 09:00, a visit of only mammals, with its own details;
- a lion on the Coast trip, undated, and an Asiatic lion (a subspecies) in the Dunes.

    python -I tools/oracle/make_taxonomies_fixture.py <out.bsxm>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"

MAMMALS = "".join(
    f'  <sighting taxonomy="test-mammals" {attributes}/>\n'
    for attributes in (
        'taxon="spPanleo" loc="lakmer" date="2026-01-01" time="08:00" count="2"',
        'taxon="spPanspe" loc="kent" date="2026-09-09" time="09:00"',
        'taxon="spPanleo" loc="coast" trip="coast"',
        'taxon="sspPanleoper" loc="dunes" date="2026-07-07" count="1"',
    )
)
MAMMAL_VISIT = """\
  <visit-info loc="kent" date="2026-09-09" time="09:00" observationType="incidental">
    <comments>mammals only</comments>
  </visit-info>
"""


def main() -> int:
    trips = (BSXM / "trips.bsxm").read_text(encoding="utf-8")
    edge = (BSXM / "edge_cases.bsxm").read_text(encoding="utf-8")
    taxonomy = re.search(r"  <taxonomy .*?\n  </taxonomy>\n", edge, re.DOTALL)
    assert taxonomy is not None
    header_end = trips.index("\n", trips.index("<report-set")) + 1
    text = trips[:header_end] + taxonomy.group(0) + trips[header_end:]
    first_visit = text.index("  <visit-info ")
    text = text[:first_visit] + MAMMALS + text[first_visit:]
    first_upgrade = text.index("  <one-time-upgrade>")
    text = text[:first_upgrade] + MAMMAL_VISIT + text[first_upgrade:]
    Path(sys.argv[1]).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
