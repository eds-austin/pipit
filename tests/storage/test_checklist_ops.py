"""Custom checklist edits give exactly Scythebill's file (tools/oracle/ChecklistOps.java on
tests/fixtures/bsxm/checklists.bsxm): after any edit, even none, Scythebill writes the
entries in Java HashMap order, and so does Pipit."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, dump

from pipit.browse.checklists import add_species, checklist_rows, with_status
from pipit.domain.java_hash import guava_capacity, hashmap_order, string_hash, table_size
from pipit.domain.locations import predefined_locations
from pipit.entry.taxa import EntryTaxa
from pipit.storage import checklist_ops as ops
from pipit.storage import integrity
from pipit.storage.checklist_ops import ChecklistError
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

# name -> (display, place, changes); the same as tools/oracle/run.sh.
CASES: dict[str, tuple[str, str, list[str]]] = {
    "unchanged": ("clements", "bayare", []),
    "unchanged_avilist": ("avilist", "bayare", []),
    "edit": (
        "clements",
        "bayare",
        [
            "status=spStrutcam=endemic",
            "remove=spCasuacas",
            "add=spArdeaalb",
            "status=spStrutmol=native",
        ],
    ),
    "small": ("clements", "poirey", ["add=spEgretthu", "add=spAnaspla"]),
}


@pytest.fixture(scope="module")
def taxa(pack: Any) -> dict[str, EntryTaxa]:
    base, avilist = pack.load_base_and_avilist()
    return {"clements": EntryTaxa(base, base), "avilist": EntryTaxa(base, avilist)}


def _open(pack: Any, tmp_path: Path) -> ListDatabase:
    result = import_bsxm(FIXTURES / "checklists.bsxm", tmp_path / "c.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    return ListDatabase.open(result.list_path)


def _edit(taxa: EntryTaxa, entries: list[ops.ChecklistEntry], changes: list[str]) -> list[Any]:
    rows = checklist_rows(taxa, entries)
    for change in changes:
        kind, _, rest = change.partition("=")
        if kind == "add":
            rows, _index = add_species(taxa, rows, rest)
            continue
        taxon, _, status = rest.partition("=")
        index = next(i for i, row in enumerate(rows) if row.row_id == taxon)
        if kind == "remove":
            del rows[index]
        else:
            rows[index] = with_status(rows[index], None if status == "native" else status)
    return rows


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(CASES))
def test_checklist_edits_match_scythebill(
    case: str, pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path
) -> None:
    display, place, changes = CASES[case]
    with _open(pack, tmp_path) as database:
        before = dump(database.connection)
        rows = _edit(taxa[display], ops.read_checklist(database.connection, place), changes)
        with database.action(case) as connection:
            ops.save_checklist(connection, place, [row.entry for row in rows])
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
        database.undo()
        assert dump(database.connection) == before
    expected = FIXTURES / f"checklists.{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_delete_matches_scythebill(pack: Any, tmp_path: Path) -> None:
    with _open(pack, tmp_path) as database:
        with database.action("delete") as connection:
            ops.delete_checklist(connection, "bayare")
        export_bsxm(database, tmp_path / "out.bsxm")
        with pytest.raises(ChecklistError), database.action("again") as connection:
            ops.delete_checklist(connection, "bayare")
    expected = FIXTURES / "checklists.delete.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_new_checklists_go_last_and_bad_ones_are_refused(pack: Any, tmp_path: Path) -> None:
    with _open(pack, tmp_path) as database:
        entries = [ops.ChecklistEntry(SightingTaxon.single("spAnaspla"))]
        with database.action("new") as connection:
            ops.save_checklist(connection, "lakmer", entries)
        places = [place for (place,) in database.connection.execute(
            "SELECT location_xml_id FROM checklists ORDER BY ord")]  # fmt: skip
        assert places[-1] == "lakmer"
        twice = [ops.ChecklistEntry(SightingTaxon.single("spAnaspla"))] * 2
        for bad in (twice, [ops.ChecklistEntry(SightingTaxon.single("spAnaspla"), status="bogus")]):
            with pytest.raises(ChecklistError), database.action("bad") as connection:
                ops.save_checklist(connection, "lakmer", bad)


def test_java_hashing() -> None:
    assert string_hash("hello") == 99162322
    assert string_hash("polygenelubricants") == -(2**31)
    assert [guava_capacity(n) for n in (0, 2, 3, 6, 7, 150)] == [1, 3, 4, 8, 10, 200]
    assert table_size(201) == 256
    # Two keys in the same bucket keep their insertion order.
    assert hashmap_order(["a", "b", "c"], [1, 2, 1], 16) == ["a", "c", "b"]
    assert hashmap_order(["a", "b", "c"], [1, 17, 1], 16) == ["a", "b", "c"]  # 17 & 15 = 1


# A new checklist from your sightings, then saved by the editor: name -> (fixture, display,
# place, changes); the same as tools/oracle/run.sh ("sightings:LOC" then "edit:LOC:...").
FROM_SIGHTINGS: dict[str, tuple[str, str, str, list[str]]] = {
    "checklist_sightings.bayare": ("checklist_sightings", "clements", "bayare", []),
    "checklist_sightings.bayare_avilist": ("checklist_sightings", "avilist", "bayare", []),
    "checklist_sightings.lakmer": ("checklist_sightings", "clements", "lakmer", []),
    "checklist_sightings.califo": ("checklist_sightings", "clements", "_usst_califo", []),
    "checklist_sightings.edited": ("checklist_sightings", "clements", "bayare",
                                   ["remove=spEgretthu", "status=spAnaspla=endemic"]),
    "queries.sightings_wa": ("queries", "clements", "wa", []),
    "queries.sightings_unst": ("queries", "clements", "unst", []),
    "queries.sightings_sit4": ("queries", "avilist", "sit4", []),
}  # fmt: skip


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(FROM_SIGHTINGS))
def test_checklists_from_sightings_match_scythebill(
    case: str, pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path
) -> None:
    from pipit.browse.checklists import checklist_from_sightings
    from pipit.query.session import ListSession
    from pipit_taxonomy.taxa.model import TaxonType

    fixture, display, place, changes = FROM_SIGHTINGS[case]
    result = import_bsxm(FIXTURES / f"{fixture}.bsxm", tmp_path / "c.pipit",
                         pack.base_taxonomy_id, pack.base_taxon_ids(),
                         predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        context = ListSession(database.connection).context(
            taxa["clements"].display, TaxonType.SUBSPECIES
        )
        entries = checklist_from_sightings(context, place)
        rows = _edit(taxa[display], entries, changes)
        with database.action(case) as connection:
            ops.save_checklist(connection, place, [row.entry for row in rows])
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
    expected = FIXTURES / f"{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


# ------------------------------------------------------------------ from text and from eBird

TEXT = Path(__file__).parents[1] / "fixtures" / "checklist_text"
EBIRD = ["cangoo", "brant", "snogoo", "rosgoo", "mallar3", "greegr", "wesgul", "gryjay",
         "stejay", "bkcchi", "ostric2", "orejun", "wrenti"]  # fmt: skip
# name -> (display, place, steps); the same as tools/oracle/run.sh. A step is a file typed
# into the text, or "click" (Find species).
FROM_TEXT: dict[str, tuple[str, str, list[str]]] = {
    "text_oregon": ("clements", "yaqbay", ["oregon.txt", "click", "click"]),
    "text_old_names": ("clements", "yaqbay", ["old_names.txt", "click", "click"]),
    "text_oregon_once": ("clements", "yaqbay", ["oregon.txt", "click"]),
    "text_oregon_more": ("clements", "yaqbay",
                         ["oregon.txt", "click", "oregon_more.txt", "click", "click"]),
    "text_oregon_avilist": ("avilist", "yaqbay", ["oregon.txt", "click", "click"]),
    "text_custom": ("clements", "poirey", ["ratites.txt", "click", "click"]),  # its list gone
    "text_one_species": ("clements", "lighth", ["egret.txt", "click"]),
}  # fmt: skip
FROM_EBIRD: dict[str, tuple[str, list[str]]] = {
    "ebird_oregon": ("yaqbay", [*EBIRD, "nosuch"]),
    "ebird_california": ("muiwoo", [*EBIRD, "cowscj1", "emu1"]),
}


def _checklists(pack: Any, database: ListDatabase) -> Any:
    from pipit.query.checklists import Checklists
    from pipit.query.session import ListSession

    connection = database.connection
    return Checklists(pack, connection, ListSession(connection, pack).query_list)


def _save_and_compare(
    database: ListDatabase, taxa: EntryTaxa, place: str, entries: list[ops.ChecklistEntry],
    case: str, tmp_path: Path,
) -> None:  # fmt: skip
    rows = _edit(taxa, entries, [])
    with database.action(case) as connection:
        ops.save_checklist(connection, place, [row.entry for row in rows])
    assert integrity.check(database.connection) == []
    export_bsxm(database, tmp_path / "out.bsxm")
    expected = FIXTURES / f"checklists.{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(FROM_TEXT))
def test_checklists_from_text_match_scythebill(
    case: str, pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path
) -> None:
    from pipit.browse.checklist_sources import ChecklistFromText

    display, place, steps = FROM_TEXT[case]
    shown = taxa[display]
    with _open(pack, tmp_path) as database:
        if case == "text_custom":
            with database.action("delete") as connection:
                ops.delete_checklist(connection, place)
        session = ChecklistFromText(
            shown.display, shown.base, _checklists(pack, database), place,
            lambda row: None if (stored := shown.stored(row)) is None else stored.taxon,
        )  # fmt: skip
        text, log = "", []
        for step in steps:
            if step == "click":
                found, _new, text = session.find(text)
                log.append(f"found {found} total {len(session.found)}\n{text}\n----\n")
            else:
                typed = (TEXT / step).read_text(encoding="utf-8")
                text = typed if not text else f"{text}\n{typed}"
                session.text_changed()
        # What each Find species left, as Scythebill left it
        expected_log = FIXTURES / f"checklists.{case}.scythebill.bsxm.txt"
        assert "".join(log) == expected_log.read_text(encoding="utf-8")
        _save_and_compare(database, shown, place, session.entries(), case, tmp_path)


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(FROM_EBIRD))
def test_checklists_from_ebird_match_scythebill(
    case: str, pack: Any, taxa: dict[str, EntryTaxa], tmp_path: Path
) -> None:
    from pipit.browse.checklist_sources import checklist_from_ebird

    place, codes = FROM_EBIRD[case]
    clements = taxa["clements"]
    with _open(pack, tmp_path) as database:
        entries = checklist_from_ebird(clements.base, _checklists(pack, database), place, codes,
                                       hotspot=False)  # fmt: skip
        _save_and_compare(database, clements, place, entries, case, tmp_path)
