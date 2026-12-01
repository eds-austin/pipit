"""The lifers map on the Special screen (Scythebill's ``LifersMapPanel``, its map and its
``LifersListPanel``): the species (or families) the Reports query hasn't recorded, by country,
and by state for the countries Scythebill has state checklists for.

It shares the Special screen's query, checklists and map data (``SpecialBackend``), and is
shown to QML as ``special.lifers``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.query.checklists import STATE_CHECKLIST_COUNTRIES, Checklists
from pipit.query.engine import EngineContext, StoredQuery, parse_query
from pipit.query.fields_place_time import LocationValue, UnsupportedQueryError
from pipit.query.fields_simple import QueryJsonError
from pipit.query.results import taxonomy_index
from pipit.special.family import eligibility
from pipit.special.lifers_map import (
    STATE_GROUP_CHECKLISTS,
    LifersMap,
    MapCodes,
    lifers_map,
    multi_region_halves,
    scope_codes,
)
from pipit.taxa.model import Taxon, TaxonType, full_name, parent_of_type
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.map_view import HAS_COUNT, ZERO, LayerRegion, MapLayer

if TYPE_CHECKING:
    from pipit.ui.backend.special_backend import SpecialBackend

log = logging.getLogger(__name__)

#: ``Messages.getText(Checklist.Status)`` for the statuses ``LifersListPanel`` labels, with
#: the house style's tone for each badge.
STATUS_LABELS = {
    "ENDEMIC": ("Endemic", "info"),
    "RARITY": ("Rarity", "warning"),
    "RARITY_FROM_INTRODUCED": ("Rarity, introduced", "warning"),
    "INTRODUCED": ("Introduced", "neutral"),
    "PROVISIONAL": ("Provisional", "neutral"),
}  # fmt: skip
#: ``STATUS_TO_SHOW``: IUCN statuses named after a species.
IUCN_SHOWN = frozenset({"EN", "CR", "EW", "EX"})
#: ``MINIMUM_SPECIES_FOR_FAMILY_HEADERS`` and ``MINIMUM_SPECIES_PER_FAMILY_FOR_HEADERS``.
_HEADERS_MINIMUM = 8
_HEADERS_PER_FAMILY = 1.5
#: ``EXCLUDED_FROM_ZOOM_FIT``: left out when fitting the United States' states to the view.
_NOT_FITTED = frozenset({"US-AK", "US-HI"})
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


class LifersBackend(QObject):
    changed = Signal()
    optionsChanged = Signal()
    selectionChanged = Signal()

    def __init__(self, special: SpecialBackend) -> None:
        super().__init__(special)
        self._special = special
        self._hide_rarities = True
        self._endemics_only = False
        self._families = False
        self._result: LifersMap | None = None
        self._taxonomy: Any = None
        self._context: EngineContext | None = None  # the last run's, for names
        self._error = ""
        self._scoped = False
        self._scope_empty = False
        self._country = ""  # the country drilled into; "" for the world
        self._selected = ""
        self._shown: list[dict[str, Any]] = []  # the places the map draws, with lifers
        self._codes: tuple[Checklists, MapCodes] | None = None
        self.layer = MapLayer()
        self.places_model = DictListModel(["code", "name", "count", "fraction", "drillable"])
        self.species_model = DictListModel(["heading", "name", "scientific", "status", "tone",
                                            "iucn"])  # fmt: skip

    # ------------------------------------------------------------ options

    def _option_changed(self) -> None:
        self.optionsChanged.emit()
        self._special.mark_stale("lifers")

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

    def _map_codes(self, checklists: Checklists) -> MapCodes:
        """The map's codes, with Russia's and Indonesia's halves as the list has them."""
        if self._codes is None or self._codes[0] is not checklists:
            pack = self._special.pack()
            assert pack is not None
            halves = multi_region_halves(checklists, pack.predefined_locations())
            self._codes = (checklists, MapCodes(self._special.map_tiers(), halves))
        return self._codes[1]

    def run(self) -> None:
        self._result = None
        self._error = ""
        self._scoped = False
        self._scope_empty = False
        context = self._context = self._special.context()
        if context is not None and not self._special.has_map():
            self._error = "The data pack has no map regions. Rebuild it to see the map."
            context = None
        if context is not None:
            checklists = self._special.checklists_for(context.query_list, context.taxonomy.id)
            assert checklists is not None  # the context needs a pack and a list too
            if not checklists.has_checklists(context.taxonomy):  # as Scythebill disables it
                self._error = ("This taxonomy has no checklists, so there's no map of "
                               "possible lifers.")  # fmt: skip
                self._show()
                return
            try:
                query = parse_query(self._special.query_json(), context.query_list,
                                    context.users)  # fmt: skip
                self._compute(context, checklists, query)
            except (QueryJsonError, UnsupportedQueryError, ValueError, KeyError) as error:
                log.info("lifers map refused: %s", error)
                self._error = str(error)
                self._result = None
        if self._result is None:
            self._country = ""
        self._show()

    def _compute(self, context: EngineContext, checklists: Checklists, query: StoredQuery) -> None:
        taxonomy = context.taxonomy
        level = TaxonType.FAMILY if self._families else TaxonType.SPECIES
        at_level = EngineContext(
            context.query_list, taxonomy, level, users=context.users, extended=context.extended
        )
        codes = self._map_codes(checklists)
        self._taxonomy = taxonomy
        eligible = eligibility(query.fields, taxonomy)
        endemics_only = self._endemics_only and not self._families
        self._result = lifers_map(at_level, checklists, query, eligible, codes,
                                  hide_rarities=self._hide_rarities,
                                  endemics_only=endemics_only)  # fmt: skip
        self._scoped = any(isinstance(value, LocationValue) and value.location_id
                           for value, _operation in query.fields)  # fmt: skip
        scope = scope_codes(query, checklists, codes)
        self._scope_empty = scope is not None and not scope.included

    # ------------------------------------------------------------ the map

    def _drawn(self) -> list[tuple[str, int, str, str]]:
        """What the map draws now, as (tier, index, code, group): the world's countries, or
        the states of the country drilled into (``statesForDrillDown``: the UK's four
        countries; Peninsular Malaysia's states as one region)."""
        special = self._special
        if not self._country:
            return [("country", i, r.code, r.code)
                    for i, r in enumerate(special.map_regions("country"))]  # fmt: skip
        if self._country == "GB":
            return [("uk", i, r.code, r.code) for i, r in enumerate(special.map_regions("uk"))]
        groups = {state: group for group, states in STATE_GROUP_CHECKLISTS.items()
                  for state in states}  # fmt: skip
        return [("state", i, r.code, groups.get(r.code, r.code))
                for i, r in enumerate(special.map_regions("state"))
                if r.parent == self._country]  # fmt: skip

    def _drillable(self, code: str) -> bool:
        """``isDrillable``: at the world view, a country with state checklists and lifers."""
        return (not self._country and code in STATE_CHECKLIST_COUNTRIES
                and self._result is not None and self._result.count(code) > 0)  # fmt: skip

    def _show(self) -> None:
        special = self._special
        result = self._result
        drawn = self._drawn() if result is not None else []
        if result is not None and self._country and not drawn:
            self._country = ""
            drawn = self._drawn()
        regions: list[LayerRegion] = []
        shown: dict[str, dict[str, Any]] = {}
        context = self._context if result is not None else None
        names = special.map_names(context) if context is not None else None
        for tier, index, code, group in drawn:
            region = special.map_regions(tier)[index]
            assert result is not None and names is not None
            count = result.count(group)
            name = _GROUP_NAMES.get(group) or names(code, region.name)
            regions.append(LayerRegion(code, name, region.extent, HAS_COUNT if count else ZERO,
                                       count, group))  # fmt: skip
            if count and group not in shown:
                shown[group] = {"code": group, "name": name, "count": count,
                                "drillable": self._drillable(group)}  # fmt: skip
        if self._country:
            fit = [code for _, _, code, _ in drawn if code not in _NOT_FITTED] or [self._country]
        elif self._scoped:
            fit = list(shown)
        else:
            fit = []
        pack = special.pack()

        def outlines_at(level: int) -> list[bytes]:
            return [special.map_outlines(tier, level)[index] for tier, index, _, _ in drawn]

        self.layer.set_regions(regions, ("lifers", self._country, id(pack)), outlines_at, fit)
        self._shown = sorted(shown.values(), key=lambda row: (-row["count"], row["name"]))
        most = self._shown[0]["count"] if self._shown else 0
        self.places_model.replace_all([row | {"fraction": row["count"] / most if most else 0.0}
                                       for row in self._shown])  # fmt: skip
        if self._selected and (result is None or not result.count(self._selected)):
            self._selected = ""
        self._show_species()
        self.changed.emit()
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
            family = None
            for taxon in taxa:
                if headed:
                    parent = parent_of_type(taxon, TaxonType.FAMILY)
                    if parent is not family:
                        family = parent
                        rows.append({"heading": True, "name": _group_name(parent), "scientific": "",
                                     "status": "", "tone": "", "iucn": ""})  # fmt: skip
                label, tone = STATUS_LABELS.get(statuses[taxon.id], ("", ""))
                common = taxon.common_name
                iucn = taxon.status if taxon.type is TaxonType.SPECIES else ""
                rows.append({"heading": False, "name": common or taxon.name,
                             "scientific": (full_name(taxon) if taxon.type is TaxonType.SPECIES
                                            else taxon.name) if common else "",
                             "status": label, "tone": tone,
                             "iucn": iucn if iucn in IUCN_SHOWN else ""})  # fmt: skip
        self.species_model.replace_all(rows)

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

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._error

    @Property(bool, notify=changed)
    def ready(self) -> bool:
        return self._result is not None

    @Property(bool, notify=changed)
    def scoped(self) -> bool:
        return self._scoped

    @Property(str, notify=changed)
    def summary(self) -> str:
        """ "10,974 possible lifers found" (``summaryText``)."""
        if self._result is None:
            return ""
        return f"{lifers_text(self._result.total, self._scoped)} found"

    @Property(str, notify=changed)
    def note(self) -> str:
        """Why the map is empty, when the query's places have no checklist to map."""
        if self._result is not None and self._scope_empty:
            return ("None of the query's locations has a built-in checklist, so no region is in "
                    "scope. Choose a region, country or state on the Reports screen.")  # fmt: skip
        return ""

    @Property(str, notify=changed)
    def country(self) -> str:
        return self._country

    @Property(str, notify=changed)
    def countryName(self) -> str:
        if not self._country:
            return ""
        context = self._context
        if context is None:
            return self._country
        region = next((r for r in self._special.map_regions("country")
                       if r.code == self._country), None)  # fmt: skip
        names = self._special.map_names(context)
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
