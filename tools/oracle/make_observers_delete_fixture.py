"""Write tests/fixtures/bsxm/observers_delete.bsxm: tests/fixtures/bsxm/observers_entry.bsxm
with more sightings given observers, for deleting observers and turning them off against
Scythebill (tools/oracle/ObserverOps.java "delete:" and "off"):

- the visit at Lake Merritt on 2026-01-01 at 08:00 (which has details) all by Cy, so dropping
  Cy's sightings leaves it empty;
- Mallard at the Bay Area on 2026-01-01 by Ann alone;
- Ann as the list's default observer (UserPreferences.PerReportSet's userId), next to
  ChosenUsers ["ben"].

    python -I tools/oracle/make_observers_delete_fixture.py <observers_entry.bsxm> <out.bsxm>
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.observer_ops import _DEFAULT_USER, _set_preference

#: (place, date, time) -> the one observer given to every sighting there
ONLY = {("lakmer", "2026-01-01", "08:00"): "cyd", ("bayare", "2026-01-01", "08:00"): "ann"}


class _AnyTaxon:
    def __contains__(self, item: object) -> bool:
        return True


def main() -> int:
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "t.pipit"
        import_bsxm(source, path, "clements2026", _AnyTaxon())
        with ListDatabase.open(path) as database, database.action("fixture") as c:
            for (place, date, time), user in ONLY.items():
                found = c.execute(
                    "SELECT id FROM sightings WHERE location_xml_id = ? AND date = ? "
                    "AND time = ? ORDER BY ord",
                    (place, date, time),
                ).fetchall()
                assert found, (place, date, time)
                c.executemany(
                    "INSERT INTO sighting_users(sighting_id, ord, user_xml_id) VALUES (?, 0, ?)",
                    [(sighting, user) for (sighting,) in found],
                )
            _set_preference(c, _DEFAULT_USER, {"userId": "ann"})
        with ListDatabase.open(path) as database:
            export_bsxm(database, out)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
