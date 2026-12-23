"""The list's own taxonomies (Scythebill's extended taxonomies, such as mammals): what they
are, and deleting one (each call runs inside the caller's ``ListDatabase.action``, so it is
one undo step).

Adding one from a ``.btxm`` file, or replacing one with a newer version of it, is
``ExtendedTaxonomyAdder``. Deleting is Scythebill's ``TaxonomyManagementPanel.removeTaxonomy``:
the taxonomy's sightings, then the taxonomy. A visit left with no sightings loses its details
too, as Scythebill doesn't save details of a visit without sightings.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from pipit.imports.taxa import TaxonResolver
from pipit.query.model import QSighting, load_query_list
from pipit.storage.errors import EditRefusedError
from pipit.storage.repository import (
    load_extended_taxonomies,
    regions_text,
    save_extended_taxa,
    save_extended_taxonomy,
)
from pipit.storage.sighting_ops import move_to_end, remove_sightings, set_taxon
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType, full_name, parent_of_type
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType


class TaxonomyError(EditRefusedError):
    pass


@dataclass(frozen=True, slots=True)
class ListTaxonomy:
    taxonomy_id: str
    name: str
    species: int
    sightings: int
    credits: tuple[str, ...]
    link_title: str  # where each taxon's page is ("iNaturalist"), or ""


def list_taxonomies(connection: sqlite3.Connection) -> list[ListTaxonomy]:
    """The list's own taxonomies, in the list's order, with their species and sightings."""
    sightings = dict(connection.execute(
        "SELECT taxonomy_id, count(*) FROM sightings WHERE taxonomy_id IS NOT NULL "
        "GROUP BY taxonomy_id"
    ).fetchall())  # fmt: skip
    species = dict(connection.execute(
        "SELECT taxonomy_id, count(*) FROM ext_taxa WHERE rank = 'species' GROUP BY taxonomy_id"
    ).fetchall())  # fmt: skip
    found = []
    for taxonomy_id, name, link_title, credits in connection.execute(
        "SELECT taxonomy_id, name, account_link_title, credits FROM ext_taxonomies ORDER BY ord"
    ):
        found.append(ListTaxonomy(taxonomy_id, name, species.get(taxonomy_id, 0),
                                  sightings.get(taxonomy_id, 0), tuple(json.loads(credits)),
                                  link_title or ""))  # fmt: skip
    return found


def extended_taxonomy(connection: sqlite3.Connection, taxonomy_id: str) -> Taxonomy | None:
    for taxonomy in load_extended_taxonomies(connection, only=taxonomy_id):
        return taxonomy
    return None


def delete_taxonomy(connection: sqlite3.Connection, taxonomy_id: str) -> int:
    """Delete the taxonomy and its sightings; returns how many sightings went."""
    if connection.execute(
        "SELECT 1 FROM ext_taxonomies WHERE taxonomy_id = ?", (taxonomy_id,)
    ).fetchone() is None:  # fmt: skip
        raise TaxonomyError("That taxonomy is no longer in the list.")
    removed = remove_sightings(connection, "taxonomy_id = ?", (taxonomy_id,))
    connection.execute("DELETE FROM ext_taxonomies WHERE taxonomy_id = ?", (taxonomy_id,))
    return removed


# ------------------------------------------------------------------ adding and replacing


def install_taxonomy(connection: sqlite3.Connection, taxonomy: Taxonomy) -> None:
    """``ExtendedTaxonomyAdder.addTaxonomy`` for a taxonomy the list doesn't have: added
    after the others."""
    if connection.execute(
        "SELECT 1 FROM ext_taxonomies WHERE taxonomy_id = ?", (taxonomy.id,)
    ).fetchone() is not None:  # fmt: skip
        raise TaxonomyError(f"The list already has {taxonomy.id}; replace it instead.")
    save_extended_taxonomy(connection, taxonomy)


@dataclass
class Replacement:
    """What replacing a list's taxonomy with a newer version (the same id) does to its
    sightings (``ExtendedTaxonomyAdder.upgradeTaxonomies``): each mapped by name into the new
    version, or not."""

    old: Taxonomy
    new: Taxonomy
    upgraded: list[tuple[int, SightingTaxon]]  # (sighting row, new taxon), in list order
    failed: list[QSighting]  # in list order

    @property
    def sightings(self) -> int:
        return len(self.upgraded) + len(self.failed)


def plan_replacement(connection: sqlite3.Connection, new: Taxonomy) -> Replacement:
    old = extended_taxonomy(connection, new.id)
    if old is None:
        raise TaxonomyError(f"The list has no {new.id} to replace.")
    resolver = TaxonResolver(new)
    upgraded: list[tuple[int, SightingTaxon]] = []
    failed: list[QSighting] = []
    for sighting in load_query_list(connection).sightings:
        if sighting.taxonomy_id != new.id:
            continue
        resolved = sighting.taxon.resolve_internal(old)
        if resolved.type is SightingTaxonType.SINGLE:
            mapped = _resolve_taxon(resolver, resolved.taxon, new)
        else:
            ids: dict[str, None] = {}
            for taxon in resolved.taxa:
                found = _resolve_taxon(resolver, taxon, new)
                if found is not None:
                    ids.update(dict.fromkeys(found.ids))
            if not ids:
                mapped = None
            elif len(ids) == 1:
                mapped = SightingTaxon.single(next(iter(ids)))
            elif resolved.type is SightingTaxonType.HYBRID:
                mapped = SightingTaxon.hybrid(ids)
            else:
                mapped = SightingTaxon.sp(ids)
        if mapped is None:
            failed.append(sighting)
        else:
            upgraded.append((sighting.row, mapped))
    return Replacement(old, new, upgraded, failed)


def _resolve_taxon(resolver: TaxonResolver, taxon: Taxon, new: Taxonomy) -> SightingTaxon | None:
    """``ExtendedTaxonomyAdder.resolveTaxon``: by the species' common and scientific names,
    and the subspecies' name."""
    species = parent_of_type(taxon, TaxonType.SPECIES)
    subspecies = taxon.name if taxon.type is TaxonType.SUBSPECIES else None
    possibilities = resolver.map(species.common_name, full_name(species), subspecies)
    return None if possibilities is None else possibilities.choose(None, new)


