"""The choropleth map: a QML item (``ChoroplethMap``, from ``import Pipit.Maps``) that draws a
``MapLayer``'s regions from the data pack's outlines, filled by count, with pan, zoom, hover and
click. It stands in for Scythebill's ``ChoroplethMapPanel``, drawn in Pipit's style: one
sequential ramp for counts, neutral fills for a real zero and for no data. A layer can instead
colour its regions by category (a species' status, from the item's ``categoryColors``), and
mark a region with a dashed outline that the view fits along with its regions. A region can be
an inset (Alaska): drawn in a box of its own at the bottom left, which stays put.

The outlines are in the Mercator world (``pipit_taxonomy.maps.projection``: 256 units wide at
zoom 0), so one painter transform places them; pens are cosmetic, so borders stay thin at any
zoom. The map is rendered into an image: a pan or zoom moves or scales the last image until it
settles, then the map is rendered again (as Scythebill does).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import (
    Property,
    QObject,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtQml import qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

from pipit.maps.clip import WorldBox
from pipit_taxonomy.maps import outlines
from pipit_taxonomy.maps.projection import MAX_LATITUDE, WORLD, to_world

NO_DATA, ZERO, HAS_COUNT = 0, 1, 2
MIN_ZOOM = 0.5
MAX_ZOOM = 10.0
SETTLE_MS = 120
#: ``INSET_MAX_WIDTH_FRACTION``, ``INSET_MAX_HEIGHT_FRACTION``: an inset box's most, of the map's.
INSET_MAX_WIDTH = 0.18
INSET_MAX_HEIGHT = 0.20
#: ``INSET_FIT_PADDING``: a box's size over that of the region in it.
INSET_PADDING = 1.1
#: Mouse movement (pixels) between press and release still counted as a click.
CLICK_SLOP = 4.0
_TOP = to_world(0.0, MAX_LATITUDE)[1]
_BOTTOM = to_world(0.0, -MAX_LATITUDE)[1]
#: The latitudes the whole-world view fits: the inhabited world, most of Antarctica left out.
_FIT_TOP = to_world(0.0, 78.0)[1]
_FIT_BOTTOM = to_world(0.0, -56.0)[1]


@dataclass(frozen=True, slots=True)
class LayerRegion:
    code: str
    name: str
    #: min x, min y, max x, max y (Mercator world; an inset's max x is past ``WORLD`` across the
    #: antimeridian)
    extent: tuple[float, float, float, float]
    status: int  # NO_DATA, ZERO or HAS_COUNT
    count: int
    group: str  # the code it's drawn as part of (itself, or e.g. Ecuador for the Galápagos)
    #: Several regions drawn as one (a country's states in scope): no border of its own, so
    #: the borders between them don't show; its neighbours' borders outline it. Without data
    #: (every county of a country out of scope), the gaps between them are filled too
    seamless: bool = False
    #: Filled by category: the ``categoryColors`` colour of this key, in place of the count's
    color: str = ""
    #: What the pointer shows for it, in place of a count (its status, say)
    label: str = ""
    #: Bordered though it has no data, as such land otherwise isn't (a state out of scope,
    #: drawn whole)
    bordered: bool = False
    #: Drawn in a box at the bottom left with this label ("AK"), not where it is; the boxes are
    #: in the regions' order
    inset: str = ""


@dataclass(frozen=True, slots=True)
class MarkedRegion:
    """A place to compare with the map, outlined dashed over the regions (Scythebill's
    ``setMarkedRegions``): its outlines by zoom level, drawn as one shape, and its extent."""

    outlines_at: Callable[[int], Sequence[bytes]]
    extent: tuple[float, float, float, float]


class MapLayer(QObject):
    """What a map draws: regions in drawing order, and their outlines by zoom level (loaded
    on first use)."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.regions: list[LayerRegion] = []
        self.minimum = 0
        self.maximum = 0
        self._outlines: Callable[[int], Sequence[bytes]] | None = None
        self.key: object = None  # what the outlines are; the item keeps its paths while equal
        self.fit: tuple[str, ...] = ()  # the codes the view fits (none: the whole world)
        self.fit_box: WorldBox | None = None  # or a box it fits
        self.marked: MarkedRegion | None = None
        self.framed_at: Callable[[int], Sequence[bytes]] | None = None
        self.min_fit_span = 0.0  # the least width (Mercator world units) a fit shows
        self.fit_margin = 0.9  # how much of the map a fit fills
        self.fit_generation = 0  # a new one fits the view again, even to the same codes

    def set_regions(self, regions: list[LayerRegion], key: object,
                    outlines_at: Callable[[int], Sequence[bytes]],
                    fit: Sequence[str] = (), *,
                    fit_box: WorldBox | None = None,
                    marked: MarkedRegion | None = None,
                    framed_at: Callable[[int], Sequence[bytes]] | None = None,
                    min_fit_span: float = 0.0, fit_margin: float = 0.9,
                    refit: bool = False) -> None:  # fmt: skip
        """``fit``: the regions (or groups) the view is fitted to when they change, as when
        the map drills into a country; none fits the whole world. ``fit_box``: a box to
        fit in place of regions (Mercator world; past ``WORLD`` across the antimeridian), when
        it isn't theirs (the states of a country, whole). ``marked``: a region
        outlined dashed, fitted too. ``framed_at``: outlines drawn over the regions by zoom
        level, around the countries they're in (kept while ``key`` is equal, as the regions'
        are). ``fit_margin``: how much of the map a fit fills (less
        leaves room for what's drawn over it). ``refit``: fit the view again even if ``fit``
        is the same (a new species' range)."""
        self.regions = regions
        self.key = key
        self.fit = tuple(fit)
        self.fit_box = fit_box
        self.marked = marked
        self.framed_at = framed_at
        self.min_fit_span = min_fit_span
        self.fit_margin = fit_margin
        if refit:
            self.fit_generation += 1
        self._outlines = outlines_at
        counts = [r.count for r in regions if r.status == HAS_COUNT]
        self.minimum = min(counts, default=0)
        self.maximum = max(counts, default=0)
        self.changed.emit()

    def outlines_at(self, level: int) -> Sequence[bytes]:
        return self._outlines(level) if self._outlines is not None else []

    @Property(bool, notify=changed)
    def fitted(self) -> bool:
        """Whether the view fits some of the map, not the whole world."""
        return bool(self.fit) or self.fit_box is not None or self.marked is not None

    @Property(int, notify=changed)
    def minimumCount(self) -> int:
        return self.minimum

    @Property(int, notify=changed)
    def maximumCount(self) -> int:
        return self.maximum


