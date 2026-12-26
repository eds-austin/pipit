"""Write a .bsxm whose photo links another app changed (``pipit.photo_links``, #85), for
Scythebill to load and save: a list imported by Pipit, with links added, changed and removed on
sightings, visits and trips, and exported. The list is edge_cases.expected2.bsxm, which
Scythebill saves unchanged (it still changes two numbers in its first save, expected.bsxm).

    python -I tools/oracle/make_photo_links_fixture.py PACK OUT.bsxm

tests/storage/test_photo_links.py makes the same list with ``make``, and its export must equal
Scythebill's save of this one (tests/fixtures/bsxm/photo_links.scythebill.bsxm).
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from pipit.domain.locations import predefined_locations
from pipit.list_reader import ListReader
from pipit.photo_links import (
    AddLink,
    ChangeLink,
    RemoveLink,
    SightingTarget,
    TripTarget,
    VisitTarget,
    save_photo_links,
)
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit_taxonomy.datapack.pack import DataPack

BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"


def make(pack: DataPack, folder: Path, out: Path) -> None:
    source = BSXM / "edge_cases.expected2.bsxm"
    path = import_bsxm(source, folder / "links.pipit", pack.base_taxonomy_id,
                       pack.base_taxon_ids(), predefined_locations(pack)).list_path  # fmt: skip
    with ListReader(path) as reader:
        contents = reader.read()
    first, linked = contents.sightings[0], contents.sightings[5]
    visit = next(v for v in contents.visits if v.photos)
    untimed = next(v for v in contents.visits if v.start_time is None)
    on_visit = VisitTarget(visit.location_id, visit.date, visit.start_time)
    trip = TripTarget("trip1")
    saved = save_photo_links(path, contents.info.id, [
        AddLink(SightingTarget(first.id), "file:///home/x/Photos/A%20%26%20B%20(1).jpg"),
        AddLink(SightingTarget(first.id), "file:///home/x/Fotos/Küste&<Meer>'\"🦆.jpg"),
        AddLink(SightingTarget(linked.id), "file:///home/x/p1.jpg"),
        ChangeLink(SightingTarget(linked.id), linked.photos[0].uri, "file:///home/x/moved.jpg"),
        AddLink(on_visit, "file:///home/x/boat.jpg"),
        RemoveLink(on_visit, visit.photos[0].uri),
        AddLink(VisitTarget(untimed.location_id, untimed.date, None), "file:///home/x/untimed.jpg"),
        ChangeLink(trip, "https://example.org/a.jpg", "file:///home/x/best.jpg"),
        RemoveLink(trip, "https://example.org/pic.JPG"),
        AddLink(trip, "file:///home/x/camp.jpg"),
        AddLink(TripTarget("trip2"), "file:///home/x/second.jpg"),
    ])  # fmt: skip
    assert saved.not_found == ()
    with ListDatabase.open(path) as database:
        export_bsxm(database, out)


if __name__ == "__main__":
    with DataPack(Path(sys.argv[1])) as opened, tempfile.TemporaryDirectory() as scratch:
        make(opened, Path(scratch), Path(sys.argv[2]))
