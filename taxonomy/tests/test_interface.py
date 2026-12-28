"""What other apps may rely on in pipit-taxonomy (docs/TAXONOMY_INTERFACE.md), pinned.

Wingbeat is built on these calls and fields and requires one ``INTERFACE_VERSION``. Adding to
the list is free: add the name here and to the guide. If a pinned name is removed, renamed or
changes meaning, keep the old one working beside the new. If that can't be done, raise
``INTERFACE_VERSION`` and tell Eric that Wingbeat is affected.
"""
# ruff: noqa: E501  (the pin keeps one name to a line)

from __future__ import annotations

import argparse
import dataclasses
import enum
import importlib
import inspect
import re
import sqlite3
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

import pipit_taxonomy
from pipit_taxonomy.datapack.pack import DataPack, PackFormatError
from pipit_taxonomy.datapack.schema import APPLICATION_ID, PACK_FORMAT
from pipit_taxonomy.packbuild import cli
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType

TAXONOMY = Path(__file__).parents[1]  # the distribution's folder
GUIDE = TAXONOMY.parent / "docs" / "TAXONOMY_INTERFACE.md"

#: Each covered name, by module, and how it looks from outside (``_shape``).
PINNED: dict[str, dict[str, str]] = {
    "pipit_taxonomy.datapack.schema": {
        "APPLICATION_ID": "1346981968",
    },
    "pipit_taxonomy.datapack.locate": {
        "user_packs_dir": "() -> Path",
        "system_packs_dirs": "() -> list[Path]",
        "search_dirs": "() -> list[Path]",
        "find_pack": "(explicit: Path | None = None) -> Path",
        "install_pack": "(source: Path) -> Path",
        "pack_version": "(path: Path) -> tuple[int, ...]",
    },
    "pipit_taxonomy.datapack.pack": {
        "PackError": "class(ValueError)",
        "PackFormatError": "class(PackError)",
        "DataPack": "class(object)",
        "DataPack.__init__": "(self, path: Path) -> None",
        "DataPack.close": "(self) -> None",
        "DataPack.__enter__": "(self) -> DataPack",
        "DataPack.__exit__": "(self, *exception: object) -> None",
        "DataPack.pack_id": "property -> str",
        "DataPack.base_taxonomy_id": "property -> str",
        "DataPack.load_taxonomy": "(self, taxonomy_id: str, base: Taxonomy | None = None) -> Taxonomy",
        "DataPack.load_base_and_avilist": "(self) -> tuple[Taxonomy, MappedTaxonomy]",
        "DataPack.names": "(self, locale: str) -> dict[str, str]",
        "DataPack.locales": "(self) -> list[str]",
        "DataPack.base_taxon_ids": "(self) -> set[str]",
        "DataPack.upgrade_taxonomies": "(self) -> list[str]",
        "DataPack.iter_upgrade_mappings": "(self, from_taxonomy: str) -> Iterator[tuple[str, str, str]]",
        "DataPack.upgrade_warnings": "(self, from_taxonomy: str) -> set[str]",
        "DataPack.iter_upgrade_subspecies": "(self, from_taxonomy: str) -> Iterator[tuple[str, str, str]]",
    },
    "pipit_taxonomy.taxa.model": {
        "TaxonType": "enum SUBSPECIES=0, GROUP=1, SPECIES=2, GENUS=3, FAMILY=4, ORDER=5, CLASS=6, PHYLUM=7",
        "TaxonType.is_species_like": "property -> bool",
        "IUCN_STATUSES": "('LC', 'NE', 'DD', 'NT', 'VU', 'EN', 'CR', 'EW', 'EX', 'IN', 'DO', 'UN')",
        "Taxon": "class(object)",
        "Taxon.id": "attribute",
        "Taxon.type": "attribute",
        "Taxon.name": "attribute",
        "Taxon.parent": "attribute",
        "Taxon.children": "attribute",
        "Taxon.taxonomy": "attribute",
        "Taxon.common_name": "attribute",
        "Taxon.account_id": "attribute",
        "Taxon.concept_id": "attribute",
        "Taxon.status": "attribute",
        "Taxon.range": "attribute",
        "Taxon.taxonomic_info": "attribute",
        "Taxon.miscellaneous": "attribute",
        "Taxon.alternate_names": "attribute",
        "Taxon.alternate_common_names": "attribute",
        "Taxon.disabled": "attribute",
        "Taxonomy": "class(object)",
        "Taxonomy.get": "(self, taxon_id: str) -> Taxon | None",
        "Taxonomy.__getitem__": "(self, taxon_id: str) -> Taxon",
        "Taxonomy.__contains__": "(self, taxon_id: object) -> bool",
        "Taxonomy.__len__": "(self) -> int",
        "Taxonomy.walk": "(self) -> Iterator[Taxon]",
        "Taxonomy.count": "(self, taxon_type: TaxonType) -> int",
        "walk": "(taxon: Taxon) -> Iterator[Taxon]",
        "parent_of_at_least_type": "(taxon: Taxon, taxon_type: TaxonType) -> Taxon",
        "parent_of_type_or_none": "(taxon: Taxon | None, taxon_type: TaxonType) -> Taxon | None",
        "parent_of_type": "(taxon: Taxon, taxon_type: TaxonType) -> Taxon",
        "first_child_of_type": "(taxon: Taxon, taxon_type: TaxonType) -> Taxon | None",
        "full_name": "(taxon: Taxon) -> str",
        "visit": "(taxon: Taxon, visitor: Callable[[Taxon], bool]) -> None",
    },
    "pipit_taxonomy.taxa.mapped": {
        "MappedTaxonomy": "class(Taxonomy)",
        "MappedTaxonomy.exact_mapping": "(self, taxon: Taxon) -> SightingTaxon | None",
        "MappedTaxonomy.exact_mappings": "(self) -> Mapping[str, SightingTaxon]",
        "MappedTaxonomy.mapping": "(self, taxon: Taxon) -> SightingTaxon | None",
        "MappedTaxonomy.mapping_of": "(self, sighting_taxon: SightingTaxon) -> SightingTaxon | None",
        "MappedTaxonomy.exact_mapping_from_base": "(self, base_id: str) -> SightingTaxon | None",
        "MappedTaxonomy.resolve_into": "(self, sighting_taxon: SightingTaxon) -> Resolved | None",
    },
    "pipit_taxonomy.taxa.sighting_taxon": {
        "SightingTaxonType": "enum SINGLE='single', SP='sp', HYBRID='hybrid', SINGLE_WITH_SECONDARY_SUBSPECIES='ssp'",
        "SightingTaxon": "fields type: SightingTaxonType, ids: tuple[str, ...], subspecies: str | None",
        "SightingTaxon.single": "static (taxon_id: str) -> SightingTaxon",
        "SightingTaxon.with_secondary_subspecies": "static (taxon_id: str, subspecies: str) -> SightingTaxon",
        "SightingTaxon.sp": "static (taxon_ids: Iterable[str]) -> SightingTaxon",
        "SightingTaxon.hybrid": "static (taxon_ids: Iterable[str]) -> SightingTaxon",
        "SightingTaxon.possibly_sp": "static (taxon_ids: Iterable[str]) -> SightingTaxon",
        "SightingTaxon.is_multiple": "property -> bool",
        "SightingTaxon.id": "property -> str",
        "SightingTaxon.resolve_internal": "(self, taxonomy: Taxonomy) -> Resolved",
        "Resolved": "fields type: SightingTaxonType, taxa: tuple[Taxon, ...]",
        "Resolved.of": "static (taxon: Taxon) -> Resolved",
        "Resolved.sp": "static (taxa: Iterable[Taxon]) -> Resolved",
        "Resolved.taxon": "property -> Taxon",
        "Resolved.sighting_taxon": "property -> SightingTaxon",
        "Resolved.smallest_type": "property -> TaxonType",
        "Resolved.largest_type": "property -> TaxonType",
        "Resolved.parent": "(self) -> SightingTaxon",
        "Resolved.parent_of_at_least_type": "(self, taxon_type: TaxonType) -> SightingTaxon",
        "Resolved.resolve_parent_of_type": "(self, taxon_type: TaxonType) -> Resolved",
    },
    "pipit_taxonomy.taxa.taxon_rows": {
        "decode": "(kind: str, taxon_id: str | None, subspecies: str | None, parts: str | None) -> SightingTaxon",
        "TaxonRow": "fields kind: str, taxon_id: str | None, subspecies: str | None, parts: tuple[str, ...]",
        "encode": "(taxon: SightingTaxon) -> TaxonRow",
        "joined": "(taxon: SightingTaxon) -> str",
        "joined_row": "(taxon: SightingTaxon) -> tuple[str, str, str | None]",
        "split": "(kind: str, ids: str, subspecies: str | None) -> SightingTaxon",
    },
    "pipit_taxonomy.taxa.avilist_names": {
        "OWN_NAME_LOCALES": "['en', 'en_AVI']",
        "mapped_names": "(mapped: MappedTaxonomy, locale: str, base_names: Mapping[str, str]) -> dict[str, str]",
    },
    "pipit_taxonomy.search.taxon_index": {
        "IndexKind": "enum COMMON='common', ALTERNATE_COMMON='alternate-common', SCIENTIFIC='scientific', ALTERNATE_SCIENTIFIC='alternate-scientific'",
        "Entry": "fields taxon_id: str, name: str",
        "TaxonIndex": "class(object)",
        "TaxonIndex.__init__": "(self, taxonomy: Taxonomy, warm: bool = True) -> None",
        "TaxonIndex.find": "(self, kind: IndexKind, query: str) -> list[Entry]",
        "TaxonIndex.entry_count": "(self, kind: IndexKind) -> int",
    },
    "pipit_taxonomy.upgrade.mapping": {
        "taxonomy_label": "(taxonomy_id: str) -> str",
        "TaxonomyMapping": "fields previous_taxonomy_id: str, singles: dict[str, SightingTaxon], warnings: frozenset[SightingTaxon], subspecies: dict[SightingTaxon, SightingTaxon]",
        "TaxonomyMapping.from_rows": "classmethod (cls, previous_taxonomy_id: str, rows: Iterable[tuple[str, str, str]], warnings: Iterable[str], subspecies: Iterable[tuple[str, str, str]] = ()) -> TaxonomyMapping",
        "TaxonomyMapping.from_pack": "classmethod (cls, pack: DataPack, previous_taxonomy_id: str) -> TaxonomyMapping",
        "Upgraded": "fields taxon: SightingTaxon, to_check: SightingTaxon | None, new_sp: SightingTaxon | None",
        "UnsettledReason": "enum NO_MAPPING='No mapping for taxon', INVALID_MAPPING='Invalid mapping'",
        "Unsettled": "fields reason: UnsettledReason, subject: str | SightingTaxon",
        "Unsettled.message": "property -> str",
        "Outcome": "pipit_taxonomy.upgrade.mapping.Upgraded | pipit_taxonomy.upgrade.mapping.Unsettled",
        "TaxonUpgrade": "fields mapping: TaxonomyMapping, base: Taxonomy, mapped: MappedTaxonomy",
        "TaxonUpgrade.from_pack": "classmethod (cls, pack: DataPack, base: Taxonomy, mapped: MappedTaxonomy, previous_taxonomy_id: str) -> TaxonUpgrade | None",
        "TaxonUpgrade.previous_taxonomy_id": "property -> str",
        "TaxonUpgrade.sighting_taxon": "(self, recorded: SightingTaxon) -> Outcome",
        "TaxonUpgrade.checklist_taxon": "(self, recorded: SightingTaxon, checklist: Callable[[], frozenset[str] | None]) -> Outcome",
    },
    "pipit_taxonomy.packbuild.cli": {
        "main": "(argv: Sequence[str] | None = None) -> int",
    },
}  # fmt: skip

