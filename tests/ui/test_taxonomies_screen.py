"""The Taxonomies screen driven by the keyboard (offscreen): switch the birds between AviList
and eBird/Clements, browse the list's own taxonomy (the test mammals) on Species and Locations,
and delete it with its sightings, then undo."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import Running, _start, _stop, ctrl, database_rows, key, wait_focus

from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
FIXTURE = Path(__file__).parents[1] / "fixtures" / "bsxm" / "taxonomies.bsxm"
MAMMALS = "SELECT count(*) FROM sightings WHERE taxonomy_id = 'test-mammals'"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "taxonomies.pipit"
    import_bsxm(FIXTURE, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                pack.predefined_locations())  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def species_names(running: Running) -> list[str]:
    return [row["common"] for row in running.species.taxa_model.rows() if not row["heading"]]


def test_taxonomies_by_keyboard(running: Running) -> None:
    window = running.window
    app = running.app
    taxonomies = running.taxonomies
    assert taxonomies.keys == ["avilist", "clements", "test-mammals"]
    assert taxonomies.current == "avilist"
    # Birds only on Species: no lions among them.
    ctrl(window, "Key_3")
    wait_until(lambda: len(species_names(running)) > 0)
    assert "Lion" not in species_names(running)

    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")
    key(window, "Key_Down")
    key(window, "Key_Return")  # eBird/Clements, saved for next time
    wait_until(lambda: taxonomies.current == "clements")
    assert app.settings.display_taxonomy == "clements"

    key(window, "Key_Down")
    key(window, "Key_Return")  # the test mammals, on Species and Locations
    wait_until(lambda: taxonomies.current == "test-mammals")
    assert app.browseTaxonomyName == "Test Mammals"
    assert app.settings.display_taxonomy == "clements"  # birds elsewhere stay as they were
    ctrl(window, "Key_3")
    wait_until(lambda: "Lion" in species_names(running))
    assert set(species_names(running)) == {"Lion", "Cave Lion"}  # the Asiatic Lion is a Lion
    lion = next(row for row in running.species.taxa_model.rows() if row["common"] == "Lion")
    assert lion["sightings"] == 3

    # Delete them (with their 4 sightings); browsing goes back to the birds. Ctrl+Z undoes.
    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")
    key(window, "Key_Delete")
    wait_focus(running, "confirmDeleteTaxonomy")
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, MAMMALS) == [(0,)])
    wait_until(lambda: taxonomies.keys == ["avilist", "clements"])
    assert taxonomies.current == "clements"
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, MAMMALS) == [(4,)])
    wait_until(lambda: taxonomies.keys == ["avilist", "clements", "test-mammals"])
    assert not running.errors  # type: ignore[attr-defined]
