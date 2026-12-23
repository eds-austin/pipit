"""A list's own taxonomy (mammals, say) as a CSV file, as Scythebill's Manage taxonomies reads
and writes one: "Add or upgrade a taxonomy" with a .csv, and "Export this taxonomy as CSV".

Ported from Scythebill's ``ui/.../taxonomy/ExtendedTaxonomyCsvImporter.java`` and
``ExtendedTaxonomyCsvExporter.java``, with the taxon IDs ``TaxonomyImpl.calculateId`` gives
(a prefix for the rank, the parent's ID for species and below, then the start of the name,
and a number if that's taken).

The file starts with two-column lines: "Taxonomy ID" (or the older "ID") and "Name" are
required; "Credits", "Account URL Format", "Account Link Title" and "Regions" are optional.
The first line with more than three columns is the header: "Order", "Family" and "Species"
are required; "Genus" (else taken from "Genus species"), "Subspecies", "Common", "Alternate Common",
"Alternate Scientific", "Range", "Status", "Extinct", "Notes", "Location Codes" and
"Account ID" are optional. Empty cells repeat the line above's order, family and genus.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterator

from pipit.bsxm.writer import checklist_entries, normalized_checklist_codes
from pipit.ebird.record_format import csv_line
from pipit.imports.taxa import java_trim
from pipit_taxonomy.taxa.model import IUCN_STATUSES, Taxon, Taxonomy, TaxonType

SUFFIX = ".csv"

_PREFIXES = {TaxonType.CLASS: "class", TaxonType.FAMILY: "fam", TaxonType.GENUS: "ge",
             TaxonType.ORDER: "ord", TaxonType.PHYLUM: "phylum", TaxonType.SPECIES: "sp",
             TaxonType.GROUP: "gr", TaxonType.SUBSPECIES: "ssp"}  # fmt: skip
_HEADER = ["Order", "Family", "Genus", "Species", "Subspecies", "Common", "Alternate Common",
           "Alternate Scientific", "Range", "Status", "Notes", "Account ID"]  # fmt: skip
_NOT_EXPORTED = (TaxonType.CLASS, TaxonType.PHYLUM, TaxonType.GROUP, TaxonType.GENUS)
_ALTERNATE_SEPARATORS = "/,\n\r"


class TaxonomyCsvError(ValueError):
    """The file isn't a taxonomy Scythebill could read (its message, as Scythebill's)."""


# ------------------------------------------------------------------ reading


def _records(data: bytes) -> Iterator[tuple[int, list[str]]]:
    """``CsvImportLines.fromReader``: each non-empty record, fields trimmed, with its number
    counting every record read (empty ones too), as ``lineNumber()`` does."""
    text = data.decode("utf-8", errors="replace")
    if text.startswith("﻿"):
        text = text[1:]
    number = 0
    for row in csv.reader(io.StringIO(text, newline=""), strict=False):
        number += 1
        if not any(row):
            continue
        if row[0] == '"':
            row[0] = ""
        if row[0].startswith("﻿"):
            row[0] = row[0][1:]
        yield number, [java_trim(field) for field in row]


def _letters(text: str) -> str:
    """``CharMatcher.javaLetter().retainFrom``, lower-cased (ASCII only, as ``Ascii``)."""
    return _ascii_lower("".join(c for c in text if c.isalpha()))


def _ascii_upper(c: str) -> str:
    return c.upper() if "a" <= c <= "z" else c


def _ascii_lower(text: str) -> str:
    return "".join(c.lower() if "A" <= c <= "Z" else c for c in text)


def _initial_caps(name: str) -> str:
    """``toInitialCaps``: ``CaseFormat.UPPER_UNDERSCORE.to(UPPER_CAMEL, ...)`` (each part
    between underscores capitalized, the underscores dropped), inside any quotes."""
    quoted = len(name) >= 2 and name.startswith('"') and name.endswith('"')
    if quoted:
        name = name[1:-1]
    name = "".join(_ascii_upper(word[:1]) + _ascii_lower(word[1:]) for word in name.split("_"))
    return f'"{name}"' if quoted else name


def _split_alternates(text: str) -> list[str]:
    """``ALTERNATE_NAME_SPLITTER``: on "/", ",", and line breaks, trimmed, empties dropped."""
    parts = [text]
    for separator in _ALTERNATE_SEPARATORS:
        parts = [piece for part in parts for piece in part.split(separator)]
    return [trimmed for part in parts if (trimmed := part.strip())]


def _short_name(name: str, length: int) -> str:
    """``getShortName``: the name's first characters, trimmed."""
    return name[:length].strip()


