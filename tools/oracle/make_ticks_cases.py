"""Write the total ticks cases for tools/oracle/PrintOracle.java's ticks mode (countries,
states and counties): on tests/fixtures/bsxm/queries.bsxm the whole list, one state, and the
list without another state; on tests/fixtures/bsxm/trip_report.bsxm (places of the user's own
in Costa Rica, counties among them) the whole list; on tests/fixtures/bsxm/ticks.bsxm
(make_ticks_fixture.py: many places, ties, and every special case of the buckets) the whole
list. Both taxonomies.

    python -I tools/oracle/make_ticks_cases.py <folder>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _location(place: str, operation: str = "ALL") -> dict[str, object]:
    return {"type": "LOCATION", "value": {"type": "IN", "id": place}, "bool": operation}


LISTS: dict[str, list[tuple[str, list[dict[str, object]]]]] = {
    "queries": [("everything", []), ("washington", [_location("wa")]),
                ("never_oregon", [_location("oregon", "NEVER")])],
    "trip_report": [("trip", [])],
    "ticks": [("places", [])],
}  # fmt: skip


def main() -> None:
    folder = Path(sys.argv[1])
    for list_name, queries in LISTS.items():
        lines = [json.dumps({"name": f"{name}_{display}", "query": {"fields": fields},
                             "display": display, "depth": "species"})
                 for display in ("clements", "avilist") for name, fields in queries]  # fmt: skip
        (folder / f"cases.{list_name}.jsonl").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
