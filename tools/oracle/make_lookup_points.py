"""Write the coordinates tools/oracle/LookupOracle.java looks up, each with what it's there to
check: the same ones every time, from the pack's map layers and Scythebill's own test.

- ``test``: every point in Scythebill's ``MapDataTest``.
- ``state``, ``country``: inside each Natural Earth state and country, so every renamed,
  promoted and placeholder code comes up.
- ``edge``: within about 2 km of an outline, on either side: borders and coasts.
- ``sea``: up to 4 degrees off an outline, around the 3.3 degree limit.
- ``lake``: in and around the lakes cut out of the states.
- ``island``: in and around the far-offshore islands, Jan Mayen and Aldabra.
- ``world``: anywhere.

    python -I tools/oracle/make_lookup_points.py <pack> <MapDataTest.java> <out.tsv> [edge points]
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path

import shapely

from pipit_taxonomy.datapack.pack import DataPack
from pipit_taxonomy.maps.lookup import COUNTRY_LAYER, STATE_LAYER

_TEST_POINT = re.compile(r"getISOCode\(\s*(-?[0-9.]+)\s*,\s*(-?[0-9.]+)\s*\)")
_OTHER_ISLANDS = [(-9.30, 70.80, -7.85, 71.20), (46.2, -9.50, 46.5, -9.20)]


def main() -> None:
    pack_path, test_source, target = (Path(argument) for argument in sys.argv[1:4])
    edges = int(sys.argv[4]) if len(sys.argv) > 4 else 3000
    pick = random.Random(41)
    points: list[tuple[str, float, float]] = []  # what for, latitude, longitude

    def around(what: str, box: tuple[float, float, float, float], by: float, count: int) -> None:
        for _ in range(count):
            points.append((what, pick.uniform(box[1] - by, box[3] + by),
                           pick.uniform(box[0] - by, box[2] + by)))  # fmt: skip

    for latitude, longitude in _TEST_POINT.findall(test_source.read_text(encoding="utf-8")):
        points.append(("test", float(latitude), float(longitude)))
    outlines = []
    with DataPack(pack_path) as pack:
        for what, layer in (("state", STATE_LAYER), ("country", COUNTRY_LAYER)):
            for _attributes, geometry, water in pack.iter_map_features(layer):
                shape = shapely.from_wkb(geometry)
                inside = shapely.point_on_surface(shape)
                points.append((what, inside.y, inside.x))
                outlines.append(shapely.get_coordinates(shape))
                if water is not None:
                    for lake in shapely.get_parts(shapely.from_wkb(water)):
                        around("lake", lake.bounds, 0.01, 4)
        for box in [island.bounds for island in pack.map_islands()] + _OTHER_ISLANDS:
            around("island", box, 0.0, 10)
            around("island", box, 4.0, 60)
    for what, count, by in (("edge", edges, 0.02), ("sea", edges, 4.0)):
        for _ in range(count):
            x, y = pick.choice(pick.choice(outlines))
            points.append((what, y + pick.uniform(-by, by), x + pick.uniform(-by, by)))
    around("world", (-180.0, -90.0, 180.0, 90.0), 0.0, edges // 2)
    lines = [f"{latitude:.6f}\t{longitude:.6f}\t{what}" for what, latitude, longitude in points
             if abs(latitude) <= 90 and abs(longitude) <= 180]  # fmt: skip
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
