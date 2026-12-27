"""Write the places and centers tools/oracle/NearestOracle.java finds the nearest places for:
the same ones every time. Around each center are places from metres to 100 km away: ten
within 50 km or many more, some, or none; also across the 180° meridian and by a pole.

    python -I tools/oracle/make_nearest_cases.py <out.tsv>
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

#: Latitude, longitude, places around it, and how far out they go in km.
CENTERS = [
    (48.8635, 2.327, 30, 60), (-33.87, 151.2, 14, 100), (0.0, -78.5, 10, 49),
    (-16.8, 179.99, 25, 80), (89.9, 10.0, 12, 60), (64.1, -21.9, 5, 70),
    (34.05, -118.24, 40, 8), (5.0, -140.0, 0, 0), (12.0, 45.0, 4, 6),
]  # fmt: skip
KM_IN_A_DEGREE = 111.19


def main() -> None:
    pick = random.Random(154)
    centers, places = [], []
    for latitude, longitude, count, reach in CENTERS:
        centers.append(f"center\t{latitude:.7f}\t{longitude:.7f}")
        for _ in range(count):
            distance, angle = pick.uniform(0, reach), pick.uniform(0, 2 * math.pi)
            north = min(90.0, latitude + distance * math.cos(angle) / KM_IN_A_DEGREE)
            across = KM_IN_A_DEGREE * math.cos(math.radians(latitude))
            east = longitude + distance * math.sin(angle) / across
            east = (east + 180) % 360 - 180
            places.append(f"P{len(places)}\t{north:.7f}\t{east:.7f}")
    Path(sys.argv[1]).write_text("\n".join(places + centers) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
