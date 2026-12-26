"""Countries, states and counties to draw on the maps, each with its eBird code: Scythebill's
``MapBoundaries`` over the bundled Natural Earth layers (``.mapbin``), computed once when the
data pack is built.

Scythebill's own tables (``StateCodeMappings.java``: Natural Earth's codes renamed to eBird's,
regions promoted to countries of their own, far offshore islands split from their state) are
read from its source, so a new Scythebill release brings its corrections along. The geometry
operations (unions, differences, buffers) are JTS's in Scythebill and GEOS's (shapely) here:
GEOS is JTS's C++ port, with the same overlay algorithm (OverlayNG). Building a pack needs
shapely (``pip install 'pipit[packbuild]'``); the app doesn't.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy
import shapely

from pipit_taxonomy.maps import outlines
from pipit_taxonomy.maps.projection import MAX_LATITUDE, WORLD

if TYPE_CHECKING:
    from pipit_taxonomy.packbuild.readers import MapFeature

#: ``PROMOTED_COUNTRY_DISPLAY_NAMES``: promoted regions countries.csv has no name for.
PROMOTED_COUNTRY_DISPLAY_NAMES = {"BQ-BO": "Bonaire", "PR": "Puerto Rico", "SX": "Sint Maarten",
                                  "PG-NSA": "Bougainville"}  # fmt: skip
#: ``PROMOTED_STATE_PARENTS``: promoted regions drawn as states of a made-up country.
PROMOTED_STATE_PARENTS = {"BQ-SA": "BQ", "BQ-SE": "BQ", "ES-CE": "ES-CEUMEL",
                          "ES-ML": "ES-CEUMEL"}  # fmt: skip
#: ``UK_CONSTITUENT_DISPLAY_NAMES``, in the order they're listed.
UK_CONSTITUENTS = {"ENG": "England", "SCT": "Scotland", "WLS": "Wales",
                   "NIR": "Northern Ireland"}  # fmt: skip
#: ``STATE_PARENT_COUNTRY_OVERRIDES``: admin_1 features whose ``iso_a2`` isn't their country.
STATE_PARENT_COUNTRY_OVERRIDES = {"-99-X15~": "AU", "-99-X14~": "AU", "US-PR": "US",
                                  "NL-SX": "NL", "TK-X01~": "NZ", "UA-43": "UA",
                                  "UA-40": "UA"}  # fmt: skip
#: ``STATES_EXTENDING_INTO_OTHER_COUNTRIES``: Morocco's states reach into Western Sahara.
STATES_EXTENDING_INTO_OTHER_COUNTRIES = {"MA": "EH"}
TRIMMED_SLIVER_MAX_AREA = 0.001
PROMOTED_REGION_TRIM_BUFFER_DEGREES = 0.02
#: ``US_STATE_FIPS_TO_ABBR``: the 50 states and DC.
_FIPS = ("01:AL 02:AK 04:AZ 05:AR 06:CA 08:CO 09:CT 10:DE 11:DC 12:FL 13:GA 15:HI 16:ID 17:IL "
         "18:IN 19:IA 20:KS 21:KY 22:LA 23:ME 24:MD 25:MA 26:MI 27:MN 28:MS 29:MO 30:MT 31:NE "
         "32:NV 33:NH 34:NJ 35:NM 36:NY 37:NC 38:ND 39:OH 40:OK 41:OR 42:PA 44:RI 45:SC 46:SD "
         "47:TN 48:TX 49:UT 50:VT 51:VA 53:WA 54:WV 55:WI 56:WY")  # fmt: skip
US_STATE_FIPS = dict(pair.split(":") for pair in _FIPS.split(" "))


class MappingsError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class FarOffshoreIsland:
    promoted_code: str
    parent_raw_code: str
    envelope: tuple[float, float, float, float]  # min x, min y, max x, max y


@dataclass(frozen=True, slots=True)
class Mappings:
    """``StateCodeMappings``' tables."""

    promotions: dict[str, str]
    name_overrides: dict[str, str]
    renames: dict[str, str]
    iso_a2_overrides: dict[str, str]
    islands: list[FarOffshoreIsland]
    #: Countries whose Natural Earth states aren't eBird's (Denmark), so none are drawn.
    unmapped_states: frozenset[str] = frozenset()