class _Builder:
    """The taxonomy as it's read: taxa added with the IDs ``registerWithNewId`` gives."""

    def __init__(self, taxonomy: Taxonomy) -> None:
        self.taxonomy = taxonomy

    def add(self, taxon_type: TaxonType, name: str, parent: Taxon | None) -> Taxon:
        """``TaxonImpl.built``: ``calculateId``."""
        base = _PREFIXES[taxon_type]
        length = 3
        if taxon_type <= TaxonType.SPECIES:
            assert parent is not None
            base += parent.id[len(_PREFIXES[parent.type]) :]
        elif taxon_type is TaxonType.GENUS:
            length = 5
        base += _short_name(name, length)
        taxon_id = base
        number = 0
        while taxon_id in self.taxonomy:
            number += 1
            taxon_id = f"{base}{number}"
        return self.taxonomy.add(taxon_id, taxon_type, name, parent)


def _find(parent: Taxon, name: str) -> Taxon | None:
    """``findByName``: a child by name."""
    return next((child for child in parent.children if child.name == name), None)


def _at(row: list[str], index: int | None) -> str:
    """``atIndex``: "" past the end of the row."""
    return row[index] if index is not None and index < len(row) else ""


def read_taxonomy_csv(data: bytes) -> Taxonomy:
    """``ExtendedTaxonomyCsvImporter.readExtendedTaxonomy``: the taxonomy, with each species'
    location codes kept as written (Scythebill's checklists for it)."""
    records = _records(data)
    metadata: dict[str, str] = {}
    header: list[str] | None = None
    for _number, row in records:
        if len(row) < 2:
            continue
        if max((i for i, value in enumerate(row) if value), default=-1) > 2:
            header = row
            break
        if not row[0] or not row[1]:
            continue
        key = _letters(row[0])
        if key == "id":
            key = "taxonomyid"
        if key in ("taxonomyid", "name", "credits", "accounturlformat", "accountlinktitle",
                   "regions"):  # fmt: skip
            metadata[key] = row[1]
    if header is None:
        raise TaxonomyCsvError("No records found")
    if "taxonomyid" not in metadata:
        raise TaxonomyCsvError('No "ID" row was found.')
    if "name" not in metadata:
        raise TaxonomyCsvError('No "Name" row was found.')
    url = metadata.get("accounturlformat")
    if url is not None and "{id}" not in url:
        url += "{id}"  # they meant to add the ID
    taxonomy = Taxonomy(metadata["taxonomyid"], metadata["name"], url,
                        metadata.get("accountlinktitle"))  # fmt: skip
    credits = metadata.get("credits")
    if credits is not None:
        taxonomy.additional_credits = [line for line in credits.replace("\r", "\n").split("\n")
                                       if line]  # fmt: skip
    # Split on commas or whitespace; no line means none, even for a taxonomy Scythebill ships.
    taxonomy.regions = frozenset(filter(None, re.split(r"[,\s]", metadata.get("regions", ""))))
    _Reader(taxonomy, header).read(records)
    return taxonomy


