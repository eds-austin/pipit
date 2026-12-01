"""Write the special reports' cases in a list's own taxonomy: the made-up mammals of
tests/fixtures/bsxm/queries_mammals.bsxm (make_mammals_fixture.py), for PrintOracle.java's
family, years, timeline, ticks and lifers modes (cases.mammals.jsonl, or
cases.queries_mammals.jsonl where the test finds cases by the list's name).

    python -I tools/oracle/make_mammal_cases.py tests/fixtures/oracle
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

TAXONOMY = "test-mammals-q"
QUERIES = {
    "everything": {"fields": []},
    "washington": {"fields": [{"type": "LOCATION", "value": {"type": "IN", "id": "wa"},
                               "bool": "ALL"}]},
    "never_oregon": {"fields": [{"type": "LOCATION", "value": {"type": "IN", "id": "oregon"},
                                 "bool": "NEVER"}]},
    "range": {"fields": [{"type": "DATE", "value": {"type": "BETWEEN", "from": "1995",
                                                    "to": "2012"}, "bool": "ALL"}]},
    "family": {"fields": [{"type": "FAMILY", "value": {"type": "IS_IN", "id": "or0"},
                           "bool": "ALL"}]},
}  # fmt: skip
LIFERS_OPTIONS = (
    ("", {"families": False, "hideRarities": True, "endemicsOnly": False}),
    ("_rarities", {"families": False, "hideRarities": False, "endemicsOnly": False}),
    ("_endemics", {"families": False, "hideRarities": True, "endemicsOnly": True}),
    ("_families", {"families": True, "hideRarities": True, "endemicsOnly": False}),
)


def case(name: str, query: object, **extra: object) -> str:
    return json.dumps({"name": f"mammals_{name}", "query": query, "display": TAXONOMY,
                       "depth": "species", **extra})  # fmt: skip


def main() -> None:
    out = Path(sys.argv[1])
    plain = [case(name, query) for name, query in QUERIES.items()]
    (out / "family" / "cases.mammals.jsonl").write_text("\n".join(plain) + "\n")
    for folder in ("timeline", "ticks"):  # these tests find their cases by the list's name
        (out / folder / "cases.queries_mammals.jsonl").write_text("\n".join(plain) + "\n")
    years = [*plain, case("from_2010", {"fields": []}, **{"from": 2010}),
             case("1990_2000", {"fields": []}, **{"from": 1990, "to": 2000})]  # fmt: skip
    (out / "years" / "cases.mammals.jsonl").write_text("\n".join(years) + "\n")
    lifers = [case(f"{name}{label}", QUERIES[name], options=options)
              for name in ("everything", "washington")
              for label, options in LIFERS_OPTIONS]  # fmt: skip
    (out / "lifers" / "cases.queries_mammals.jsonl").write_text("\n".join(lifers) + "\n")


if __name__ == "__main__":
    main()
