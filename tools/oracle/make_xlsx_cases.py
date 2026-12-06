"""Write the spreadsheet cases for tools/oracle/PrintOracle.java's xlsx mode: the 30 reference
queries with Save as spreadsheet's default options, then every option, sort, names order,
observer column, taxonomy and depth on a few of them.

    python -I tools/oracle/make_xlsx_cases.py queries.txt cases.jsonl [TAXONOMY]

With TAXONOMY (a list taxonomy's id), the same in that taxonomy, at species and subspecies
depth instead of the birds' taxonomies, and "show all taxonomies" both ways round.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

#: ``ReportSpreadsheetPreferences``' defaults.
DEFAULTS = {"includeScientific": True, "showFamilies": True, "showStatus": True,
            "showNotes": False, "onlyCountable": False, "omitSpAndHybrid": False,
            "maximumSightings": 1, "sortType": "DEFAULT", "sortSightingsType": "DEFAULT",
            "userOutput": "NONE", "subspeciesInSeparateColumn": False}  # fmt: skip
VARIATIONS: list[tuple[str, dict[str, object], str]] = [
    ("scientific_first", {}, "SCIENTIFIC_FIRST"),
    ("scientific_only", {}, "SCIENTIFIC_ONLY"),
    ("common_only", {"includeScientific": False}, "COMMON_FIRST"),
    ("no_sightings", {"maximumSightings": 0}, "COMMON_FIRST"),
    ("three_sightings", {"maximumSightings": 3}, "COMMON_FIRST"),
    ("notes", {"showNotes": True, "maximumSightings": 2}, "COMMON_FIRST"),
    ("abbreviations", {"userOutput": "USER_ABBREVIATIONS", "maximumSightings": 2},
     "COMMON_FIRST"),
    ("observer_names", {"userOutput": "USER_NAMES"}, "COMMON_FIRST"),
    ("observers_notes", {"userOutput": "BOTH", "showNotes": True}, "COMMON_FIRST"),
    ("newest", {"sortType": "BY_DATE"}, "COMMON_FIRST"),
    ("newest_two", {"sortType": "BY_DATE", "maximumSightings": 2}, "COMMON_FIRST"),
    ("longest", {"sortType": "BY_DATE_DESCENDING", "showNotes": True}, "COMMON_FIRST"),
    ("day_of_year", {"sortType": "BY_DAY_OF_YEAR"}, "SCIENTIFIC_FIRST"),
    ("most_recorded", {"sortType": "BY_SIGHTING_COUNT", "maximumSightings": 0},
     "COMMON_FIRST"),
    ("sightings_latest", {"sortSightingsType": "BY_DATE_DESCENDING", "maximumSightings": 3},
     "COMMON_FIRST"),
    ("sightings_count", {"sortSightingsType": "BY_SIGHTING_COUNT", "maximumSightings": 3},
     "COMMON_FIRST"),
    ("only_countable", {"onlyCountable": True}, "COMMON_FIRST"),
    ("omit_sp", {"omitSpAndHybrid": True}, "COMMON_FIRST"),
    ("no_status", {"showStatus": False}, "COMMON_FIRST"),
    ("no_families", {"showFamilies": False}, "COMMON_FIRST"),
]  # fmt: skip
VARIED_QUERIES = (2, 22, 24, 29)  # Washington, sp.s, seen 3 times in Idaho, lifers highlighted
DEPTH_VARIATIONS: list[tuple[str, dict[str, object], str]] = [
    ("", {}, "COMMON_FIRST"),
    ("_no_sightings", {"maximumSightings": 0}, "COMMON_FIRST"),
    ("_subspecies_column", {"subspeciesInSeparateColumn": True}, "COMMON_FIRST"),
    ("_subspecies_column_scientific", {"subspeciesInSeparateColumn": True},
     "SCIENTIFIC_FIRST"),
    ("_subspecies_column_common_only",
     {"subspeciesInSeparateColumn": True, "includeScientific": False}, "COMMON_FIRST"),
]  # fmt: skip


def case(name: str, query: object, *, display: str = "clements", depth: str = "species",
         options: dict[str, object] | None = None, names: str = "COMMON_FIRST") -> str:  # fmt: skip
    return json.dumps({"name": name, "query": query, "display": display, "depth": depth,
                       "namesOrder": names,
                       "options": {**DEFAULTS, **(options or {})}})  # fmt: skip


#: "Show all taxonomies" with other options: a sheet for each other taxonomy.
ALL_TAXONOMIES: list[tuple[str, dict[str, object]]] = [
    ("", {}),
    ("_no_families", {"showFamilies": False}),
    ("_notes", {"showNotes": True, "maximumSightings": 3}),
    ("_countable", {"onlyCountable": True, "omitSpAndHybrid": True}),
    ("_newest", {"sortType": "BY_DATE", "maximumSightings": 2}),
]


def all_taxonomies_cases(queries: list[object], taxonomy: str) -> list[str]:
    """On the list with its own taxonomy, both ways round: that taxonomy with the birds'
    sheet, and the birds (eBird/Clements and AviList) with its sheet."""
    lines = []
    for number in (1, 2, 22, 29):
        query = queries[number - 1]
        for label, options in ALL_TAXONOMIES:
            every = {**options, "showAllTaxonomies": True}
            lines.append(case(f"q{number:02d}_all_taxonomies{label}", query, display=taxonomy,
                              options=every))  # fmt: skip
            lines.append(case(f"q{number:02d}_birds_all_taxonomies{label}", query,
                              options=every))  # fmt: skip
        every = {"showAllTaxonomies": True}
        lines.append(case(f"q{number:02d}_subspecies_all_taxonomies", query, display=taxonomy,
                          depth="subspecies", options=every))  # fmt: skip
        lines.append(case(f"q{number:02d}_avilist_all_taxonomies", query, display="avilist",
                          options=every))  # fmt: skip
    return lines


def main() -> None:
    queries = [json.loads(line) for line in Path(sys.argv[1]).read_text().split("\n") if line]
    if len(sys.argv) > 3:
        taxonomy = sys.argv[3]
        lines = [case(f"q{i:02d}", query, display=taxonomy) for i, query in enumerate(queries, 1)]
        for number in VARIED_QUERIES:
            for label, options, names in VARIATIONS:
                lines.append(case(f"q{number:02d}_{label}", queries[number - 1], display=taxonomy,
                                  options=options, names=names))  # fmt: skip
        for number in (1, 2, 22, 29):
            for label, options, names in DEPTH_VARIATIONS:
                lines.append(case(f"q{number:02d}_subspecies{label}", queries[number - 1],
                                  display=taxonomy, depth="subspecies", options=options,
                                  names=names))  # fmt: skip
        lines += all_taxonomies_cases(queries, taxonomy)
        Path(sys.argv[2]).write_text("\n".join(lines) + "\n")
        return
    lines = [case(f"q{i:02d}", query) for i, query in enumerate(queries, 1)]
    for number in VARIED_QUERIES:
        for label, options, names in VARIATIONS:
            lines.append(case(f"q{number:02d}_{label}", queries[number - 1], options=options,
                              names=names))  # fmt: skip
    for number in (1, 2, 22, 29):
        lines.append(case(f"q{number:02d}_avilist_species", queries[number - 1],
                          display="avilist"))  # fmt: skip
        for display, depth in (("clements", "subspecies"), ("avilist", "group")):
            for label, options, names in DEPTH_VARIATIONS:
                lines.append(case(f"q{number:02d}_{display}_{depth}{label}", queries[number - 1],
                                  display=display, depth=depth, options=options,
                                  names=names))  # fmt: skip
    Path(sys.argv[2]).write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