_COMMENTS = re.compile(r"/\*.*?\*/|//[^\n]*", re.DOTALL)
_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')
_NUMBER = r"\s*(-?[0-9.]+)\s*"
_ISLAND = re.compile(
    r'new\s+FarOffshoreIsland\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*new\s+Envelope\('
    + ",".join([_NUMBER] * 4) + r"\)\s*\)"
)  # fmt: skip


def _pairs(text: str) -> dict[str, str]:
    strings = [match.group(1) for match in _STRING.finditer(text)]
    if len(strings) % 2:
        raise MappingsError(f"odd number of strings in {text[:60]!r}")
    return dict(zip(strings[::2], strings[1::2], strict=True))


def _declaration(source: str, name: str) -> str:
    """The statement declaring ``name``: from its ``=`` to its ``;``."""
    match = re.search(rf"\b{name}\s*=", source)
    if match is None:
        raise MappingsError(f"no {name} in StateCodeMappings")
    end = source.index(";", match.end())
    return source[match.end() : end]


def read_mappings(source: str) -> Mappings:
    """The tables of ``StateCodeMappings.java``'s source (comments are skipped: some hold
    entries deliberately left out)."""
    code = _COMMENTS.sub("", source)
    renames: dict[str, str] = {}
    for statement in re.findall(r"\brenames\.put\(([^;]*)\);", code):
        renames.update(_pairs(statement))
    if not renames:
        raise MappingsError("no STATE_CODE_RENAMES entries in StateCodeMappings")
    islands = []
    for match in _ISLAND.finditer(_declaration(code, "FAR_OFFSHORE_ISLANDS")):
        min_x, max_x, min_y, max_y = (float(match.group(i)) for i in range(3, 7))
        islands.append(FarOffshoreIsland(match.group(1), match.group(2),
                                         (min_x, min_y, max_x, max_y)))  # fmt: skip
    return Mappings(
        promotions=_pairs(_declaration(code, "STATE_CODE_PROMOTIONS")),
        name_overrides=_pairs(_declaration(code, "STATE_NAME_OVERRIDES")),
        renames=renames,
        iso_a2_overrides=_pairs(_declaration(code, "ISO_A2_OVERRIDES")),
        islands=islands,
        unmapped_states=frozenset(
            match.group(1)
            for match in _STRING.finditer(_declaration(code, "COUNTRIES_WITH_UNMAPPED_STATES"))
        ),
    )


def read_countries_with_states(source: str) -> list[str]:
    """``COUNTRIES_WITH_STATES`` of ``MapData.java``'s source: countries whose Natural Earth
    states are eBird's, so a lookup gives the state."""
    declaration = _declaration(_COMMENTS.sub("", source), "COUNTRIES_WITH_STATES")
    codes = [match.group(1) for match in _STRING.finditer(declaration)]
    if not codes:
        raise MappingsError("no COUNTRIES_WITH_STATES entries in MapData")
    return codes


def countries_without_subdivisions(all_states: Iterable[Sequence[str]]) -> set[str]:
    """``countriesWithoutSubdivisions``: countries whose only predefined "states" are an
    ``XX-`` placeholder (the Faroe Islands, Hong Kong), from all-states.csv's rows (header
    first)."""
    by_country: dict[str, list[str]] = {}
    for fields in list(all_states)[1:]:
        if fields and fields[3] != "Country":
            by_country.setdefault(fields[2], []).append(fields[0])
    return {code[:-1] for codes in by_country.values() if all(c.endswith("-") for c in codes)
            for code in codes}  # fmt: skip


@dataclass(slots=True)
class Region:
    code: str
    name: str
    parent: str | None
    geometry: Any  # a shapely geometry, lon/lat


