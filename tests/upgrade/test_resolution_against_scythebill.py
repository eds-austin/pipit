"""After the taxonomy upgrade, as Scythebill does it (tools/oracle/ResolveOracle.java) on the
three upgrade fixtures: the notice's lists (the taxa to check and the sp., in taxonomic order,
with their names), the offer to resolve with checklists (its counts and "X will become Y"),
the list after accepting it, and after resolving sp. by hand one sighting at a time. Both
lists export byte for byte as Scythebill saves them; undo brings back the list before."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from pipit.output.names import resolved_common_name, resolved_full_name
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.storage.database import ListDatabase
from pipit.storage.lists import export_bsxm, import_bsxm
from pipit.storage.sighting_ops import change_taxa, set_sps_to_resolve, sps_to_resolve
from pipit.taxa.sighting_taxon import SightingTaxon
from pipit.upgrade.resolution import (
    nearest_checklist,
    plan_checklist_resolution,
    sightings_to_resolve,
    still_sp,
    to_resolve,
)
from pipit.upgrade.taxonomy import TaxonomyUpgrader

FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"
YEARS = ("2025", "2022", "2015")
EXPECTED = json.loads((FIXTURES / "upgrade_resolve.json").read_text())


@pytest.fixture(scope="module")
def upgrader(pack: Any) -> TaxonomyUpgrader:
    loaded: list[Any] = []

    def taxonomies() -> Any:
        if not loaded:
            loaded.append(pack.load_base_and_avilist())
        return loaded[0]

    return TaxonomyUpgrader(pack, taxonomies)


def ids(taxon: SightingTaxon) -> str:
    return ",".join(taxon.ids)


def exported(database: ListDatabase, path: Path) -> dict[str, Any]:
    export_bsxm(database, path)
    data = path.read_bytes()
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


@pytest.mark.scythebill
@pytest.mark.parametrize("year", YEARS)
def test_resolution_matches_scythebill(
    pack: Any, upgrader: TaxonomyUpgrader, year: str, tmp_path: Path
) -> None:
    source = tmp_path / f"upgrade_{year}.bsxm"
    source.write_bytes(gzip.decompress((FIXTURES / f"upgrade_{year}.bsxm.gz").read_bytes()))
    result = import_bsxm(
        source,
        tmp_path / "list.pipit",
        pack.base_taxonomy_id,
        pack.base_taxon_ids(),
        pack.predefined_locations(),
        upgrader=upgrader,
    )
    tracker = result.taxonomy_upgrade
    assert tracker is not None
    base = tracker.base
    lines: list[str] = []
    for resolved in still_sp(base, tracker.warnings):
        lines.append(
            f"warn {ids(resolved.sighting_taxon)}\t{resolved_common_name(resolved)} "
            f"({resolved_full_name(resolved)})"
        )
    for resolved in still_sp(base, tracker.sps):
        lines.append(f"sp {ids(resolved.sighting_taxon)}\t{resolved_common_name(resolved)}")
    pending = to_resolve(base, tracker.sps)

    with ListDatabase.open(result.list_path) as database:
        connection = database.connection
        query_list = load_query_list(connection)
        nearest = nearest_checklist(Checklists(pack, connection, query_list), base.id)
        plan = plan_checklist_resolution(base, query_list.sightings, pending, nearest)
        if plan is None:
            lines.append("counts none")
        else:
            lines.append(
                f"counts {plan.considered} {plan.resolved} {plan.still_sp} {plan.unchanged}"
            )
            lines.extend(
                f"become {ids(line.before.sighting_taxon)} ->"
                + "".join(f" {ids(a.sighting_taxon)}" for a in line.after)
                for line in plan.becomes
            )
            before = exported(database, tmp_path / "before.bsxm")
            with database.action("Resolve sp. with checklists") as writing:
                change_taxa(writing, list(plan.changes))
                set_sps_to_resolve(writing, plan.remaining)
            assert exported(database, tmp_path / "resolved.bsxm") == EXPECTED[f"{year}.resolved"]
            database.undo()
            assert exported(database, tmp_path / "undone.bsxm") == before
            assert sps_to_resolve(connection) == frozenset()
            database.redo()
            pending = plan.remaining
        assert sps_to_resolve(connection) == pending
        lines.extend(sorted(f"remaining {ids(taxon)}" for taxon in pending))

        # By hand, as ResolveOracle does: every third sighting still to resolve, up to 40,
        # becomes the (k mod n)-th of its sorted IDs, one sighting at a time.
        eligible = sightings_to_resolve(load_query_list(connection).sightings, pending)
        changed = 0
        for k, sighting in enumerate(eligible):
            if changed >= 40:
                break
            if k % 3 != 0:
                continue
            chosen = sorted(sighting.taxon.ids)[changed % len(sighting.taxon.ids)]
            with database.action("Resolve a sp.") as writing:
                change_taxa(writing, [(sighting.row, SightingTaxon.single(chosen))])
            changed += 1
        lines.append(f"manual {changed}")
        assert exported(database, tmp_path / "manual.bsxm") == EXPECTED[f"{year}.manual"]

    assert lines == (FIXTURES / f"upgrade_{year}.resolve.txt").read_text().splitlines()