#: What ``pipit-build-pack`` takes: each option, and what follows it.
PINNED_OPTIONS = {
    "--scythebill": "Path",
    "--out": "Path",
    "--revision": "int",
    "--validate": "Path",
    "--no-sources": "flag",
}

#: Read from an object, not declared on its class.
PINNED_ATTRIBUTES = {
    "Taxonomy": {
        "id", "name", "root", "account_url_format", "account_link_title", "additional_credits",
    },
    "MappedTaxonomy": {"base"},
    "DataPack": {"path", "meta"},
    "PackFormatError": {"pack_format", "reads_format"},
}  # fmt: skip


def _pack_file(path: Path, pack_format: int) -> Path:
    """A file with only what opening a pack checks: its application id and its metadata."""
    with sqlite3.connect(path) as connection:
        connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        connection.execute("CREATE TABLE pack_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.executemany(
            "INSERT INTO pack_meta VALUES (?, ?)",
            [("format", str(pack_format)), ("pack_id", "2026.1"), ("base_taxonomy", "base")],
        )
    connection.close()
    return path


def _signature(call: Callable[..., object]) -> str:
    """Its parameters and what it returns, as written in the source."""
    return str(inspect.signature(call)).replace("'", "")


def _shape(module: str, name: str) -> str:
    """How one covered name looks from outside: a call's signature, a record's fields, an
    enum's members, a constant's value."""
    owner: object = importlib.import_module(module)
    *parents, last = name.split(".")
    try:
        for part in parents:
            owner = getattr(owner, part)
        found = inspect.getattr_static(owner, last)
    except AttributeError:
        return "missing"
    if isinstance(found, property):
        assert found.fget is not None
        return f"property -> {inspect.signature(found.fget).return_annotation}"
    if isinstance(found, staticmethod):
        return f"static {_signature(found.__func__)}"
    if isinstance(found, classmethod):
        return f"classmethod {_signature(found.__func__)}"
    if inspect.ismemberdescriptor(found):
        return "attribute"
    if isinstance(found, type) and issubclass(found, enum.Enum):
        return "enum " + ", ".join(f"{member.name}={member.value!r}" for member in found)
    if isinstance(found, type) and dataclasses.is_dataclass(found):
        return "fields " + ", ".join(
            f"{field.name}: {field.type}"
            for field in dataclasses.fields(found)
            if not field.name.startswith("_")
        )
    if isinstance(found, type):
        return "class(" + ", ".join(base.__name__ for base in found.__bases__) + ")"
    if callable(found):
        return _signature(found)
    if isinstance(found, frozenset):
        return repr(sorted(found))
    return repr(found)


