"""Write tests/fixtures/bsxm/ticks.bsxm: the Costa Rica trip (tests/fixtures/bsxm/trip_report.bsxm)
with more to count for total ticks (tools/oracle/PrintOracle.java's ticks mode):

- sightings in many built-in countries and states, one to three species each, so many places
  tie on their species count and TotalTicksPanel's list falls back to its HashMap's order;
- every special case of TotalTicksProcessor's buckets: states counted as a country
  (Galápagos, Saint Pierre and Miquelon, San Andrés), pseudo-countries counted as their
  country (Svalbard, Norfolk Island, Christmas Island, the US Minor Outlying Islands),
  offshore regions counted as a state (Macquarie Island, Easter Island, Socotra, Prince
  Edward and Marion Islands), a country inside another (England, Puerto Rico), and countries
  the list has twice (the United States, Russia, Indonesia);
- counties of the user's own in Washington and Hawaii;
- a sp. of two species, which isn't counted.

    python -I tools/oracle/make_ticks_fixture.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"
SPECIES = ("spColum1pas", "spHylommom", "spGalburuf", "spBombyced", "spAulacpra", "spTytofur",
           "spTityrinq", "spSarcopap", "spPhaet2aet", "spPassedom", "spNotho1bon",
           "spMicro3cup", "spHelio4ful", "spSulasul")  # fmt: skip
PLACES = ("_ct_nicara", "_ct_panama", "_ct_mexico", "_ct_canada", "_ct_colomb", "_ct_ecuado",
          "_ct_galisl", "_ct_finlan", "_ct_france", "_ct_norway", "_ct_svalba", "_ct_sapiam",
          "_ct_sapysc", "_usst_pueric", "_ct_socotr", "_ct_yemen", "_ct_macisl", "_ct_norisl",
          "_ct_chrisl", "_ct_austra", "_ct_easisl", "_ct_chile", "_ct_unsmoi", "_ct_indone",
          "_ct_indone1", "_ct_russia", "_ct_russia1", "_scyco_GB-ENG", "_ct_unikin",
          "_ct_preami", "_ct_unista1", "_ct_unista2", "_usst_hawaii", "_usst_oregon",
          "_usst_washin", "kingco", "clalco", "pierco", "honoco")  # fmt: skip
WASHINGTON = '        <state id="_usst_washin" name="Washington" ebirdCode="WA"/>'
HAWAII = '        <state id="_usst_hawaii" name="Hawaii" ebirdCode="HI"/>'


def main() -> int:
    text = (BSXM / "trip_report.bsxm").read_text(encoding="utf-8")
    for line, counties in ((WASHINGTON, (("kingco", "King County"), ("clalco", "Clallam County"),
                                         ("pierco", "Pierce County"))),
                           (HAWAII, (("honoco", "Honolulu County"),))):  # fmt: skip
        assert line in text, line
        indent = line[: len(line) - len(line.lstrip())]
        opened = line.removesuffix("/>") + ">"
        inner = [f'{indent}  <county id="{xml_id}" name="{name}"/>' for xml_id, name in counties]
        text = text.replace(line, "\n".join([opened, *inner, f"{indent}</state>"]))
    added = []
    for i, place in enumerate(PLACES):
        for j in range(1 + i % 3):
            taxon = SPECIES[(i * 5 + j * 3) % len(SPECIES)]
            added.append(f'  <sighting taxon="{taxon}" loc="{place}" date="2025-03-{1 + j:02d}"'
                         ' count="1"/>')  # fmt: skip
    added.append('  <sighting sp="spTytofur,spSulasul" loc="_ct_mexico" date="2025-03-04"/>')
    lines = text.split("\n")
    last = max(i for i, line in enumerate(lines) if line.startswith("  <sighting "))
    lines[last + 1 : last + 1] = added
    out = BSXM / "ticks.bsxm"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {out}: {len(added)} sightings added at {len(PLACES)} places")
    return 0


if __name__ == "__main__":
    sys.exit(main())
