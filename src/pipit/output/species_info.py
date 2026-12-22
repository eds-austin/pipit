"""A species' description, as Scythebill's species info pop-up shows it: a port of
``SpeciesInfoDescriber.toHtmlAndPlainText`` for one species (the lifers map's list, which
passes no checklist and no supplement), written as the same HTML and plain text.

What it gives, in order: the species' names (common first, or scientific, by the names
preference), its IUCN status unless Least Concern, its names in the other built-in taxonomy
where they differ (AviList for Clements, Clements/eBird for AviList), its family (when the
list shows no family headings), its alternate English names, its eBird and Avibase links,
its range (cut short at a word, unless expanded), its groups or subspecies with their
ranges, and Scythebill's taxonomy notes.

The plain text is ``TeeToPlainTextResponseWriter``'s: a line per ``<br>``, a blank line after
each paragraph, a list's items indented two spaces per level after a tab, and a link's
address after its text.

With a checklist (the checklist status report's), its status for the species goes right
under the names, as Scythebill writes it: raw, so its tags are in the plain text too.

Not ported: sp. and hybrid cards, a group's or subspecies' own block (the lifers list and the
checklist status report describe only species), a containing place's checklist and local
rarities (the Enter screen's).

With ``range_map`` (the species has transposed checklist data: ``has_range_map``), "Range:"
links to the species' range map (``SHOW_MAP_URL`` and the species' ID), and is written even
when the species has no range text, as Scythebill writes it.
"""

from __future__ import annotations

from dataclasses import dataclass

from pipit.output.html_writer import HtmlWriter
from pipit.output.names import (
    common_name,
    compound_name,
    join_from_end,
    resolved_common_name,
    resolved_full_name,
    taxon_status,
)
from pipit.query.checklists import Checklist
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType, full_name
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

#: Ranges longer than this are cut short, until expanded.
COLLAPSED_RANGE_LENGTH = 200
_GROUP_INDENT_PIXELS = 14
#: Longer names get spaces around their slashes, so they can wrap.
_BREAKABLE_SLASH_LENGTH = 40
_NAME_JOINER = "/"
_STATUS_TEXT = {"LC": "Least Concern", "NE": "Not Evaluated", "DD": "Data Deficient",
                "NT": "Near Threatened", "VU": "Vulnerable", "EN": "Endangered",
                "CR": "Critically Endangered", "EW": "Extinct in the Wild", "EX": "Extinct",
                "IN": "Feral form", "DO": "Domestic form", "UN": "Undescribed"}  # fmt: skip
_SCIENTIFIC_FIRST = ("SCIENTIFIC_FIRST", "SCIENTIFIC_ONLY")


@dataclass(frozen=True, slots=True)
class Display:
    """How a description is shown (``Display`` with its ``Palette``): colors are "#rrggbb"."""

    muted: str = "#8b97a6"
    link: str = "#4c9aff"
    range_expanded: bool = False
    range_toggle: bool = True
    collapsed_length: int = COLLAPSED_RANGE_LENGTH


#: The link that toggles a long range ("more" and "less").
TOGGLE_RANGE_URL = "http://scythebill.range/"
#: The link that shows the species' range map ("Range:"), followed by the species' ID.
SHOW_MAP_URL = "http://scythebill.map/"


@dataclass(frozen=True, slots=True)
class Description:
    html: str
    #: Everything, the range in full, with links' addresses (for copying)
    plain_text: str


