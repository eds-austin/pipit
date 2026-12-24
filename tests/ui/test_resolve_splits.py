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

from pipit.domain.locations import predefined_locations
from pipit.storage.lists import import_bsxm
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon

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
        predefined_locations(pack),
    )
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def test_upgrade_notice_and_resolve_splits(running: Running, tmp_path: Path) -> None:
    from PySide6.QtCore import QUrl

    window = running.window
    upgrade = running.upgrade
    running.app.setBrowseTaxonomy("clements")  # the counts are Scythebill's in eBird/Clements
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


class _AnyTaxon:
    def __contains__(self, _item: object) -> bool:
        return True


def _scroll_the_notice(running: Running) -> None:
    """In the smallest window it stays inside, and the keys reach the end of it: Page Down and
    Up the whole notice, Down and Up its lists, the first to its end and then the next."""
    from PySide6.QtCore import QObject

    window = running.window
    window.resize(1024, 640)
    notice, body, sps, becomes = (
        window.findChild(QObject, name)
        for name in ("upgradeNotice", "upgradeBody", "upgradeSps", "upgradeBecomes")
    )

    def left(view: Any) -> float:
        end = view.property("contentHeight") - view.property("height")
        return float(end - view.property("contentY"))

    wait_until(lambda: 0 < notice.property("height") <= 640)
    assert left(body) > 0
    for _ in range(10):
        key(window, "Key_PageDown")
    wait_until(lambda: abs(left(body)) < 1)
    for _ in range(10):
        key(window, "Key_PageUp")
    wait_until(lambda: body.property("contentY") == 0)
    assert left(sps) > 0
    assert left(becomes) > 0
    for _ in range(sps.property("count") + 2 * becomes.property("count")):
        key(window, "Key_Down")
    wait_until(lambda: abs(left(sps)) < 1 and abs(left(becomes)) < 1)
    key(window, "Key_Up")
    wait_until(lambda: left(becomes) > 1 and abs(left(sps)) < 1)


def test_list_in_last_years_taxonomy_upgrades_on_open(
    qapp: object, built_pack: Path, tmp_path: Path
) -> None:
    """A list stored in Clements 2022 opens with this year's pack (here at startup, before the
    screens exist): it's upgraded after a snapshot, the notice says where the snapshot is,
    and "Not now" leaves every new sp. in Resolve splits."""
    from pipit.bsxm.reader import read_bsxm
    from pipit.storage.database import ListDatabase
    from pipit.storage.repository import save_report

    path = tmp_path / "old.pipit"
    data = gzip.decompress((FIXTURES / "upgrade_2022.bsxm.gz").read_bytes())
    database = ListDatabase.create(path)
    with database.bulk("Import") as connection:
        save_report(connection, read_bsxm(data, "clements2022", _AnyTaxon()).report)
    database.close()
    running = _start(path, built_pack, tmp_path / "backups")
    try:
        upgrade = running.upgrade
        running.app.setBrowseTaxonomy("clements")
        wait_until(lambda: upgrade.noticeOpen)
        snapshot = upgrade.notice["snapshot"]
        assert snapshot.startswith("pre-taxonomy-upgrade-")
        assert list((tmp_path / "backups").rglob(snapshot))
        assert not running.app.readOnly
        wait_focus(running, "upgradeUseChecklists")
        _scroll_the_notice(running)
        upgrade.finishNotice(False)
        wait_until(lambda: not upgrade.noticeOpen)
        wait_until(lambda: running.shell.currentKey == "taxonomies")
        wait_until(lambda: upgrade.pendingSightings == 421)
        assert not running.errors  # type: ignore[attr-defined]

        # On a read-only list, Done says so (it used to raise) and keeps them.
        messages: list[str] = []
        running.app.message.connect(messages.append)
        running.app.database.read_only = True
        upgrade.finish()
        assert messages == ["This list is read-only"]
        assert upgrade.pendingSightings == 421
        running.app.database.read_only = False
    finally:
        _stop(running)


def test_resolve_splits_in_avilist(running: Running, tmp_path: Path) -> None:
    """With AviList shown, Resolve splits is in AviList, as Scythebill's is in your preferred
    taxonomy: a sp. AviList doesn't split is hidden, the names and choices are AviList's,
    and a choice is stored as its eBird/Clements mapping. Back in eBird/Clements, all of
    them show again."""
    from PySide6.QtCore import QUrl

    window = running.window
    upgrade = running.upgrade
    source = tmp_path / "old.bsxm"
    source.write_bytes(gzip.decompress((FIXTURES / "upgrade_2022.bsxm.gz").read_bytes()))
    running.app.setBrowseTaxonomy("clements")
    running.app.importScythebill(QUrl.fromLocalFile(str(source)))
    wait_until(lambda: upgrade.noticeOpen)
    key(window, "Key_Return")
    wait_until(lambda: not upgrade.noticeOpen)
    wait_until(lambda: upgrade.pendingSightings == 394)
    clements_groups = len(upgrade.groupKeys)

    running.app.setBrowseTaxonomy("avilist")
    wait_until(lambda: upgrade.pendingSightings == 346)  # 48 aren't a sp. in AviList
    assert len(upgrade.groupKeys) == 290 < clements_groups  # some sp. merge in AviList
    first = upgrade.groups.rows()[0]
    assert first["common"].startswith("Brown Tinamou (C.o.cerviniventris)/(C.o.knoxi)/")
    assert upgrade.choices[0]["common"] == "Brown Tinamou (C.o.cerviniventris)"

    # 1 on the first sighting: AviList's first choice, stored as its eBird/Clements mapping.
    display = running.app.entry_taxa.display
    expected = display.mapping_of(SightingTaxon.single("sspCryptobscer"))
    wait_focus(running, "resolveGroups")
    key(window, "Key_Return")
    wait_focus(running, "resolveSightings")
    sighting = upgrade.sightingIds[0]
    key(window, "Key_1", text="1")
    wait_until(lambda: upgrade.pendingSightings == 345)
    stored = database_rows(running, f"SELECT taxon_id FROM sightings WHERE id = {sighting}")
    assert expected is not None and stored == [(expected.id,)]
    ctrl(window, "Key_Z")
    wait_until(lambda: upgrade.pendingSightings == 346)

    running.app.setBrowseTaxonomy("clements")
    wait_until(lambda: upgrade.pendingSightings == 394)
    assert not running.errors  # type: ignore[attr-defined]
