"""Write lists in older eBird/Clements taxonomies for the taxonomy upgrade oracle
(tools/oracle/RoundTrip.java: Scythebill's load, upgrade and save), as
tests/fixtures/bsxm/upgrade_<year>.bsxm.gz.

Each is tests/fixtures/bsxm/checklist_status.bsxm (every built-in country, places in Costa Rica,
California, Oregon and the UK) in an older taxonomy, its sightings kept where their IDs exist
there, with:
- a sighting of every old ID (2025, the realistic case), or of every ID that doesn't map to
  itself (older years), at places cycled through several countries;
- sp. and hybrids of pairs whose parts split, lump (so they can become one taxon) or merge;
- sightings with a secondary subspecies: the subspecies supplement's own (2022), a 2026
  subspecies name on a species that maps to one taxon, and a name that matches nothing;
- the test mammal taxonomy (from edge_cases.expected.bsxm) and sightings in it, which must not
  change;
- custom checklists at places in Costa Rica, California, Kent and Indonesia with every ID that
  becomes a sp. (narrowed by the place's built-in checklist), a sp. entry, and two entries that
  become the same taxon.

The 2025 list is one the 2025 release would have saved: it hasn't had the one-time upgrade
EBird2026States, and has the places that upgrade changes, as in Scythebill's
EBird2026StatesTest: South Korean states recoded and renamed (one rename clashing with a
built-in sibling's name), Moldova's Chisinau, Vietnamese provinces that swap codes, are
absorbed into another, or collide with a place of the user's ("Ho Chi Minh City"), and a
renamed Argentine state. It hasn't had the three for eBird's late-2026 places either, and has
some of the places they change (make_places_2026_fixture.py has them all). The older lists record
every one-time upgrade as done, so only the taxonomy is upgraded.

    python -I tools/oracle/make_upgrade_fixtures.py <pack.sqlite>
"""

from __future__ import annotations

import gzip
import re
import sqlite3
import sys
from pathlib import Path

BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"
YEARS = {"2025": "clements2025", "2022": "clements2022", "2015": "clements2015"}
PLACES = ("caralag", "laselva", "montbos", "lakmer", "muiwoo", "yaqbay", "kent", "_ct_indone1",
          "_ct_russia", "_ct_austra", "_ct_ecuado", "_ct_unikin", "_usst_hawaii")  # fmt: skip
CHECKLIST_PLACES = ("carara", "lakmer", "kent", "_ct_indone1")
#: The 2025 list's places for the upgrades of places: (country ID, state XML with its children,
#: each a name or a name and eBird code), and the places its sightings are at.
STATES_2025: dict[str, list[tuple[str, str, str | None, list[str | tuple[str, str]]]]] = {
    "_ct_soukor": [
        ("_scyco_KR-42", "Gangwon-do", "KR-42", ["Sokcho"]),
        ("pusan", "Pusan", "KR-26", ["Haeundae"]),
        ("_scyco_KR-11", "Seoul-teukbyeolsi", "KR-11", []),
        ("_scyco_KR-99", "Seoul", "KR-99", ["Gangnam"]),
        ("jeju", "Jeju", "KR-49", []),
    ],
    "_ct_moldov": [("_scyco_MD-CH", "Chisinau", "MD-CH", ["Botanica"])],
    "_ct_vietna": [
        ("_scyco_VN-33", "Dak Lak", "VN-33", ["Yok Don National Park"]),
        ("_scyco_VN-66", "Hung Yen", "VN-66", ["Van Lam"]),
        ("_scyco_VN-20", "Thai Binh", "VN-20", []),
        ("_scyco_VN-35", "Lam Dong", "VN-35", ["Da Lat"]),
        ("_scyco_VN-28", "Kon Tum", "VN-28", ["Ngoc Linh Nature Reserve", "Mang Den", "Ngoc Lay"]),
        ("_scyco_VN-65", "Sai Gon", "VN-65", ["Tan Son Nhat Interntional Airport"]),
        ("_scyco_VN-03", "Ha Giang", "VN-03", ["Dong Van"]),
        ("hcmc", "Ho Chi Minh City", None, []),
    ],
    "_ct_argent": [("_scyco_AR-B", "Buenos Aires", "AR-B", ["Costanera Sur"])],
    "_ct_denmar": [("_scyco_DK-82", "Region Midtjylland", "DK-82", ["Aarhus"]),
                   ("fyn", "Fyn", None, ["Bagenkop"])],
    "_ct_irelan": [("_scyco_IE-C", "Connaught", "IE-C", [("Galway", "IE-C-G")])],
    "_ct_poland": [("_scyco_PL-LD", "Lódzkie", "PL-LD", [])],
    "_ct_thaila": [("_scyco_TH-S", "Phatthaya", "TH-S", ["Jomtien Beach"])],
}  # fmt: skip
ONE_TIME = ("TaxonFixesForIoc101", "CountryNames2019", "CountryNames2023", "CountryNames2024",
            "CountryNames2025", "VinBreastedAmazonIoc", "IocCentralisAfricanGreyWoodpecker",
            "EBird2026States", "moveImageTripLinksToPhotos", "CountryNames2026",
            "EBirdLate2026States", "EBird2026UkAndIrelandCounties")  # fmt: skip
