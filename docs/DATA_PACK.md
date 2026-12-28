# Data packs

A data pack is one read-only SQLite file holding everything Pipit needs about the world's birds for one taxonomy release: the eBird/Clements base taxonomy, the AviList view over it, regional checklists, localized names, mappings that upgrade older sightings, predefined locations and map outlines. Your own sightings never go in a pack.

The code that reads, finds and builds packs is the `pipit-taxonomy` distribution in `taxonomy/`
(the `pipit_taxonomy` package), which does not depend on Pipit, so other apps can read the same
pack the same way ([ADR 0001](adr/0001-taxonomy-code-is-a-distribution-of-its-own.md)). The
pack format is defined in `taxonomy/src/pipit_taxonomy/datapack/schema.py`. `PACK_FORMAT` is bumped whenever a table changes, and a pack of another format is refused with both formats in the error: "pipit-pack-2026.3.sqlite is format 4; the installed pipit-taxonomy reads format 5". The message names no app, since every app that reads the pack shows it. What those apps may rely on in the code is in [TAXONOMY_INTERFACE.md](TAXONOMY_INTERFACE.md); its number is separate, and a change of format alone doesn't raise it.

## With no pack

Pipit stops at the Pack screen when it finds no pack it can use (#87). The screen gives the reason if a pack was found but can't be used: another format, a `--pack` file that isn't there, or a chosen file that isn't a pack. It also lists the folders searched and gives the commands to build one, with a copy button. **Choose a pack file…** copies a pack into `~/.local/share/pipit/packs` as `pipit-pack-<id>.sqlite` (`pipit_taxonomy.datapack.locate.install_pack`), replacing one with the same id, so Wingbeat finds it too. **Look again** searches again. When a pack turns up, the list asked for at startup opens.

## Building a pack

Phase 1 converts the data Scythebill already prepares each year:

```bash
.venv/bin/pipit-build-pack --scythebill ~/Projects/scythebill-birdlist --out datapacks
```

This takes about 25 seconds and writes `datapacks/pipit-pack-2026.1.sqlite`, about 135 MB. When Scythebill's data changes within a year, add `--revision`: 2026.2 (`--revision 2`) is the first with eBird's late-2026 places, which upgrade the lists opened with it (see [LISTS.md](LISTS.md)), 2026.3 (`--revision 3`) the first in pack format 4, and 2026.4 (`--revision 4`) the first in pack format 5, which adds the tables for looking up coordinates. It needs shapely for the map boundaries: install the taxonomy code with `pip install -e './taxonomy[packbuild]'`. The app itself doesn't need it. The `datapacks/` folder is git-ignored. Packs are built locally and are not redistributed; see "Licensing" below.

- **Safe to interrupt.** The pack is written to a `.building` file in one transaction, vacuumed, checked with SQLite's integrity check, and only then renamed into location.
- **Deterministic.** The same sources give a byte-identical file. The pack records a hash of every source file, plus the Scythebill commit, instead of a build time.
- **Validated on every build.** The build prints a report. To validate an existing pack:

```bash
.venv/bin/pipit-build-pack --validate datapacks/pipit-pack-2026.1.sqlite   # against the sources
.venv/bin/pipit-build-pack --validate datapacks/pipit-pack-2026.1.sqlite --no-sources
```

## What the validator checks

- SQLite integrity and foreign keys.
- Each taxonomy's tree order (every taxon sits inside its parent's range).
- Every AviList mapping points at an existing Clements taxon.
- The stored Clements→AviList resolutions equal a fresh recomputation.
- Every checklist entry is a known species of its taxonomy.
- Every upgrade mapping points at an existing current taxon.
- Every map outline is a MultiPolygon, there are map regions to draw, and none of the map code tables is empty.
- Against the sources: taxon counts per rank equal the element counts in the XML.
- Against the sources: the 573 per-region checklists agree exactly with Scythebill's `.transpose` files, in both taxonomies.

Two warnings are expected for the 2026 data:

- **12 Clements species have no AviList counterpart.** They are extinct forms AviList does not list. Scythebill gives the same answer.
- **One checklist status was read as native.** `MY-PEN.csv` spells a native status out as "native". Scythebill reads any status text it doesn't know as native, so Pipit stores it the same way and records it in the pack metadata.

## What is in a pack