def test_the_interface_is_pinned() -> None:
    """Other apps are built on these. A call or field removed, renamed or changed in meaning
    needs a higher INTERFACE_VERSION, and Eric told that Wingbeat is affected."""
    found = {
        module: {name: _shape(module, name) for name in names} for module, names in PINNED.items()
    }
    assert (pipit_taxonomy.INTERFACE_VERSION, found) == (1, PINNED)


def test_the_pack_format_is_a_number_of_its_own() -> None:
    """Its value is not pinned: a change of format alone doesn't raise INTERFACE_VERSION."""
    assert type(PACK_FORMAT) is int


def test_the_attributes_read_from_objects_are_pinned(tmp_path: Path) -> None:
    base = Taxonomy("base", "Base")
    path = _pack_file(tmp_path / "pipit-pack-2026.1.sqlite", PACK_FORMAT)
    with pytest.raises(PackFormatError) as refused:
        DataPack(_pack_file(tmp_path / "another-format.sqlite", PACK_FORMAT + 1))
    with DataPack(path) as pack:
        objects = {
            "Taxonomy": base,
            "MappedTaxonomy": MappedTaxonomy(base, "mapped", "Mapped"),
            "DataPack": pack,
            "PackFormatError": refused.value,
        }
        missing = {
            f"{name}.{attribute}"
            for name, attributes in PINNED_ATTRIBUTES.items()
            for attribute in attributes
            if not hasattr(objects[name], attribute)
        }
        # What other apps read from a pack's metadata.
        assert (pack.path, pack.meta["format"], pack.pack_id, pack.base_taxonomy_id) == (
            path, str(PACK_FORMAT), "2026.1", "base",
        )  # fmt: skip
    assert objects.keys() == PINNED_ATTRIBUTES.keys()
    assert not missing
    assert (refused.value.pack_format, refused.value.reads_format) == (PACK_FORMAT + 1, PACK_FORMAT)