@dataclass(slots=True)
class Boundaries:
    countries: list[Region] = field(default_factory=list)
    states: dict[str, list[Region]] = field(default_factory=dict)  # by country code
    uk: list[Region] = field(default_factory=list)  # England, Scotland, Wales, N. Ireland
    counties: dict[str, list[Region]] = field(default_factory=dict)  # by US state code


def _combine(geometries: Sequence[Any]) -> Any:
    """``combineGeometries``: one as is, several unioned (borders dissolved)."""
    if len(geometries) == 1:
        return geometries[0]
    return shapely.union_all(shapely.GeometryCollection(list(geometries)))


def _parts(geometry: Any) -> list[Any]:
    return list(shapely.get_parts(geometry))


def _group[K, V](pairs: Iterable[tuple[K, V]]) -> dict[K, list[V]]:
    """An ``ImmutableListMultimap``: keys in first-seen order, values in order."""
    found: dict[K, list[V]] = {}
    for key, value in pairs:
        found.setdefault(key, []).append(value)
    return found


def _flatten(states: dict[str, list[Region]]) -> list[tuple[str, Region]]:
    return [(country, state) for country, regions in states.items() for state in regions]


def build_boundaries(countries: Sequence[MapFeature], states: Sequence[MapFeature],
                     counties: Sequence[MapFeature], mappings: Mappings,
                     without_subdivisions: set[str]) -> Boundaries:  # fmt: skip
    """``MapBoundariesImpl``'s constructor (and its lazily built counties) over the three
    layers' features, in their stored order."""

    def geometry(feature: MapFeature) -> Any:
        return shapely.from_wkb(feature.geometry)

    raw_states = _build_states(states, mappings, geometry)
    found = Boundaries()
    found.countries = _build_countries(countries, raw_states, mappings, geometry)
    promoted = _promoted_states(raw_states, mappings)
    kept = {country: regions for country, regions in promoted.items()
            if country not in without_subdivisions | mappings.unmapped_states}  # fmt: skip
    found.states = _trimmed_to_other_countries(kept, found.countries)
    found.uk = _uk_constituents(found.states.get("GB", []))
    found.counties = _build_counties(counties, geometry)
    return found


def _build_states(features: Sequence[MapFeature], mappings: Mappings,
                  geometry_of: Any) -> dict[str, list[Region]]:  # fmt: skip
    """``buildStates``: features grouped by (country, eBird code), unioned."""
    islands_by_parent = _group((island.parent_raw_code, island) for island in mappings.islands)
    grouped: list[tuple[tuple[str, str], tuple[str, str, Any]]] = []
    for feature in features:
        raw_code = feature.attributes.get("iso_3166_2")
        parent = feature.attributes.get("iso_a2")
        if raw_code is None or parent is None:
            continue
        parent = STATE_PARENT_COUNTRY_OVERRIDES.get(raw_code, parent)
        own_name = feature.attributes.get("name") or raw_code
        resolved = mappings.name_overrides.get(f"{parent}|{own_name}")
        if resolved is None:
            resolved = mappings.renames.get(raw_code, raw_code)
        geometry = geometry_of(feature)
        islands = islands_by_parent.get(raw_code)
        if islands:
            remainder = []
            by_island: dict[str, list[Any]] = {}
            for part in _parts(geometry):
                min_x, min_y, max_x, max_y = part.bounds
                matched = next((island for island in islands
                                if min_x <= island.envelope[2] and island.envelope[0] <= max_x
                                and min_y <= island.envelope[3]
                                and island.envelope[1] <= max_y), None)  # fmt: skip
                if matched is None:
                    remainder.append(part)
                else:
                    by_island.setdefault(matched.promoted_code, []).append(part)
            geometry = _combine(remainder)
            for code, parts in by_island.items():
                grouped.append(((parent, code), (parent, code, _combine(parts))))
        grouped.append(((parent, resolved), (parent, own_name, geometry)))
    result: dict[str, list[Region]] = {}
    for (_parent, code), members in _group(grouped).items():
        parent, name, _geometry = members[0]
        combined = _combine([member[2] for member in members])
        result.setdefault(parent, []).append(Region(code, name, parent, combined))
    return result


