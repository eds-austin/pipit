"""Write tests/fixtures/bsxm/checklist_sightings.bsxm: the locations fixture plus sightings
for checking a checklist made from your sightings against Scythebill
(tools/oracle/ChecklistOps.java "sightings:LOC", CreateChecklistPanel.yourSightings).

In the Bay Area (Lake Merritt, Point Reyes and its Lighthouse) and outside it (Muir Woods,
Kent), by three observers or none:
- Mallard: the species as provisionally introduced, then its subspecies conboschas (uncertain, then
  introduced) and platyrhynchos (plain), each replacing the species' status in turn;
- American Black Duck: only sightings that decide nothing (domestic, dead);
- Great Egret: only as a group, introduced but not established;
- Snowy Egret: not by me, then better view desired; and a sp. of two of its subspecies
  (provisionally introduced), which becomes Snowy Egret again;
- a Mallard / American Black Duck sp. (plain) and hybrid (introduced);
- Red-tailed Hawk at Muir Woods and Ruddy Duck in Kent (outside the Bay Area), and an
  unplaced Osprey.

    python -I tools/oracle/make_checklist_sightings_fixture.py <out.bsxm>
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.repository import new_sighting_uuid

BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"

#: (kind, taxa, place, status, observers)
SIGHTINGS = [
    ("single", ["spAnaspla"], "lakmer", "provisionallyIntroduced", []),
    ("single", ["sspAnasplacon"], "lakmer", "idUncertain", ["ann"]),
    ("single", ["sspAnasplacon"], "poirey", "intro", []),
    ("single", ["sspAnasplapla"], "bayare", "none", ["ann", "ben"]),
    ("single", ["spAnasrub"], "lakmer", "domestic", []),
    ("single", ["spAnasrub"], "lighth", "dead", ["ben"]),
    ("single", ["grArdeaalbegr"], "lighth", "notEstablished", []),
    ("single", ["spEgretthu"], "poirey", "notByMe", ["ben"]),
    ("single", ["spEgretthu"], "lighth", "bvd", ["ann"]),
    ("sp", ["sspEgretthubre", "sspEgretthuthu"], "lakmer", "provisionallyIntroduced", []),
    ("sp", ["spAnaspla", "spAnasrub"], "bayare", "none", []),
    ("hybrid", ["spAnaspla", "spAnasrub"], "lakmer", "intro", ["ann"]),
    ("single", ["spButeo1jam"], "muiwoo", "none", []),
    ("single", ["spOxyurjam"], "kent", "none", []),
    ("single", ["spPandihal"], None, "none", []),
]


class _AnyTaxon:
    def __contains__(self, item: object) -> bool:
        return True


def main() -> int:
    out = Path(sys.argv[1])
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "t.pipit"
        import_bsxm(BSXM / "locations.bsxm", path, "clements2026", _AnyTaxon())
        with ListDatabase.open(path) as database, database.action("fixture") as c:
            c.execute("DELETE FROM sightings")
            for order, (xml_id, name, abbreviation) in enumerate(
                [("ann", "Ann", "AB"), ("ben", "Ben", "BC")]
            ):
                c.execute("INSERT INTO users(xml_id, name, abbreviation, ord) VALUES (?, ?, ?, ?)",
                          (xml_id, name, abbreviation, order))  # fmt: skip
            for order, (kind, taxa, place, status, users) in enumerate(SIGHTINGS):
                cursor = c.execute(
                    "INSERT INTO sightings(ord, kind, taxon_id, location_xml_id, date, date_y, "
                    "status, uuid) VALUES (?, ?, ?, ?, '2026', 2026, ?, ?)",
                    (
                        order,
                        kind,
                        taxa[0] if kind == "single" else None,
                        place,
                        status,
                        new_sighting_uuid(),
                    ),
                )
                if kind != "single":
                    c.executemany(
                        "INSERT INTO sighting_taxa(sighting_id, ord, taxon_id) VALUES (?, ?, ?)",
                        [(cursor.lastrowid, index, taxon) for index, taxon in enumerate(taxa)],
                    )
                c.executemany(
                    "INSERT INTO sighting_users(sighting_id, ord, user_xml_id) VALUES (?, ?, ?)",
                    [(cursor.lastrowid, index, user) for index, user in enumerate(users)],
                )
        with ListDatabase.open(path) as database:
            export_bsxm(database, out)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
