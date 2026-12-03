"""The list database's taxon columns: written and read back through one codec (no Qt)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipit.storage.database import ListDatabase
from pipit.storage.taxon_rows import (
    decode,
    encode,
    joined,
    joined_row,
    part_rows,
    split,
    taxon_columns,
)
from pipit.taxa.sighting_taxon import SightingTaxon

TAXA = [
    SightingTaxon.single("spAnaspla"),
    SightingTaxon.with_secondary_subspecies("spAnaspla", "conboschas"),
    SightingTaxon.sp(["spAytmar", "spAytaff"]),
    SightingTaxon.hybrid(["spAnaspla", "spAnasrub"]),
]


def _write(database: ListDatabase, taxon: SightingTaxon, parts: tuple[str, ...] = ()) -> int:
    stored = encode(taxon)
    with database.action("write") as connection:
        cursor = connection.execute(
            "INSERT INTO sightings(ord, kind, taxon_id, subspecies) VALUES "
            "((SELECT coalesce(max(ord), -1) + 1 FROM sightings), ?, ?, ?)",
            (stored.kind, stored.taxon_id, stored.subspecies),
        )
        assert cursor.lastrowid is not None
        rows = part_rows(cursor.lastrowid, stored)
        if parts:  # as if written out of order
            rows = [(cursor.lastrowid, i, part) for i, part in enumerate(parts)]
        connection.executemany(
            "INSERT INTO sighting_taxa(sighting_id, ord, taxon_id) VALUES (?, ?, ?)", rows
        )
    return cursor.lastrowid


def _read(database: ListDatabase, row: int) -> SightingTaxon:
    columns = database.connection.execute(
        f"SELECT {taxon_columns('s')} FROM sightings s WHERE s.id = ?", (row,)
    ).fetchone()
    return decode(*columns)


@pytest.fixture
def database(tmp_path: Path) -> ListDatabase:
    return ListDatabase.create(tmp_path / "list.pipit")


@pytest.mark.parametrize("taxon", TAXA, ids=lambda taxon: taxon.type.value)
def test_every_kind_reads_back_as_written(database: ListDatabase, taxon: SightingTaxon) -> None:
    assert _read(database, _write(database, taxon)) == taxon


def test_the_kind_is_the_type_value() -> None:
    assert [encode(taxon).kind for taxon in TAXA] == ["single", "ssp", "sp", "hybrid"]


def test_a_sp_written_out_of_order_reads_back_sorted(database: ListDatabase) -> None:
    taxon = SightingTaxon.sp(["spAytmar", "spAytaff"])
    row = _write(database, taxon, parts=("spAytmar", "spAytaff"))
    assert _read(database, row).ids == ("spAytaff", "spAytmar")


@pytest.mark.parametrize("taxon", TAXA, ids=lambda taxon: taxon.type.value)
def test_joined_ids_split_back(taxon: SightingTaxon) -> None:
    kind, ids, subspecies = joined_row(taxon)
    assert ids == joined(taxon)
    assert split(kind, ids, subspecies) == taxon


@pytest.mark.parametrize(
    "columns",
    [
        ("single", None, None, None),  # no taxon
        ("single", "spAnaspla", "conboschas", None),  # a subspecies on a single
        ("ssp", "spAnaspla", None, None),  # no subspecies
        ("sp", None, None, "spAytaff"),  # one part
        ("sp", None, None, None),  # no parts
        ("hybrid", "spAnaspla", None, "spAnaspla,spAnasrub"),  # a taxon and parts
        ("genus", "spAnaspla", None, None),  # not a kind
    ],
)
def test_a_malformed_row_is_refused(
    columns: tuple[str, str | None, str | None, str | None],
) -> None:
    with pytest.raises(ValueError):
        decode(*columns)


def test_equal_columns_share_one_taxon() -> None:
    assert decode("sp", None, None, "a,b") is decode("sp", None, None, "a,b")