def _resolve_country_code(feature: MapFeature, mappings: Mappings) -> str | None:
    iso_a2 = feature.attributes.get("ISO_A2")
    if iso_a2 is None:
        return None
    override = mappings.iso_a2_overrides.get(iso_a2)
    if override is not None:
        return override
    iso_a2_eh = feature.attributes.get("ISO_A2_EH")
    code = iso_a2_eh if iso_a2_eh is not None else iso_a2
    return None if code == "-99" else code


def _build_countries(features: Sequence[MapFeature], states: dict[str, list[Region]],
                     mappings: Mappings, geometry_of: Any) -> list[Region]:  # fmt: skip
    """``buildCountries`` then ``addPromotedCountries``."""
    by_code = _group(
        (code, (feature.attributes.get("NAME") or code,
                feature.attributes.get("ISO_A2") != "-99", geometry_of(feature)))
        for feature in features
        if (code := _resolve_country_code(feature, mappings)) is not None
    )  # fmt: skip
    countries: dict[str, Region] = {}
    for code, members in by_code.items():
        name = members[0][0]
        if len(members) > 1:
            name = next((member[0] for member in members if member[1]), name)
        countries[code] = Region(code, name, None, _combine([m[2] for m in members]))

    promoted_states = [(code, state) for _country, state in _flatten(states)
                       if (code := mappings.promotions.get(state.code)) is not None]  # fmt: skip
    promoted = _group((code, state.geometry) for code, state in promoted_states)
    to_trim = _group((state.parent, state.geometry) for _code, state in promoted_states)
    synthetic: dict[str, list[Any]] = {}
    for code, geometries in promoted.items():
        synthetic_parent = PROMOTED_STATE_PARENTS.get(code)
        if synthetic_parent is not None:
            synthetic.setdefault(synthetic_parent, []).extend(geometries)
            continue
        name = PROMOTED_COUNTRY_DISPLAY_NAMES.get(code, code)
        countries[code] = Region(code, name, None, _combine(geometries))
    for code, geometries in synthetic.items():
        name = PROMOTED_COUNTRY_DISPLAY_NAMES.get(code, code)
        countries[code] = Region(code, name, None, _combine(geometries))
    for parent_code, geometries in to_trim.items():
        parent = countries.get(str(parent_code))
        if parent is None:
            continue
        removal = shapely.buffer(_combine(geometries), PROMOTED_REGION_TRIM_BUFFER_DEGREES)
        trimmed = shapely.difference(parent.geometry, removal)
        countries[parent.code] = Region(parent.code, parent.name, None, trimmed)
    return list(countries.values())


def _promoted_states(states: dict[str, list[Region]],
                     mappings: Mappings) -> dict[str, list[Region]]:  # fmt: skip
    """``addPromotedStates``: promoted states leave their country; Saba and Sint Eustatius
    (Ceuta, Melilla) become states of their made-up country."""
    result: list[tuple[str, Region]] = []
    for country, state in _flatten(states):
        promoted_code = mappings.promotions.get(state.code)
        if promoted_code is None:
            result.append((country, state))
            continue
        synthetic_parent = PROMOTED_STATE_PARENTS.get(promoted_code)
        if synthetic_parent is not None:
            name = PROMOTED_COUNTRY_DISPLAY_NAMES.get(promoted_code, promoted_code)
            region = Region(promoted_code, name, synthetic_parent, state.geometry)
            result.append((synthetic_parent, region))
    return _group(result)


def _trimmed_to_other_countries(states: dict[str, list[Region]],
                                countries: list[Region]) -> dict[str, list[Region]]:  # fmt: skip
    """``trimmedToOtherCountries``: Morocco's states without Western Sahara."""
    by_code = {country.code: country.geometry for country in countries}
    result: list[tuple[str, Region]] = []
    for country, state in _flatten(states):
        other_code = STATES_EXTENDING_INTO_OTHER_COUNTRIES.get(country)
        other = by_code.get(other_code) if other_code is not None else None
        if other is None or not _bounds_intersect(other.bounds, state.geometry.bounds):
            result.append((country, state))
            continue
        trimmed = shapely.difference(state.geometry, other)
        parts = [part for part in _parts(trimmed) if part.area >= TRIMMED_SLIVER_MAX_AREA]
        if parts:
            result.append((country, Region(state.code, state.name, state.parent,
                                           _combine(parts))))  # fmt: skip
    return _group(result)