def _path(blob: bytes) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for rings in outlines.decode(blob):
        for ring in rings:
            xs = ring[0::2]
            ys = ring[1::2]
            path.addPolygon(QPolygonF([QPointF(x, y) for x, y in zip(xs, ys, strict=True)]))
            path.closeSubpath()
    return path


def ramp_color(stops: Sequence[QColor], fraction: float) -> QColor:
    """The sequential ramp's color ``fraction`` of the way from its first stop to its last."""
    if not stops:
        return QColor()
    if len(stops) == 1:
        return QColor(stops[0])
    position = max(0.0, min(1.0, fraction)) * (len(stops) - 1)
    index = min(int(position), len(stops) - 2)
    within = position - index
    low, high = stops[index], stops[index + 1]
    return QColor.fromRgbF(
        low.redF() + (high.redF() - low.redF()) * within,
        low.greenF() + (high.greenF() - low.greenF()) * within,
        low.blueF() + (high.blueF() - low.blueF()) * within,
    )


def _color_property(name: str, notify: Any) -> Any:
    """A QColor property over the attribute ``name``; setting it renders the map again."""

    def getter(self: ChoroplethMap) -> QColor:
        return QColor(getattr(self, name))

    def setter(self: ChoroplethMap, color: QColor) -> None:
        setattr(self, name, QColor(color))
        self._rerender()
        self.colorsChanged.emit()

    return Property(QColor, getter, setter, notify=notify)