def test_the_taxon_ranks_keep_their_order() -> None:
    """Callers compare ranks (``taxon.type < TaxonType.SPECIES``), so the order is covered."""
    assert sorted(TaxonType) == [
        TaxonType.SUBSPECIES, TaxonType.GROUP, TaxonType.SPECIES, TaxonType.GENUS,
        TaxonType.FAMILY, TaxonType.ORDER, TaxonType.CLASS, TaxonType.PHYLUM,
    ]  # fmt: skip


def test_the_pack_builder_command_is_pinned() -> None:
    """Other apps tell their users to run ``pipit-build-pack`` with these options."""
    project = tomllib.loads((TAXONOMY / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["scripts"]["pipit-build-pack"] == "pipit_taxonomy.packbuild.cli:main"
    options = {
        option: "flag" if isinstance(action, argparse._StoreTrueAction) else action.type.__name__  # type: ignore[union-attr]
        for action in cli.argument_parser()._actions
        for option in action.option_strings
        if option not in ("-h", "--help")
    }
    assert options == PINNED_OPTIONS


def test_the_guide_lists_what_is_pinned() -> None:
    """The written list and the pin are one list: every pinned name is in the guide, in
    backticks, under its module."""
    guide = re.sub(r"```.*?```", "", GUIDE.read_text(encoding="utf-8"), flags=re.DOTALL)
    written = set(re.findall(r"`([^`]+)`", guide))
    pinned = {module for module in PINNED}
    pinned |= {name for names in PINNED.values() for name in names}
    pinned |= {f"{cls}.{name}" for cls, names in PINNED_ATTRIBUTES.items() for name in names}
    pinned |= set(PINNED_OPTIONS)
    # A call is written with its brackets, as `find_pack()`.
    written |= {name.removesuffix("()") for name in written}
    assert sorted(pinned - written) == []
