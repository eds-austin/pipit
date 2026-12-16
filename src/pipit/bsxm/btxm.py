"""``.btxm`` files: one extended taxonomy (mammals, say) on its own, as Scythebill's Manage
taxonomies reads and writes them (``ExtendedTaxonomyXmlImporter``, ``ExtendedTaxonomyXmlExporter``):
an ``<extended-taxonomy>`` element around the same ``<taxonomy>`` a ``.bsxm`` embeds. Each
taxon's checklist codes are kept as read and written as Scythebill re-writes them.
"""

from __future__ import annotations

from xml.etree import ElementTree

from pipit.bsxm.writer import XmlOut, write_taxonomy
from pipit_taxonomy.taxa.model import Taxonomy
from pipit_taxonomy.taxa.xml_reader import NAMESPACE, TaxonomyFormatError, embedded_taxonomy

SUFFIX = ".btxm"
_ROOT = "extended-taxonomy"


class BtxmError(ValueError):
    pass


def _local(tag: str) -> str:
    return tag.rpartition("}")[2]


def read_btxm(data: bytes) -> tuple[Taxonomy, list[str]]:
    """The taxonomy in a ``.btxm`` file, and warnings (unknown elements skipped)."""
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise BtxmError(f"not well-formed XML: {error}") from error
    if _local(root.tag) != _ROOT:
        raise BtxmError(f"Unexpected root element: {_local(root.tag)}")
    taxonomies = [child for child in root if _local(child.tag) == "taxonomy"]
    if not taxonomies:
        raise BtxmError("no taxonomy in the file")
    if len(taxonomies) > 1:
        raise BtxmError("Multiple extended taxonomies in a single .btxm file")
    if not taxonomies[0].get("id"):
        raise BtxmError("the taxonomy has no id")
    warnings: list[str] = []
    try:
        taxonomy = embedded_taxonomy(taxonomies[0], warnings)
    except TaxonomyFormatError as error:
        raise BtxmError(str(error)) from error
    return taxonomy, warnings


def write_btxm(taxonomy: Taxonomy) -> bytes:
    """``ExtendedTaxonomyXmlExporter.writeExtendedTaxonomy``."""
    out = XmlOut()
    out.start_document()
    out.start(_ROOT)
    out.attribute("xmlns", NAMESPACE)
    out.attribute("version", "1.0")
    write_taxonomy(out, taxonomy)
    out.end(_ROOT)
    return out.getvalue().encode("utf-8")