class _Writer:
    """HTML (``HtmlResponseWriter``) and its plain text (``TeeToPlainTextResponseWriter``)."""

    def __init__(self) -> None:
        self.html = HtmlWriter(indent=False)
        self._plain: list[str] = []
        self._lists = 0
        self._indent = ""
        self._last_started = ""
        self._links: list[str] = []

    @property
    def plain_text(self) -> str:
        return "".join(self._plain)

    def _new_line(self) -> None:
        self._plain.append("\n" + self._indent)

    def start(self, name: str) -> None:
        self.html.start(name)
        self._last_started = name
        if name == "br":
            self._new_line()
        elif name == "ul":
            self._lists += 1
            self._indent = "  " * self._lists
            self._new_line()
        elif name == "li":
            self._plain.append("\t")

    def attribute(self, name: str, value: str) -> None:
        self.html.attribute(name, value)
        if name == "href" and self._last_started == "a":
            self._links.append(value)

    def end(self, name: str) -> None:
        self.html.end(name)
        if name == "a" and self._links:
            self._plain.append(f" ({self._links.pop()})")
        elif name == "p":
            self._plain.append("\n\n")
        elif name == "ul":
            self._plain.append("\n")
            self._lists -= 1
            self._indent = "  " * self._lists
        elif name == "li":
            self._new_line()

    def text(self, text: str) -> None:
        self.html.write_text(text)
        self._plain.append(text)

    def raw(self, html: str) -> None:
        """``writeRawText``: unescaped, and as is into the plain text too (tags and all)."""
        self.html.raw(html)
        self._plain.append(html)

    def br(self) -> None:
        self.start("br")
        self.end("br")

    def muted(self, display: Display) -> None:
        self.start("span")
        self.attribute("style", f"color: {display.muted};")

    def link(self, href: str, display: Display) -> None:
        self.start("a")
        self.attribute("href", href)
        self.attribute("style", f"color: {display.link};")


class _Lines:
    """``Lines``: a run of header lines, each after a line break, or (after a local status)
    in a paragraph of their own, opened by the first."""

    def __init__(self, in_new_paragraph: bool) -> None:
        self._in_new_paragraph = in_new_paragraph
        self._started = not in_new_paragraph

    def start_line(self, writer: _Writer) -> None:
        if self._started:
            writer.br()
        elif self._in_new_paragraph:
            writer.start("p")
        self._started = True

    def finish(self, writer: _Writer) -> None:
        if self._in_new_paragraph and self._started:
            writer.end("p")


@dataclass(frozen=True, slots=True)
class LocalChecklist:
    """The checklist a species is described against (``setChecklist``), and its location's
    name as shown (``LocationNames.name``)."""

    checklist: Checklist
    name: str


#: ``Messages`` formats of the local statuses (the place's name escaped into ``{}``).
_LOCAL_STATUS_FORMATS = {
    "ENDEMIC": "<b>Endemic</b> to {}",
    "ESCAPED": "An escapee, <b>not yet introduced</b>, in {}",
    "INTRODUCED": "An <b>introduced</b> species in {}",
    "PROVISIONALLY_INTRODUCED": "A <b>provisionally introduced</b> species in {}",
    "EXTINCT": "A species <b>extinct</b> in {}",
    "RARITY": "A <b>rarity</b>, not typically found in {}",
    # Scythebill's properties line runs on with no space after the comma
    "RARITY_FROM_INTRODUCED": ("A <b>rarity</b>, derived from <b>introduced</b> populations,"
                               "and not typically found in {}"),
}  # fmt: skip


def html_escape(text: str) -> str:
    """``HtmlResponseWriter.htmlEscape`` (Guava's ``htmlEscaper``)."""
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))  # fmt: skip


def local_status_html(species: Taxon, local: LocalChecklist) -> str:
    """``localStatusHtml`` for a species (no containing checklist, no local rarities): where
    it's endemic, that it's not on the checklist (not for a domestic form), or its status there
    unless native; "" when there's nothing to say."""
    status = local.checklist.status(SightingTaxon.single(species.id))
    name = html_escape(local.name)
    if status is None:
        if taxon_status(species) == "DO":
            return ""
        return f"<p><b>Not on the {name} checklist</b></p>"
    if status == "NATIVE":
        return ""
    return f"<p>{_LOCAL_STATUS_FORMATS[status].format(name)}</p>"


