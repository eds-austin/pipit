"""Write tests/fixtures/bsxm/scorer.bsxm: the checklists fixture (custom checklists for the
Bay Area, with every status, and Point Reyes, with one rarity) plus sightings for checking
Scythebill's ranking of species by where and when you've seen them (LocationTaxonScorer,
tools/oracle/ScorerOps.java).

Sightings at every level around Lake Merritt (the park, the Bay Area, Point Reyes and its
Lighthouse beside it, California, the United States), outside it (Muir Woods in Marin
County, Oregon's Yaquina Bay, Kent) and nowhere:
- Mallard at Lake Merritt more often than a bucket counts, in months around the year
  (December next to January);
- its subspecies, dated and only by year;
- a sp. and a hybrid, which score nothing;
- a trip at Lake Merritt in June whose sightings have no date of their own, and so take
  the trip's;
- ostriches and cassowaries that the Bay Area's checklist also lists (some as rarities).

    python -I tools/oracle/make_scorer_fixture.py <out.bsxm>
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.repository import new_sighting_uuid

BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"

#: (kind, taxa, place, date or None for the trip's)
SIGHTINGS: list[tuple[str, list[str], str | None, str | None]] = [
    ("single", ["spAnaspla"], "lakmer", "2026-01-05"),
    ("single", ["spAnaspla"], "lakmer", "2025-12-20"),
    ("single", ["spAnaspla"], "lakmer", "2024-03-01"),
    ("single", ["spAnaspla"], "lakmer", "2026-07-04"),
    ("single", ["sspAnasplacon"], "lakmer", "2026-09-10"),
    ("single", ["sspAnasplapla"], "bayare", "2026"),
    ("single", ["spAnasrub"], "poirey", "2025-11"),
    ("single", ["spAnasrub"], "yaqbay", "2026-01-02"),
    ("single", ["spEgretthu"], "lighth", "2026-02-14"),
    ("single", ["sspEgretthubre"], "lighth", "2026-05-14"),
    ("single", ["spArdeaalb"], "_usst_califo", "2026-01"),
    ("single", ["spArdeaalb"], "_ct_unista", "2019"),
    ("single", ["spButeo1jam"], "muiwoo", "2026-08-01"),
    ("single", ["spOxyurjam"], "kent", "2026-01-01"),
    ("single", ["spPandihal"], None, "2026-01-01"),
    ("single", ["spStrutcam"], "lakmer", "2026-04-01"),
    ("single", ["spCasuaben"], "_usst_califo", "2026-10-01"),
    ("sp", ["spAnaspla", "spAnasrub"], "lakmer", "2026-01-01"),
    ("hybrid", ["spAnaspla", "spAnasrub"], "lakmer", "2026-01-01"),
    ("single", ["spGaviaimm"], "lakmer", None),
    ("single", ["spAnaspla"], "lakmer", None),
]


def main() -> int:
    out = Path(sys.argv[1])
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "t.pipit"
        import_bsxm(BSXM / "checklists.bsxm", path, "clements2026", _AnyTaxon())
        with ListDatabase.open(path) as database, database.action("fixture") as c:
            c.execute("DELETE FROM sightings")
            c.execute("DELETE FROM trips")
            c.execute(
                "INSERT INTO trips(xml_id, location_xml_id, start_date, end_date, name, ord) "
                "VALUES ('june', 'lakmer', '2026-06-10', '2026-06-12', 'June', 0)"
            )
            for order, (kind, taxa, place, date) in enumerate(SIGHTINGS):
                parts: list[int | None] = [int(part) for part in date.split("-")] if date else []
                y, m, d = [*parts, None, None, None][:3]
                cursor = c.execute(
                    "INSERT INTO sightings(ord, kind, taxon_id, location_xml_id, date, date_y, "
                    "date_m, date_d, trip_xml_id, uuid) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (order, kind, taxa[0] if kind == "single" else None, place, date, y, m, d,
                     None if date else "june", new_sighting_uuid()),
                )  # fmt: skip
                if kind != "single":
                    c.executemany(
                        "INSERT INTO sighting_taxa(sighting_id, ord, taxon_id) VALUES (?, ?, ?)",
                        [(cursor.lastrowid, index, taxon) for index, taxon in enumerate(taxa)],
                    )
        with ListDatabase.open(path) as database:
            export_bsxm(database, out)
    print(f"wrote {out}")
    return 0


class _AnyTaxon:
    def __contains__(self, item: object) -> bool:
        return True


if __name__ == "__main__":
    raise SystemExit(main())
