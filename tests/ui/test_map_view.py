"""The map item's category fills, marked region and fit (``pipit.ui.map_view``), as the
range map uses them."""

from __future__ import annotations

import gc
import math
import weakref
from typing import Any

import pytest


def test_category_fill_marked_region_and_fit(qapp: object) -> None:
    from PySide6.QtGui import QColor

    from pipit.ui.map_view import (
        HAS_COUNT,
        ZERO,
        ChoroplethMap,
        LayerRegion,
        MapLayer,
        MarkedRegion,
    )

    native = LayerRegion("A", "A", (10.0, 10.0, 12.0, 12.0), HAS_COUNT, 1, "A",
                         color="NATIVE", label="Regular")  # fmt: skip
    unlisted = LayerRegion("B", "B", (100.0, 50.0, 101.0, 51.0), ZERO, 0, "B")
    layer = MapLayer()
    item = ChoroplethMap()
    item.setWidth(400)
    item.setHeight(300)
    item.setProperty("mapLayer", layer)
    item.setProperty("categoryColors", {"NATIVE": "#2FBF71"})
    assert item._fill(native) == QColor("#2FBF71")
    assert item._fill(unlisted) == item._zero

    # The regions to fit and the marked region, together
    marked = MarkedRegion(lambda _level: [], (100.0, 50.0, 101.0, 51.0))
    layer.set_regions([native, unlisted], "k", lambda _level: [], ["A"], marked=marked,
                      refit=True)  # fmt: skip
    item._fit()
    assert item._center == ((10.0 + 101.0) / 2, (10.0 + 51.0) / 2)

    # A small range: at least the least span wide
    generation = layer.fit_generation
    layer.set_regions([native, unlisted], "k", lambda _level: [], ["A"], min_fit_span=40.0,
                      fit_margin=0.5, refit=True)  # fmt: skip
    assert layer.fit_generation == generation + 1
    item._fit()
    assert item._center == (11.0, 11.0)
    assert math.isclose(item._zoom, math.log2(min(400 / 40.0, 300 / 2.0) * 0.5))


@pytest.mark.ui
def test_a_map_made_by_qml_lets_go_of_its_layer(qapp: object) -> None:
    """PySide keeps an item QML created after its window is gone. The layer it shows leads to
    an open data pack, so it mustn't keep that too (#158)."""
    from PySide6.QtQml import QQmlApplicationEngine

    from pipit.ui.map_view import MapLayer, register_types

    register_types()
    engine = QQmlApplicationEngine()
    engine.loadData(b"import QtQuick\nimport Pipit.Maps\nWindow { ChoroplethMap {} }")
    window: Any = engine.rootObjects()[0]
    layer = MapLayer()
    item = window.contentItem().childItems()[0]
    item.setProperty("mapLayer", layer)
    assert item._layer is layer

    freed = weakref.ref(layer)
    del layer, item, window, engine
    gc.collect()
    assert freed() is None
