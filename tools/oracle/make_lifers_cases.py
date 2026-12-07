"""Write the lifers map cases for tools/oracle/PrintOracle.java's lifers mode. On
tests/fixtures/bsxm/checklist_status.bsxm (with Russia and Indonesia in two regions each): the
whole world with LifersMapPanel's defaults (rarities hidden), with rarities, endemics only and
families; places as scopes (Asia, Europe, Indonesia, the United Kingdom, Hawaii, Ecuador, a
park), synthetic regions (the ABA region with and without Hawaii, the Western Palearctic, the
Oriental region), "never" a country; family and IUCN rows; dates. On
tests/fixtures/bsxm/queries.bsxm: the world and one state. Both taxonomies.

Also the range map's cases (PrintOracle.java's range mode, every species' range) in
range.jsonl: checklist_status.bsxm (its Russian and Indonesian halves) in both taxonomies,
and queries_mammals.bsxm's own taxonomy.

    python -I tools/oracle/make_lifers_cases.py <folder>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

Field = dict[str, object]
DEFAULTS = {"families": False, "hideRarities": True, "endemicsOnly": False}


def _field(field_type: str, value: dict[str, object], bool_op: str = "ALL") -> Field:
    return {"type": field_type, "value": value, "bool": bool_op}


def _in(place: str, bool_op: str = "ALL") -> Field:
    return _field("LOCATION", {"type": "IN", "id": place}, bool_op)


CHECKLIST_STATUS: list[tuple[str, list[Field], dict[str, bool]]] = [
    ("world", [], {}),
    ("world_rarities", [], {"hideRarities": False}),
    ("world_endemics", [], {"endemicsOnly": True}),
    ("world_families", [], {"families": True}),
    ("families_endemics", [], {"families": True, "endemicsOnly": True}),
    ("asia", [_in("__asia")], {}),
    ("europe_rarities", [_in("__europe")], {"hideRarities": False}),
    ("indonesia", [_in("_ct_indone1")], {}),
    ("united_kingdom", [_in("_ct_unikin")], {}),
    ("hawaii", [_in("_usst_hawaii")], {}),
    ("ecuador_families", [_in("_ct_ecuado")], {"families": True}),
    ("park", [_in("laselva")], {}),
    ("aba", [_in("***aba***")], {}),
    ("aba_without_hawaii", [_in("***abawh***")], {}),
    ("western_palearctic", [_in("***wepale***")], {}),
    ("oriental", [_in("***orireg***")], {}),
    ("never_ecuador", [_in("_ct_ecuado", "NEVER")], {}),
    ("two_places", [_in("_ct_spain"), _in("_ct_malays", "ANY")], {}),
    ("hummingbirds", [_field("FAMILY", {"type": "IS_IN", "id": "famTro"})], {}),
    ("never_pigeons", [_field("FAMILY", {"type": "IS_IN", "id": "famCol"}, "NEVER")], {}),
    ("near_threatened", [_field("SPECIES_STATUS", {"type": "IS_OR_WORSE", "statusId": "NT"})],
     {}),
    ("early_february", [_field("DATE", {"type": "BETWEEN", "from": "2025-02-01",
                                         "to": "2025-02-03"})], {}),
]  # fmt: skip
QUERIES: list[tuple[str, list[Field], dict[str, bool]]] = [
    ("everything", [], {}),
    ("washington", [_in("wa")], {}),
]
LISTS = {"checklist_status": CHECKLIST_STATUS, "queries": QUERIES}


def main() -> None:
    folder = Path(sys.argv[1])
    for list_name, cases in LISTS.items():
        lines = [json.dumps({"name": f"{list_name}_{name}_{display}",
                             "query": {"fields": fields}, "display": display,
                             "depth": "species", "options": DEFAULTS | options})
                 for display in ("clements", "avilist")
                 for name, fields, options in cases]  # fmt: skip
        (folder / f"cases.{list_name}.jsonl").write_text("\n".join(lines) + "\n")
    ranges = [json.dumps({"name": f"range_{list_name}_{display}", "list": list_name,
                          "query": {"fields": []}, "display": display, "depth": "species"})
              for list_name, display in (("checklist_status", "clements"),
                                         ("checklist_status", "avilist"),
                                         ("queries_mammals", "test-mammals-q"))]  # fmt: skip
    (folder / "range.jsonl").write_text("\n".join(ranges) + "\n")


if __name__ == "__main__":
    main()