class _Reader:
    """The main section: one line per order, family, species or subspecies."""

    def __init__(self, taxonomy: Taxonomy, header: list[str]) -> None:
        self.builder = _Builder(taxonomy)
        self.root = self.builder.add(TaxonType.CLASS, taxonomy.id, None)
        self.root.common_name = taxonomy.name
        index = {_letters(name): i for i, name in enumerate(header)}

        def required(name: str) -> int:
            if name.lower() not in index:
                raise TaxonomyCsvError(f'No "{name}" header was found.')
            return index[name.lower()]

        def optional(*names: str) -> int | None:
            return next((index[name] for name in names if name in index), None)

        self.order = required("Order")
        self.family = required("Family")
        self.species = required("Species")
        self.genus = index.get("genus")
        self.subspecies = index.get("subspecies")
        self.common = optional("common", "commonname")
        self.range = optional("range", "distribution")
        self.alternate_common = optional("alternate", "alternatecommon")
        self.alternate_scientific = optional("alternatescientific")
        self.status = optional("status")
        self.extinct = optional("extinct")
        self.notes = optional("notes")
        self.location_codes = optional("locationcodes")
        self.account_id = optional("accountid")

    def read(self, records: Iterator[tuple[int, list[str]]]) -> None:
        order: Taxon | None = None
        family: Taxon | None = None
        genus: Taxon | None = None
        species: Taxon | None = None
        for number, row in records:
            name = _at(row, self.order)
            if name:
                name = _initial_caps(name)
                if order is None or order.name != name:
                    order = _find(self.root, name)
                    if order is None:
                        order = self._group_taxon(TaxonType.ORDER, name, self.root, row,
                                                  named=not _at(row, self.family))  # fmt: skip
                        family = None
            name = _at(row, self.family)
            if name:
                name = _initial_caps(name)
                if family is None or family.name != name:
                    if order is None:
                        raise TaxonomyCsvError(
                            f'Family "{name}" found without any Order (line {number:,d})'
                        )
                    family = _find(order, name)
                    if family is None:
                        family = self._group_taxon(TaxonType.FAMILY, name, order, row)
                        genus = None
            name = self._genus_name(row, number)
            if name:
                name = _initial_caps(name)
                if genus is None or genus.name != name:
                    if family is None:
                        raise TaxonomyCsvError(
                            f'Genus "{name}" found without any Family (line {number:,d})'
                        )
                    genus = _find(family, name)
                    if genus is None:
                        genus = self.builder.add(TaxonType.GENUS, name, family)
                        species = None
            name = self._species_name(row).lower()
            if name and (species is None or species.name != name):
                if genus is None:
                    raise TaxonomyCsvError(
                        f'Species "{name}" found without any Genus (line {number:,d})'
                    )
                _not_present(genus, name, "A Species", number)
                species = self.builder.add(TaxonType.SPECIES, name, genus)
                # With a subspecies on the line, the other fields are the subspecies'.
                if not _at(row, self.subspecies):
                    self._fields(species, row)
                codes = _at(row, self.location_codes)
                if codes:
                    species.checklists = codes
            self._subspecies(row, number, species)

    def _subspecies(self, row: list[str], number: int, species: Taxon | None) -> None:
        name = _at(row, self.subspecies)
        if not name:
            return
        if " " in name and species is not None:  # a trinomial: the species' part dropped
            full = f"{species.parent.name if species.parent else ''} {species.name} "
            name = name.removeprefix(full)
        if species is None:
            raise TaxonomyCsvError(
                f'Subspecies "{name}" found without any Species (line {number:,d})'
            )
        _not_present(species, name, "A Subspecies", number)
        self._fields(self.builder.add(TaxonType.SUBSPECIES, name, species), row)

    def _group_taxon(self, taxon_type: TaxonType, name: str, parent: Taxon, row: list[str], *,
                     named: bool = True) -> Taxon:  # fmt: skip
        """A new order or family; a line with nothing below it names it."""
        taxon = self.builder.add(taxon_type, name, parent)
        common = _at(row, self.common)
        if named and not _at(row, self.species) and self.common is not None and common:
            taxon.common_name = common
            if self.account_id is not None:
                taxon.account_id = _at(row, self.account_id) or None
        return taxon

    def _genus_name(self, row: list[str], number: int) -> str:
        if self.genus is not None:
            return _at(row, self.genus)
        both = _at(row, self.species)  # "Genus species"
        if not both:
            return ""
        if " " not in both:
            raise TaxonomyCsvError(
                f'Expected a genus and a species, but only found "{both}" (line {number:,d})'
            )
        return both[: both.index(" ")]

    def _species_name(self, row: list[str]) -> str:
        if self.genus is not None:
            return _at(row, self.species)
        both = _at(row, self.species)
        return both[both.index(" ") + 1 :] if " " in both else ""

    def _fields(self, taxon: Taxon, row: list[str]) -> None:
        """``setAdditionalFields``."""
        common = _at(row, self.common)
        if self.common is not None and common:
            if self.alternate_common is not None:
                taxon.common_name = common
            else:  # "Name / Other name": the first, then the alternates
                names = _split_alternates(common)
                if names:
                    taxon.common_name = names[0]
                    if len(names) > 1:
                        taxon.alternate_common_names = names[1:]
        if self.account_id is not None:
            taxon.account_id = _at(row, self.account_id) or None
        if text := _at(row, self.range):
            taxon.range = text
        if text := _at(row, self.alternate_common):
            taxon.alternate_common_names = _split_alternates(text)
        if text := _at(row, self.alternate_scientific):
            taxon.alternate_names = _split_alternates(text)
        status = "".join(_ascii_upper(c) for c in _at(row, self.status))
        if status in IUCN_STATUSES:
            taxon.status = status
        extinct = "".join(_ascii_upper(c) for c in _at(row, self.extinct))
        if extinct and extinct not in ("0", "N"):
            taxon.status = "EX"
        if text := _at(row, self.notes):
            taxon.taxonomic_info = text


