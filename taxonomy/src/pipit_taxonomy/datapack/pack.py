"""Open an installed data pack (read-only) and load what the app needs from it."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pipit_taxonomy.datapack.schema import APPLICATION_ID, PACK_FORMAT
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType


class PackError(ValueError):
    pass


class PackFormatError(PackError):
    """The pack is in another format than this package reads. The message names no app: each
    app that shows it adds its own advice, from the two formats."""

    def __init__(self, name: str, pack_format: int | None, reads_format: int) -> None:
        self.pack_format = pack_format  #: the pack's; None when it has none, or not a number
        self.reads_format = reads_format  #: the one the installed pipit-taxonomy reads
        found = "has no format number" if pack_format is None else f"is format {pack_format}"
        super().__init__(
            f"{name} {found}; the installed pipit-taxonomy reads format {reads_format}"
        )


@dataclass(frozen=True, slots=True)
class ChecklistRow:
    taxon_id: str
    status: str  # "" = native


@dataclass(frozen=True, slots=True)
class MapRegion:
    """A country, state or county the maps draw, with its eBird code."""

    code: str
    name: str  # Natural Earth's (or Scythebill's) name; the UI names built-in places itself
    parent: str | None  # a state's country, a county's state
    extent: tuple[float, float, float, float]  # min x, min y, max x, max y (Mercator world)
    bounds: tuple[float, float, float, float]  # west, south, east, north (degrees)
    inside: tuple[float, float]  # a point inside the outline: longitude, latitude


@dataclass(frozen=True, slots=True)
class MapIsland:
    """A far-offshore island eBird has apart from the state the map draws it with."""

    code: str
    parent: str  # the state's code in the map layer
    bounds: tuple[float, float, float, float]  # west, south, east, north (degrees)


def _format_number(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


class DataPack:
    """A read-only connection to one pack. Not thread-safe; open one per thread."""

    def __init__(self, path: Path) -> None:
        if not path.is_file():
            raise PackError(f"no data pack at {path}")
        self.path = path
        uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"
        self._connection = sqlite3.connect(uri, uri=True)
        try:
            application_id = self._scalar("PRAGMA application_id")
        except sqlite3.DatabaseError:  # not an SQLite file at all
            application_id = None
        if application_id != APPLICATION_ID:
            self.close()
            raise PackError(f"{path.name} is not a Pipit data pack")
        try:
            self.meta: dict[str, str] = {
                str(key): str(value)
                for key, value in self._connection.execute("SELECT key, value FROM pack_meta")
            }
        except sqlite3.Error as error:
            self.close()
            raise PackError(f"{path.name} is damaged ({error})") from error
        if self.meta.get("format") != str(PACK_FORMAT):
            self.close()
            raise PackFormatError(path.name, _format_number(self.meta.get("format")), PACK_FORMAT)

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> DataPack:
        return self

    def __exit__(self, *exception: object) -> None:
        self.close()

    def _scalar(self, sql: str, *parameters: object) -> object:
        row = self._connection.execute(sql, parameters).fetchone()
        return row[0] if row else None

    @property
    def connection(self) -> sqlite3.Connection:
        return self._connection

    @property
    def pack_id(self) -> str:
        return self.meta["pack_id"]

    @property
    def base_taxonomy_id(self) -> str:
        return self.meta["base_taxonomy"]

    # ------------------------------------------------------------ taxonomies

    def load_taxonomy(self, taxonomy_id: str, base: Taxonomy | None = None) -> Taxonomy:
        """Rebuild a taxonomy tree. A mapped taxonomy needs its loaded ``base``."""
        row = self._connection.execute(
            "SELECT name, kind, base_id, account_url_format, account_link_title "
            "FROM taxonomies WHERE id = ?",
            (taxonomy_id,),
        ).fetchone()
        if row is None:
            raise PackError(f"no taxonomy {taxonomy_id!r} in {self.path.name}")
        name, kind, base_id, url_format, link_title = row
        taxonomy: Taxonomy
        if kind == "mapped":
            if base is None or base.id != base_id:
                raise PackError(f"{taxonomy_id} needs its base taxonomy {base_id}")
            taxonomy = MappedTaxonomy(base, taxonomy_id, name)
            taxonomy.account_url_format = url_format
            taxonomy.account_link_title = link_title
        else:
            taxonomy = Taxonomy(taxonomy_id, name, url_format, link_title)
        taxonomy.additional_credits = [
            text
            for (text,) in self._connection.execute(
                "SELECT text FROM taxonomy_credits WHERE taxonomy_id = ? ORDER BY ord",
                (taxonomy_id,),
            )
        ]
        for (
            taxon_id, parent_id, rank, taxon_name, common_name, account_id, concept_id, status,
            range_text, taxonomic_info, miscellaneous, disabled,
        ) in self._connection.execute(
            "SELECT id, parent_id, rank, name, common_name, account_id, concept_id, status, "
            "range, taxonomic_info, miscellaneous, disabled "
            "FROM taxa WHERE taxonomy_id = ? ORDER BY taxo_ord",
            (taxonomy_id,),
        ):  # fmt: skip
            parent = taxonomy[parent_id] if parent_id is not None else None
            taxon = taxonomy.add(taxon_id, TaxonType.from_xml_name(rank), taxon_name, parent)
            taxon.common_name = common_name
            taxon.account_id = account_id
            taxon.concept_id = concept_id
            taxon.status = status
            taxon.range = range_text
            taxon.taxonomic_info = taxonomic_info
            taxon.miscellaneous = miscellaneous
            taxon.disabled = bool(disabled)
        for taxon_id, kind_name, alternate in self._connection.execute(
            "SELECT taxon_id, kind, name FROM alternate_names WHERE taxonomy_id = ? "
            "ORDER BY taxon_id, kind, ord",
            (taxonomy_id,),
        ):
            taxon = taxonomy[taxon_id]
            if kind_name == "common":
                taxon.alternate_common_names.append(alternate)
            else:
                taxon.alternate_names.append(alternate)
        if isinstance(taxonomy, MappedTaxonomy):
            mappings = {}
            for taxon_id, mapping_kind, base_ids, subspecies in self._connection.execute(
                "SELECT m.taxon_id, m.kind, m.base_ids, m.subspecies FROM mappings m "
                "JOIN taxa t ON t.taxonomy_id = m.taxonomy_id AND t.id = m.taxon_id "
                "WHERE m.taxonomy_id = ? ORDER BY t.taxo_ord",
                (taxonomy_id,),
            ):
                mappings[taxonomy[taxon_id]] = _mapping(mapping_kind, base_ids, subspecies)
            taxonomy.set_mappings(mappings)
        return taxonomy

    def load_base_and_avilist(self) -> tuple[Taxonomy, MappedTaxonomy]:
        base = self.load_taxonomy(self.base_taxonomy_id)
        mapped_id = self.meta["mapped_taxonomies"].split(",")[0]
        avilist = self.load_taxonomy(mapped_id, base)
        assert isinstance(avilist, MappedTaxonomy)
        return base, avilist

    def resolutions(self, taxonomy_id: str) -> dict[str, SightingTaxon]:
        """Stored ``resolveInto`` results: base ID -> mapped sighting taxon."""
        result = {}
        for base_id, kind, ids in self._connection.execute(
            "SELECT base_id, kind, ids FROM resolutions WHERE taxonomy_id = ?", (taxonomy_id,)
        ):
            parts = ids.split(",")
            result[base_id] = (
                SightingTaxon.single(parts[0])
                if kind == "single"
                else SightingTaxon(SightingTaxonType(kind), tuple(parts))
            )
        return result

    # ------------------------------------------------------------ checklists

    def checklist_regions(self, taxonomy_id: str) -> list[str]:
        return [
            region
            for (region,) in self._connection.execute(
                "SELECT DISTINCT region FROM checklists WHERE taxonomy_id = ? ORDER BY region",
                (taxonomy_id,),
            )
        ]

    def checklist(self, taxonomy_id: str, region: str) -> list[ChecklistRow]:
        return [
            ChecklistRow(taxon_id, status)
            for taxon_id, status in self._connection.execute(
                "SELECT taxon_id, status FROM checklists WHERE taxonomy_id = ? AND region = ? "
                "ORDER BY ord",
                (taxonomy_id, region),
            )
        ]

    def transposed_checklists(self, taxonomy_id: str) -> list[tuple[str, str, str]]:
        """Every checklist row of a taxonomy: (taxon ID, status, region)."""
        return self._connection.execute(
            "SELECT taxon_id, status, region FROM checklists WHERE taxonomy_id = ? "
            "ORDER BY region, ord",
            (taxonomy_id,),
        ).fetchall()

    def names(self, locale: str) -> dict[str, str]:
        """Localized common names by base taxon ID."""
        return dict(
            self._connection.execute("SELECT taxon_id, name FROM names WHERE locale = ?", (locale,))
        )

    def locales(self) -> list[str]:
        return [
            locale
            for (locale,) in self._connection.execute(
                "SELECT DISTINCT locale FROM names ORDER BY locale"
            )
        ]

    def location_rows(self, source: str) -> list[list[str]]:
        """Rows of one of Scythebill's predefined-location CSVs, header first."""
        return [
            json.loads(fields)
            for (fields,) in self._connection.execute(
                "SELECT fields FROM location_rows WHERE source = ? ORDER BY ord", (source,)
            )
        ]

    def split_report_rows(self, version: str) -> list[list[str]]:
        """Rows of Scythebill's ``report-<version>.csv`` (splits and lumps since that
        taxonomy version), header first; empty if the pack doesn't have it."""
        return self.location_rows(f"report-{version}.csv")

    def location_display_names(self, locale: str = "") -> dict[str, str]:
        """Scythebill's ``locations.properties`` (``locale`` "": English): display names of
        built-in places by code, and of regions by key."""
        return dict(self._connection.execute(
            "SELECT key, name FROM display_names WHERE kind = 'location' AND locale = ?",
            (locale,),
        ).fetchall())  # fmt: skip

    def map_regions(self, tier: str) -> list[MapRegion]:
        """The regions the maps draw at ``tier`` ("country", "state", "uk" or "county"), in
        Scythebill's order (``MapBoundaries``)."""
        rows = self._connection.execute(
            "SELECT code, name, parent, min_x, min_y, max_x, max_y,"
            " west, south, east, north, inside_long, inside_lat FROM map_regions"
            " WHERE tier = ? ORDER BY ord",
            (tier,),
        ).fetchall()
        return [MapRegion(row[0], row[1], row[2], row[3:7], row[7:11], row[11:13])
                for row in rows]  # fmt: skip

    def iter_map_features(
        self, layer: str
    ) -> Iterator[tuple[dict[str, str | None], bytes, bytes | None]]:
        """A Natural Earth layer's features in order: attributes, shape and lakes (WKB)."""
        for attributes, geometry, water in self._connection.execute(
            "SELECT attributes, geometry, water FROM map_features WHERE layer = ? ORDER BY ord",
            (layer,),
        ):
            yield json.loads(attributes), geometry, water

    def map_codes(self, kind: str) -> dict[str, str]:
        """The layers' codes (or names) to eBird's, for one of ``map_codes``' kinds."""
        return dict(
            self._connection.execute("SELECT source, code FROM map_codes WHERE kind = ?", (kind,))
        )

    def map_islands(self) -> list[MapIsland]:
        return [
            MapIsland(code, parent, (west, south, east, north))
            for code, parent, west, south, east, north in self._connection.execute(
                "SELECT code, parent, west, south, east, north FROM map_islands ORDER BY ord"
            )
        ]

    def map_outlines(self, tier: str, level: int) -> list[bytes]:
        """Each of ``map_regions(tier)``'s outlines at ``level``
        (``pipit_taxonomy.maps.outlines``)."""
        return [outline for (outline,) in self._connection.execute(
            "SELECT outline FROM map_outlines WHERE tier = ? AND level = ? ORDER BY ord",
            (tier, level),
        )]  # fmt: skip

    def base_taxon_ids(self) -> set[str]:
        return {
            taxon_id
            for (taxon_id,) in self._connection.execute(
                "SELECT id FROM taxa WHERE taxonomy_id = ?", (self.base_taxonomy_id,)
            )
        }

    def iter_upgrade_mappings(self, from_taxonomy: str) -> Iterator[tuple[str, str, str]]:
        """(from id, kind, to id) with "same ID" rows expanded."""
        for from_id, kind, to_id in self._connection.execute(
            "SELECT from_id, kind, to_id FROM upgrade_mappings WHERE from_taxonomy = ?",
            (from_taxonomy,),
        ):
            yield from_id, kind, from_id if to_id is None else to_id

    def upgrade_taxonomies(self) -> list[str]:
        """The older taxonomies a list can be upgraded from (``TaxonomyMappingLoader`` IDs)."""
        return [
            taxonomy
            for (taxonomy,) in self._connection.execute(
                "SELECT DISTINCT from_taxonomy FROM upgrade_mappings ORDER BY from_taxonomy"
            )
        ]

    def upgrade_warnings(self, from_taxonomy: str) -> set[str]:
        """The new IDs a list upgraded from ``from_taxonomy`` should be warned about."""
        return {
            to_id
            for (to_id,) in self._connection.execute(
                "SELECT to_id FROM upgrade_warnings WHERE from_taxonomy = ?", (from_taxonomy,)
            )
        }

    def iter_upgrade_subspecies(self, from_taxonomy: str) -> Iterator[tuple[str, str, str]]:
        """(species ID, AviList subspecies name, new ID): the subspecies supplement."""
        yield from self._connection.execute(
            "SELECT species_id, subspecies, to_id FROM upgrade_subspecies_mappings "
            "WHERE from_taxonomy = ? ORDER BY ord",
            (from_taxonomy,),
        )


def _mapping(kind: str, base_ids: str, subspecies: str | None) -> SightingTaxon:
    if kind == "single":
        return SightingTaxon.single(base_ids)
    if kind == "sp":
        return SightingTaxon.sp(base_ids.split(","))
    if kind == "ssp" and subspecies is not None:
        return SightingTaxon.with_secondary_subspecies(base_ids, subspecies)
    raise PackError(f"bad mapping kind {kind!r}")