| Table | Contents |
|---|---|
| `taxonomies`, `taxa`, `alternate_names`, `taxonomy_credits` | The Clements and AviList trees, with every field from the XML. |
| `mappings` | AviList's `<map>`, `<spmap>` and `<sspmap>` definitions, in Clements IDs. |
| `resolutions` | Precomputed AviList counterpart of every Clements taxon. |
| `names` | 71 localized name sets keyed by Clements ID. AviList names are derived from them at runtime (`pipit_taxonomy/taxa/avilist_names.py`). |
| `checklists` | 573 regions for each taxonomy. An empty status means native. |
| `upgrade_mappings`, `upgrade_warnings`, `upgrade_subspecies_mappings` | Old→current IDs for every older Clements release Scythebill supports, from 6.5 to 2025. |
| `location_rows`, `display_names` | Scythebill's predefined-location CSVs and display names, as on disk, and its importers' tables (`location-aliases.csv`, `imported-countries-{de,fr,nl}.csv`, `ebird-checklist-headers.csv`), and the splits-and-lumps tables (`report-<version>.csv`, from Scythebill's app resources). Interpreting them is part of M2 (`.bsxm` import), M6 (imports) and M7 (splits and lumps). |
| `map_features` | Natural Earth countries, states and US counties as WKB, as Scythebill bundles them. |
| `map_codes`, `map_islands` | Since format 5: Scythebill's corrections of those layers' codes to eBird's (`StateCodeMappings`), the countries whose states are eBird's (`MapData`), and the far-offshore islands eBird has apart from their state. For looking up coordinates; see below. |
| `map_regions` | What the maps draw: Scythebill's `MapBoundaries` over those layers. Every country, each country's states, England, Scotland, Wales and Northern Ireland, and each US state's counties, with their eBird codes and extents. Since format 4, also each one's extent in degrees and a point inside it, which place locations that have no coordinates (see "Inferred trips" in [BROWSING.md](BROWSING.md)). |
| `map_outlines` | Each region's outline for drawing, at four zoom levels: clipped to the latitudes the map shows, projected (Mercator), simplified, and packed as float32 (`pipit/maps/outlines.py`). About 12 MB. |

Sightings are always stored with Clements IDs. AviList is a view: `pipit_taxonomy/taxa/mapped.py` maps between the two, and so does the `resolutions` table.

## The country and state at coordinates

`CodeLookup.code_at` (`pipit_taxonomy/maps/lookup.py`) gives the eBird code of the country or state at a latitude and longitude, as Scythebill's `MapData.getISOCode` does, or none. It needs no network and no geometry library.

- **At sea**, it's the nearest country or state within 3.3 degrees (about 200 nautical miles). The sea nearest a far-offshore island (Easter Island, Juan Fernández, Prince Edward and Marion, Socotra) belongs to the island.
- **Lakes** cut out of the drawn states, such as the Great Lakes, belong to their state.
- **Some countries have no states here**, because Natural Earth's aren't eBird's (Denmark). They give the country alone.
- **Places with no country** (Guantanamo Bay, the Spratly Islands) give none.

The shapes load at the first lookup, not with the pack. Use the lookup on the pack's own thread.

## Matching Scythebill exactly

The search rules (`pipit_taxonomy/search/`), the AviList mapping (`taxa/mapped.py`) and the AviList names (`taxa/avilist_names.py`) are ports of Scythebill's code. They are checked against Scythebill itself:

- `tools/oracle/run.sh` builds Scythebill's model module from a scratch copy of the checkout. Neither the checkout nor `~/.m2` is touched, and the copy leaves out `.git` and any `.bsxm`.
- It then runs `tools/oracle/Oracle.java` over a corpus of 671 queries and every taxon, and stores the answers in `tests/fixtures/oracle` as counts and hashes of taxon IDs. No names are stored.
- `taxonomy/tests/search/test_against_scythebill.py` requires an exact match. On the 2026 data that covers:

| Check | Compared |
|---|---|
| Search results | 5,368 |
| Clements→AviList resolutions | 35,733 |
| AviList→Clements mappings and disabled flags | 33,769 |
| Derived AviList names (de, fr, en_GB, ja) | 34,090 |

None differ.

The map regions are checked against Scythebill's `MapBoundaries` (`tools/oracle/MapOracle.java`, `taxonomy/tests/packbuild/test_map_boundaries_against_scythebill.py`). All 266 countries, 3,644 states, 4 UK countries and 3,143 US counties have the same codes, names, parents and order. Their shapes match too: the same polygon count and extent, the same area to a millionth, and the same point inside. Scythebill computes them with JTS, and Pipit with GEOS, JTS's C++ port, which uses the same overlay algorithm. Scythebill's code tables (`StateCodeMappings.java`: 1,111 renamed codes, 32 promoted regions, and so on) are read from its source when the pack is built. That includes `COUNTRIES_WITH_UNMAPPED_STATES`: Denmark has no state shapes, because Natural Earth has only the five regions eBird used before late 2026.

The coordinate lookup is checked against Scythebill's `MapData.getISOCode` (`tools/oracle/LookupOracle.java`, `taxonomy/tests/maps/test_lookup_against_scythebill.py`): 13,314 points, among them one in every Natural Earth state and country, borders and coasts, the sea, lakes and the islands, all give the same code.

Search speed is tested too. A keystroke searches all four indexes (common, alternate common, scientific, alternate scientific), and the 95th percentile must stay under 10 ms. It is well under 1 ms for typical queries and about 3 ms for a single letter.

## The yearly update

1. Update the Scythebill checkout to the release with the new taxonomy.
2. Build and validate a pack. If the year is unchanged, use `--revision 2` or higher.
3. Run `tools/oracle/run.sh` to regenerate the oracle fixtures, then run `scripts/ci.sh`.
4. The pack carries the new upgrade mappings. Applying them to your list is milestone M8.

An independent pipeline from the raw Clements and AviList releases is planned for later; this pack format is what it will produce.

## Licensing

- Clements/eBird data comes from the Cornell Lab of Ornithology. Its terms require attribution and limit redistribution.
- AviList is CC BY 4.0.
- Natural Earth is public domain.
- The regional checklists, mappings and names were prepared by Scythebill (Apache 2.0).

Each pack lists these in `pack_meta.attributions`. Check the terms before publishing a pack or bundling one in a package.