def _not_present(parent: Taxon, name: str, kind: str, number: int) -> None:
    """``checkNotAlreadyPresent``."""
    if _find(parent, name) is not None:
        raise TaxonomyCsvError(
            f'{kind} named "{name}" was already added to {parent.name} (line {number})'
        )


# ------------------------------------------------------------------ writing


def write_taxonomy_csv(taxonomy: Taxonomy) -> bytes:
    """``ExtendedTaxonomyCsvExporter.writeExtendedTaxonomy``."""
    lines = [csv_line(["Taxonomy ID", taxonomy.id]), csv_line(["Name", taxonomy.name])]
    if taxonomy.additional_credits:
        lines.append(csv_line(["Credits", "\n".join(taxonomy.additional_credits)]))
    if taxonomy.account_url_format is not None:
        lines.append(csv_line(["Account URL Format", taxonomy.account_url_format]))
    if taxonomy.account_link_title is not None:
        lines.append(csv_line(["Account Link Title", taxonomy.account_link_title]))
    if taxonomy.regions:
        lines.append(csv_line(["Regions", ",".join(sorted(taxonomy.regions))]))
    taxa = list(taxonomy.walk())
    checklists = any(checklist_entries(taxon) for taxon in taxa)
    header = [*_HEADER, "Location Codes"] if checklists else _HEADER
    lines.append(csv_line(list(header)))
    current: dict[TaxonType, str | None] = dict.fromkeys(
        (TaxonType.ORDER, TaxonType.FAMILY, TaxonType.GENUS, TaxonType.SPECIES)
    )
    for taxon in taxa:
        if taxon.type in _NOT_EXPORTED:
            continue
        line: list[str | None] = [None] * len(header)
        line[5] = taxon.common_name
        line[11] = taxon.account_id
        if taxon.type is TaxonType.ORDER:
            current[TaxonType.ORDER] = line[0] = taxon.name
        elif taxon.type is TaxonType.FAMILY:
            current[TaxonType.FAMILY] = line[1] = taxon.name
        else:
            _species_line(taxon, line, current, checklists=checklists)
        lines.append(csv_line(line))
    return "".join(lines).encode("utf-8")


def _above(taxon: Taxon, taxon_type: TaxonType) -> Taxon | None:
    """``TaxonUtils.getParentOfTypeOrNull``."""
    found = taxon.parent
    while found is not None and found.type is not taxon_type:
        found = found.parent
    return found


def _species_line(taxon: Taxon, line: list[str | None],
                  current: dict[TaxonType, str | None], *, checklists: bool) -> None:  # fmt: skip
    """A species or subspecies: its genus (and family and order) when they change."""
    genus = _above(taxon, TaxonType.GENUS)
    assert genus is not None
    if genus.name != current[TaxonType.GENUS]:
        current[TaxonType.GENUS] = line[2] = genus.name
        for taxon_type, column in ((TaxonType.FAMILY, 1), (TaxonType.ORDER, 0)):
            above = _above(taxon, taxon_type)
            if above is not None and above.name != current[taxon_type]:
                current[taxon_type] = line[column] = above.name
    if taxon.type is TaxonType.SUBSPECIES:
        species = _above(taxon, TaxonType.SPECIES)
        if species is not None and species.name != current[TaxonType.SPECIES]:
            current[TaxonType.SPECIES] = line[3] = species.name
        line[4] = taxon.name
    elif taxon.type is TaxonType.SPECIES:
        current[TaxonType.SPECIES] = line[3] = taxon.name
    if taxon.range is not None:
        line[8] = taxon.range
    if taxon.status != "LC":
        line[9] = taxon.status
    if taxon.taxonomic_info is not None:
        line[10] = taxon.taxonomic_info
    line[6] = "/".join(taxon.alternate_common_names)
    line[7] = "/".join(taxon.alternate_names)
    if checklists:
        line[12] = ",".join(normalized_checklist_codes(taxon))
