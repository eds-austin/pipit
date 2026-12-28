# What other apps may use of the taxonomy code

`pipit-taxonomy` (the `pipit_taxonomy` package, in `taxonomy/`) is shared with other apps that read the data pack, such as Wingbeat ([ADR 0001](adr/0001-taxonomy-code-is-a-distribution-of-its-own.md)). Another app is built separately from Pipit, so a newer `pipit-taxonomy` can end up under an older build of it. This guide lists the calls and fields such an app may rely on. Everything else in the package can change without notice.

```python
import pipit_taxonomy
from pipit_taxonomy.datapack.locate import find_pack
from pipit_taxonomy.datapack.pack import DataPack, PackError, PackFormatError

if pipit_taxonomy.INTERFACE_VERSION != 1:
    ...  # stop: this build was written for interface 1

try:
    with DataPack(find_pack()) as pack:
        base, avilist = pack.load_base_and_avilist()
except PackFormatError as error:
    print(error, error.pack_format, error.reads_format)  # add the app's own advice
except PackError as error:
    print(error)
```

## Its version

`pipit_taxonomy.INTERFACE_VERSION` is 1.

- **It goes up** when something listed here is removed, renamed, or means something else.
- **It stays** when calls and fields are added, here or anywhere else in the package.
- **The package's own version** (`0.1.0.dev0`) is not the signal. It follows Pipit's releases, so it changes whether or not anything broke.
- **The pack's format** (`PACK_FORMAT`) is a separate number. A change of format alone doesn't raise the interface version: an app handles it when it opens a pack (see [A pack in another format](#a-pack-in-another-format)).

An app works with exactly one number, and checks it in two places:

- **In the app**, by comparing `pipit_taxonomy.INTERFACE_VERSION` with the number it was written for before it uses anything else. A package from before this guide has no such name.
- **In its RPM**, by requiring `pipit-taxonomy(interface) = 1`, which the `pipit-taxonomy` RPM provides (see [PACKAGING.md](PACKAGING.md)). `dnf` then refuses to put a breaking update of Pipit under an older build of the app.

`taxonomy/tests/test_interface.py` pins every name below, and checks that this guide lists each one. To add to the list, add the name to the test and to this guide. If a change makes the test fail, keep the old name working beside the new one. If that can't be done, raise the version and tell Eric that Wingbeat is affected.

The test pins names, parameters and fields. What a call means is pinned by the tests of each module (see [TESTING.md](TESTING.md)), and a change of meaning raises the version just as a rename does.

## Finding and opening a pack

`pipit_taxonomy.datapack.locate` is where packs are kept and which one is used, the same for every app:

| Call | What it gives |
|---|---|
| `user_packs_dir()` | The user's packs folder, `~/.local/share/pipit/packs` |
| `system_packs_dirs()` | Where an installed package puts packs, such as `/usr/share/pipit/packs` |
| `search_dirs()` | Every folder searched, in order: the user's, the system's, then `./datapacks` |
| `find_pack()` | The pack to use: the path given, else the newest version found. `PackError` if there is none |
| `install_pack()` | Copies a pack file into the user's folder under the name that is looked for, and gives the new path. `PackError`, and nothing copied, if it isn't a pack the package reads |
| `pack_version()` | A pack file's version from its name: `pipit-pack-2026.1.sqlite` is `(2026, 1)` |

`pipit_taxonomy.datapack.pack` opens one, read-only:

| Name | What it gives |
|---|---|
| `DataPack` | A read-only connection to one pack file. Open one per thread |
| `DataPack.__init__` | Opens the file at a path. `PackError` if it isn't a pack, is damaged, or is in another format |
| `DataPack.close`, `DataPack.__enter__`, `DataPack.__exit__` | Closing it, by hand or with `with` |
| `DataPack.path` | The file |
| `DataPack.meta` | The pack's metadata as text. The keys covered are `format`, `pack_id` and `base_taxonomy` |
| `DataPack.pack_id` | The pack's version, such as `2026.1` |
| `DataPack.base_taxonomy_id` | The eBird/Clements taxonomy it holds, such as `clements2026` |
| `DataPack.load_taxonomy` | One taxonomy by id. A mapped one needs its base, already loaded |
| `DataPack.load_base_and_avilist` | The eBird/Clements taxonomy and the AviList view over it |
| `DataPack.base_taxon_ids` | Every taxon id in the base taxonomy, without loading it |
| `DataPack.names`, `DataPack.locales` | Common names in another language by base taxon id, and the languages there are |
| `DataPack.upgrade_taxonomies` | The older taxonomies the pack can upgrade from |
| `DataPack.iter_upgrade_mappings`, `DataPack.upgrade_warnings`, `DataPack.iter_upgrade_subspecies` | The upgrade's rows, as `TaxonomyMapping.from_rows` takes them |
| `PackError` | Why a pack can't be found, opened or copied. A `ValueError`, with a message fit to show the user |
| `PackFormatError` | A `PackError`: the pack is in another format |
| `PackFormatError.pack_format`, `PackFormatError.reads_format` | The pack's format, and the one the installed package reads |

`pipit_taxonomy.datapack.schema` has `APPLICATION_ID`, the number that marks an SQLite file as a data pack, and `PACK_FORMAT`, whose value isn't covered.

Not covered: the pack's tables and `DataPack.connection`, which change with the format; and the checklists, locations, split reports and maps a pack also holds.

### A pack in another format

Opening a pack whose format isn't the one the package reads raises `PackFormatError`. Its message gives both formats and names no app: "pipit-pack-2026.3.sqlite is format 4; the installed pipit-taxonomy reads format 5". Each app adds its own advice, from `pack_format` and `reads_format`. `pack_format` is `None` for a pack with no format number.

## Taxa

`pipit_taxonomy.taxa.model` is a taxonomy as a tree:

| Name | What it gives |
|---|---|
| `Taxonomy` | One taxonomy, loaded from a pack |
| `Taxonomy.id`, `Taxonomy.name` | Such as `clements2026` and its title |
| `Taxonomy.root` | The taxon at the top of the tree |
| `Taxonomy.account_url_format`, `Taxonomy.account_link_title`, `Taxonomy.additional_credits` | The link to a species account, and the credits to show |
| `Taxonomy.get`, `Taxonomy.__getitem__`, `Taxonomy.__contains__` | A taxon by id: `None` or `KeyError` when there is none, and whether there is one |
| `Taxonomy.__len__`, `Taxonomy.count` | How many taxa, in all and of one rank |
| `Taxonomy.walk` | Every taxon, in taxonomic order |
| `Taxon` | One taxon |
| `Taxon.id`, `Taxon.type`, `Taxon.name` | Its id, its rank, and its scientific name at that rank (a species' is its epithet) |
| `Taxon.parent`, `Taxon.children`, `Taxon.taxonomy` | Where it is in the tree |
| `Taxon.common_name`, `Taxon.alternate_common_names`, `Taxon.alternate_names` | Its English name, and other common and scientific names it is found by |
| `Taxon.account_id`, `Taxon.concept_id` | Its eBird species code and Avibase concept id |
| `Taxon.status` | Its IUCN status, one of `IUCN_STATUSES` |
| `Taxon.range`, `Taxon.taxonomic_info`, `Taxon.miscellaneous` | The taxonomy's notes on it |
| `Taxon.disabled` | Whether a mapped taxonomy leaves it out |
| `TaxonType` | The ranks, from `SUBSPECIES` up to `PHYLUM`. Their order is covered, so ranks can be compared |
| `TaxonType.is_species_like` | Whether a rank is a species, group or subspecies |
| `full_name()` | A taxon's whole scientific name, such as "Larus argentatus" |
| `walk()`, `visit()` | A taxon and everything under it |
| `parent_of_type()`, `parent_of_type_or_none()`, `parent_of_at_least_type()`, `first_child_of_type()` | The taxon at a rank, above or below. `parent_of_at_least_type()` and `first_child_of_type()` can give the taxon itself |

`pipit_taxonomy.taxa.sighting_taxon` is what was identified, which can be more than one taxon:

| Name | What it gives |
|---|---|
| `SightingTaxonType` | The four kinds: single, sp., hybrid, and single with a secondary subspecies. Their values are what a row stores |
| `SightingTaxon` | A kind, its taxon ids and a subspecies name, with no taxonomy loaded |
| `SightingTaxon.single`, `SightingTaxon.with_secondary_subspecies`, `SightingTaxon.sp`, `SightingTaxon.hybrid`, `SightingTaxon.possibly_sp` | Making one of each kind |
| `SightingTaxon.id`, `SightingTaxon.is_multiple` | A single one's id, and whether it has several |
| `SightingTaxon.resolve_internal` | Its taxa in a loaded taxonomy, as a `Resolved` |
| `Resolved` | A sighting taxon with its taxa found |
| `Resolved.of`, `Resolved.sp` | Making one from taxa |
| `Resolved.taxon`, `Resolved.sighting_taxon` | A single one's taxon, and back to ids |
| `Resolved.smallest_type`, `Resolved.largest_type` | The lowest and highest rank among its taxa |
| `Resolved.parent`, `Resolved.parent_of_at_least_type`, `Resolved.resolve_parent_of_type` | The same identification one rank up, or at a rank |

`pipit_taxonomy.taxa.mapped` is AviList as a view over the base taxonomy:

| Name | What it gives |
|---|---|
| `MappedTaxonomy` | A `Taxonomy` whose taxa map onto a base taxonomy's |
| `MappedTaxonomy.base` | The base taxonomy |
| `MappedTaxonomy.mapping`, `MappedTaxonomy.exact_mapping`, `MappedTaxonomy.exact_mappings` | What a mapped taxon is in the base taxonomy |
| `MappedTaxonomy.mapping_of` | The same, for a sighting taxon |
| `MappedTaxonomy.exact_mapping_from_base`, `MappedTaxonomy.resolve_into` | What a base taxon, or a sighting taxon in base ids, is in the mapped taxonomy |

`pipit_taxonomy.taxa.taxon_rows` is how a sighting taxon is stored, so two apps' records compare directly:

| Name | What it gives |
|---|---|
| `TaxonRow` | The stored columns: kind, taxon id, subspecies, and the parts of a sp. or hybrid |
| `encode()`, `decode()` | A sighting taxon to its columns and back. `ValueError` if they make no sense |
| `joined()`, `joined_row()`, `split()` | The same with the ids as one text, joined by commas |

Not covered there: `taxon_columns` and `part_rows`, which are written for Pipit's own tables.

`pipit_taxonomy.taxa.avilist_names` gives AviList's names in another language: `mapped_names()`, from the base taxonomy's names, and `OWN_NAME_LOCALES`, the languages AviList has names of its own for.

Not covered in `taxa`: reading taxonomy files (`xml_reader`), downloading them (`downloads`), `shipped_regions`, and building a taxonomy (`Taxonomy.add`, `MappedTaxonomy.set_mappings`).

## Search

`pipit_taxonomy.search.taxon_index` finds taxa by what is typed, as Scythebill does:

| Name | What it gives |
|---|---|
| `TaxonIndex` | The searchable names of one taxonomy |
| `TaxonIndex.__init__` | Builds the indexes of a loaded taxonomy, which takes a moment |
| `TaxonIndex.find` | The entries one kind of name matches, in the index's order |
| `TaxonIndex.entry_count` | How many names of one kind there are |
| `IndexKind` | The four kinds of name: common, alternate common, scientific, alternate scientific |
| `Entry` | A match: the taxon's id and the name that matched |

What is covered is which entries a query finds. Ranking them is the caller's: Pipit's ranking is in `pipit.entry`, not in this package. Not covered: the engine under it (`indexer`, `normalize`, `word_separator`).

## The taxonomy upgrade

`pipit_taxonomy.upgrade.mapping` says what a taxon recorded in an older eBird/Clements taxonomy becomes in the pack's. Applying that to stored records is each app's own.

| Name | What it gives |
|---|---|
| `TaxonUpgrade` | The upgrade from one older taxonomy, with the pack's taxonomies |
| `TaxonUpgrade.from_pack` | The upgrade from an older taxonomy, or `None` if the pack has no mapping from it |
| `TaxonUpgrade.previous_taxonomy_id` | The older taxonomy |
| `TaxonUpgrade.sighting_taxon` | What a recorded taxon becomes: an `Upgraded` or an `Unsettled` |
| `TaxonUpgrade.checklist_taxon` | The same for a checklist's entry: a single taxon that became a sp. is narrowed to the species on the checklist given |
| `Outcome` | `Upgraded` or `Unsettled` |
| `Upgraded` | The new taxon, with what the user should check and what became a sp. |
| `Unsettled` | A taxon that couldn't be settled, which keeps its old value |
| `Unsettled.message` | The reason and the id or taxon at fault, as text |
| `UnsettledReason` | No mapping, or a mapping that makes no sense |
| `TaxonomyMapping` | The mapping from one older taxonomy |
| `TaxonomyMapping.from_pack`, `TaxonomyMapping.from_rows` | Reading it from a pack, or from rows |
| `taxonomy_label()` | An id as a title: `clements2022` is "eBird/Clements 2022" |

## Building a pack

`pipit-build-pack` builds a pack from a Scythebill checkout (see [DATA_PACK.md](DATA_PACK.md)). Other apps print its commands for their users, so its name and options are covered. It is `main()` in `pipit_taxonomy.packbuild.cli`.

| Option | What it does |
|---|---|
| `--scythebill` | The Scythebill checkout to build from |
| `--out` | The folder the pack is written to |
| `--revision` | The pack's revision within the year: 2 builds `2026.2` |
| `--validate` | Checks a pack that is already built, and builds nothing |
| `--no-sources` | With `--validate`, checks the pack without the checkout |

It ends with 0 for a pack that passes, 1 for one that doesn't, and 2 when the checkout can't be read. Not covered: the rest of `pipit_taxonomy.packbuild`, and what the command prints.

## Not covered at all

`pipit_taxonomy.maps` (the projection, outlines and coordinate lookup), and anything not named above.