def replace_taxonomy(connection: sqlite3.Connection, plan: Replacement,
                     chosen: dict[int, SightingTaxon] | None = None) -> int:  # fmt: skip
    """Replace the taxonomy with its newer version, in its place among the list's taxonomies.
    The mapped sightings get their new taxa and go to the end of the list, in their order, as
    Scythebill's remove-and-add does; then any that couldn't be mapped but were given a taxon
    (``chosen``: row -> taxon in the new version). The rest are deleted (a visit left without
    sightings loses its details). Unlike Scythebill, the details of a visit whose sightings
    all map are kept: Scythebill removes every sighting before adding them back, which loses
    them. Returns how many sightings were deleted."""
    chosen = chosen or {}
    taxonomy = plan.new
    left_out = [s.row for s in plan.failed if s.row not in chosen]
    removed = 0
    if left_out:
        removed = remove_sightings(connection, "id IN (SELECT value FROM json_each(?))",
                                   (json.dumps(left_out),))  # fmt: skip
    connection.execute(
        "UPDATE ext_taxonomies SET name = ?, account_url_format = ?, account_link_title = ?, "
        "credits = ?, regions = ? WHERE taxonomy_id = ?",
        (taxonomy.name, taxonomy.account_url_format, taxonomy.account_link_title,
         json.dumps(taxonomy.additional_credits, ensure_ascii=False), regions_text(taxonomy),
         taxonomy.id),
    )  # fmt: skip
    connection.execute("DELETE FROM ext_taxa WHERE taxonomy_id = ?", (taxonomy.id,))
    save_extended_taxa(connection, taxonomy)
    changes = [*plan.upgraded,
               *((s.row, chosen[s.row]) for s in plan.failed if s.row in chosen)]  # fmt: skip
    for row, taxon in changes:
        if taxon.ids and any(taxonomy.get(taxon_id) is None for taxon_id in taxon.ids):
            raise TaxonomyError(f"{', '.join(taxon.ids)} isn't in {taxonomy.name}.")
        set_taxon(connection, row, taxon, taxonomy.id)
    move_to_end(connection, [row for row, _ in changes])
    return removed
