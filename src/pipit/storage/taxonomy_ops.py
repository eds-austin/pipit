"""The list's own taxonomies (Scythebill's extended taxonomies, such as mammals): what they
are, and deleting one (each call runs inside the caller's ``ListDatabase.action``, so it is
one undo step).

Deleting is Scythebill's ``TaxonomyManagementPanel.removeTaxonomy``: the taxonomy's sightings,
then the taxonomy. A visit left with no sightings loses its details too, as Scythebill doesn't
save details of a visit without sightings.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from pipit.storage.repository import load_extended_taxonomies
from pipit.storage.sighting_ops import remove_sightings
from pipit.taxa.model import Taxonomy


class TaxonomyError(ValueError):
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
