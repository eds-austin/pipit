"""Observers: turning them on, adding and editing give exactly Scythebill's file
(tools/oracle/ObserverOps.java, as its Preferences > Observers tab does them), one undo takes
each back, refused ones change nothing, and the suggested abbreviations are Scythebill's."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_storage import FIXTURES, dump

from pipit.domain.locations import predefined_locations
from pipit.storage import integrity
from pipit.storage import observer_ops as ops
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.observer_ops import Observer, ObserverError

Operation = Callable[[sqlite3.Connection], object]
SUGGESTIONS = Path(__file__).parents[1] / "fixtures" / "oracle" / "observers.suggest.tsv"


def _spec(spec: str) -> tuple[str, str]:
    name, _, abbreviation = spec.partition("|")
    return name, abbreviation


def _on(spec: str, *, add_to_all: bool) -> Operation:
    return lambda c: ops.turn_on(c, *_spec(spec), add_to_all=add_to_all)


def _add(*specs: str) -> Operation:
    return lambda c: [ops.add_observer(c, *_spec(spec)) for spec in specs]


def _edit(*edits: tuple[str, str]) -> Operation:
    return lambda c: [ops.edit_observer(c, xml_id, *_spec(spec)) for xml_id, spec in edits]


def _delete(*deletes: tuple[str, bool]) -> Operation:
    return lambda c: [ops.delete_observer(c, xml_id, drop_only_theirs=drop)
                      for xml_id, drop in deletes]  # fmt: skip


# name -> (list, operation); the same as tools/oracle/run.sh (observers).
CASES: dict[str, tuple[str, Operation]] = {
    "on_all": ("visits.bsxm", _on("Mara Quinn|MQ", add_to_all=True)),
    "on_none": ("visits.bsxm", _on("Mara Quinn|MQ", add_to_all=False)),
    "on_empty": ("new_list.scythebill.bsxm", _on("Theo Park|", add_to_all=True)),
    "on_prefs": ("stored_queries.bsxm", _on("Mara Quinn|MQ", add_to_all=True)),
    "add": ("checklist_sightings.bsxm",
            _add("Ann Lee|AL", "Ana Lewis|AnLe", "|XY", "  Theo   Park |")),
    "edit": ("checklist_sightings.bsxm", _edit(("ben", "Ben Carter|BC"), ("ann", "Ann|AN"))),
    "delete_cy_drop": ("observers_delete.bsxm", _delete(("cyd", True))),
    "delete_cy_leave": ("observers_delete.bsxm", _delete(("cyd", False))),
    "delete_ann_drop": ("observers_delete.bsxm", _delete(("ann", True))),
    "delete_ann_leave": ("observers_delete.bsxm", _delete(("ann", False))),
    "delete_all": ("observers_delete.bsxm",
                   _delete(("ann", False), ("ben", True), ("cyd", True))),
    "off": ("observers_delete.bsxm", ops.turn_off),
    "off_no_prefs": ("checklist_sightings.bsxm", ops.turn_off),
}  # fmt: skip


def _import(name: str, pack: Any, tmp_path: Path) -> Path:
    result = import_bsxm(FIXTURES / name, tmp_path / "t.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    return result.list_path


@pytest.mark.scythebill
@pytest.mark.parametrize("case", sorted(CASES))
def test_observer_changes_match_scythebill(case: str, pack: Any, tmp_path: Path) -> None:
    source, operation = CASES[case]
    with ListDatabase.open(_import(source, pack, tmp_path)) as database:
        before = dump(database.connection)
        with database.action(case) as connection:
            operation(connection)
        assert integrity.check(database.connection) == []
        export_bsxm(database, tmp_path / "out.bsxm")
        database.undo()
        assert dump(database.connection) == before
    expected = FIXTURES / f"observers.{case}.scythebill.bsxm"
    assert (tmp_path / "out.bsxm").read_bytes() == expected.read_bytes()


@pytest.mark.scythebill
def test_refused_changes_change_nothing(pack: Any, tmp_path: Path) -> None:
    with ListDatabase.open(_import("checklist_sightings.bsxm", pack, tmp_path)) as database:
        before = dump(database.connection)
        refusals: list[tuple[Operation, str]] = [
            (_add("Ann Brook|AB"), ops.ALREADY_TAKEN),  # Ann's
            (_add("Ann Brook|A B"), ops.FORBIDDEN_CHARACTER),
            (_add("Ann Brook|A,B"), ops.FORBIDDEN_CHARACTER),
            (_add("   |"), ops.NAME_OR_ABBREVIATION),
            (_edit(("ben", "Ben|AB")), ops.ALREADY_TAKEN),
            (_edit(("nobody", "Who|WH")), "That observer no longer exists."),
            (_on("Mara Quinn|MQ", add_to_all=True), "This list already has observers."),
            (_delete(("nobody", True)), "That observer no longer exists."),
        ]
        for refused, message in refusals:
            with pytest.raises(ObserverError, match=message), database.action("no") as c:
                refused(c)
        assert dump(database.connection) == before
        # An observer keeps its own abbreviation when edited.
        with database.action("keep") as connection:
            ops.edit_observer(connection, "ann", "Ann Brook", "AB")
        assert ops.observers(database.connection)[0] == Observer("ann", "Ann Brook", "AB")


def test_suggested_abbreviations_match_scythebill() -> None:
    """Scythebill's suggestions (ObserverOps.java "suggest:") with Ann (AB) and Ben (BC)."""
    found = [Observer("ann", "Ann", "AB"), Observer("ben", "Ben", "BC")]
    for line in SUGGESTIONS.read_text(encoding="utf-8").splitlines():
        spec, _, expected = line.partition("\t")
        name, _, editing = spec.partition("|")
        assert ops.suggest_abbreviation(found, name, editing or None) == expected, spec


