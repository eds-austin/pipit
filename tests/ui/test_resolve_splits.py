"""After importing a list in an older taxonomy (offscreen, by the keyboard): the upgrade notice
offers checklist resolution, Enter accepts it, and Resolve splits on the Taxonomies screen
shows what's left; digits resolve the chosen or ticked sightings, Ctrl+Z undoes, Done
forgets the rest. Counts are Scythebill's (tests/upgrade/test_resolution_against_scythebill)."""

from __future__ import annotations

import gzip
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import Running, _start, _stop, ctrl, database_rows, key, wait_focus

from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"
PENDING = "SELECT count(*) FROM sps_to_resolve"


@pytest.fixture
def running(
    qapp: object, pack: Any, built_pack: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Running]:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))  # where imports go
    path = tmp_path / "trips.pipit"
    import_bsxm(
        FIXTURES / "trips.bsxm",
        path,
        pack.base_taxonomy_id,
        pack.base_taxon_ids(),
        pack.predefined_locations(),
    )
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_upgrade_notice_and_resolve_splits(running: Running, tmp_path: Path) -> None:
    from PySide6.QtCore import QUrl

    window = running.window
    upgrade = running.upgrade
    source = tmp_path / "old.bsxm"
    source.write_bytes(gzip.decompress((FIXTURES / "upgrade_2022.bsxm.gz").read_bytes()))
    running.app.importScythebill(QUrl.fromLocalFile(str(source)))
    wait_until(lambda: upgrade.noticeOpen)
    notice = upgrade.notice
    assert notice["from"] == "eBird/Clements 2022"
    assert notice["checklists"] is True
    assert (notice["considered"], notice["resolved"], notice["narrowed"], notice["unchanged"]) == (
        421,
        27,
        3,
        391,
    )
    assert notice["sightings"] == 421 and notice["sps"] and notice["becomes"]
    wait_focus(running, "upgradeUseChecklists")

    # Enter takes the offer: one undo step, and what's left goes to Resolve splits.
    key(window, "Key_Return")
    wait_until(lambda: not upgrade.noticeOpen)
    wait_until(lambda: running.shell.currentKey == "taxonomies")
    wait_until(lambda: upgrade.pendingSightings == 391 + 3)
    pending = database_rows(running, PENDING)[0][0]
    assert pending > 0
    wait_focus(running, "resolveGroups")

    # Into the sightings; 1 makes the chosen one the sp.'s first species.
    key(window, "Key_Return")
    wait_focus(running, "resolveSightings")
    key(window, "Key_1", text="1")
    wait_until(lambda: upgrade.pendingSightings == 393)
    ctrl(window, "Key_Z")
    wait_until(lambda: upgrade.pendingSightings == 394)

    # Ctrl+A ticks them all; 2 makes every one of them the second species.
    group = upgrade.groups.rows()[upgrade.groupKeys.index(upgrade.selectedKey)]
    sightings = group["sightings"]
    wait_focus(running, "resolveSightings")
    ctrl(window, "Key_A")
    key(window, "Key_2", text="2")
    wait_until(lambda: upgrade.pendingSightings == 394 - sightings)
    ctrl(window, "Key_Z")
    wait_until(lambda: upgrade.pendingSightings == 394)

    # Done forgets the rest (they stay a sp.); Ctrl+Z brings them back.
    upgrade.finish()
    wait_until(lambda: not upgrade.hasPending)
    assert database_rows(running, PENDING) == [(0,)]
    ctrl(window, "Key_Z")
    wait_until(lambda: upgrade.hasPending)
    assert database_rows(running, PENDING) == [(pending,)]
    # And the checklist resolution itself is one undo step before that.
    ctrl(window, "Key_Z")
    wait_until(lambda: upgrade.pendingSightings == 421)
    assert not running.errors  # type: ignore[attr-defined]
