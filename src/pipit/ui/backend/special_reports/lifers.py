"""The lifers map on the Special screen (Scythebill's ``LifersMapPanel``, its map and its
``LifersListPanel``): the species (or families) the Reports query hasn't recorded, by country,
and by state for the countries Scythebill has state checklists for.

It counts the Reports screen's query, like the other reports (``SpecialReport``). QML:
``special.lifers``.
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import Property, QMimeData, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication

from pipit.maps.geography import Piece
from pipit.output.species_info import Description, Display, SpeciesDescriber
from pipit.query.checklists import STATE_CHECKLIST_COUNTRIES
from pipit.query.engine import EngineContext
from pipit.query.fields_place_time import LocationValue
from pipit.query.results import taxonomy_index
from pipit.query.session import QueryRun
from pipit.special.family import eligibility
from pipit.special.lifers_map import (
    LifersMap,
    ScopeCodes,
    lifers_map,
    scope_codes,
)
from pipit.special.range_map import has_range_map
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport
from pipit.ui.backend.special_reports.species_range import SpeciesRange
from pipit.ui.map_view import HAS_COUNT, ZERO, LayerRegion, MapLayer
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, TaxonType, full_name, parent_of_type

log = logging.getLogger(__name__)

#: ``Messages.getText(Checklist.Status)`` for the statuses ``LifersListPanel`` labels, with
#: the house style's tone for each badge.
STATUS_LABELS = {
    "ENDEMIC": ("Endemic", "info"),
    "RARITY": ("Rarity", "warning"),
    "RARITY_FROM_INTRODUCED": ("Rarity, introduced", "warning"),
    "INTRODUCED": ("Introduced", "neutral"),
    "PROVISIONALLY_INTRODUCED": ("Provisionally introduced", "neutral"),
}  # fmt: skip
#: ``STATUS_TO_SHOW``: IUCN statuses named after a species.
IUCN_SHOWN = frozenset({"EN", "CR", "EW", "EX"})
#: The most regions the location search lists.
REGION_MATCHES = 12
#: The pop-up's muted text and links: the house style's muted text and accent.
POPUP_MUTED = "#8b97a6"
POPUP_LINK = "#4c9aff"
#: ``MINIMUM_SPECIES_FOR_FAMILY_HEADERS`` and ``MINIMUM_SPECIES_PER_FAMILY_FOR_HEADERS``.
_HEADERS_MINIMUM = 8
_HEADERS_PER_FAMILY = 1.5
#: ``EXCLUDED_FROM_ZOOM_FIT``: drawn in boxes of their own with these labels, and left out when
#: fitting the United States' states to the view.
_INSETS = {"US-AK": "AK", "US-HI": "HI"}
_GROUP_NAMES = {"MY-PEN": "Peninsular Malaysia"}  # MAP_REGION_PENINSULAR_MALAYSIA


def lifers_text(count: int, scoped: bool) -> str:
    """ "1,532 possible lifers", or (scoped to some places) "1,532 possibilities"."""
    if scoped:
        return "1 possibility" if count == 1 else f"{count:,} possibilities"
    return "1 possible lifer" if count == 1 else f"{count:,} possible lifers"


def shows_family_headers(species: list[Taxon]) -> bool:
    """``showsFamilyHeaders``: only for a list long enough, with several species a family."""
    if len(species) < _HEADERS_MINIMUM:
        return False
    families = {parent_of_type(taxon, TaxonType.FAMILY).id for taxon in species}
    return len(species) >= _HEADERS_PER_FAMILY * len(families)


class LifersReportBackend(SpecialReport):
    updated = Signal()
    optionsChanged = Signal()
    selectionChanged = Signal()
    rangeChanged = Signal()  # the pop-up's long ranges shown in full, or cut short

    key = "lifers"
    label = "lifers map"

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._hide_rarities = True
        self._endemics_only = False
        self._families = False
        self._result: LifersMap | None = None
        self._taxonomy: Any = None
        self._scoped = False
        self._scope: ScopeCodes | None = None
        self._drawn_scope: frozenset[str] = frozenset()  # the scope's codes, as the map draws it
        self._scope_empty = False
        self._country = ""  # the country drilled into; "" for the world
        self._selected = ""
        self._shown: list[dict[str, Any]] = []  # the places the map draws, with lifers
        self.layer = MapLayer()
        self.places_model = DictListModel(["code", "name", "count", "fraction", "drillable"])
        self.species_model = DictListModel(["heading", "name", "scientific", "status", "tone",
                                            "iucn", "taxonId"])  # fmt: skip
        self._family_headings = False  # whether the list shows family headings
        self.found_model = DictListModel(["code", "name", "path"])
        self._range_expanded = False  # the pop-up's long ranges, shown in full
        self.species_range = SpeciesRange(self)  # the pop-up's map mode

    # ------------------------------------------------------------ options

    def _option_changed(self) -> None:
        self.optionsChanged.emit()
        self.invalidate()

    @Property(bool, notify=optionsChanged)
    def hideRarities(self) -> bool:
        return self._hide_rarities

    @Slot(bool)
    def setHideRarities(self, hide: bool) -> None:
        if hide != self._hide_rarities:
            self._hide_rarities = hide
            self._option_changed()

    @Property(bool, notify=optionsChanged)
    def endemicsOnly(self) -> bool:
        """Ignored for families, as Scythebill ignores it (endemism is a species' status)."""
        return self._endemics_only

    @Slot(bool)
    def setEndemicsOnly(self, only: bool) -> None:
        if only != self._endemics_only:
            self._endemics_only = only
            self._option_changed()

    @Property(bool, notify=optionsChanged)
    def families(self) -> bool:
        return self._families

    @Slot(bool)
    def setFamilies(self, families: bool) -> None:
        if families != self._families:
            self._families = families
            self._option_changed()

    # ------------------------------------------------------------ running

    def clear(self) -> None:
        self._result = None
        self._scoped = False
        self._scope_empty = False

    def check(self, context: EngineContext) -> str | None:
        geography = self.geography
        if geography is None or not geography.has_map():
            return "The data pack has no map regions. Rebuild it to see the map."
        if not self.checklists().has_checklists(context.taxonomy):  # as Scythebill disables it
            return "This taxonomy has no checklists, so there's no map of possible lifers."
        return None

    def compute(self, run: QueryRun) -> LifersMap:
        context, checklists, query = run.context, run.checklists, run.query
        assert checklists is not None  # there's a pack whenever there's a context
        taxonomy = context.taxonomy
        level = TaxonType.FAMILY if self._families else TaxonType.SPECIES
        at_level = self.context_at(context, level)
        codes = self.map_codes(checklists)
        self._taxonomy = taxonomy
        eligible = eligibility(query.fields, taxonomy)
        endemics_only = self._endemics_only and not self._families
        found = lifers_map(
            at_level,
            checklists,
            query,
            eligible,
            codes,
            hide_rarities=self._hide_rarities,
            endemics_only=endemics_only,
        )
        self._scoped = any(isinstance(value, LocationValue) and value.location_id
                           for value, _operation in query.fields)  # fmt: skip
        scope = scope_codes(query, checklists, codes)
        self._scope_empty = scope is not None and not scope.included
        # For drawing only: what's counted stays as Scythebill scopes it
        self._drawn_scope = codes.with_uk_counties(scope.included) if scope else frozenset()
        self._scope = scope
        return found

    def show(self, found: LifersMap | None) -> None:
        self._result = found
        if found is None:
            self._country = ""
        self._show()

    # ------------------------------------------------------------ the map

    def _drillable(self, code: str) -> bool:
        """``isDrillable``: at the world view, a country with state checklists and lifers."""
        return not self._country and self._has_states(code)

    def _has_states(self, code: str) -> bool:
        """A country whose states the map can show, whatever it shows now."""
        return (code in STATE_CHECKLIST_COUNTRIES and self._result is not None
                and self._result.count(code) > 0)  # fmt: skip

    def _show(self) -> None:
        geography = self.geography
        result = self._result if geography is not None else None
        drawn = geography.lifers_drawn(self._country) if geography and result else []
        if geography is not None and result is not None and self._country and not drawn:
            self._country = ""
            drawn = geography.lifers_drawn(self._country)
        regions: list[LayerRegion] = []
        shown: dict[str, dict[str, Any]] = {}
        context = self.shown_context if result is not None else None
        names = (geography.names(self.place_names())
                 if geography is not None and context is not None else None)  # fmt: skip
        scope = self._scope
        if geography is not None and drawn and not self._country and scope is not None:
            pieces = geography.scoped_pieces(self._drawn_scope, scope.clip)
        else:
            pieces = [Piece(tier, index, code, group) for tier, index, code, group in drawn]
        for piece in pieces:
            assert geography is not None and result is not None and names is not None
            code, group = piece.code, piece.group
            region = geography.regions(piece.tier)[piece.index]
            name = _GROUP_NAMES.get(group) or names(code, region.name)
            if not piece.in_scope:  # the part of a country out of scope: no count, no choosing
                regions.append(LayerRegion(f"{code}~out", name, geography.piece_extent(piece),
                                           ZERO, 0, f"{code}~out"))  # fmt: skip
                continue
            count = result.count(group)
            inset = _INSETS.get(code, "") if self._country else ""
            extent = region.extent if piece.tier != "country" else geography.piece_extent(piece)
            if inset:  # its box fits it across the antimeridian (the Aleutians)
                extent = geography.pieces_extent([piece]) or extent
            regions.append(LayerRegion(code, name, extent, HAS_COUNT if count else ZERO,
                                       count, group, seamless=len(piece.states) > 1,
                                       inset=inset))  # fmt: skip
            if count and group not in shown:
                shown[group] = {"code": group, "name": name, "count": count,
                                "drillable": self._drillable(group)}  # fmt: skip
        if self._country:
            fit = [code for _, _, code, _ in drawn if code not in _INSETS] or [self._country]
        elif self._scoped:
            fit = list(shown)
        else:
            fit = []

        def outlines_at(level: int) -> list[bytes]:
            assert geography is not None
            return geography.piece_outlines(pieces, level)

        key = ("lifers", self._country, id(geography), tuple(pieces) if scope else None)
        self.layer.set_regions(regions, key, outlines_at, fit)
        self._shown = sorted(shown.values(), key=lambda row: (-row["count"], row["name"]))
        most = self._shown[0]["count"] if self._shown else 0
        self.places_model.replace_all([row | {"fraction": row["count"] / most if most else 0.0}
                                       for row in self._shown])  # fmt: skip
        if self._selected and (result is None or not result.count(self._selected)):
            self._selected = ""
        self._show_species()
        self.updated.emit()
        self.selectionChanged.emit()

    def _show_species(self) -> None:
        """``LifersListPanel.setSelection``: the chosen region's taxa in taxonomic order, with
        family headings when they help."""
        result = self._result
        rows: list[dict[str, Any]] = []
        if result is not None and self._selected and self._taxonomy is not None:
            taxonomy = self._taxonomy
            statuses = result.for_country(self._selected)
            order = taxonomy_index(taxonomy)
            taxa = [t for t in (taxonomy.get(i) for i in statuses) if t is not None]
            taxa.sort(key=lambda taxon: order.get(taxon.id, 0))
            headed = result.taxon_type is TaxonType.SPECIES and shows_family_headers(taxa)
            self._family_headings = headed
            family = None
            for taxon in taxa:
                if headed:
                    parent = parent_of_type(taxon, TaxonType.FAMILY)
                    if parent is not family:
                        family = parent
                        rows.append({"heading": True, "name": _group_name(parent), "scientific": "",
                                     "status": "", "tone": "", "iucn": "",
                                     "taxonId": ""})  # fmt: skip
                label, tone = STATUS_LABELS.get(statuses[taxon.id], ("", ""))
                common = taxon.common_name
                iucn = taxon.status if taxon.type is TaxonType.SPECIES else ""
                rows.append({"heading": False, "name": common or taxon.name,
                             "scientific": (full_name(taxon) if taxon.type is TaxonType.SPECIES
                                            else taxon.name) if common else "",
                             "status": label, "tone": tone,
                             "iucn": iucn if iucn in IUCN_SHOWN else "",
                             "taxonId": taxon.id if taxon.type is TaxonType.SPECIES
                             else ""})  # fmt: skip
        self.species_model.replace_all(rows)

    # ------------------------------------------------------------ the species pop-up

    def _species_at(self, index: int) -> Taxon | None:
        rows = self.species_model.rows()
        if self._taxonomy is None or not 0 <= index < len(rows) or not rows[index]["taxonId"]:
            return None
        found: Taxon | None = self._taxonomy.get(str(rows[index]["taxonId"]))
        return found

    def _describe(self, index: int) -> Description | None:
        """``SpeciesInfoPopover`` for the list's species at ``index`` (None for a heading or
        a family): Scythebill's description, the family named when there are no headings,
        "Range:" a link to its map when a checklist lists it."""
        species = self._species_at(index)
        birds = self._app.taxa.get("avilist")
        if species is None or birds is None or not isinstance(birds.display, MappedTaxonomy):
            return None
        describer = SpeciesDescriber(birds.base, birds.display)
        display = Display(muted=POPUP_MUTED, link=POPUP_LINK,
                          range_expanded=self._range_expanded)  # fmt: skip
        range_map = has_range_map(self.checklists(), self._taxonomy, species)
        return describer.describe(species, include_family=not self._family_headings,
                                  display=display, range_map=range_map)  # fmt: skip

    @Slot(int, int, result=int)
    def speciesRowFrom(self, index: int, by: int) -> int:
        """The row ``by`` rows on from ``index`` (from -1: the first), passing over family
        headings and kept within the list; -1 for a list of headings only."""
        rows = self.species_model.rows()
        taxa = [i for i, row in enumerate(rows) if not row["heading"]]
        if not taxa:
            return -1
        if index < 0:
            return taxa[0]
        position = sum(1 for i in taxa if i < index) if index not in taxa else taxa.index(index)
        return taxa[max(0, min(len(taxa) - 1, position + by))]

    @Slot(int, result=bool)
    def describable(self, index: int) -> bool:
        return self._species_at(index) is not None

    @Slot(int, result=str)
    def description(self, index: int) -> str:
        """The pop-up's HTML ("" for a heading or a family)."""
        found = self._describe(index)
        return "" if found is None else found.html

    @Slot(int, result=str)
    def descriptionText(self, index: int) -> str:
        """Everything in the pop-up as plain text, with links' addresses (for copying)."""
        found = self._describe(index)
        return "" if found is None else found.plain_text

    @Slot(int)
    def copyDescription(self, index: int) -> None:
        """The pop-up's copy button: its text, in full, as HTML and plain text."""
        found = self._describe(index)
        if found is None:
            return
        data = QMimeData()
        data.setHtml(found.html)
        data.setText(found.plain_text)
        QGuiApplication.clipboard().setMimeData(data)
        self._app.message.emit("Copied the species' description")

    @Slot()
    def toggleRange(self) -> None:
        """The pop-up's "more" and "less": a long range in full, or cut short again."""
        self._range_expanded = not self._range_expanded
        self.rangeChanged.emit()

    @Property(bool, notify=rangeChanged)
    def rangeExpanded(self) -> bool:
        return self._range_expanded

    @Slot(int)
    def showRange(self, index: int) -> None:
        """The pop-up's map mode (``SpeciesRangeMapPanel`` in ``SpeciesInfoPopover``): the
        range of the list's species at ``index``, nothing outlined; none for a heading or a
        family."""
        species = self._species_at(index)
        geography = self.geography
        if species is None or geography is None or not geography.has_map():
            self.species_range.clear()
            return
        checklists = self.checklists()
        self.species_range.show(species, self._taxonomy, geography=geography,
                                checklists=checklists, codes=self.map_codes(checklists),
                                names=geography.names(self.place_names()))  # fmt: skip

    @Property(QObject, constant=True)
    def range(self) -> SpeciesRange:
        """The range map the pop-up shows in its map mode (``showRange``)."""
        return self.species_range

    # ------------------------------------------------------------ for QML

    @Property(QObject, constant=True)
    def mapLayer(self) -> MapLayer:
        return self.layer

    @Property(QObject, constant=True)
    def places(self) -> DictListModel:
        return self.places_model

    @Property(QObject, constant=True)
    def species(self) -> DictListModel:
        return self.species_model

    @Property(bool, notify=updated)
    def ready(self) -> bool:
        return self._result is not None

    @Property(bool, notify=updated)
    def scoped(self) -> bool:
        return self._scoped

    @Property(str, notify=updated)
    def summary(self) -> str:
        """ "10,974 possible lifers found" (``summaryText``)."""
        if self._result is None:
            return ""
        return f"{lifers_text(self._result.total, self._scoped)} found"

    @Property(str, notify=updated)
    def note(self) -> str:
        """Why the map is empty, when the query's places have no checklist to map."""
        if self._result is not None and self._scope_empty:
            return ("None of the query's locations has a built-in checklist, so no region is in "
                    "scope. Choose a region, country or state on the Reports screen.")  # fmt: skip
        return ""

    @Property(str, notify=updated)
    def country(self) -> str:
        return self._country

    @Property(str, notify=updated)
    def countryName(self) -> str:
        if not self._country:
            return ""
        context = self.shown_context
        if context is None:
            return self._country
        geography = self.geography
        if geography is None:
            return self._country
        region = next((r for r in geography.regions("country")
                       if r.code == self._country), None)  # fmt: skip
        names = geography.names(self.place_names())
        return str(names(self._country, region.name if region is not None else self._country))

    @Slot(int, result=str)
    def countText(self, count: int) -> str:
        return lifers_text(count, self._scoped)

    @Slot(str, result=bool)
    def drillable(self, code: str) -> bool:
        return self._drillable(code)

    @Slot(str)
    def drill(self, code: str) -> None:
        """Show the country's states (a double-click on it), keeping it chosen."""
        if self._drillable(code):
            self._country = code
            self._selected = code
            self._show()

    @Slot()
    def back(self) -> None:
        """Back to the world, with the country still chosen."""
        if self._country:
            self._selected = self._country
            self._country = ""
            self._show()

    @Property(str, notify=selectionChanged)
    def selectedCode(self) -> str:
        return self._selected

    @Property(int, notify=selectionChanged)
    def selectedIndex(self) -> int:
        return next((i for i, row in enumerate(self._shown) if row["code"] == self._selected), -1)

    @Property(str, notify=selectionChanged)
    def selectedTitle(self) -> str:
        """ "Ecuador: 1,532 possible lifers" (``LIFERS_MAP_LIST_TITLE_FORMAT``)."""
        if self._result is None or not self._selected:
            return ""
        name = self._name_of(self._selected)
        return f"{name}: {lifers_text(self._result.count(self._selected), self._scoped)}"

    def _name_of(self, code: str) -> str:
        row = next((row for row in self._shown if row["code"] == code), None)
        if row is not None:
            return str(row["name"])
        if code == self._country:
            return str(self.countryName)
        return code

    # ------------------------------------------------------------ finding a region

    def _regions_by_name(self) -> list[dict[str, str]]:
        """Every region the map can show: the world's countries, then the states of each
        country it can drill into (as the map names them), with the country they're in."""
        geography = self.geography
        if geography is None or self.shown_context is None:
            return []
        names = geography.names(self.place_names())
        found: list[dict[str, str]] = []
        countries: dict[str, str] = {}
        for tier, index, code, _group in geography.lifers_drawn(""):
            name = names(code, geography.regions(tier)[index].name)
            countries[code] = name
            found.append({"code": code, "name": name, "path": "Country"})
        for country, country_name in countries.items():
            if not self._has_states(country):
                continue
            seen: set[str] = set()
            for tier, index, code, group in geography.lifers_drawn(country):
                if group in seen:
                    continue
                seen.add(group)
                name = _GROUP_NAMES.get(group) or names(code, geography.regions(tier)[index].name)
                found.append({"code": group, "name": name, "path": country_name})
        return found

    @Slot(str)
    def findRegions(self, text: str) -> None:
        """Regions whose name has ``text`` in it, those starting with it first (Scythebill's
        location search beside the map, which moves the map, never the query)."""
        needle = text.strip().casefold()
        rows = self._regions_by_name() if needle else []
        starting = [row for row in rows if row["name"].casefold().startswith(needle)]
        within = [row for row in rows
                  if needle in row["name"].casefold() and row not in starting]  # fmt: skip
        self.found_model.replace_all((starting + within)[:REGION_MATCHES])

    @Property(QObject, constant=True)
    def found(self) -> DictListModel:
        return self.found_model

    @Slot(int)
    def goToFound(self, index: int) -> None:
        rows = self.found_model.rows()
        if 0 <= index < len(rows):
            self.goTo(str(rows[index]["code"]))

    @Slot(str)
    def goTo(self, code: str) -> None:
        """``ChoroplethMapPanel.selectLocation``: a country chosen on the world map; a state
        chosen in its country, drilled into (from another country, by way of the world)."""
        country = code.split("-", 1)[0]
        world = self.geography is not None and any(
            drawn_code == code for _t, _i, drawn_code, _g in self.geography.lifers_drawn("")
        )
        if world or "-" not in code or not self._has_states(country):
            target = code if world or "-" not in code else country
            if self._country:
                self._country = ""
                self._show()
            self.select(target)
            return
        if self._country != country:
            self._country = country
            self._show()
        self.select(code)

    @Slot(str)
    def select(self, code: str) -> None:
        """Choose a region (a click on the map); one without lifers clears the choice."""
        result = self._result
        self._selected = code if result is not None and result.count(code) else ""
        self._show_species()
        self.selectionChanged.emit()

    @Slot(int)
    def selectIndex(self, index: int) -> None:
        if 0 <= index < len(self._shown):
            self.select(str(self._shown[index]["code"]))

    @Slot(int, int)
    def stepIndex(self, index: int, step: int) -> None:
        if self._shown:
            self.selectIndex(max(0, min(len(self._shown) - 1, index + step)))


def _group_name(taxon: Taxon) -> str:
    """A family heading: its common name, or its scientific name."""
    common = taxon.common_name
    return common if common and common != taxon.name else taxon.name