@dataclass(frozen=True, slots=True)
class SpeciesDescriber:
    """``SpeciesInfoDescriber``: ``clements`` and ``avilist`` name a species in the other."""

    clements: Taxonomy
    avilist: MappedTaxonomy
    names_order: str = "COMMON_FIRST"

    def describe(self, species: Taxon, *, include_family: bool, display: Display = Display(),
                 local: LocalChecklist | None = None,
                 range_map: bool = False) -> Description:  # fmt: skip
        """``toHtmlAndPlainText`` for ``species``: the HTML as ``display`` shows it, and the
        plain text of everything (the range in full, without "more"). ``local``: the
        checklist it's described against (the checklist status report's location's), whose
        status for it goes under its names. ``range_map``: "Range:" links to its range map."""
        shown = _Writer()
        self._write(species, include_family, display, shown, local=local, range_map=range_map)
        full = _Writer()
        everything = Display(display.muted, display.link, range_expanded=True,
                             range_toggle=False,
                             collapsed_length=display.collapsed_length)  # fmt: skip
        self._write(species, include_family, everything, full, local=local,
                    range_map=range_map)  # fmt: skip
        return Description(shown.html.text(), full.plain_text)

    def _write(self, species: Taxon, include_family: bool, display: Display,
               writer: _Writer, *, local: LocalChecklist | None,
               range_map: bool) -> None:  # fmt: skip
        self._main_names(species, writer)
        # The local status right under the names (``writeHtml``), raw
        status_html = "" if local is None else local_status_html(species, local)
        writer.raw(status_html)
        lines = _Lines(in_new_paragraph=status_html != "")
        self._header_names(species, include_family, display, lines, writer)
        if account_url(species) is not None or avibase_url(species) is not None:
            lines.start_line(writer)
            _links(species, display, writer)
        lines.finish(writer)
        _range(species, display, writer, range_map)
        self._children(species, display, writer)
        if species.taxonomic_info is not None:
            writer.start("p")
            writer.start("b")
            writer.text("Taxonomy:")
            writer.end("b")
            writer.text(" ")
            writer.text(species.taxonomic_info)
            writer.end("p")

    # ------------------------------------------------------------ the header

    def _main_names(self, species: Taxon, writer: _Writer) -> None:
        """``writeMainNames``: the names, and the IUCN status unless Least Concern."""
        common = common_name(species)
        scientific = full_name(species)
        scientific_first = self.names_order in _SCIENTIFIC_FIRST
        primary, secondary = (scientific, common) if scientific_first else (common, scientific)
        writer.start("span")
        writer.attribute("style", "font-size: 1.3em; font-weight: bold;")
        writer.text(_breakable_slashes(primary))
        writer.end("span")
        writer.br()
        writer.start("i")
        writer.text(_breakable_slashes(secondary))
        writer.end("i")
        status = taxon_status(species)
        if status != "LC":
            writer.br()
            writer.start("b")
            writer.text(_STATUS_TEXT[status])
            writer.end("b")

    def _header_names(self, species: Taxon, include_family: bool, display: Display,
                      lines: _Lines, writer: _Writer) -> None:  # fmt: skip
        """``writeOtherNames``: the other taxonomy's names, the family, alternate names."""
        self._other_taxonomy_names(species, common_name(species), full_name(species), display,
                                   lines=lines, writer=writer)  # fmt: skip
        if include_family:
            family = _parent_of_type_or_none(species, TaxonType.FAMILY)
            if family is not None:
                lines.start_line(writer)
                writer.start("b")
                writer.text("Family:")
                writer.end("b")
                writer.text(" ")
                writer.text(self._family_name(family))
        _alternate_names(species, display, lines, writer)

    def _family_name(self, family: Taxon) -> str:
        """``familyDisplayName``: "Common (Scientific)", or the scientific name alone."""
        if family.common_name is not None and family.common_name != family.name:
            return compound_name(family, self.names_order)
        return family.name

    def _other_names(self, species: Taxon) -> tuple[str, str, str] | None:
        """``otherTaxonomyNames``: the other built-in taxonomy's name, and the species' common
        and scientific names there (None outside the built-in taxonomies, or with no match)."""
        sighting = SightingTaxon.single(species.id)
        if species.taxonomy is self.clements:
            resolved = self.avilist.resolve_into(sighting)
            if resolved is None:
                return None
            at_species = resolved.parent_of_at_least_type(TaxonType.SPECIES)
            other_common = resolved_common_name(at_species.resolve_internal(self.avilist))
            return "AviList", other_common, resolved_full_name(resolved)
        if species.taxonomy is self.avilist:
            mapped = self.avilist.mapping_of(sighting)
            if mapped is None:
                return None
            resolved = mapped.resolve_internal(self.clements)
            at_group = resolved.parent_of_at_least_type(TaxonType.GROUP)
            other_common = resolved_common_name(at_group.resolve_internal(self.clements))
            return "Clements/eBird", other_common, resolved_full_name(resolved)
        return None

    def _other_taxonomy_names(self, species: Taxon, common: str, scientific: str,
                              display: Display, *, lines: _Lines,
                              writer: _Writer) -> None:  # fmt: skip
        other = self._other_names(species)
        if other is None:
            return
        taxonomy_name, other_common, other_scientific = other
        # A species is its own species and group, so it's compared with its own name
        common_differs = other_common != common
        scientific_differs = other_scientific != scientific
        if not (common_differs or scientific_differs):
            return
        lines.start_line(writer)
        writer.muted(display)
        writer.text(taxonomy_name + ":")
        if common_differs:
            writer.text(" ")
            writer.text(_breakable_slashes(other_common))
        if scientific_differs:
            writer.text(" ")
            writer.start("i")
            writer.text(_breakable_slashes(other_scientific))
            writer.end("i")
        writer.end("span")

    # ------------------------------------------------------------ groups and subspecies

    def _children(self, species: Taxon, display: Display, writer: _Writer) -> None:
        """``writeChildTaxaList`` with nothing focused."""
        children = species.children
        if not children:
            return
        has_groups = any(child.type is TaxonType.GROUP for child in children)
        writer.start("p")
        writer.attribute("style", "margin-bottom: 0px;")
        writer.muted(display)
        writer.start("b")
        writer.text("Groups" if has_groups else "Subspecies")
        writer.end("b")
        writer.end("span")
        writer.end("p")
        _start_list(writer)
        for child in children:
            if child.type is TaxonType.GROUP:
                writer.start("li")
                self._child_text(child, writer)
                writer.end("li")
                if child.children:
                    _start_list(writer)
                    for subspecies in child.children:
                        writer.start("li")
                        self._child_text(subspecies, writer)
                        writer.end("li")
                    writer.end("ul")
            elif child.type is TaxonType.SUBSPECIES:
                writer.start("li")
                self._child_text(child, writer)
                writer.end("li")
        writer.end("ul")

    def _child_text(self, child: Taxon, writer: _Writer) -> None:
        """``writeChildTaxonName``, then its range."""
        common = child.common_name
        name = child.name
        if common is not None and _is_name_repeated(common, name):
            writer.start("b")
            writer.text(common)
            writer.end("b")
        elif self.names_order in _SCIENTIFIC_FIRST:
            writer.start("i")
            writer.text(name)
            writer.end("i")
            if common is not None:
                writer.text(" ")
                writer.start("b")
                writer.text(common)
                writer.end("b")
        else:
            if common is not None:
                writer.start("b")
                writer.text(common)
                writer.end("b")
                writer.text(" ")
            writer.start("i")
            writer.text(name)
            writer.end("i")
        if child.range is not None:
            writer.text(": ")
            writer.text(child.range)


