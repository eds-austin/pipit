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


def test_a_box_is_fitted_and_then_the_world(qapp: object) -> None:
    """The view fits a box whatever the regions are, 0 comes back to it, and a layer with
    nothing to fit goes back to the world."""
    from pipit.ui.map_view import ZERO, ChoroplethMap, LayerRegion, MapLayer
    from pipit_taxonomy.maps.projection import WORLD

    region = LayerRegion("A", "A", (10.0, 10.0, 12.0, 12.0), ZERO, 0, "A")
    layer = MapLayer()
    item = ChoroplethMap()
    item.setWidth(400)
    item.setHeight(300)
    item.setProperty("mapLayer", layer)
    item.resetView()
    world = (item._center, item._zoom)
    assert not layer.fitted

    # Across the antimeridian: from 240 to 20 past the world's edge
    layer.set_regions([region], "k", lambda _level: [], fit_box=(240.0, 80.0, WORLD + 20, 100.0))
    assert layer.fitted
    assert item._center == ((240.0 + WORLD + 20) / 2 - WORLD, 90.0)
    fitted = (item._center, item._zoom)
    item.pan(50, 20)
    item.zoomIn()
    assert (item._center, item._zoom) != fitted
    # The same box again leaves the view where the user moved it
    moved = (item._center, item._zoom)
    layer.set_regions([region], "k", lambda _level: [], fit_box=(240.0, 80.0, WORLD + 20, 100.0))
    assert (item._center, item._zoom) == moved
    item.resetView()
    assert (item._center, item._zoom) == fitted

    layer.set_regions([region], "k", lambda _level: [])
    assert (item._center, item._zoom) == world


def _square(left: float, top: float, right: float, bottom: float) -> list[Any]:
    """An outline's polygon: a rectangle in the Mercator world."""
    return [[left, top, right, top, right, bottom, left, bottom]]


def _inset_map(insets: bool = True) -> tuple[Any, Any]:
    """An 800 by 600 map of a mainland that fills it, and two states: "AK", 40 by 30 across
    the antimeridian (its larger part, past the seam, is 30 wide), and "HI", 20 by 5."""
    from pipit.ui.map_view import HAS_COUNT, ChoroplethMap, LayerRegion, MapLayer
    from pipit_taxonomy.maps import outlines
    from pipit_taxonomy.maps.projection import WORLD

    blobs = [
        outlines.encode([_square(0.0, 0.0, 250.0, 250.0)]),
        outlines.encode([_square(WORLD - 10, 50.0, WORLD, 80.0), _square(0.0, 50.0, 30.0, 80.0)]),
        outlines.encode([_square(5.0, 110.0, 25.0, 115.0)]),
    ]
    regions = [
        LayerRegion("US-48", "Mainland", (0.0, 0.0, 250.0, 250.0), HAS_COUNT, 5, "US-48"),
        LayerRegion("US-AK", "Alaska", (WORLD - 10, 50.0, WORLD + 30, 80.0), HAS_COUNT, 7,
                    "US-AK", inset="AK" if insets else ""),
        LayerRegion("US-HI", "Hawaii", (5.0, 110.0, 25.0, 115.0), HAS_COUNT, 9,
                    "US-HI", inset="HI" if insets else ""),
    ]  # fmt: skip
    layer = MapLayer()
    layer.set_regions(regions, "k", lambda _level: blobs, ["US-48"])
    item = ChoroplethMap()
    item.setWidth(800)
    item.setHeight(600)
    item.setProperty("insetMargin", 10.0)
    item.setProperty("insetGap", 8.0)
    item.setProperty("mapLayer", layer)
    item.resetView()
    return item, layer


def _boxes(item: Any) -> dict[str, tuple[float, float, float, float]]:
    return {box["label"]: (box["x"], box["y"], box["width"], box["height"])
            for box in item.property("insets")}  # fmt: skip


def _code_at(item: Any, x: float, y: float) -> str:
    from PySide6.QtCore import QPointF

    index = item.region_at(QPointF(x, y))
    return "" if index < 0 else str(item.mapLayer.regions[index].code)


def test_inset_boxes_take_their_regions_shape(qapp: object) -> None:
    """Up to 18% of the width (144) and 20% of the height (120), from the bottom left, as
    ``computeInsetBox``: 40 by 30 is held by the width, and 20 by 5 too."""
    item, _layer = _inset_map()
    assert _boxes(item) == {"AK": (10, 482, 144, 108), "HI": (162, 554, 144, 36)}
    # A flat map: held by the height, 20% of 200
    item.setHeight(200)
    assert _boxes(item)["AK"] == (10, 150, 53, 40)


def test_inset_boxes_stay_put_and_are_hit_first(qapp: object) -> None:
    """A click in a box finds its state, or nothing: never the region beneath. The boxes and
    what's in them stay where they are as the map moves, and the state isn't at its real
    place."""
    item, _layer = _inset_map()
    boxes = _boxes(item)

    def check() -> None:
        assert _boxes(item) == boxes
        assert _code_at(item, 10 + 72, 482 + 54) == "US-AK"
        assert _code_at(item, 162 + 72, 554 + 18) == "US-HI"
        assert _code_at(item, 10 + 2, 482 + 2) == ""  # the box's edge, the mainland beneath
        assert _code_at(item, 400, 300) == "US-48"

    check()
    item.pan(30, -20)
    check()
    item.zoomIn()
    check()
    item.resetView()
    # Hawaii's real place is the mainland's
    scale = 2 ** item.property("zoom")
    x = item.width() / 2 + (15.0 - item._center[0]) * scale
    y = item.height() / 2 + (112.5 - item._center[1]) * scale
    assert _code_at(item, x, y) == "US-48"
    # Nor does showing it move the map there
    view = (item._center, item._zoom)
    item.showRegion("US-HI")
    assert (item._center, item._zoom) == view


def test_an_inset_across_the_antimeridian_is_one_piece(qapp: object) -> None:
    """Both of Alaska's sides are in its box, the west (of the seam) a quarter of its width."""
    from PySide6.QtGui import QColor, QImage, QPainter

    item, _layer = _inset_map()
    x, y, width, height = _boxes(item)["AK"]
    across = [_code_at(item, x + width * part, y + height / 2) for part in (0.1, 0.35, 0.9)]
    assert across == ["US-AK"] * 3
    assert _code_at(item, x + width * 0.02, y + height / 2) == ""  # the margin around it

    # And drawn there, in its count's color
    item.setProperty("ramp", ["#000000", "#ffffff"])
    item.setProperty("insetColor", "#ff0000")
    image = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    item.paint(painter)
    painter.end()
    half = QColor.fromRgbF(0.5, 0.5, 0.5)  # 7, between 5 and 9
    for part in (0.1, 0.35, 0.9):
        found = image.pixelColor(round(x + width * part), round(y + height / 2))
        assert abs(found.red() - half.red()) <= 1 and found.red() == found.blue()
    assert image.pixelColor(round(x + 2), round(y + height / 2)) == QColor("#ff0000")


def test_no_insets_no_boxes(qapp: object) -> None:
    """The boxes go when the layer has no inset regions (back to the world)."""
    item, layer = _inset_map()
    changes: list[bool] = []
    item.insetsChanged.connect(lambda: changes.append(True))
    plain, plain_layer = _inset_map(insets=False)
    assert _boxes(plain) == {}
    layer.set_regions(plain_layer.regions, "world", plain_layer.outlines_at)
    assert _boxes(item) == {}
    assert changes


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
