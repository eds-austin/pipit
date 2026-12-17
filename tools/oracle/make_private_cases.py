"""Write the private checks' cases for a real list (Eric's): the same oracle modes as the
fixtures, on queries made from the list itself. Everything goes in OUT, a private folder
(it holds the list's contents); nothing is printed but counts.

The queries: everything, each of the list's saved reports (Reports type; total ticks' query
part), and each country with sightings ("in" that country). Case names are numbers and place
IDs, never the saved reports' names.

    python -I tools/oracle/make_private_cases.py pack.sqlite list.bsxm OUT

Writes OUT/{print,xlsx,trip,ebird,csv}/cases.jsonl; the special reports' in
OUT/special/{family,years,timeline,ticks,splits,lifers}/cases.jsonl; OUT/stored/<case>.jsonl
(stored-query operations on the list's saved reports); and OUT/import/cases.jsonl (whose
input files private_checks.sh makes). Run by tools/oracle/private_checks.sh.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from pipit.domain.locations import predefined_locations
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.stored_query_ops import stored_queries
from pipit_taxonomy.datapack.pack import DataPack

ORACLE = Path(__file__).parents[2] / "tests" / "fixtures" / "oracle"
BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"
PRINT_OPTIONS = {"includeScientific": True, "showFamilies": True, "showStatus": True,
                 "maximumSightings": 1, "sortType": "DEFAULT", "sortSightingsType": "DEFAULT",
                 "compactPrinting": False, "onlyCountable": False,
                 "omitSpAndHybrid": False}  # fmt: skip
XLSX_OPTIONS = {"includeScientific": True, "showFamilies": True, "showStatus": True,
                "showNotes": False, "onlyCountable": False, "omitSpAndHybrid": False,
                "maximumSightings": 1, "sortType": "DEFAULT", "sortSightingsType": "DEFAULT",
                "userOutput": "NONE", "subspeciesInSeparateColumn": False}  # fmt: skip
TRIP_OPTIONS = {"includeScientific": True, "includeItinerary": True, "includeSpeciesTable": True,
                "includeSpeciesList": True, "showStatus": True, "lifersInBold": True}  # fmt: skip


def queries(pack: DataPack, bsxm: Path) -> tuple[dict[str, object], list[str]]:
    with tempfile.TemporaryDirectory() as scratch:
        result = import_bsxm(bsxm, Path(scratch) / "list.pipit", pack.base_taxonomy_id,
                             pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
        with ListDatabase.open(result.list_path, read_only=True) as database:
            connection = database.connection
            saved = stored_queries(connection)
            countries = [xml_id for (xml_id,) in connection.execute(
                "SELECT DISTINCT country.xml_id FROM sightings s "
                "JOIN locations l ON l.xml_id = s.location_xml_id "
                "JOIN location_closure c ON c.descendant = l.id "
                "JOIN locations country ON country.id = c.ancestor AND country.type = 'country' "
                "ORDER BY country.xml_id"
            )]  # fmt: skip
    found: dict[str, object] = {"everything": {"fields": []}}
    for number, query in enumerate(saved, 1):
        found[f"saved{number}"] = json.loads(query.query_json)
    for xml_id in countries:
        found[f"country{xml_id}"] = {"fields": [{"type": "LOCATION",
                                                 "value": {"type": "IN", "id": xml_id},
                                                 "bool": "ALL"}]}  # fmt: skip
    return found, [query.name for query in saved]


def stored_ops(names: list[str]) -> dict[str, list[dict[str, object]]]:
    """StoredQueriesOracle's operations on the list's own saved reports (by name: these
    files stay private too): the fixtures' additions, then replacing, removing, renaming
    and moving the list's first report."""
    fixture = ORACLE / "stored_queries"

    def ops(name: str) -> list[dict[str, object]]:
        text = (fixture / f"{name}.jsonl").read_text()
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    found: dict[str, list[dict[str, object]]] = {
        "unchanged": [], "add": ops("add"), "ticks": ops("ticks"),
    }  # fmt: skip
    if names:
        first = names[0]
        replacement = {"op": "add", "name": first, "json": '{"fields":[]}'}
        found["replace"] = [replacement]
        found["remove"] = [{"op": "remove", "name": first}]
        found["rename"] = [{"op": "rename", "name": first, "to": "Renamed “report” & co"}]
        found["move"] = [{"op": "move", "from": 0, "to": len(names) - 1}]
        found["all"] = [*ops("add"), *ops("ticks"),
                        {"op": "rename", "name": first, "to": "Renamed"},
                        {"op": "move", "from": 0, "to": len(names) + 1}]  # fmt: skip
    return found


