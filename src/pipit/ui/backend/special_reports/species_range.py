"""One species' range map for QML (``pipit.special.range_map``): its layer, legend and note,
and the location outlined. The checklist status report shows one beside the species'
information, the location being checked outlined; the lifers map's species pop-up shows one
in its map mode, with nothing outlined (Scythebill's ``SpeciesInfoPopover``). QML:
``RangeMap.qml``, given this as ``range``.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal

from pipit.maps.geography import MapGeography
from pipit.query.checklists import Checklists
from pipit.special.lifers_map import MapCodes, species_range
from pipit.special.range_map import (
    MIN_FIT_SPAN_DEGREES,
    RangeMap,
    RegionNames,
    range_map,
    status_text,
)
from pipit.ui.map_view import HAS_COUNT, ZERO, LayerRegion, MapLayer, MarkedRegion
from pipit_taxonomy.maps.projection import WORLD
from pipit_taxonomy.taxa.model import Taxon, Taxonomy


class SpeciesRange(QObject):
    changed = Signal()  # another species or location, or none

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.layer = MapLayer()
        self._range: RangeMap | None = None
        self._key: tuple[Any, ...] | None = None
        self._name = ""
        self._marked_name = ""

    def show(self, species: Taxon, taxonomy: Taxonomy, *, geography: MapGeography,
             checklists: Checklists, codes: MapCodes, names: RegionNames,
             marked: tuple[str | None, str] | None = None) -> None:  # fmt: skip
        """``species``' range, ``marked`` (a location's code, if it has one, and its name)
        outlined; fitted to them when either changes, and left alone when neither does."""
        key = (species.id, marked, id(taxonomy), id(geography), id(checklists))
        if key == self._key:
            return
        self._key = key
        result = species_range(checklists, taxonomy, species.id, codes)
        found = self._range = range_map(geography, result, codes, names,
                                        None if marked is None else marked[0])  # fmt: skip
        self._name = species.common_name or species.name
        self._marked_name = marked[1] if marked is not None and found.marked else ""
        regions = [
            LayerRegion(r.piece.code, r.name, geography.piece_extent(r.piece),
                        HAS_COUNT if r.status else ZERO, 1 if r.status else 0, r.piece.group,
                        color=r.status or "", label=status_text(r.status) if r.status else "")
            for r in found.regions
        ]  # fmt: skip
        pieces = [r.piece for r in found.regions]
        outlined = None
        if found.marked_extent is not None:
            outlined = MarkedRegion(lambda level: geography.piece_outlines(found.marked, level),
                                    found.marked_extent)  # fmt: skip
        self.layer.set_regions(
            regions, ("range", tuple(pieces), id(geography)),
            lambda level: geography.piece_outlines(pieces, level),
            [] if found.empty else found.fit, marked=outlined,
            min_fit_span=WORLD * MIN_FIT_SPAN_DEGREES / 360,
            fit_margin=0.7, refit=True,
        )  # fmt: skip
        self.changed.emit()

    def clear(self) -> None:
        """No species to map."""
        if self._key is not None:
            self._range, self._key = None, None
            self.layer.set_regions([], None, lambda _level: [])
            self.changed.emit()

    @property
    def result(self) -> RangeMap | None:
        return self._range

    # ------------------------------------------------------------ for QML

    @Property(QObject, constant=True)
    def mapLayer(self) -> MapLayer:
        return self.layer

    @Property(bool, notify=changed)
    def shown(self) -> bool:
        """There's a species mapped."""
        return self._range is not None

    @Property(str, notify=changed)
    def name(self) -> str:
        """The species mapped."""
        return self._name if self._range is not None else ""

    @Property(str, notify=changed)
    def note(self) -> str:
        """``SPECIES_RANGE_NO_DATA``, when no checklist lists the species."""
        if self._range is None or not self._range.empty:
            return ""
        return f"No range data is available for {self._name}."

    @Property("QVariantList", notify=changed)
    def legend(self) -> list[dict[str, str]]:
        """``StatusLegend``: each status the species has, highest priority first."""
        statuses = [] if self._range is None else self._range.statuses
        return [{"status": status, "label": status_text(status)} for status in statuses]

    @Property(str, notify=changed)
    def marked(self) -> str:
        """The location outlined (empty: none, or it isn't on the map)."""
        return self._marked_name
