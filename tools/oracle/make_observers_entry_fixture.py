"""Write tests/fixtures/bsxm/observers_entry.bsxm: tests/fixtures/bsxm/visits.bsxm with three
observers, some of its sightings theirs, and Ben as the observer last chosen for entry, for
checking Who on the Enter screen against Scythebill (tools/oracle/EditVisit.java "who:").

- Ann Brook (AB), Ben Carter (BC) and Cy Dunn (no abbreviation);
- at Lake Merritt on 2026-08-08 at 08:00: Mallard by Ben and Ann, its subspecies by Ann, the
  sp. by Cy, Ruddy Duck by Ben, the rest by no one;
- the list's preferences: ChosenUsers ["ben"].

    python -I tools/oracle/make_observers_entry_fixture.py <visits.bsxm> <out.bsxm>
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.observer_ops import set_chosen_observers

USERS = [("ann", "Ann Brook", "AB"), ("ben", "Ben Carter", "BC"), ("cyd", "Cy Dunn", None)]
#: (taxon, or None for the sp.) -> observers, at Lake Merritt, 2026-08-08 08:00
AT_LAKE_MERRITT = {"spAnaspla": ["ben", "ann"], "sspAnasplapla": ["ann"], None: ["cyd"],
                   "spOxyurjam": ["ben"]}  # fmt: skip


class _AnyTaxon:
    def __contains__(self, item: object) -> bool:
        return True


def main() -> int:
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "t.pipit"
        import_bsxm(source, path, "clements2026", _AnyTaxon())
        with ListDatabase.open(path) as database, database.action("fixture") as c:
            c.executemany(
                "INSERT INTO users(xml_id, name, abbreviation, ord) VALUES (?, ?, ?, ?)",
                [(*user, order) for order, user in enumerate(USERS)],
            )
            for taxon, users in AT_LAKE_MERRITT.items():
                found = c.execute(
                    "SELECT id FROM sightings WHERE location_xml_id = 'lakmer' "
                    "AND date = '2026-08-08' AND time = '08:00' AND taxon_id IS ? "
                    "AND kind = ? ORDER BY ord LIMIT 1",
                    (taxon, "single" if taxon else "sp"),
                ).fetchone()
                assert found is not None, taxon
                c.executemany(
                    "INSERT INTO sighting_users(sighting_id, ord, user_xml_id) VALUES (?, ?, ?)",
                    [(found[0], order, user) for order, user in enumerate(users)],
                )
            set_chosen_observers(c, ["ben"])
        with ListDatabase.open(path) as database:
            export_bsxm(database, out)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
