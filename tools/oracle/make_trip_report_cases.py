"""Write the trip report cases for tools/oracle/PrintOracle.java's trip mode, on
tests/fixtures/bsxm/trip_report.bsxm: reports over the Costa Rica trip (with Costa Rica's
checklist), a park, a county, a California visit, the whole list and a synthetic region
(AOS Area - North), then every option,
names order, depth and taxonomy on the Costa Rica one.

    python -I tools/oracle/make_trip_report_cases.py cases.jsonl

With a list taxonomy's id after it (the mammals of queries_mammals.bsxm), reports in that
taxonomy instead: everything, at subspecies depth and scientific names first, its two trips
as the Reports and Trips screens make them, and everything in the birds, whose report lists
the mammals' lifers too; and with "show all taxonomies", a section for the other taxonomy.

    python -I tools/oracle/make_trip_report_cases.py cases.mammals.jsonl test-mammals-q
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

#: ``TripReportPreferences``' defaults.
DEFAULTS = {"includeScientific": True, "includeItinerary": True, "includeSpeciesTable": True,
            "includeSpeciesList": True, "showStatus": True, "lifersInBold": True}  # fmt: skip


def _in(place: str) -> dict[str, object]:
    return {"fields": [{"type": "LOCATION", "value": {"type": "IN", "id": place},
                        "bool": "ALL"}]}  # fmt: skip


COSTA_RICA = _in("_ct_cosric")
QUERIES: list[tuple[str, dict[str, object]]] = [
    ("costa_rica", COSTA_RICA),
    ("everything", {"fields": []}),
    ("carara", _in("carara")),
    ("valle", _in("valle")),
    ("california", _in("_usst_califo")),
    ("selva", _in("laselva")),
    ("february", {"fields": [{"type": "DATE", "value": {"type": "BETWEEN",
                  "from": "2025-02-07", "to": "2025-02-10"}, "bool": "ALL"}]}),
    # A synthetic region as the report's place: titled by its name (Scythebill 9549c7235;
    # before, it failed)
    ("aos_north", _in("***aou***")),
]  # fmt: skip
VARIATIONS: list[tuple[str, dict[str, object], str, str, str, bool]] = [
    # label, options, names order, display, depth, miles
    ("scientific_first", {}, "SCIENTIFIC_FIRST", "clements", "species", False),
    ("scientific_only", {}, "SCIENTIFIC_ONLY", "clements", "species", False),
    ("common_only", {"includeScientific": False}, "COMMON_FIRST", "clements", "species",
     False),
    ("no_itinerary", {"includeItinerary": False}, "COMMON_FIRST", "clements", "species",
     False),
    ("no_table", {"includeSpeciesTable": False}, "COMMON_FIRST", "clements", "species",
     False),
    ("no_list", {"includeSpeciesList": False}, "COMMON_FIRST", "clements", "species", False),
    ("no_list_scientific", {"includeSpeciesList": False}, "SCIENTIFIC_FIRST", "clements",
     "species", False),
    ("itinerary_only", {"includeSpeciesTable": False, "includeSpeciesList": False},
     "COMMON_FIRST", "clements", "species", False),
    ("no_status", {"showStatus": False}, "COMMON_FIRST", "clements", "species", False),
    ("no_lifers", {"lifersInBold": False}, "COMMON_FIRST", "clements", "species", False),
    ("miles", {}, "COMMON_FIRST", "clements", "species", True),
    ("subspecies", {}, "COMMON_FIRST", "clements", "subspecies", False),
    ("subspecies_scientific", {}, "SCIENTIFIC_FIRST", "clements", "subspecies", False),
    ("group_common_only", {"includeScientific": False}, "COMMON_FIRST", "clements", "group",
     False),
    ("avilist", {}, "COMMON_FIRST", "avilist", "species", False),
    ("avilist_subspecies", {}, "COMMON_FIRST", "avilist", "subspecies", False),
]  # fmt: skip


def case(name: str, query: object, *, options: dict[str, object] | None = None,
         names: str = "COMMON_FIRST", display: str = "clements", depth: str = "species",
         miles: bool = False, trips: list[str] | None = None) -> str:  # fmt: skip
    found: dict[str, object] = {"name": name, "query": query, "display": display,
                                "depth": depth, "namesOrder": names, "useMiles": miles,
                                "options": {**DEFAULTS, **(options or {})}}  # fmt: skip
    if trips is not None:
        found["trips"] = trips
    return json.dumps(found, ensure_ascii=False)


def list_taxonomy_cases(taxonomy: str) -> list[str]:
    everything: dict[str, object] = {"fields": []}
    lines = [case("everything", everything, display=taxonomy),
             case("everything_subspecies", everything, display=taxonomy, depth="subspecies"),
             case("everything_scientific_only", everything, display=taxonomy,
                  names="SCIENTIFIC_ONLY"),
             case("spring_trip", everything, display=taxonomy, trips=["trip1"]),
             case("birds_everything", everything)]  # fmt: skip
    # "Show all taxonomies": a section for the other taxonomy, both ways round
    every = {"showAllTaxonomies": True}
    lines += [case("everything_all_taxonomies", everything, display=taxonomy, options=every),
              case("everything_subspecies_all_taxonomies", everything, display=taxonomy,
                   depth="subspecies", options=every),
              case("spring_trip_all_taxonomies", everything, display=taxonomy, trips=["trip1"],
                   options=every),
              case("birds_everything_all_taxonomies", everything, options=every),
              case("birds_avilist_all_taxonomies", everything, display="avilist",
                   options=every),
              case("birds_scientific_all_taxonomies", everything, names="SCIENTIFIC_FIRST",
                   options={**every, "lifersInBold": False})]  # fmt: skip
    for name, trips in (
        ("trips_screen_spring", ["trip1"]),
        ("trips_screen_both", ["trip1", "trip2"]),
    ):
        found = json.loads(case(name, everything, display=taxonomy, trips=trips))
        found["fromTrips"] = True
        lines.append(json.dumps(found, ensure_ascii=False))
    found = json.loads(
        case(
            "trips_screen_both_all_taxonomies",
            everything,
            display=taxonomy,
            trips=["trip1", "trip2"],
            options={"showAllTaxonomies": True},
        )
    )
    found["fromTrips"] = True
    lines.append(json.dumps(found, ensure_ascii=False))
    return lines


def main() -> None:
    if len(sys.argv) > 2:
        Path(sys.argv[1]).write_text("\n".join(list_taxonomy_cases(sys.argv[2])) + "\n")
        return
    lines = [case(name, query) for name, query in QUERIES]
    for label, options, names, display, depth, miles in VARIATIONS:
        lines.append(case(f"costa_rica_{label}", COSTA_RICA, options=options, names=names,
                          display=display, depth=depth, miles=miles))  # fmt: skip
    lines.append(case("everything_subspecies", {"fields": []}, depth="subspecies"))
    lines.append(case("selva_scientific_only", _in("laselva"), names="SCIENTIFIC_ONLY"))
    # As from the Trips screen: the trips given, not matched
    lines.append(case("trip_part_two", COSTA_RICA, trips=["cr2"]))
    lines.append(case("trips_both", {"fields": []}, trips=["cr2", "cr1"]))
    # From the Trips screen: the selected trips' sightings, their place and checklist
    trips_cases = [
        ("trips_screen_cr1", ["cr1"], "species"),
        ("trips_screen_cr2", ["cr2"], "species"),
        ("trips_screen_both", ["cr1", "cr2"], "subspecies"),
        ("trips_screen_california", ["ca24"], "species"),
        ("trips_screen_all", ["ca24", "cr1", "cr2"], "species"),
        ("trips_screen_two_countries", ["ca24", "cr1"], "species"),
    ]
    for name, trips, depth in trips_cases:
        found = json.loads(case(name, {"fields": []}, depth=depth, trips=trips))
        found["fromTrips"] = True
        lines.append(json.dumps(found, ensure_ascii=False))
    Path(sys.argv[1]).write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