def test_new_ids_follow_scythebill() -> None:
    assert ops.new_observer_id("Ann Lee", "AL", set()) == "anle"
    assert ops.new_observer_id("Ana Lewis", None, {"anle"}) == "anle1"
    assert ops.new_observer_id("Ana Lewis", None, {"anle", "anle1"}) == "anle2"
    assert ops.new_observer_id(None, "XY", set()) == "xy"
    assert ops.new_observer_id(None, "", set()) == "u"
    assert ops.new_observer_id("Éva Ödön", None, set()) == "évöd"
    assert ops.collapse_name("  Theo \t  Park ") == "Theo Park"


@pytest.mark.scythebill
def test_chosen_observers_skip_unknown_ones(pack: Any, tmp_path: Path) -> None:
    with ListDatabase.open(_import("checklist_sightings.bsxm", pack, tmp_path)) as database:
        assert ops.chosen_observers(database.connection) == []
        with database.action("choose") as connection:
            ops.set_chosen_observers(connection, ["ben", "gone", "ann", "ben"])
        assert ops.chosen_observers(database.connection) == ["ben", "ann"]


@pytest.mark.scythebill
def test_usage_and_turning_off_twice(pack: Any, tmp_path: Path) -> None:
    """What deleting asks about (UserSetPanel.deleteUser), and "off" only with observers."""
    with ListDatabase.open(_import("observers_delete.bsxm", pack, tmp_path)) as database:
        c = database.connection
        assert ops.observer_usage(c, "ann") == ops.ObserverUsage(sightings=3, only_theirs=2)
        assert ops.observer_usage(c, "ben") == ops.ObserverUsage(sightings=2, only_theirs=1)
        assert ops.observer_usage(c, "cyd") == ops.ObserverUsage(sightings=3, only_theirs=3)
        assert ops.observer_usage(c, "gone") == ops.ObserverUsage(sightings=0, only_theirs=0)
        with database.action("drop") as connection:
            assert ops.delete_observer(connection, "cyd", drop_only_theirs=True) == 3
        with database.action("off") as connection:
            ops.turn_off(connection)
        assert ops.observers(database.connection) == []
        before = dump(database.connection)
        with pytest.raises(ObserverError, match="no observers"), database.action("no") as c2:
            ops.turn_off(c2)
        assert dump(database.connection) == before