def _bounds_intersect(first: tuple[float, ...], second: tuple[float, ...]) -> bool:
    return (first[0] <= second[2] and second[0] <= first[2]
            and first[1] <= second[3] and second[1] <= first[3])  # fmt: skip


def _uk_constituents(counties: list[Region]) -> list[Region]:
    """``buildUkConstituentCountries``: the UK's counties ("GB-ENG-LND") unioned by their
    constituent country."""
    by_constituent = _group(
        (parts[1], county.geometry)
        for county in counties
        if len(parts := county.code.split("-", 2)) >= 2
    )
    return [Region(f"GB-{key}", name, "GB", _combine(by_constituent[key]))
            for key, name in UK_CONSTITUENTS.items() if by_constituent.get(key)]  # fmt: skip


def _build_counties(features: Sequence[MapFeature], geometry_of: Any) -> dict[str, list[Region]]:
    """``buildCounties``: US counties by state, coded "US-WA-073" from their FIPS code."""
    result: list[tuple[str, Region]] = []
    for feature in features:
        fips = feature.attributes.get("FIPS")
        if fips is None or len(fips) != 7 or not fips.startswith("US"):
            continue
        state = US_STATE_FIPS.get(fips[2:4])
        if state is None:
            continue
        state_code = f"US-{state}"
        county_fips = fips[4:]
        name = feature.attributes.get("NAME") or county_fips
        result.append((state_code, Region(f"{state_code}-{county_fips}", name, state_code,
                                          geometry_of(feature))))  # fmt: skip
    return _group(result)


def _project(coordinates: Any) -> Any:
    """Longitude/latitude to the Mercator world (``projection.to_world``), vectorized."""
    sin_y = numpy.clip(numpy.sin(numpy.radians(coordinates[:, 1])), -0.9999, 0.9999)
    x = WORLD / 2 + coordinates[:, 0] * (WORLD / 360.0)
    y = WORLD / 2 + 0.5 * numpy.log((1 + sin_y) / (1 - sin_y)) * -(WORLD / (2 * numpy.pi))
    return numpy.column_stack([x, y])


def outlines_for(geometry: Any) -> dict[int, bytes]:
    """The region's outline at each of ``outlines.LEVELS``: clipped to the latitudes the map
    shows, projected, and simplified (keeping each ring valid)."""
    clipped = shapely.clip_by_rect(geometry, -180.0, -MAX_LATITUDE, 180.0, MAX_LATITUDE)
    projected = shapely.transform(clipped, _project)
    found = {}
    for level in outlines.LEVELS:
        simplified = shapely.simplify(projected, outlines.tolerance(level), preserve_topology=True)
        polygons = []
        for part in shapely.get_parts(simplified):
            if part.geom_type != "Polygon" or part.is_empty:
                continue
            rings = [part.exterior, *part.interiors]
            polygons.append([numpy.asarray(ring.coords, dtype="<f4")[:-1].ravel()
                             for ring in rings])  # fmt: skip
        found[level] = outlines.encode(polygons)
    return found


def world_extent(geometry: Any) -> tuple[float, float, float, float]:
    """The region's extent in the Mercator world, within the latitudes the map shows."""
    clipped = shapely.clip_by_rect(geometry, -180.0, -MAX_LATITUDE, 180.0, MAX_LATITUDE)
    if clipped.is_empty:
        clipped = geometry
    min_x, min_y, max_x, max_y = shapely.transform(clipped, _project).bounds
    return min_x, min_y, max_x, max_y


def point_inside(geometry: Any) -> tuple[float, float]:
    """A point inside the region (longitude, latitude): JTS's ``getInteriorPoint``."""
    point = shapely.point_on_surface(geometry)
    return point.x, point.y
