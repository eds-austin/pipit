"""How the list database stores what a sighting (or checklist entry) is of: the only code that
reads or writes those columns.

A sighting row has ``kind`` (``SightingTaxonType``'s value: single, sp, hybrid or ssp),
``taxon_id`` (single, or the base taxon of ssp), and ``subspecies`` (ssp only). The parts of
a sp. or hybrid are rows of ``sighting_taxa``, in ``ord``. Checklist entries and
``sps_to_resolve`` keep the IDs in one text column, joined by commas. A sp. or hybrid's IDs
are always sorted (``SightingTaxon`` sorts them).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

_MULTIPLE = (SightingTaxonType.SP, SightingTaxonType.HYBRID)
_TYPES = {taxon_type.value: taxon_type for taxon_type in SightingTaxonType}


def taxon_columns(table: str = "sightings") -> str:
    """The four columns ``decode`` takes, for a SELECT from ``table`` (``sightings``, or its
    alias): a sp. or hybrid's parts come joined by commas, in order."""
    return (
        f"{table}.kind, {table}.taxon_id, {table}.subspecies, "
        f"CASE WHEN {table}.kind IN ('sp', 'hybrid') THEN (SELECT group_concat(p.taxon_id, "
        f"',' ORDER BY p.ord) FROM sighting_taxa p WHERE p.sighting_id = {table}.id) END"
    )


@lru_cache(maxsize=8192)
def decode(kind: str, taxon_id: str | None, subspecies: str | None,
           parts: str | None) -> SightingTaxon:  # fmt: skip
    """A sighting's stored columns (``taxon_columns``) as a taxon. ValueError if they don't
    make one. Taxa are immutable, so equal columns share one (a list has far fewer distinct
    taxa than sightings)."""
    if kind == "single" and taxon_id is not None and subspecies is None and parts is None:
        return SightingTaxon.single(taxon_id)
    taxon_type = _TYPES.get(kind)
    if taxon_type is None:
        raise ValueError(f"{kind!r} is not a kind of taxon")
    if taxon_type in _MULTIPLE:
        if taxon_id is not None or subspecies is not None or not parts:
            raise ValueError(f"a stored {kind} needs its parts and nothing else")
        return _multiple(taxon_type, parts.split(","))
    if taxon_id is None or parts is not None:
        raise ValueError(f"a stored {kind} needs its taxon and no parts")
    if taxon_type is SightingTaxonType.SINGLE_WITH_SECONDARY_SUBSPECIES:
        if subspecies is None:
            raise ValueError(f"a stored ssp of {taxon_id} needs its subspecies")
        return SightingTaxon.with_secondary_subspecies(taxon_id, subspecies)
    raise ValueError(f"a stored single {taxon_id} has a subspecies")


@dataclass(frozen=True, slots=True)
class TaxonRow:
    """A taxon as a sighting row stores it; ``parts`` go to ``sighting_taxa``."""

    kind: str
    taxon_id: str | None
    subspecies: str | None
    parts: tuple[str, ...]


def encode(taxon: SightingTaxon) -> TaxonRow:
    if taxon.is_multiple:
        return TaxonRow(taxon.type.value, None, None, taxon.ids)
    return TaxonRow(taxon.type.value, taxon.ids[0], taxon.subspecies, ())


def part_rows(sighting_id: int, stored: TaxonRow) -> list[tuple[int, int, str]]:
    """``(sighting_id, ord, taxon_id)`` rows of ``sighting_taxa``."""
    return [(sighting_id, i, taxon_id) for i, taxon_id in enumerate(stored.parts)]


def joined(taxon: SightingTaxon) -> str:
    """The IDs in one text column (checklist entries, ``sps_to_resolve``), and a key."""
    return ",".join(taxon.ids)


def joined_row(taxon: SightingTaxon) -> tuple[str, str, str | None]:
    """``(kind, taxon_ids, subspecies)``, as a checklist entry stores the taxon."""
    return (taxon.type.value, joined(taxon), taxon.subspecies)


def split(kind: str, ids: str, subspecies: str | None) -> SightingTaxon:
    """A taxon stored with ``joined`` IDs. ValueError if they don't make one."""
    if _TYPES.get(kind) in _MULTIPLE:
        return decode(kind, None, subspecies, ids)
    return decode(kind, ids, subspecies, None)


def _multiple(taxon_type: SightingTaxonType, ids: Iterable[str]) -> SightingTaxon:
    if taxon_type is SightingTaxonType.SP:
        return SightingTaxon.sp(ids)
    return SightingTaxon.hybrid(ids)
