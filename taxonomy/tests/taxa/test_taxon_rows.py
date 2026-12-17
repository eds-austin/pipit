"""The stored taxon columns: written and read back through one codec, on the two tables
``taxon_columns`` reads (a list database has more columns; Pipit's tests cover those)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest

from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon
from pipit_taxonomy.taxa.taxon_rows import (
    decode,
    encode,
    joined,
    joined_row,
    part_rows,
    split,
    taxon_columns,
)

TAXA = [
    SightingTaxon.single("spAnaspla"),
    SightingTaxon.with_secondary_subspecies("spAnaspla", "conboschas"),
    SightingTaxon.sp(["spAytmar", "spAytaff"]),
    SightingTaxon.hybrid(["spAnaspla", "spAnasrub"]),
]


def _write(database: sqlite3.Connection, taxon: SightingTaxon, parts: tuple[str, ...] = ()) -> int:
    stored = encode(taxon)
    with database as connection:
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


def _read(database: sqlite3.Connection, row: int) -> SightingTaxon:
    columns = database.execute(
        f"SELECT {taxon_columns('s')} FROM sightings s WHERE s.id = ?", (row,)
    ).fetchone()
    return decode(*columns)


_SCHEMA = """
CREATE TABLE sightings(
    id INTEGER PRIMARY KEY, ord INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('single', 'sp', 'hybrid', 'ssp')),
    taxon_id TEXT, subspecies TEXT
) STRICT;
CREATE TABLE sighting_taxa(
    id INTEGER PRIMARY KEY,
    sighting_id INTEGER NOT NULL REFERENCES sightings(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL, taxon_id TEXT NOT NULL,
    UNIQUE (sighting_id, ord), UNIQUE (sighting_id, taxon_id)
) STRICT;
"""


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:")
    connection.executescript(_SCHEMA)
    yield connection
    connection.close()


@pytest.mark.parametrize("taxon", TAXA, ids=lambda taxon: taxon.type.value)
def test_every_kind_reads_back_as_written(
    database: sqlite3.Connection, taxon: SightingTaxon
) -> None:
    assert _read(database, _write(database, taxon)) == taxon


def test_the_kind_is_the_type_value() -> None:
    assert [encode(taxon).kind for taxon in TAXA] == ["single", "ssp", "sp", "hybrid"]


def test_a_sp_written_out_of_order_reads_back_sorted(database: sqlite3.Connection) -> None:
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