def write(path: Path, cases: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(case) + "\n" for case in cases))


def main() -> int:
    pack_path, bsxm, out = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), Path(sys.argv[3])
    with DataPack(pack_path) as pack:
        found, names = queries(pack, bsxm)
    displays = ("clements", "avilist")
    write(out / "print" / "cases.jsonl", [
        {"name": f"{name}_{display}", "query": query, "display": display, "depth": "species",
         "fileName": "list", "date": "12/1/26", "namesOrder": "COMMON_FIRST",
         "options": PRINT_OPTIONS}
        for name, query in found.items() for display in displays
    ])  # fmt: skip
    write(out / "xlsx" / "cases.jsonl", [
        {"name": f"{name}_{display}", "query": query, "display": display, "depth": "species",
         "namesOrder": "COMMON_FIRST", "options": XLSX_OPTIONS}
        for name, query in found.items() for display in displays
    ])  # fmt: skip
    write(out / "trip" / "cases.jsonl", [
        {"name": f"{name}_{display}", "query": query, "display": display, "depth": "species",
         "namesOrder": "COMMON_FIRST", "useMiles": False, "options": TRIP_OPTIONS}
        for name, query in found.items() for display in displays
    ])  # fmt: skip
    write(out / "ebird" / "cases.jsonl", [
        {"name": name, "query": query, "display": "clements", "depth": "group"}
        for name, query in found.items()
    ])  # fmt: skip
    write(out / "csv" / "cases.jsonl", [
        {"name": f"{name}_{display}", "query": query, "display": display, "depth": "species",
         "excel": False}
        for name, query in found.items() for display in displays
    ])  # fmt: skip
    stored = out / "stored"
    stored.mkdir(parents=True, exist_ok=True)
    for name, ops in stored_ops(names).items():
        (stored / f"{name}.jsonl").write_text("".join(json.dumps(op) + "\n" for op in ops))
    new_list = str((BSXM / "new_list.scythebill.bsxm").resolve())
    write(out / "import" / "cases.jsonl", [
        {"format": "myData", "name": "my_data_new", "list": new_list, "file": "my_data.csv"},
        {"format": "myData", "name": "my_data_avilist", "list": new_list, "file": "my_data.csv",
         "display": "avilist"},
        {"format": "myData", "name": "my_data_own", "list": str(bsxm), "file": "my_data.csv"},
        {"format": "lifeList2023", "name": "life_new", "list": new_list, "file": "life.csv"},
        {"format": "ebirdRecord", "name": "record_new", "list": new_list, "file": "record.csv"},
        {"format": "scythebillCsv", "name": "csv_new", "list": new_list,
         "file": "scythebill.csv"},
        {"format": "scythebillCsv", "name": "csv_own", "list": str(bsxm),
         "file": "scythebill.csv"},
    ])  # fmt: skip
    special = out / "special"
    plain = [{"name": f"{name}_{display}", "query": query, "display": display,
              "depth": "species"}
             for name, query in found.items() for display in displays]  # fmt: skip
    for report in ("family", "timeline", "ticks", "splits"):
        write(special / report / "cases.jsonl", plain)
    write(special / "years" / "cases.jsonl", [
        *plain,
        *({"name": f"everything_2000_2010_{display}", "query": {"fields": []},
           "display": display, "depth": "species", "from": 2000, "to": 2010}
          for display in displays),
    ])  # fmt: skip
    lifers_options = {"": {"families": False, "hideRarities": True, "endemicsOnly": False},
                      "_rarities": {"families": False, "hideRarities": False,
                                    "endemicsOnly": False},
                      "_endemics": {"families": False, "hideRarities": True,
                                    "endemicsOnly": True},
                      "_families": {"families": True, "hideRarities": True,
                                    "endemicsOnly": False}}  # fmt: skip
    write(special / "lifers" / "cases.jsonl", [
        *({**case, "options": lifers_options[""]} for case in plain),
        *({"name": f"everything{label}_{display}", "query": {"fields": []},
           "display": display, "depth": "species", "options": options}
          for label, options in lifers_options.items() if label for display in displays),
    ])  # fmt: skip
    print(f"{len(found)} queries: everything, saved reports and countries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
