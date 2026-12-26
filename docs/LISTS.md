# Lists: storage, import, export, undo and backups

A Pipit list is one SQLite file (`<name>.pipit`) holding exactly what a Scythebill `.bsxm` holds. A list exports back to the same `.bsxm` Scythebill itself would write, byte for byte. The data pack (taxonomies, checklists) is separate and read-only; see [DATA_PACK.md](DATA_PACK.md).

## Command line

```bash
.venv/bin/pipit-list import List.bsxm ~/.local/share/pipit/lists/List.pipit
.venv/bin/pipit-list export List.pipit Copy.bsxm     # opens in Scythebill
.venv/bin/pipit-list check List.pipit                # every integrity check
.venv/bin/pipit-list backup List.pipit               # a snapshot now
.venv/bin/pipit-list undo List.pipit                 # and redo
.venv/bin/pipit-list restore List.pipit BACKUP.zip   # the current list is snapshotted first
```

`--pack` chooses a data pack; by default the newest in `~/.local/share/pipit/packs` or `./datapacks` is used. `--backups` changes the backup folder (default `~/.local/share/pipit/backups`).

## Exactly like Scythebill

The reader (`bsxm/reader.py`) and writer (`bsxm/writer.py`) are ports of Scythebill's parser and writer, including every normalization Scythebill applies when it opens a file:

- **Restored and renamed locations.** Missing locations become "RESTORED LOCATION" placeholders. Empty names become "(Unnamed)", and duplicate sibling names get " duplicate".
- **Dates.** Two-digit years are fixed.
- **Visits.** A visit missing a required field becomes "historical", and fields hidden by its protocol are dropped.
- **Trips.** A trip's end time replaces its start time; this is a Scythebill bug, kept for compatibility.
- **Numbers.** Areas and distances are 32-bit floats rounded to three decimals and printed with Java's `Float.toString`.

These are checked against Scythebill itself, using `tools/oracle/RoundTrip.java`, which runs Scythebill's own load, upgrades and save:

| File | Result |
|---|---|
| Your list (23,813 sightings) | identical to Scythebill's re-save, and a fixed point |
| Scythebill's `large_sample.bsxm` (30,000 sightings) | identical |
| `tests/fixtures/bsxm/edge_cases.bsxm` | identical, including Scythebill's second pass |
| Java float formatting and parsing | identical on 2,607 values |

The edge-case file covers trips, links and photos, observers, every protocol and fallback, odd numbers and coordinates, partial dates, restored and duplicate locations, sp., hybrid and subspecies forms, checklists, an embedded taxonomy with every checklist-code form, unknown elements, and Unicode.

Scythebill's own output is not always a fixed point. A latitude of `-0.0000000` reads back as `0.0000000`, and an area written as `0.0` is dropped on the next load. Pipit matches both passes.

## What import accepts

