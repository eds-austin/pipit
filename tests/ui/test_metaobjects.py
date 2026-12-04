"""Every object QML sees keeps its class's one metaobject. PySide gives a QObject a metaobject
of its own, freed with it, when a signal is connected to one of its methods that isn't a
``@Slot``. QML caches what a class has by its metaobject's address, so once another object's
metaobject takes a freed address, QML could see that object with the wrong class's members.
In long test runs, the Taxonomies screen sometimes found its backend's methods missing that
way. Connected methods must be slots."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.ui


def _metaobject(item: Any) -> int:
    import shiboken6

    return int(shiboken6.getCppPointer(item.metaObject())[0])


def test_backends_share_their_class_metaobject(qapp: object, tmp_path: Path) -> None:
    from pipit.ui.assembly import AppOptions, build

    def built() -> dict[str, Any]:
        options = AppOptions.sandboxed(pack_path=tmp_path / "no-pack.sqlite",
                                       backups_root=tmp_path / "backups")  # fmt: skip
        return build(options).named()

    first, second = built(), built()
    own = [name for name in first
           if _metaobject(first[name]) != _metaobject(second[name])]  # fmt: skip
    assert own == []


def test_map_items_share_their_class_metaobject(qapp: object) -> None:
    from pipit.ui.map_view import ChoroplethMap, MapLayer

    maps = [ChoroplethMap(), ChoroplethMap()]
    for item in maps:
        item.setProperty("mapLayer", MapLayer())
    assert _metaobject(maps[0]) == _metaobject(maps[1])
