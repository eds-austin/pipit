"""A list from before eBird's late-2026 places, opened with this pack (offscreen, by the
keyboard): the notice says what became of its locations and where the snapshot is, and Enter
closes it without touching the list or anything still to resolve."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from qt_wait import wait_until
from test_enter_screen import Running, _start, _stop, database_rows, key, wait_focus

from pipit.bsxm.reader import read_bsxm
from pipit.storage.database import ListDatabase
from pipit.storage.repository import save_report
from pipit.storage.sighting_ops import set_sps_to_resolve
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
PLACES = Path(__file__).parents[1] / "fixtures" / "bsxm" / "places_2026.bsxm"


class _AnyTaxon:
    def __contains__(self, _item: object) -> bool:
        return True


def _stored(path: Path) -> None:
    """As an earlier Pipit kept it, with a sp. still to resolve."""
    report = read_bsxm(PLACES.read_bytes(), "clements2026", _AnyTaxon()).report
    sp = SightingTaxon(SightingTaxonType.SP, ("spAnaspla", "spAnasrub"))
    with ListDatabase.create(path) as database, database.bulk("Import") as connection:
        save_report(connection, report)
        set_sps_to_resolve(connection, frozenset({sp}))


def _open(qapp: object, built_pack: Path, tmp_path: Path) -> Running:
    path = tmp_path / "places.pipit"
    if not path.exists():
        _stored(path)
    return _start(path, built_pack, tmp_path / "backups")


def test_the_notice_after_places_are_upgraded(
    qapp: object, built_pack: Path, tmp_path: Path
) -> None:
    running = _open(qapp, built_pack, tmp_path)
    try:
        upgrade = running.upgrade
        wait_until(lambda: upgrade.noticeOpen)
        notice = upgrade.notice
        assert notice["taxonomy"] is False
        assert notice["snapshot"].startswith("pre-places-upgrade-")
        assert list((tmp_path / "backups").rglob(notice["snapshot"]))
        assert {"before": "Omagh", "after": "Tyrone"} in notice["renamed"]
        assert "Merseyside" in notice["nowCustom"]
        assert "Isles of Scilly" in notice["nowBuiltIn"]
        assert running.app.undoLabel == ""
        wait_focus(running, "upgradeContinue")
        # More locations than fit: the arrow keys scroll them, and stop at each end.
        names = running.window.findChild(QObject, "upgradeLocations")
        assert names.property("count") > 10
        key(running.window, "Key_Up")
        assert names.property("contentY") == 0
        for _ in range(names.property("count")):
            key(running.window, "Key_Down")
        end = names.property("contentHeight") - names.property("height")
        wait_until(lambda: abs(names.property("contentY") - end) < 1)
        key(running.window, "Key_Return")
        wait_until(lambda: not upgrade.noticeOpen)
        assert running.app.undoLabel == ""
        assert database_rows(running, "SELECT count(*) FROM sps_to_resolve") == [(1,)]
        assert running.shell.currentKey == "home"
        assert not running.errors  # type: ignore[attr-defined]
    finally:
        _stop(running)
    # Told once.
    again = _open(qapp, built_pack, tmp_path)
    try:
        assert not again.upgrade.noticeOpen
    finally:
        _stop(again)