#: Those a list saved by the 2025 release hasn't had.
SINCE_2025 = ("EBird2026States", "CountryNames2026", "EBirdLate2026States",
              "EBird2026UkAndIrelandCounties")  # fmt: skip


def _mappings(pack: sqlite3.Connection, taxonomy: str) -> list[tuple[str, str, str]]:
    rows = pack.execute("SELECT from_id, kind, coalesce(to_id, from_id) FROM upgrade_mappings "
                        "WHERE from_taxonomy = ? ORDER BY from_id", (taxonomy,))  # fmt: skip
    return [(str(a), str(b), str(c)) for a, b, c in rows]


def _ranks(pack: sqlite3.Connection, taxonomy: str) -> dict[str, str]:
    base = pack.execute("SELECT id FROM taxonomies WHERE kind = 'base'").fetchone()[0]
    del taxonomy
    return {str(i): str(r) for i, r in pack.execute(
        "SELECT id, rank FROM taxa WHERE taxonomy_id = ?", (base,))}  # fmt: skip


def _children(pack: sqlite3.Connection) -> dict[str, list[str]]:
    base = pack.execute("SELECT id FROM taxonomies WHERE kind = 'base'").fetchone()[0]
    found: dict[str, list[str]] = {}
    query = (
        "SELECT name, parent_id FROM taxa WHERE taxonomy_id = ? AND rank = 'subspecies' "
        "ORDER BY taxo_ord"
    )
    for name, parent in pack.execute(query, (base,)):
        found.setdefault(str(parent), []).append(str(name))
    return found


def _sighting(attribute: str, value: str, place: str, day: int, extra: str = "") -> str:
    return (f'  <sighting {attribute}="{value}"{extra} loc="{place}" '
            f'date="2024-{1 + day // 28 % 12:02d}-{1 + day % 28:02d}"/>')  # fmt: skip


def _add_states(lines: list[str]) -> tuple[list[str], list[str]]:
    """The 2025 list's places for EBird2026States, under their countries; the IDs of the
    states and their children (for sightings)."""
    places: list[str] = []
    out: list[str] = []
    for line in lines:
        found = re.search(r'<country id="([^"]+)"', line)
        if found is None or found.group(1) not in STATES_2025 or not line.endswith("/>"):
            out.append(line)
            continue
        indent = line[: len(line) - len(line.lstrip())]
        out.append(line[:-2] + ">")
        for xml_id, name, code, children in STATES_2025[found.group(1)]:
            kind = "county" if code is None else "state"
            code_attr = "" if code is None else f' ebirdCode="{code}"'
            places.append(xml_id)
            if not children:
                out.append(f'{indent}  <{kind} id="{xml_id}" name="{name}"{code_attr}/>')
                continue
            out.append(f'{indent}  <{kind} id="{xml_id}" name="{name}"{code_attr}>')
            for i, child in enumerate(children):
                child_id = f"{xml_id.strip('_')}c{i}".replace("-", "")
                places.append(child_id)
                child_name, child_code = (child, None) if isinstance(child, str) else child
                child_attr = "" if child_code is None else f' ebirdCode="{child_code}"'
                out.append(f'{indent}    <county id="{child_id}" name="{child_name}"{child_attr}/>')
            out.append(f"{indent}  </{kind}>")
        out.append(f"{indent}</country>")
    return out, places