Pipit imports lists saved by current Scythebill (format 18.1.0 or later). It applies the one-time upgrades such files can still need, and records them as Scythebill does: `moveImageTripLinksToPhotos`, and `EBird2026States`, which a list last saved by the 2025 release needs (eBird's 2026 changes to states in South Korea, Moldova and Vietnam, and a few renames; `pipit.storage.ebird2026_states`, done on the stored list before the built-in locations are reassigned). The three for eBird's late-2026 places are done the same way; see "eBird's late-2026 places" below.

A list in an older eBird/Clements taxonomy (back to Clements 6.5) is upgraded to the data pack's (clements2026) as it's imported, as Scythebill does when it opens one. See "Taxonomy upgrades" below.

It refuses, with a message to open and save the file in Scythebill first:

- a file in a taxonomy the data pack has no mapping from;
- a file that still needs any other Scythebill upgrade;
- a file that uses a taxon this data pack doesn't have.

Everything Scythebill itself refuses is refused too: unknown taxa, malformed dates, duplicate IDs.

Import also runs Scythebill's on-load `ReassignNewBuiltInLocations` (after the stored list has been checked against the file): a location of yours that matches a newer built-in location under the same parent is replaced by the built-in one, so the list matches what Scythebill shows after opening the same file. The locations replaced are listed as warnings.

## Taxonomy upgrades

Each eBird/Clements release renames, splits and lumps species. Scythebill ships a mapping from
every older release straight to the current one, and the data pack carries the same tables
(`upgrade_mappings`, `upgrade_warnings`, `upgrade_subspecies_mappings`). The upgrade is a port
of Scythebill's `UpgradeTrackerImpl`. What each taxon becomes is the mapping core shared with
other apps (`pipit_taxonomy.upgrade.mapping`); applying it to a list is `pipit.upgrade.taxonomy`:

- **A sighting of one taxon** takes its mapping: the same taxon, a new ID, or, where the old
  species was split and the sighting can't say which part it was, a sp. of the parts.
- **A sp. or hybrid** has each part mapped and the result simplified (all of a species'
  subspecies become the species). If only one taxon is left, the sighting is of that taxon.
- **A sighting with a subspecies** (a subspecies name kept from AviList) uses the mapping's
  subspecies supplement when it has one. Otherwise the species is mapped, and the subspecies is
  looked for by name under it in AviList; if found, it becomes that subspecies' taxon.
  Otherwise the name is kept on the new species (or dropped, if the species became a sp.).
- **Custom checklists** map the same way, except that an entry that became a sp. is narrowed
  to the species on the location's nearest built-in checklist. Two entries that become the same
  taxon are one entry, with the later one's status.
- **Extended taxonomies** (mammals, say) aren't touched.

The upgrade notes the new taxa worth checking (none in the 2026 mappings) and the sightings
that became a sp., for the notice after the upgrade.

Checked against Scythebill's load, upgrade and save (`RoundTrip.java`), on lists generated by
`tools/oracle/make_upgrade_fixtures.py`: Clements 2025 (a sighting of every one of its 33,000
IDs), 2022 and 2015 (every ID that doesn't map to itself), each with sp., hybrids, subspecies,
custom checklists in Costa Rica, California and Indonesia, and mammal sightings. The 2025 list
is one the 2025 release would have saved: it also needs `EBird2026States`, and has the locations
that upgrade changes (Scythebill's own test cases: Korean recodes and renames, one clashing
with a sibling's name; Chisinau; Vietnamese provinces that swap codes, are absorbed, or collide
with a location of the user's). All three export byte for byte as Scythebill saves them, with the
same notes. Importing the 2025 list takes 2.9 s.

### After the upgrade: the notice and Resolve splits

Scythebill follows an upgrade with three steps, and Pipit does the same
(`pipit.upgrade.resolution`, `UpgradeBackend`):

1. **The notice** (`TaxonomyUpgradeNotice`). It lists the taxa to check by hand and the
   species that became a sp., in taxonomic order. As in Scythebill, both lists leave out
   anything that isn't a sp. in eBird/Clements, whichever taxonomy you display.
2. **Resolve with checklists?** (`ChecklistResolution`). This step is offered only when it would
   change something. Each sighting of one of those sp. keeps the taxa whose species is on its
   location's nearest built-in checklist, when some but not all of them are. The notice gives
   the counts (resolved, narrowed but still a sp., left as they are) and each "X will become Y".
   Accepting is one undo step. The changed sightings move to the end of the list, as
   Scythebill's remove-and-add moves them.
3. **Resolve splits** (`ResolveTaxaPanel`) on the Taxonomies screen (Ctrl+8). It shows each sp.
   still to resolve and its sightings, and offers one of the sp.'s taxa for one or more of
   them (`SpResolverComboBox`'s choices, in the same order). Each change is one undo step, and
   the sighting moves to the end, as Scythebill's `SightingBrowsePanel.save` does.

Scythebill forgets the sp. to resolve when its window closes. Pipit keeps them with the list
(table `sps_to_resolve`, schema 5) until you press Done, and records them before the
checklists step. Undoing that step therefore leaves every sp. to resolve by hand. The notice
stays in eBird/Clements, whichever taxonomy you display, as Scythebill's does.

An import leads to Resolve splits too (`ImportController`). When a name fits more than one
species and the place's checklist keeps several of them ("Bean Goose" in Czechia: Taiga and
Tundra Bean Goose), the sighting is imported as a sp. of those. The review counts them, and
after Import, Resolve splits opens with them. They are kept in the import's own undo step,
beside any sp. still to resolve from before (Scythebill replaces those, but it forgets them
when its window closes anyway). As in Scythebill, only sp. that are still a sp. in the
taxonomy you display are kept.

Resolve splits, like Scythebill's (`ResolveTaxaPanel.forceResolveTaxonomy`), works in the bird
taxonomy you display. With AviList, the sp. are AviList's: a sp. that AviList doesn't split
is hidden (`getQueryDefinition`'s `MappedTaxonomy` predicate), the sp. that AviList merges
are one group, and the choices are AviList's taxa, in taxonomic order. A choice is stored as
its eBird/Clements mapping (`getSightingTaxonInBaseTaxonomy`), which may be a subspecies, a
group or another sp. Switch to eBird/Clements to see every sp. again.

Checked against Scythebill (`tools/oracle/ResolveOracle.java`) on the three upgrade lists. The
oracle loads and upgrades each list, builds the notice's lists, accepts the checklists, then
resolves 40 sightings by hand, one at a time. Then it shows Resolve splits with AviList preferred (its
groups, each group's choices, how many sightings are hidden) and resolves up to 40 more
sightings by hand in AviList. Pipit's notice lines (names included), counts and
"will become" lines match, and so do the AviList groups, choices and hidden counts; the three saved lists are byte-identical (by size and SHA-256 in
`tests/fixtures/bsxm/upgrade_resolve.json`). On the 2022 list, 27 of 421 sightings are resolved
and 3 narrowed. Planning the checklist step takes 0.6 s on the 2025 list (33,600 sightings).

### eBird's late-2026 places

Late in 2026 eBird changed its states and counties again. Scythebill has three one-time upgrades
for them, and Pipit does the same (`pipit.storage.late_2026_places`), in this order:

| Recorded as | What it does |
|---|---|
| `CountryNames2026` | New names for states in Spain, Poland and Venezuela (Lódzkie is Łódzkie) |
| `EBirdLate2026States` | Phatthaya becomes a city of your own inside Chon Buri. Denmark's five old regions become locations of your own, since eBird's thirteen new ones don't nest in them |
| `EBird2026UkAndIrelandCounties` | New codes for Galway, Dublin, Cork and Tipperary; new names for six English and Northern Irish counties (Omagh is Tyrone); six more (Merseyside, Tyne and Wear, Belfast and so on) become locations of your own, as each is now split between two; a location of yours in Cornwall for the whole Isles of Scilly becomes the new county |

A location that becomes your own keeps its name, its sightings and the locations inside it, and
loses its eBird code.

- **An imported file** gets those it hasn't had, before the built-in locations are reassigned.
- **A list already in Pipit** gets them the next time it's opened, once (next section).
- **A pack from before the new places** can't do them, so they aren't recorded as done either,
  and a newer pack does them later (`pipit.storage.place_upgrades.unavailable_upgrades`).
- **A name that's taken** stops the upgrade, as it stops Scythebill, which can't open such a list:
  a location of yours called Isles of Scilly directly in England, say, as well as one for the
  islands in Cornwall. The import fails, or the stored list opens read-only, saying which name.

`tests/fixtures/bsxm/places_2026.bsxm` (from `tools/oracle/make_places_2026_fixture.py`) has every
one of these places, with names that clash. Imported, and stored and then upgraded in place, it
exports byte for byte as Scythebill saves it. The 2025 list above needs both kinds of upgrade.

### A list kept from before a newer pack

When a new data pack arrives, your lists may still be in last year's taxonomy, or not have had
the latest upgrades of places. Each one is upgraded the first time you open it with the new pack
(`pipit.storage.pack_upgrade`). When only places change, step 2 is left out:

1. **A snapshot first.** `pre-taxonomy-upgrade-<time>.zip` goes in the list's backup folder, or
   `pre-places-upgrade-<time>.zip` when only places change. It holds the list and its `.bsxm`,
   and is never rotated away. A list that needs both has one snapshot, and one notice.
2. **The same upgrade as an import.** The stored list is loaded and upgraded exactly as an
   imported file would be. The changed taxa are written back where they are, so sightings keep
   their place in the list and their row. The stored list is then exported and compared byte
   for byte with the upgraded one.
3. **What Scythebill runs on load.** The one-time upgrades the list hasn't had come next
   (`EBird2026States` too, for a list from the 2025 data), then `ReassignNewBuiltInLocations`
   against the new pack's built-in locations.
4. **Undo history is cleared**, because it refers to the old taxa and locations. After a
   taxonomy upgrade, so is any sp. left to resolve from an earlier one.

All of this is one transaction, so a failure leaves the list as it was, open read-only with the
reason; it's tried again at the next open. The notice and Resolve splits follow, as after an
import. The notice names the snapshot and lists the locations with new names, those that are now
your own, and the new built-in ones. Up and Down scroll the lists in it, each in turn, and
Page Up and Page Down the whole notice when the window is too short for it. Scythebill upgrades
places without saying so; Pipit says so because the undo history goes too. A list in a
taxonomy the pack can't upgrade from (too old, or newer than the pack) opens read-only, with
the reason, and isn't touched. An upgrade at startup, when the last list reopens, is shown as
soon as the window is up.

The simulated 2025 to 2026 upgrade checks this. The three upgrade lists are stored in
Clements 2025, 2022 and 2015, as a Pipit of that year would have kept them, then opened with
this pack. Each exports byte for byte as Scythebill's load-upgrade-save of the same file, with
the same notes, and the snapshot holds the list as it was.

## Reading a list from another app

Another app reads a list through `pipit.list_reader`, and changes its photo links through
`pipit.photo_links`, never with SQL of its own. See [LIST_READER.md](LIST_READER.md).

### Links from another app and undo

Photo links that another app (Wingbeat) adds, changes or removes aren't in Pipit's undo history,
so Ctrl+Z only undoes what was done in Pipit, and Redo isn't cleared. Undo stays right around
them:

- **A link's row id is never used again** (`AUTOINCREMENT` on `photos`, schema 10). Undo steps
  name rows by number, so a deleted link's number must still be free when undo puts it back, and
  a link that undo takes away must not be another one by then. The migration also counts the
  numbers in steps recorded before it.
- **Undoing an added sighting** that has been given a link since removes both, and redo brings
  both back.
- **Undoing a deletion** can bring back a link the other app has since moved or removed. It
  corrects that when it next compares.
- **An import** reads the list before it's reviewed and stored. Links saved in between are kept
  (`imports/commit.py`), except on what the import replaces.

## The list's id

Every list has a random, permanent id (a UUID, `list_id` in `meta`, schema 9), so another app
(Wingbeat) can tell one list from another. It's made once, as the list is created or migrated.

| What happens | Id |
|---|---|
| Any edit, undo or redo | Kept |
| Taxonomy upgrade, later schema changes | Kept |
| Restoring a backup | The id in the backup: in place, the same list |
| Restoring a backup from before schema 9 over a list | The id of the list it replaces |
| Restoring one where there's no list | New id |
| Importing a `.bsxm` | New id, even from a file this list exported |
| Copying the `.pipit` file | The copy has the same id |

- **Copies.** Pipit can't tell a copy of the file from the original, so both have one id, and
  another app takes them for the same list. For a separate list, export a `.bsxm` and import it:
  its sightings get new ids too.
- **Made by** the migration (`0009_list_id.sql`), outside any undo step, and the database refuses
  to change or delete it. It's in row 0 of `meta`: undo steps name rows by number, and a recorded
  one may put back a row at any number from 1 up.
- **Restoring an older backup** writes the replaced list's id into the restored file
  (`backup.restore`) before it takes the list's place, and the migration leaves an id that's
  already there. If the replaced list is too damaged to read, its id is lost and the restored
  list gets a new one. `pipit-list restore` stops at a damaged list (see Data integrity).
- **Not in the `.bsxm`**, which stays exactly Scythebill's.

## Sighting ids

Every sighting has a random, permanent id (a UUID, `sightings.uuid`, schema 7), so another app
(Wingbeat) can keep track of it. An id belongs to one sighting and is never used for another. The
row id (`sightings.id`) promises nothing: SQLite gives a deleted sighting's to a new one. Pipit
uses row ids only inside the list, for undo, photos, observers and entry drafts.

| What happens | Id |
|---|---|
| Any edit, move, re-identification, trip or location change | Kept |
| Taxonomy upgrade | Kept |
| Undo and redo, including of a deletion or an addition | The same id comes back |
| Two sightings merge | The one that stays keeps its id; the other id is gone |
| Taken out of an entry and typed again | New id |
| Replaced by an eBird or CSV import | New id |
| Importing a `.bsxm` | New ids |
| Restoring a backup | The ids in the backup |

- **Made by** `new_sighting_uuid` (`storage/repository.py`), in the two places that insert
  sightings: `save_sightings` (imports) and `entry/commit.py`. The database refuses a missing,
  repeated or changed id.
- **Older lists** get ids when they're next opened. Their undo history is kept: a recorded step
  that puts back a deleted sighting is given an id too. A backup from before schema 7 has no ids,
  so its sightings get new ones each time it's restored and opened.
- **Not in the `.bsxm`**, which stays exactly Scythebill's. A list exported and imported again has
  new ids.

## Regions of a list's own taxonomies

A regional taxonomy says which places it covers, as eBird codes (`regions="GB,GG,IE,IM,JE"` on UK
Bees; `-US-HI` leaves a place out). Pipit keeps them as Scythebill 21.7 does, but doesn't show them
or use them yet. They're in `ext_taxonomies.regions` (schema 8), a sorted JSON array:

| Stored | Means | Read as |
|---|---|---|
| `["GB", "IE"]` | These regions | The same |
| `[]` | None: it covers everywhere | None |
| NULL | Never recorded: stored before schema 8 | The regions Scythebill ships for that ID, or none |

- **Reading a `.bsxm` or `.btxm`.** Without the attribute, the 15 regional taxonomies Scythebill
  ships get their regions by ID (`pipit_taxonomy.taxa.shipped_regions`, a copy of
  `ShippedTaxonomyRegions`), and the next export writes them. An empty attribute means none.
- **Older lists.** Regions that Pipit dropped before schema 8 can't be recovered, except for the
  shipped taxonomies or by adding the taxonomy's file again.

`tests/fixtures/bsxm/taxonomies_regions.bsxm` (from `tools/oracle/make_regions_fixtures.py`) has
each case, and exports exactly as Scythebill saves it.

## Data integrity

- **All or nothing.** An import is read, checked, written in one transaction, then exported again from the database and compared byte for byte with the expected output. Any difference deletes the new list.
- **Always saved.** Every change is one SQLite transaction (WAL, `synchronous=FULL`, foreign keys on), so there is no Save command and a crash loses nothing that was committed. Closing a list moves everything saved into the `.pipit` file itself (`ListDatabase.close`), even while another app is reading it, so a copy of that file alone is complete.
- **Undo and redo.** Generated triggers record the inverse of every change to every table (except derived ones such as `location_closure`, which its own triggers keep current, during undo and redo too). Undo replays them in one transaction, so the database returns to exactly its earlier state. The last 200 actions are kept, and an action that changes nothing isn't recorded.
 - **How a sighting's bird is stored.** `sightings.kind` is the `SightingTaxonType` value: `single` or `ssp` keep the taxon in `taxon_id` (and `ssp` its subspecies name in `subspecies`); a `sp` or `hybrid` keeps its parts as rows of `sighting_taxa`, in `ord`. Checklist entries and `sps_to_resolve` keep the IDs in one column, joined by commas. A sp. or hybrid's IDs are always sorted. `pipit_taxonomy/taxa/taxon_rows.py` is the only code that reads or writes these columns: `taxon_columns()` is the SELECT fragment (it brings a sp.'s parts along with `group_concat`), `decode` turns those columns into a `SightingTaxon` (refusing a row that doesn't make one, and sharing one object per distinct taxon), `encode` and `part_rows` write it, and `joined`/`split` handle the comma form. The integrity checks on open read the raw rows on purpose.
 - **One way to edit.** Every edit a screen makes goes through `ListEditor` (`app.edits`, in `pipit/ui/backend/list_edit.py`): one undoable action, named in Undo; then every view refreshes and the status bar names the change, ending "· Ctrl+Z undoes". It answers each failure the same way: a rule the change breaks (`EditRefusedError`, which every `*_ops` error extends) shows its own message and saves nothing; a read-only list says "This list is read-only"; a database error is logged and shown as "Could not save: …". `apply_steps` makes several undo steps with one refresh and one message, for an edit whose parts should undo separately (accepting checklist resolution after an upgrade). Entering a day and imports keep their own commits.
- **Checks on open.** Every open runs SQLite's quick check and foreign-key check, then Pipit's own checks: the sp. and hybrid structure, extended taxa, the location tree (no cycles, and the `location_closure` index of every ancestor matches a fresh walk of the tree), migration checksums, and taxa against the data pack. If any fails, the list opens read-only ("repair mode"), so nothing is written on top of damage.
- **Backups.** One zip per day, holding the database and the same list as `.bsxm`, so Scythebill can open every backup. Pipit keeps the latest 7 daily, 5 weekly and 12 monthly backups. Snapshots (`pre-<operation>-<time>.zip`) are taken before risky operations and are never rotated away.
- **Restoring** (`pipit-list restore`) snapshots the current list first, migrating it if it's from an older schema. If the current list is damaged, it can't be snapshotted, so the command stops and changes nothing: move the file away, then restore. The backup is checked before it takes the list's place: one that's damaged, or isn't a list, is refused, whether or not there's a list there. Every failure prints `error: …` and exits 1.
- **Schema changes.** Numbered SQL migrations, each recorded with its checksum. A list made by a newer Pipit is refused rather than misread.

## Speed

Measured on this machine:

| List | Import | Open and back up | Export |
|---|---|---|---|
| Your list (23,813 sightings) | 2.9 s | 1.3 s | 1.1 s |
| `large_sample` (30,000 sightings) | under 5 s (tested) | | under 3 s (tested) |

## App settings

The list to reopen is one of the app settings, kept in `settings.toml` in the config folder, not in a list (`pipit/config/settings.py`). While Pipit runs they live in one `SettingsStore`, which every screen reads and changes, through `app.settings` and `app.update_settings`.

- **Saving.** Each change is saved at once. A change to the value a setting already has saves nothing.
- **If a save fails** (a full disk, say), the status bar says so and the log has it. The change still holds until you quit, and the next change saves it too. A list opens all the same.
- **Two windows.** Each running Pipit has its own copy, so the last one to save a change wins.
