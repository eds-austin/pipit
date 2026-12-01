"""Write newer versions of the test mammals (tests/fixtures/btxm/test-mammals.btxm, Scythebill's
own export of the taxonomy in taxonomies.bsxm), for checking replacing a list's taxonomy with a
newer version against Scythebill (tools/oracle/ExtendedTaxonomyOracle.java):

- v2: every taxon has a new ID, the cave lion is now "Eurasian Cave Lion" (found by its
  scientific name), a leopard is new, and the taxonomy is renamed: every sighting maps.
- v3: v2 without the cave lion: its sighting can't be mapped.

    python -I tools/oracle/make_btxm_versions.py <test-mammals.btxm> <out dir>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

LEOPARD = """\
            <species name="pardus" id="spPanpar2">
              <common-name>Leopard</common-name>
              <checklists>KE,IN</checklists>
            </species>
"""


def main() -> int:
    v1 = Path(sys.argv[1]).read_text(encoding="utf-8")
    out = Path(sys.argv[2])
    v2 = re.sub(r'id="((?:sp|ssp)[A-Za-z]+)"', r'id="\g<1>2"', v1)
    v2 = v2.replace('name="Test Mammals"', 'name="Test Mammals 2"')
    v2 = v2.replace("<common-name>Cave Lion</common-name>",
                    "<common-name>Eurasian Cave Lion</common-name>")  # fmt: skip
    v2 = v2.replace(
        '            <species name="tigris"', LEOPARD + '            <species name="tigris"'
    )
    cave = re.search(
        r'            <species name="spelaea".*?            </species>\n', v2, re.DOTALL
    )
    assert cave is not None
    v3 = v2.replace(cave.group(0), "")
    (out / "test-mammals.v2.btxm").write_text(v2, encoding="utf-8")
    (out / "test-mammals.v3.btxm").write_text(v3, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