def build(pack: sqlite3.Connection, year: str, taxonomy: str) -> str:  # noqa: PLR0915
    rows = _mappings(pack, taxonomy)
    kinds = {from_id: kind for from_id, kind, _to in rows}
    targets = {from_id: to_id for from_id, _kind, to_id in rows}
    old_ids = set(kinds)
    text = (BSXM / "checklist_status.bsxm").read_text(encoding="utf-8")
    text = text.replace('taxonomy="clements2026"', f'taxonomy="{taxonomy}"', 1)
    edge = (BSXM / "edge_cases.expected.bsxm").read_text(encoding="utf-8")
    mammals = edge[edge.index("  <taxonomy ") : edge.index("  </taxonomy>\n") + 14]
    text = text.replace("  <locations>", mammals + "  <locations>", 1)

    # Existing sightings and checklist entries: kept where the old taxonomy has every ID.
    def known(line: str) -> bool:
        found = re.search(r' (taxon|sp|hybrid|taxonSsp)="([^"]*)"', line)
        if found is None or 'taxonomy="test-mammals"' in line:
            return True
        ids = re.split(r"[,|]", found.group(2))
        if found.group(1) == "taxonSsp":
            ids = ids[:1]
        return all(taxon_id in old_ids for taxon_id in ids)

    lines = [line for line in text.split("\n")
             if not line.lstrip().startswith(("<sighting ", "<entry ")) or known(line)]  # fmt: skip
    lines = [line for line in lines if "<one-time-upgrade>" not in line]
    state_places: list[str] = []
    if year == "2025":
        lines, state_places = _add_states(lines)

    chosen = (
        sorted(old_ids)
        if year == "2025"
        else sorted(from_id for from_id, kind, to_id in rows if kind != "SAME" or to_id != from_id)
    )
    places = PLACES + tuple(state_places)
    added = [_sighting("taxon", taxon_id, places[i % len(places)], i)
             for i, taxon_id in enumerate(chosen)]  # fmt: skip
    # sp. and hybrids: pairs of neighbors among splits, lumps and merges
    moving = [from_id for from_id, kind, _to in rows if kind in ("SPLT", "LUMP", "MULT", "SM??")]
    lumps: dict[str, list[str]] = {}
    for from_id, kind, to_id in rows:
        if kind == "LUMP":
            lumps.setdefault(to_id, []).append(from_id)
    pairs = [(moving[i], moving[i + 1]) for i in range(0, min(len(moving) - 1, 400), 2)]
    pairs += [(group[0], group[1]) for group in lumps.values() if len(group) > 1][:100]
    for i, (first, second) in enumerate(pairs):
        if first == second:
            continue
        attribute = "hybrid" if i % 4 == 3 else "sp"
        added.append(_sighting(attribute, ",".join(sorted((first, second))),
                               PLACES[i % len(PLACES)], i))  # fmt: skip
    # Secondary subspecies
    ranks = _ranks(pack, taxonomy)
    children = _children(pack)
    supplement = pack.execute(
        "SELECT species_id, subspecies FROM upgrade_subspecies_mappings "
        "WHERE from_taxonomy = ? ORDER BY ord", (taxonomy,)).fetchall()  # fmt: skip
    ssps = [(str(s), str(n)) for s, n in supplement if s in old_ids][:200]
    species = [from_id for from_id, kind, to_id in rows
               if ranks.get(to_id) == "species" and kind != "MULT"]  # fmt: skip
    ssps += [(from_id, children[targets[from_id]][0]) for from_id in species
             if children.get(targets[from_id])][:300]  # fmt: skip
    ssps += [(from_id, "zznomatch") for from_id in species[:50]]
    ssps += [(from_id, "zznomatch") for from_id, kind, _to in rows if kind == "MULT"][:50]
    for i, (taxon_id, name) in enumerate(ssps):
        added.append(_sighting("taxonSsp", f"{taxon_id}|{name}", PLACES[i % len(PLACES)], i))
    added.append('  <sighting taxonomy="test-mammals" taxon="spPanleo" loc="kent" '
                 'date="2024-02-02" count="2"/>')  # fmt: skip
    # Custom checklists
    mults = [from_id for from_id, kind, _to in rows if kind == "MULT"]
    checklists = []
    for place in CHECKLIST_PLACES:
        entries = [f'    <entry taxon="{taxon_id}"/>' for taxon_id in mults]
        if len(moving) > 1:
            entries.append(f'    <entry sp="{",".join(sorted(moving[:2]))}" status="rarity"/>')
        for group in list(lumps.values())[:3]:
            if len(group) > 1:
                entries.append(f'    <entry taxon="{group[0]}"/>')
                entries.append(f'    <entry taxon="{group[1]}" status="endemic"/>')
        checklists += [f'  <checklist loc="{place}">', *entries, "  </checklist>"]

    last = max(i for i, line in enumerate(lines) if line.startswith("  <sighting "))
    lines[last + 1 : last + 1] = added
    first_checklist = next((i for i, line in enumerate(lines) if line.startswith("  <checklist ")),
                           None)  # fmt: skip
    at = first_checklist if first_checklist is not None else last + 1 + len(added)
    lines[at:at] = checklists
    end = max(i for i, line in enumerate(lines) if line.startswith("</report-set>"))
    lines[end:end] = [f"  <one-time-upgrade>{name}</one-time-upgrade>" for name in ONE_TIME
                      if year != "2025" or name not in SINCE_2025]  # fmt: skip
    return "\n".join(lines)


def main() -> int:
    pack = sqlite3.connect(sys.argv[1])
    for year, taxonomy in YEARS.items():
        text = build(pack, year, taxonomy)
        out = BSXM / f"upgrade_{year}.bsxm.gz"
        out.write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
        print(f"wrote {out}: {text.count('<sighting ')} sightings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
