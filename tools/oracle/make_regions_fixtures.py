"""Write the test mammals (tests/fixtures/btxm/test-mammals.btxm) with regions, the places a
regional taxonomy covers, for checking them against Scythebill (tools/oracle/run.sh):

- regions.unordered.btxm: out of order, with spaces, empty entries, a repeat and an exclusion;
- regions.shipped.btxm: the ID of a taxonomy Scythebill ships, saved before there were regions;
- regions.shipped_empty.btxm: another such ID, with an empty attribute (no regions);
- taxonomies_regions.bsxm: taxonomies.bsxm with all three as its own taxonomies.

    python -I tools/oracle/make_regions_fixtures.py <btxm dir> <bsxm dir>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

UNORDERED = ' regions="US, CA,,-US-HI , US,"'
CASES = {
    "unordered": ("test-mammals", UNORDERED),
    "shipped": ("OdonataNA", ""),
    "shipped_empty": ("United Kingdom Bees", ' regions=""'),
}


def main() -> int:
    btxm, bsxm = Path(sys.argv[1]), Path(sys.argv[2])
    mammals = (btxm / "test-mammals.btxm").read_text(encoding="utf-8")
    embedded = []
    for name, (taxonomy_id, regions) in CASES.items():
        text = mammals.replace('id="test-mammals"', f'id="{taxonomy_id}"', 1)
        text = text.replace('accountLinkTitle="Example"', f'accountLinkTitle="Example"{regions}', 1)
        (btxm / f"regions.{name}.btxm").write_text(text, encoding="utf-8")
        taxonomy = re.search(r"  <taxonomy .*?\n  </taxonomy>\n", text, re.DOTALL)
        assert taxonomy is not None
        embedded.append(taxonomy.group(0))
    report = (bsxm / "taxonomies.bsxm").read_text(encoding="utf-8")
    start = report.index("  <taxonomy ")
    end = report.index("  </taxonomy>\n") + len("  </taxonomy>\n")
    (bsxm / "taxonomies_regions.bsxm").write_text(
        report[:start] + "".join(embedded) + report[end:], encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
