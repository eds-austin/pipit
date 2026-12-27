"""Total ticks (Scythebill's ``TotalTicksPanel``): the species of each country, state or
county counted separately and summed, with its map. QML: ``special.ticks``."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from pipit.maps.geography import Piece
from pipit.output.export_jobs import ExportKind, TicksSpreadsheetJob
from pipit.output.print_html import query_root
from pipit.output.ticks_xlsx import place_namer
from pipit.query.engine import EngineContext, StoredQuery
from pipit.query.results import taxonomy_index
from pipit.query.session import QueryRun
from pipit.special.ticks_map import RegionStatus, TicksMap, ticks_map
from pipit.special.ticks_scope import has_county_map, ticks_scope
from pipit.special.total_ticks import COUNTRY_KINDS, Bucket, Ticks, total_ticks
from pipit.special.total_ticks import TYPES as TICK_TYPES
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport
from pipit.ui.backend.special_reports.family import count_text
from pipit.ui.backend.species_browser import SpeciesBrowser
from pipit.ui.map_view import HAS_COUNT, NO_DATA, ZERO, LayerRegion, MapLayer

#: ``TotalTicksPanel.showQueryResults``'s explanations, by kind.
EXPLANATIONS = {
    "COUNTRY": "The result of counting each country list separately, then summing each count "
               "together.",
    "COUNTRY_OFFSHORE_SEPARATE": "The result of counting each country list separately, with "
                                 "offshore regions such as the Galápagos or Svalbard counted "
                                 "as their own countries, then summing each count together.",
    "STATE": "The result of counting each state list separately, then summing each count "
             "together.",
    "COUNTY": "The result of counting each county list separately, then summing each count "
              "together.",
}  # fmt: skip
_PLACES = {"COUNTRY": ("country", "countries"),
           "COUNTRY_OFFSHORE_SEPARATE": ("country", "countries"),
           "STATE": ("state or province", "states and provinces"),
           "COUNTY": ("county", "counties")}  # fmt: skip


#: Each kind's name (``TotalTickType.toString``): "COUNTRY" is "Country".
KIND_LABELS = dict(TICK_TYPES)


#: What the pointer shows, in place of a count, for a region out of scope.
OUT_OF_SCOPE = "Outside the query's locations"


class TicksReportBackend(SpecialReport):
    updated = Signal()
    selectionChanged = Signal()
    savingChanged = Signal()  # a spreadsheet save started or finished

    key = "ticks"
    label = "total ticks"

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._kind = "COUNTRY"
        self._ticks: Ticks | None = None
        self._shown: list[tuple[Bucket, list[str]]] = []
        self._selected = -1
        self._map: TicksMap | None = None
        self._no_county_map = False
        self._place_labels: dict[str, str] = {}
        self.rows_model = DictListModel(["name", "count", "fraction"])
        self._browser = SpeciesBrowser(self)
        self._reports.exportsChanged.connect(self.savingChanged)
        self.layer = MapLayer()

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._ticks = None
        self._shown = []
        self._no_county_map = False

    def compute(self, run: QueryRun) -> tuple[StoredQuery, Ticks]:
        return run.query, total_ticks(run.context, run.query, self._kind, self._world_codes())

    def _world_codes(self) -> frozenset[str]:
        """The codes the map draws as countries (offshore regions count as countries)."""
        geography = self.geography
        if geography is None or not geography.has_map():
            return frozenset()
        return frozenset(region.code for region in geography.regions("country"))

    def show(self, found: tuple[StoredQuery, Ticks] | None) -> None:
        rows: list[dict[str, Any]] = []
        context = self.shown_context
        if found is not None and context is not None:
            query, self._ticks = found
            self._place_labels = {}
            self._shown = self._ticks.by_place()
            names = self._names(query_root(query, context.query_list))
            most = max((len(species) for _, species in self._shown), default=0)
            rows = [{"name": names(place), "count": len(species),
                     "fraction": len(species) / most if most else 0.0}
                    for place, species in self._shown]  # fmt: skip
            self._show_map(context, query)
        self._selected = -1
        self.rows_model.replace_all(rows)
        self._browser.clear()
        self.updated.emit()
        self.selectionChanged.emit()

    def _names(self, root: str | None) -> Callable[[Bucket], str]:
        """``TotalTicksResult.toString``'s name: a country by its display name, anything else
        by ``pathName`` below the query's location. A location Scythebill creates while
        counting (Macquarie Island's Tasmania) isn't in the list: its built-in name, then its
        country's."""
        places = self.place_names()
        built_in: dict[str, str] = {}

        def name(place: Bucket) -> str:
            if place.xml_id is None:
                if not built_in:
                    geography = self.geography
                    assert geography is not None  # there's a pack whenever there's a context
                    rows = geography.all_states()[1:]
                    built_in.update((fields[0], fields[1]) for fields in rows if fields)
                found = built_in.get(place.key, place.key)
                country = next((xml_id for xml_id, p in places.places.items()
                                if p.code == place.key.split("-", 1)[0]), None)  # fmt: skip
                return found if country is None else f"{found}, {places.path_name(country, root)}"
            located = places.places[place.xml_id]
            if located.type == "country":
                return places.name(located)
            return places.path_name(place.xml_id, root)

        return name

    def _show_map(self, context: EngineContext, query: StoredQuery) -> None:
        assert self._ticks is not None
        geography = self.geography
        self._no_county_map = False
        if geography is None or not geography.has_map():
            self._map = None
            return
        codes = {place.code for place in context.query_list.places.values() if place.code}
        found = self._map = ticks_map(self._ticks, self._kind, geography.tiers(),
                                      geography.all_states(), codes)  # fmt: skip
        names = geography.names(self.place_names())
        checklists = self.checklists()
        scope = ticks_scope(query, checklists, self.map_codes(checklists))
        frames: list[Piece] = []
        if scope is not None and self._kind in COUNTRY_KINDS:
            pieces = geography.scoped_pieces(scope.included, scope.clip)
        elif scope is not None:
            pieces = geography.scoped_ticks_drawn(self._kind, scope.included)
            frames = geography.scope_countries(self._kind, scope.included)
            self._no_county_map = self._kind == "COUNTY" and not has_county_map(scope.included)
        else:
            pieces = [Piece(tier, index, region.code, region.code)
                      for tier, index in geography.ticks_drawn(self._kind)
                      for region in [geography.regions(tier)[index]]]  # fmt: skip
        status_of = {RegionStatus.HAS_COUNT: HAS_COUNT, RegionStatus.ZERO: ZERO,
                     RegionStatus.NO_DATA: NO_DATA}  # fmt: skip
        regions = []
        for piece in pieces:
            code = piece.code
            name = names(code, geography.regions(piece.tier)[piece.index].name)
            extent = geography.piece_extent(piece)
            if not piece.in_scope:  # no count, no choosing
                # Scythebill's: the rest of a country a zero, other countries' regions no data
                status = ZERO if self._kind in COUNTRY_KINDS else NO_DATA
                regions.append(LayerRegion(f"{code}~out", name, extent, status, 0, f"{code}~out",
                                           label=OUT_OF_SCOPE,
                                           seamless=status == NO_DATA and not piece.collapsed,
                                           bordered=piece.collapsed))  # fmt: skip
                continue
            regions.append(LayerRegion(
                code, name, extent, status_of[found.status(code)], found.count(code),
                found.group_code(code), seamless=len(piece.states) > 1))  # fmt: skip

        def outlines_at(level: int) -> list[bytes]:
            return geography.piece_outlines(pieces, level)

        def frames_at(level: int) -> list[bytes]:
            return geography.piece_outlines(frames, level)

        key = (self._kind, id(geography), (tuple(pieces), tuple(frames)) if scope else None)
        fit_box = None if scope is None else geography.ticks_extent(self._kind, scope.included)
        self.layer.set_regions(regions, key, outlines_at, fit_box=fit_box, framed_at=frames_at)

    # ------------------------------------------------------------ for QML

    @Property("QVariantList", constant=True)
    def kinds(self) -> list[list[str]]:
        return [list(kind) for kind in TICK_TYPES]

    @Property(str, notify=updated)
    def kind(self) -> str:
        return self._kind

    @Slot(str)
    def setKind(self, kind: str) -> None:
        if kind != self._kind and kind in EXPLANATIONS:
            self._kind = kind
            self.updated.emit()
            self.invalidate()

    @Property(str, notify=updated)
    def total(self) -> str:
        return "" if self._ticks is None else count_text(self._ticks.total)

    @Property(str, notify=updated)
    def summary(self) -> str:
        """ "412 species in 9 countries"."""
        if self._ticks is None:
            return ""
        one, many = _PLACES[self._kind]
        places = len(self._shown)
        if not places:
            return f"No species in any {one}."
        return (f"{count_text(len(self._ticks.species))} species in {count_text(places)} "
                f"{one if places == 1 else many}")  # fmt: skip

    @Property(str, notify=updated)
    def explanation(self) -> str:
        return EXPLANATIONS[self._kind]

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model

    @Property(int, notify=selectionChanged)
    def selected(self) -> int:
        return self._selected

    @Property(str, notify=selectionChanged)
    def selectedName(self) -> str:
        if not 0 <= self._selected < len(self._shown):
            return ""
        return str(self.rows_model.rows()[self._selected]["name"])

    @Slot(int)
    def select(self, index: int) -> None:
        """A location's species in taxonomic order, as Scythebill's species browser lists
        them, with their sightings there and the visits they were on."""
        context = self.shown_context
        if context is None or self._ticks is None or not 0 <= index < len(self._shown):
            return
        self._selected = index
        taxonomy = context.taxonomy
        order = taxonomy_index(taxonomy)
        place, species = self._shown[index]
        listed = sorted(species, key=lambda taxon_id: order.get(taxon_id, 0))
        names = {}
        for species_id in listed:
            taxon = taxonomy.get(species_id)
            names[species_id] = species_id if taxon is None else taxon.common_name or taxon.name
        within = [(s, taxon) for s, taxon, bucket in self._ticks.sightings if bucket == place]
        if not self._place_labels:
            names_of = self.place_names()
            self._place_labels = {xml_id: names_of.name(p)
                                  for xml_id, p in names_of.places.items()}  # fmt: skip
        self._browser.show(within, listed, names, self._place_labels)
        self.selectionChanged.emit()

    @Property(QObject, constant=True)
    def browser(self) -> SpeciesBrowser:
        return self._browser

    @Slot(int, int)
    def step(self, index: int, step: int) -> None:
        """Choose the location ``step`` rows from ``index``, kept within the list."""
        if self._shown:
            self.select(max(0, min(len(self._shown) - 1, index + step)))

    @Property(str, notify=selectionChanged)
    def selectedCode(self) -> str:
        """The chosen location's code, as the map knows it ("" if it has none)."""
        if not 0 <= self._selected < len(self._shown):
            return ""
        place = self._shown[self._selected][0]
        return place.key if place.coded else ""

    @Slot(str)
    def selectCode(self, code: str) -> None:
        """Choose the location the map's region ``code`` stands for (a click on the map)."""
        for index, (place, _species) in enumerate(self._shown):
            if place.coded and place.key == code:
                self.select(index)
                return
        self._selected = -1
        self._browser.clear()
        self.selectionChanged.emit()

    # ------------------------------------------------------------ Remember

    @Slot(result=str)
    def rememberName(self) -> str:
        """``rememberQuery``'s suggestion: "Washington Country Total Ticks" (the query's name,
        then ``TOTAL_TICKS_REPORT_NAME_FORMAT``)."""
        name = f"{KIND_LABELS[self._kind]} Total Ticks"
        query = str(self._reports.queryName())
        return f"{query} {name}" if query else name

    @Slot(str, result=bool)
    def remember(self, name: str) -> bool:
        """Save the query and kind as a total ticks report, which Scythebill lists too."""
        return bool(self._reports.saveTicks(name, self._kind))

    # ------------------------------------------------------------ Save as spreadsheet

    @Property(bool, notify=updated)
    def hasTicks(self) -> bool:
        """Whether there's anything to save (Scythebill disables the button otherwise)."""
        return self._ticks is not None and bool(self._ticks.species)

    @Property(bool, notify=savingChanged)
    def savingSpreadsheet(self) -> bool:
        return self._reports.exports.busy(ExportKind.TICKS)

    @Slot(result=str)
    def spreadsheetFileName(self) -> str:
        """``saveSpreadsheet``'s suggestion: "<abbreviation>-ticks-country.xlsx", or
        "country-ticks.xlsx" for a query without one."""
        kind = self._kind.lower()
        name = str(self._reports.spreadsheetFileName())  # "report-<abbreviation>.xlsx"
        if name == "report.xlsx":
            return f"{kind}-ticks.xlsx"
        return f"{name.removeprefix('report-').removesuffix('.xlsx')}-ticks-{kind}.xlsx"

    @Slot(QUrl)
    def saveSpreadsheet(self, url: QUrl) -> None:
        """``saveSpreadsheet``: the ticks shown, as an .xlsx, opened once written."""
        context = self.shown_context
        if self._ticks is None or not self._ticks.species or context is None:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".xlsx":
            path = path.with_name(path.name + ".xlsx")
        built_in: dict[str, str] = {}
        geography = self.geography
        if geography is not None:
            built_in = {fields[0]: fields[1] for fields in geography.all_states()[1:] if fields}
        namer = place_namer(self.place_names(), built_in)
        job = TicksSpreadsheetJob(self._ticks, context.taxonomy, namer, path)
        self._reports.exports.start(ExportKind.TICKS, job, self._reports.open_written)
        self.savingChanged.emit()

    @Property(QObject, constant=True)
    def mapLayer(self) -> MapLayer:
        return self.layer

    @Property(bool, notify=updated)
    def noCountyMap(self) -> bool:
        """Whether a notice stands in for the map: counties, with nothing in the US or UK in
        the query's locations (``NO_COUNTY_DATA_CARD``)."""
        # The kind too: a new one is told of (``setKind``) before its run
        return self._no_county_map and self._kind == "COUNTY"

    @Property(int, notify=updated)
    def mapSpecies(self) -> int:
        return 0 if self._map is None else self._map.total_species