class ChoroplethMap(QQuickPaintedItem):
    mapLayerChanged = Signal()
    colorsChanged = Signal()
    hoverChanged = Signal()
    selectionChanged = Signal()
    viewChanged = Signal()
    insetsChanged = Signal()
    regionClicked = Signal(str)
    regionDoubleClicked = Signal(str)

    seaColor = _color_property("_sea", colorsChanged)
    zeroColor = _color_property("_zero", colorsChanged)
    noDataColor = _color_property("_no_data", colorsChanged)
    borderColor = _color_property("_border", colorsChanged)
    hoverColor = _color_property("_hover", colorsChanged)
    selectedColor = _color_property("_selected", colorsChanged)
    markedColor = _color_property("_marked", colorsChanged)
    frameColor = _color_property("_frame", colorsChanged)
    insetColor = _color_property("_inset", colorsChanged)
    insetBorderColor = _color_property("_inset_border", colorsChanged)

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.setAcceptHoverEvents(True)
        self.setKeepMouseGrab(True)  # a drag pans the map, never scrolls what it's in
        self.setAntialiasing(True)
        self._layer: MapLayer | None = None
        self._paths: dict[int, list[QPainterPath]] = {}
        self._paths_key: object = None
        self._sea = QColor("#0E1116")
        self._zero = QColor("#232B37")
        self._no_data = QColor("#1B222C")
        self._border = QColor("#2A3340")
        self._hover = QColor("#8B97A6")
        self._selected = QColor("#E6EDF3")
        self._marked = QColor("#F2545B")
        self._frame = QColor("#5D6876")
        self._inset = QColor("#0E1116")
        self._inset_border = QColor("#3A4656")
        self._inset_margin = 0.0
        self._inset_gap = 0.0
        self._ramp: list[QColor] = []
        self._palette: dict[str, QColor] = {}
        self._marked_paths: dict[int, QPainterPath] = {}
        self._frame_paths: dict[int, list[QPainterPath]] = {}
        self._center = (WORLD / 2, WORLD / 2)
        self._zoom = -1.0  # fitted to the width on first paint
        self._hovered = -1
        self._selected_code = ""
        self._image: QImage | None = None
        self._image_view: tuple[float, ...] | None = None
        self._auto_fit = True  # refitted to the size, until the user moves it
        self._fit_codes: tuple[str, ...] = ()  # what the fit is: these regions, or the world
        self._fit_box: WorldBox | None = None
        self._fit_generation = 0
        self._press: QPointF | None = None
        self._press_center = self._center
        self._dragging = False
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE_MS)
        self._settle.timeout.connect(self._rerender)
        # PySide never frees the Python half of an item QML created. Without this it would keep
        # the layer, its geography and their open data pack after the window is gone.
        held = self.__dict__
        self.destroyed.connect(
            lambda: held.update(_layer=None, _paths={}, _marked_paths={}, _image=None)
        )

    # ------------------------------------------------------------ properties

    def _get_layer(self) -> MapLayer | None:
        return self._layer

    def _set_layer(self, layer: MapLayer | None) -> None:
        if layer is self._layer:
            return
        if self._layer is not None:
            self._layer.changed.disconnect(self._layer_changed)
        self._layer = layer
        if layer is not None:
            layer.changed.connect(self._layer_changed)
        self._layer_changed()
        self.mapLayerChanged.emit()

    mapLayer = Property(QObject, _get_layer, _set_layer, notify=mapLayerChanged)

    def _get_ramp(self) -> list[QColor]:
        return list(self._ramp)

    def _set_ramp(self, colors: list[Any]) -> None:
        self._ramp = [QColor(color) for color in colors]
        self._rerender()
        self.colorsChanged.emit()

    ramp = Property("QVariantList", _get_ramp, _set_ramp, notify=colorsChanged)

    def _get_palette(self) -> dict[str, QColor]:
        return dict(self._palette)

    def _set_palette(self, colors: dict[str, Any]) -> None:
        self._palette = {key: QColor(color) for key, color in colors.items()}
        self._rerender()
        self.colorsChanged.emit()

    #: The fills of regions coloured by category (``LayerRegion.color``), by key.
    categoryColors = Property("QVariantMap", _get_palette, _set_palette, notify=colorsChanged)

    def _get_inset_margin(self) -> float:
        return self._inset_margin

    def _set_inset_margin(self, margin: float) -> None:
        self._inset_margin = margin
        self.insetsChanged.emit()
        self.update()

    #: Between the inset boxes and the map's left and bottom edges.
    insetMargin = Property(float, _get_inset_margin, _set_inset_margin, notify=insetsChanged)

    def _get_inset_gap(self) -> float:
        return self._inset_gap

    def _set_inset_gap(self, gap: float) -> None:
        self._inset_gap = gap
        self.insetsChanged.emit()
        self.update()

    #: Between one inset box and the next.
    insetGap = Property(float, _get_inset_gap, _set_inset_gap, notify=insetsChanged)

    @Property("QVariantList", notify=insetsChanged)
    def insets(self) -> list[dict[str, Any]]:
        """The inset boxes, for their labels: ``label``, ``x``, ``y``, ``width``, ``height``."""
        return [{"label": region.inset, "x": box.x(), "y": box.y(),
                 "width": box.width(), "height": box.height()}
                for _index, region, box in self._inset_boxes()]  # fmt: skip

    def _get_selected_code(self) -> str:
        return self._selected_code

    def _set_selected_code(self, code: str) -> None:
        if code != self._selected_code:
            self._selected_code = code
            self.update()
            self.selectionChanged.emit()

    selectedCode = Property(str, _get_selected_code, _set_selected_code, notify=selectionChanged)

    def _hovered_region(self) -> LayerRegion | None:
        if self._layer is None or not 0 <= self._hovered < len(self._layer.regions):
            return None
        return self._layer.regions[self._hovered]

    @Property(str, notify=hoverChanged)
    def hoveredCode(self) -> str:
        region = self._hovered_region()
        return "" if region is None else region.group

    @Property(str, notify=hoverChanged)
    def hoveredName(self) -> str:
        region = self._hovered_region()
        return "" if region is None else region.name

    @Property(str, notify=hoverChanged)
    def hoveredLabel(self) -> str:
        region = self._hovered_region()
        return "" if region is None else region.label

    @Property(int, notify=hoverChanged)
    def hoveredCount(self) -> int:
        region = self._hovered_region()
        return -1 if region is None or region.status == NO_DATA else region.count

    @Property(float, notify=viewChanged)
    def zoom(self) -> float:
        return self._zoom

    # ------------------------------------------------------------ the view

    @Slot()
    def _layer_changed(self) -> None:
        layer = self._layer
        if layer is None or layer.key != self._paths_key:
            self._paths = {}
            self._frame_paths = {}
            self._paths_key = None if layer is None else layer.key
        self._marked_paths = {}
        fit = () if layer is None else layer.fit
        box = None if layer is None else layer.fit_box
        generation = 0 if layer is None else layer.fit_generation
        if (fit, box, generation) != (self._fit_codes, self._fit_box, self._fit_generation):
            self._fit_codes = fit
            self._fit_box = box
            self._fit_generation = generation
            self._auto_fit = True
            if self._zoom >= 0:
                self._fit()
                self._clamp()
                self.viewChanged.emit()
        self._hovered = -1
        self.hoverChanged.emit()
        self.insetsChanged.emit()
        self._rerender()

    def _scale(self) -> float:
        return float(2.0**self._zoom)

    def _clamp(self) -> None:
        """Keep the view within the world's top and bottom (its sides wrap)."""
        half = self.height() / 2 / self._scale()
        top, bottom = _TOP + half, _BOTTOM - half
        x, y = self._center
        y = (top + bottom) / 2 if top > bottom else min(max(y, top), bottom)
        x = math.fmod(x, WORLD)
        self._center = (x + WORLD if x < 0 else x, y)

    def _transform(self) -> QTransform:
        scale = self._scale()
        return QTransform(scale, 0, 0, scale, self.width() / 2 - self._center[0] * scale,
                          self.height() / 2 - self._center[1] * scale)  # fmt: skip

    def _to_world(self, point: QPointF) -> tuple[float, float]:
        scale = self._scale()
        return (self._center[0] + (point.x() - self.width() / 2) / scale,
                self._center[1] + (point.y() - self.height() / 2) / scale)  # fmt: skip

    @Slot()
    def zoomIn(self) -> None:
        self._zoom_at(self._zoom + 1, QPointF(self.width() / 2, self.height() / 2))

    @Slot()
    def zoomOut(self) -> None:
        self._zoom_at(self._zoom - 1, QPointF(self.width() / 2, self.height() / 2))

    @Slot(float, float)
    def pan(self, dx: float, dy: float) -> None:
        """Move the view by (dx, dy) screen pixels."""
        scale = self._scale()
        self._center = (self._center[0] + dx / scale, self._center[1] + dy / scale)
        self._view_moved()

    @Slot()
    def resetView(self) -> None:
        """What the layer fits, or the whole (inhabited) world."""
        self._auto_fit = True
        self._fit()
        self._view_moved(settle=False)

    def _fit(self) -> None:
        """The layer's box or regions (and marked region) to fit, or the whole (inhabited)
        world."""
        if self._layer is not None and self._fit_box is not None:
            self._show_box(self._fit_box, self._layer.fit_margin, MAX_ZOOM)
            return
        marked = self._layer.marked if self._layer is not None else None
        if (self._fit_codes or marked is not None) and self._fit_extents(
            set(self._fit_codes),
            self._layer.fit_margin if self._layer else 0.9,
            MAX_ZOOM,
            marked=marked,
        ):
            return
        scale = min(max(1.0, self.width()) / WORLD,
                    max(1.0, self.height()) / (_FIT_BOTTOM - _FIT_TOP))  # fmt: skip
        self._zoom = min(max(math.log2(scale), MIN_ZOOM), MAX_ZOOM)
        self._center = (WORLD / 2, (_FIT_TOP + _FIT_BOTTOM) / 2)

    @Slot(str)
    def showRegion(self, code: str) -> None:
        """Center and zoom on the region (or group) ``code``, leaving some margin."""
        if self._fit_extents({code}, 0.8, MAX_ZOOM - 3):
            self._auto_fit = False
            self._view_moved(settle=False)

    def _fit_extents(self, codes: set[str], margin: float, max_zoom: float, *,
                     marked: MarkedRegion | None = None) -> bool:  # fmt: skip
        """Center and zoom on the regions (or groups) ``codes`` and the ``marked`` region, at
        least the layer's ``min_fit_span`` wide; False if there are none."""
        if self._layer is None:
            return False
        extents = [r.extent for r in self._layer.regions
                   if not r.inset and (r.code in codes or r.group in codes)]  # fmt: skip
        if marked is not None:
            extents.append(marked.extent)
        if not extents:
            return False
        min_x = min(e[0] for e in extents)
        min_y = min(e[1] for e in extents)
        max_x = max(e[2] for e in extents)
        max_y = max(e[3] for e in extents)
        if max_x - min_x > WORLD / 2:  # parts on both sides of the antimeridian
            east = [e for e in extents if e[0] >= WORLD / 2]
            min_x = min((e[0] for e in east), default=min_x)
            max_x = max(e[2] + (WORLD if e[2] < WORLD / 2 else 0) for e in extents)
        self._show_box((min_x, min_y, max_x, max_y), margin, max_zoom)
        return True

    def _show_box(self, box: WorldBox, margin: float,
                  max_zoom: float) -> None:  # fmt: skip
        assert self._layer is not None
        min_x, min_y, max_x, max_y = box
        span_x = max(max_x - min_x, 0.5, self._layer.min_fit_span)
        span_y = max(max_y - min_y, 0.5)
        zoom = math.log2(min(max(1.0, self.width()) / span_x,
                             max(1.0, self.height()) / span_y) * margin)  # fmt: skip
        self._zoom = min(max(zoom, MIN_ZOOM), max_zoom)
        self._center = ((min_x + max_x) / 2, (min_y + max_y) / 2)

    def _zoom_at(self, zoom: float, anchor: QPointF) -> None:
        zoom = min(max(zoom, MIN_ZOOM), MAX_ZOOM)
        if zoom == self._zoom:
            return
        world = self._to_world(anchor)
        self._zoom = zoom
        scale = self._scale()
        self._center = (world[0] - (anchor.x() - self.width() / 2) / scale,
                        world[1] - (anchor.y() - self.height() / 2) / scale)  # fmt: skip
        self._view_moved()

    def _view_moved(self, *, settle: bool = True) -> None:
        if settle:
            self._auto_fit = False  # the user moved it
        self._clamp()
        self.viewChanged.emit()
        if settle:
            self.update()  # the last image, moved, until the view settles
            self._settle.start()
        else:
            self._rerender()

    @Slot()
    def _rerender(self) -> None:
        self._image = None
        self.update()

    # ------------------------------------------------------------ insets

    def _inset_boxes(self) -> list[tuple[int, LayerRegion, QRectF]]:
        """The inset regions, by index, and their boxes (``computeInsetBox``): each its
        region's shape, up to the most of the map's width and height, side by side from the
        bottom left."""
        if self._layer is None:
            return []
        found = []
        x = self._inset_margin
        most_width = round(self.width() * INSET_MAX_WIDTH)
        most_height = round(self.height() * INSET_MAX_HEIGHT)
        for index, region in enumerate(self._layer.regions):
            if not region.inset:
                continue
            min_x, min_y, max_x, max_y = region.extent
            span_x, span_y = max_x - min_x, max_y - min_y
            aspect = span_x / span_y if span_x > 0 and span_y > 0 else 1.0
            if most_width / aspect <= most_height:
                width, height = most_width, max(1, round(most_width / aspect))
            else:
                width, height = max(1, round(most_height * aspect)), most_height
            box = QRectF(x, self.height() - self._inset_margin - height, width, height)
            found.append((index, region, box))
            x = box.right() + self._inset_gap
        return found

    @staticmethod
    def _inset_transform(region: LayerRegion, box: QRectF) -> QTransform:
        """``fitGeometryToBox``: from the Mercator world to the region's box."""
        min_x, min_y, max_x, max_y = region.extent
        scale = min(box.width() / max(max_x - min_x, 1e-6),
                    box.height() / max(max_y - min_y, 1e-6)) / INSET_PADDING  # fmt: skip
        center = box.center()
        return QTransform(scale, 0, 0, scale, center.x() - (min_x + max_x) / 2 * scale,
                          center.y() - (min_y + max_y) / 2 * scale)  # fmt: skip

    def _inset_path(self, index: int, transform: QTransform) -> QPainterPath:
        """The inset region's outlines, simplified for its box's scale."""
        paths = self._paths_at(outlines.level_for(math.log2(max(transform.m11(), 1e-6))))
        return paths[index] if index < len(paths) else QPainterPath()

    def _paint_insets(self, painter: QPainter) -> None:
        """The boxes, over the map and never moved with it, each with its region (outlined
        when it's hovered or chosen)."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index, region, box in self._inset_boxes():
            painter.fillRect(box, self._inset)
            transform = self._inset_transform(region, box)
            path = self._inset_path(index, transform)
            fill = self._fill(region)
            highlight = self._highlight_pen(region)
            painter.save()
            painter.setClipRect(box)
            base = painter.transform()
            for offset in (0.0, WORLD) if region.extent[2] > WORLD else (0.0,):
                painter.setTransform(QTransform.fromTranslate(offset, 0) * transform * base)
                painter.setBrush(QBrush(fill))
                painter.setPen(self._region_pen(region, fill))
                painter.drawPath(path)
                if highlight is not None:
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(highlight)
                    painter.drawPath(path)
            painter.restore()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(self._inset_border, 1.0))
            painter.drawRect(box.adjusted(0.5, 0.5, -0.5, -0.5))

    # ------------------------------------------------------------ drawing

    def _level(self) -> int:
        return outlines.level_for(self._zoom)

    def _paths_at(self, level: int) -> list[QPainterPath]:
        found = self._paths.get(level)
        if found is None:
            layer = self._layer
            found = [] if layer is None else [_path(blob) for blob in layer.outlines_at(level)]
            self._paths[level] = found
        return found

    def _frames_at(self, level: int) -> list[QPainterPath]:
        """The outlines drawn over the regions at ``level``."""
        found = self._frame_paths.get(level)
        if found is None:
            framed_at = None if self._layer is None else self._layer.framed_at
            found = [] if framed_at is None else [_path(blob) for blob in framed_at(level)]
            self._frame_paths[level] = found
        return found

    def _offsets(self) -> list[float]:
        """The copies of the world (by x offset) the view shows."""
        half = self.width() / 2 / self._scale()
        first = math.floor((self._center[0] - half) / WORLD)
        last = math.floor((self._center[0] + half) / WORLD)
        return [k * WORLD for k in range(first, last + 1)]

    def _fill(self, region: LayerRegion) -> QColor:
        if region.color:
            return self._palette.get(region.color, self._zero)
        if region.status == NO_DATA:
            return self._no_data
        if region.status == ZERO or self._layer is None:
            return self._zero
        low, high = self._layer.minimum, self._layer.maximum
        fraction = 1.0 if high <= low else (region.count - low) / (high - low)
        return ramp_color(self._ramp, fraction)

    def _region_pen(self, region: LayerRegion, fill: QColor) -> QPen:
        """The region's border."""
        if region.seamless and region.status == NO_DATA:
            pen = QPen(fill, 0.75)  # or the sea shows between thousands of counties
        elif region.seamless:
            pen = QPen(Qt.PenStyle.NoPen)
        elif region.status == HAS_COUNT:
            pen = QPen(fill.darker(135), 0.75)
        elif region.status == ZERO or region.bordered:
            pen = QPen(self._border, 0.5)
        else:
            pen = QPen(Qt.PenStyle.NoPen)
        pen.setCosmetic(True)
        return pen

    def _highlight_pen(self, region: LayerRegion) -> QPen | None:
        """The outline of a region that's chosen or hovered (or whose group is); else None."""
        hovered = self._hovered_region()
        selected = bool(self._selected_code) and self._selected_code in (region.code, region.group)
        if not selected and (hovered is None or region.group != hovered.group):
            return None
        pen = QPen(self._selected if selected else self._hover, 2.0 if selected else 1.25)
        pen.setCosmetic(True)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    def _render(self) -> QImage:
        ratio = self.window().devicePixelRatio() if self.window() is not None else 1.0
        size = QSize(max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio)))
        image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(ratio)
        image.fill(self._sea)
        layer = self._layer
        if layer is None or not layer.regions:
            return image
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paths = self._paths_at(self._level())
        base = self._transform()
        view = QRectF(0, 0, self.width(), self.height())
        for offset in self._offsets():
            transform = QTransform.fromTranslate(offset, 0) * base
            painter.setTransform(transform)
            inverse, _ok = transform.inverted()
            visible = inverse.mapRect(view)
            for region, path in zip(layer.regions, paths, strict=False):
                if region.inset:
                    continue
                min_x, min_y, max_x, max_y = region.extent
                if (max_x < visible.left() or min_x > visible.right()
                        or max_y < visible.top() or min_y > visible.bottom()):  # fmt: skip
                    continue
                fill = self._fill(region)
                painter.setBrush(QBrush(fill))
                painter.setPen(self._region_pen(region, fill))
                painter.drawPath(path)
            pen = QPen(self._frame, 1.0)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for path in self._frames_at(self._level()):
                if path.boundingRect().intersects(visible):
                    painter.drawPath(path)
        painter.end()
        return image

    def paint(self, painter: QPainter) -> None:
        if self.width() <= 0 or self.height() <= 0:
            return
        if self._zoom < 0:
            self._fit()
            self._clamp()
        view = (self._center[0], self._center[1], self._zoom, self.width(), self.height())
        if self._image is None or (view != self._image_view and not self._settle.isActive()):
            self._image = self._render()
            self._image_view = view
        if self._image_view == view:
            painter.drawImage(QPointF(0, 0), self._image)
        else:  # mid-gesture: the last image, moved and scaled to where it now belongs
            x, y, zoom = (self._image_view or view)[:3]
            ratio = 2.0 ** (self._zoom - zoom)
            scale = self._scale()
            left = self.width() / 2 + (x - self._center[0]) * scale - self.width() / 2 * ratio
            top = self.height() / 2 + (y - self._center[1]) * scale - self.height() / 2 * ratio
            painter.fillRect(QRectF(0, 0, self.width(), self.height()), self._sea)
            target = QRectF(left, top, self.width() * ratio, self.height() * ratio)
            painter.drawImage(target, self._image)
        painter.save()
        self._paint_highlights(painter)
        painter.restore()
        self._paint_insets(painter)

    def _paint_highlights(self, painter: QPainter) -> None:
        layer = self._layer
        if layer is None or not layer.regions:
            return
        paths = self._paths_at(self._level())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        base = self._transform()
        for offset in self._offsets():
            painter.setTransform(QTransform.fromTranslate(offset, 0) * base)
            for index, region in enumerate(layer.regions):
                pen = None if region.inset else self._highlight_pen(region)
                if pen is None or index >= len(paths):
                    continue
                painter.setPen(pen)
                painter.drawPath(paths[index])
            marked = self._marked_path()
            if marked is not None:
                pen = QPen(self._marked, 2.0)
                pen.setCosmetic(True)
                pen.setDashPattern([5.0, 3.0])
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.drawPath(marked)

    def _marked_path(self) -> QPainterPath | None:
        """The marked region's outlines at the current level, as one shape: the borders
        between its parts (a group of states) don't show."""
        marked = None if self._layer is None else self._layer.marked
        if marked is None:
            return None
        level = self._level()
        found = self._marked_paths.get(level)
        if found is None:
            parts = [_path(blob) for blob in marked.outlines_at(level)]
            found = parts[0] if parts else QPainterPath()
            for part in parts[1:]:
                found = found.united(part)
            self._marked_paths[level] = found
        return found

    # ------------------------------------------------------------ input

    def region_at(self, point: QPointF) -> int:
        """The index of the region under ``point`` (screen pixels), or -1. Within an inset box
        that's its region or none, never one beneath the box."""
        layer = self._layer
        if layer is None:
            return -1
        for index, region, box in self._inset_boxes():
            if box.contains(point):
                transform = self._inset_transform(region, box)
                inverse, _ok = transform.inverted()
                inside = inverse.map(point)
                inside.setX(inside.x() % WORLD)
                return index if self._inset_path(index, transform).contains(inside) else -1
        x, y = self._to_world(point)
        x = math.fmod(x, WORLD)
        x = x + WORLD if x < 0 else x
        paths = self._paths_at(self._level())
        found = QPointF(x, y)
        for index in range(min(len(paths), len(layer.regions)) - 1, -1, -1):
            if layer.regions[index].inset:
                continue
            min_x, min_y, max_x, max_y = layer.regions[index].extent
            if min_x <= x <= max_x and min_y <= y <= max_y and paths[index].contains(found):
                return index
        return -1

    def _set_hovered(self, index: int) -> None:
        if index != self._hovered:
            self._hovered = index
            self.update()
            self.hoverChanged.emit()

    def hoverMoveEvent(self, event: Any) -> None:
        self._set_hovered(self.region_at(event.position()))

    def hoverLeaveEvent(self, event: Any) -> None:
        self._set_hovered(-1)

    def mousePressEvent(self, event: Any) -> None:
        self._press = event.position()
        self._press_center = self._center
        self._dragging = False
        self.forceActiveFocus()
        event.accept()

    def mouseMoveEvent(self, event: Any) -> None:
        if self._press is None:
            return
        delta = event.position() - self._press
        if not self._dragging and abs(delta.x()) + abs(delta.y()) < CLICK_SLOP:
            return
        self._dragging = True
        scale = self._scale()
        self._center = (self._press_center[0] - delta.x() / scale,
                        self._press_center[1] - delta.y() / scale)  # fmt: skip
        self._view_moved()

    def mouseReleaseEvent(self, event: Any) -> None:
        if self._press is not None and not self._dragging:
            index = self.region_at(event.position())
            region = None if self._layer is None or index < 0 else self._layer.regions[index]
            if region is not None and region.status != NO_DATA:
                self.regionClicked.emit(region.group)
        self._press = None
        self._dragging = False

    def mouseDoubleClickEvent(self, event: Any) -> None:
        index = self.region_at(event.position())
        region = None if self._layer is None or index < 0 else self._layer.regions[index]
        if region is not None and region.status != NO_DATA:
            self.regionDoubleClicked.emit(region.group)
        event.accept()

    def wheelEvent(self, event: Any) -> None:
        steps = event.angleDelta().y() / 120.0
        if steps:
            self._zoom_at(self._zoom + steps * 0.5, event.position())
        event.accept()

    def geometryChange(self, new: QRectF, old: QRectF) -> None:
        super().geometryChange(new, old)
        if new.size() != old.size():
            self.insetsChanged.emit()
        if new.size() != old.size() and self._zoom >= 0:
            if self._auto_fit:
                self._fit()
            self._clamp()
            self._rerender()


_registered = False


def register_types() -> None:
    """``import Pipit.Maps`` in QML: ``ChoroplethMap`` (once per process)."""
    global _registered  # noqa: PLW0603 (QML types are registered once per process)
    if not _registered:
        qmlRegisterType(ChoroplethMap, "Pipit.Maps", 1, 0, "ChoroplethMap")
        qmlRegisterType(MapLayer, "Pipit.Maps", 1, 0, "MapLayer")
        _registered = True