def _start_list(writer: _Writer) -> None:
    writer.start("ul")
    writer.attribute("style", "margin-top: 0px; margin-bottom: 0px; margin-left: "
                     f"{_GROUP_INDENT_PIXELS}px; padding-left: 0px;")  # fmt: skip


def _is_name_repeated(common: str, name: str) -> bool:
    """``isNameRepeated``: the common name already ends with the scientific one."""
    bare = name[1:-1] if name.startswith("(") and name.endswith(")") else name
    return (common in (name, bare) or common.endswith(" " + name)
            or common.endswith("(" + bare + ")"))  # fmt: skip


def _alternate_names(species: Taxon, display: Display, lines: _Lines, writer: _Writer) -> None:
    """``writeAlternateNames``: the alternate English names (Pipit's names are English, so
    the common name is never among them)."""
    names = list(species.alternate_common_names)
    if not names:
        return
    lines.start_line(writer)
    writer.muted(display)
    writer.text("Alternate names:")
    writer.text(" ")
    writer.text(join_from_end(names, _NAME_JOINER))
    writer.end("span")


def account_url(species: Taxon) -> str | None:
    """``getTaxonAccountUrl``: the account format with the species' code."""
    url_format = species.taxonomy.account_url_format
    if species.account_id is None or url_format is None:
        return None
    return url_format.replace("{id}", species.account_id)


def avibase_url(species: Taxon) -> str | None:
    if species.concept_id is None:
        return None
    return f"https://avibase.bsc-eoc.org/species.jsp?avibaseid={species.concept_id}"


def birds_of_the_world_url(species: Taxon) -> str | None:
    """``birdsOfTheWorldUrl``: the Birds of the World account of an eBird/Clements species,
    or of the one an AviList species is or is part of (none when it's several); a group or
    subspecies has none."""
    if species.type is not TaxonType.SPECIES:
        return None
    if isinstance(species.taxonomy, MappedTaxonomy):
        mapping = species.taxonomy.mapping(species)
        if mapping is None:
            return None
        resolved = mapping.resolve_internal(species.taxonomy.base).resolve_parent_of_type(
            TaxonType.SPECIES
        )
        if resolved.type is not SightingTaxonType.SINGLE:
            return None
        species = resolved.taxa[0]
    account = account_url(species)
    if account is None or not account.startswith("https://ebird.org/species/"):
        return None
    return f"https://birdsoftheworld.org/bow/species/{species.account_id}"


def _links(species: Taxon, display: Display, writer: _Writer) -> None:
    """``writeLinksInline``: the account, BotW and Avibase links (on a line of their own,
    which the caller starts)."""
    account = account_url(species)
    avibase = avibase_url(species)
    if account is not None:
        writer.link(account, display)
        title = species.taxonomy.account_link_title
        writer.text("Taxon Page" if title is None else f"{title} Page")
        writer.end("a")
    birds_of_the_world = birds_of_the_world_url(species)
    if birds_of_the_world is not None:
        if account is not None:
            writer.text(" · ")
        writer.link(birds_of_the_world, display)
        writer.text("BotW")
        writer.end("a")
    if (account is not None or birds_of_the_world is not None) and avibase is not None:
        writer.text(" · ")
    if avibase is not None:
        writer.link(avibase, display)
        writer.text("Avibase")
        writer.end("a")


def species_range(species: Taxon) -> str | None:
    """``TaxonUtils.getRange``: the species' range, else its children's, joined by ";"."""
    if species.range is not None:
        return species.range
    ranges = [found for child in species.children if (found := species_range(child)) is not None]
    return ";".join(ranges) if ranges else None


def collapse_range(text: str, length: int = COLLAPSED_RANGE_LENGTH) -> str:
    """``collapseRange``: at most ``length`` characters, cut at a word, with an ellipsis."""
    if len(text) <= length:
        return text
    cut = length if text[length] == " " else text.rfind(" ", 0, length + 1)
    if cut <= 0:
        cut = length
    return text[:cut] + "…"


def _range(species: Taxon, display: Display, writer: _Writer, range_map: bool) -> None:
    """``writeRange``: muted, cut short when long and not expanded, with "more" or "less";
    "Range:" a link to the range map with ``range_map`` (then written even with no text)."""
    text = species_range(species)
    if text is None and not range_map:
        return
    writer.start("p")
    writer.muted(display)
    writer.start("b")
    if range_map:
        writer.link(SHOW_MAP_URL + species.id, display)
        writer.text("Range:")
        writer.end("a")
    else:
        writer.text("Range:")
    writer.end("b")
    writer.text(" ")
    if text is None:
        writer.end("span")
        writer.end("p")
        return
    too_long = len(text) > display.collapsed_length
    collapsed = too_long and not display.range_expanded
    writer.text(collapse_range(text, display.collapsed_length) if collapsed else text)
    if too_long and display.range_toggle:
        writer.text(" ")
        writer.link(TOGGLE_RANGE_URL, display)
        writer.text("less" if display.range_expanded else "more")
        writer.end("a")
    writer.end("span")
    writer.end("p")


def _breakable_slashes(name: str) -> str:
    return name if len(name) <= _BREAKABLE_SLASH_LENGTH else name.replace("/", " / ")


def _parent_of_type_or_none(taxon: Taxon, taxon_type: TaxonType) -> Taxon | None:
    current: Taxon | None = taxon
    while current is not None and current.type is not taxon_type:
        current = current.parent
    return current
