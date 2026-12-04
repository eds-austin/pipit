# Testing

Run every quality gate with:

```bash
scripts/ci.sh
```

It runs ruff, the ruff format check, strict mypy and pytest. UI tests run offscreen (`QT_QPA_PLATFORM=offscreen`), so no display is needed. They start the window exactly as `pipit.app` does, through `pipit.ui.assembly` (`build`, then `load`) with the app's own theme, sandboxed by `AppOptions.sandboxed`: default settings that are never saved, no keyring, no browser, backups in a temporary folder. `--smoke-test` and `--screenshot` run sandboxed the same way.

## Set up

Pipit uses Fedora's `python3-pyside6`, so the virtualenv must see system packages:

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e '.[packbuild]' pytest ruff mypy
```

## What the tests cover

- **Qt-free logic** (`tests/test_navigation.py`, `test_settings.py`, `test_paths.py`, `test_desktop.py`): palette matching, back history, settings validation and atomic saves, XDG paths, the per-user launcher.
- **Layering** (`tests/test_smoke.py`): core modules must not import Qt. Add new core packages to `CORE_MODULES`.
- **Rendering** (`tests/test_smoke.py`): every screen and overlay is rendered offscreen to a screenshot. Any QML warning fails the test, because a broken binding still "loads".
- **Keyboard** (`tests/ui/test_shell.py`): the real main window is driven by key events. Ctrl+1…8, Ctrl+, and Ctrl+N switch screens, Alt+Left goes back, the palette runs commands from typed text and arrow keys, and Ctrl+B collapses the sidebar and saves the setting.

- **Taxonomy** (`tests/taxa/`): the mapping rules on a small hand-made taxonomy (exact, lumped, duplicate, from children, more than three subspecies, families, base species plus AviList subspecies, disabling).
- **Search** (`tests/search/`): Scythebill's normalization and splitting rules, the fast engine against a literal port on random data, and Scythebill's own indexer test cases.
- **Data pack** (`tests/packbuild/`): readers, building, validation, determinism, loading, and the CLI. The map regions must equal Scythebill's `MapBoundaries` (`tools/oracle/MapOracle.java`): every country, state, UK country and US county, with the same codes, names, parents, order, area, extent and polygon count.
- **Against Scythebill** (`tests/search/test_against_scythebill.py`): exact agreement with answers recorded from Scythebill itself, and the 10 ms search budget. See [DATA_PACK.md](DATA_PACK.md).

- **Values** (`tests/domain/`): partial dates, counts, times, coordinates, and Java's float formatting and parsing (ground truth recorded from Java in `tests/fixtures/java/floats.tsv`).
- **.bsxm** (`tests/bsxm/`): reading and writing compared byte for byte with Scythebill's own re-saves of an edge-case file and its 30,000-sighting sample, plus everything Scythebill refuses.
- **Lists** (`tests/storage/`): lossless import and export through the database, the speed budgets, all-or-nothing imports, undo and redo back to the exact earlier state, repair mode for damaged lists, backups, rotation and restore, and the `pipit-list` command. See [LISTS.md](LISTS.md).
- **Taxonomy upgrades** (`tests/upgrade/`): lists in Clements 2025, 2022 and 2015 (`tools/oracle/make_upgrade_fixtures.py`) must import and export byte for byte as Scythebill's load-upgrade-save writes them (`RoundTrip.java`), with the same notes (taxa to check, sightings that became a sp.); a taxonomy without a mapping, or an import without the upgrader, is refused and leaves nothing. See docs/LISTS.md.

- **Entering** (`tests/entry/`, `tests/ui/test_enter_screen.py`): input parsing, problems, drafts, ranking for a location, saving (built-in counties, new locations, update in place, one-step undo), and the real window driven only by the keyboard through a two-location day of 41 species with an sp. and a new location. Entry tests start from `tests/fixtures/bsxm/new_list.scythebill.bsxm`, an empty list exactly as Scythebill creates one (`tools/oracle/NewList.java`). `test_checklist_first_entry` drives the checklist-first workflow: a blank entry with the date focused, Tab to the location, its checklist in the list, Space recording a banding code (and not a word like "black"), Space ticking and unticking in the list, a bird's details by Enter, the entry kept across screens, a recorded location and date not loaded (saving adds to it), and Discard.
- **Locations** (`tests/storage/test_location_ops.py`, `tests/browse/`, `tests/ui/test_locations_screen.py`): delete, merge (including a recursive merge), move and `ReassignNewBuiltInLocations` give byte-identical files to Scythebill's own result on `tests/fixtures/bsxm/locations.bsxm` (made by `tools/oracle/make_locations_fixture.py`; Scythebill's results by `tools/oracle/LocationOps.java`, both run from `tools/oracle/run.sh`). Refused changes change nothing. A seeded fuzz test applies random adds, moves, merges, deletes and renames, then checks after each step, and after every undo and redo, that the tree, the `location_closure` index and every sighting are intact. The browse queries are checked for subtree totals and roll-up to species, and the real window is driven by keyboard through filtering, adding, deleting, merging and one-step undo.
- **Editing visits** (`tests/entry/test_edit_visit.py`, `tests/ui/test_edit_visit_screen.py`): `tests/fixtures/bsxm/visits.bsxm` (from `tools/oracle/make_visits_fixture.py`) has a visit with notes and flags, a subspecies, a sp., a duplicate taxon, taxa that AviList maps to a subspecies and to a sp., and a visit record, plus an untimed visit. `tools/oracle/EditVisit.java` edits it through Scythebill's `SingleLocationEdit`, and Pipit's load, edit and save must give the same bytes in all eight cases; two pick subspecies (an `ssp:OLD:NEW` op that does what Scythebill's subspecies column does, `test_subspecies.py` covers the choices, labels and status rule, and `test_picking_a_subspecies` drives Ctrl+Shift+S in the real window). Also checked: one undo restores the file, observers stay with re-saved sightings, drafts keep what was loaded, and the real window opens a visit from Locations, adds a bird, saves and undoes.
- **eBird hotspots for new locations** (`tests/ebird/test_hotspots.py`, `tests/ui/test_hotspot_lookup.py`, `test_a_new_location_can_be_an_ebird_hotspot` in `tests/ui/test_enter_screen.py`, `test_new_location_as_an_ebird_hotspot` in `tests/ui/test_locations_screen.py`): `tools/oracle/HotspotNames.java` runs Scythebill's own `EBirdGeocoder.normalizeName` and `EBirdHotspots.findByName` (by reflection; it needs the compiled ui module, as `run.sh` builds it) over `tests/fixtures/ebird/hotspots.csv` for each name in `hotspot-names.txt`, and Pipit must give the same normalized name and the same matches for all 25 (`hotspot-names.scythebill.tsv`). Also checked: the region asked about (never the whole US), where a chosen hotspot puts the location (into a US county, into England and then Kent from the UK, never out of the user's own location), the hour-long cache, the request and its key header, the messages with no key or no answer, and both screens driven by keyboard against a fake eBird (no network), down to the saved row and one undo.
- **Entering trips** (`tests/entry/test_enter_trip.py`, `test_a_trip_by_keyboard_only` in `tests/ui/test_enter_screen.py`): `tools/oracle/EditVisit.java` in trip mode (`TIME` given as `trip:END`, with `name:` and `notes:` ops) enters three new trips into `trips.bsxm` through Scythebill's `SingleLocationEdit`: with a name, notes, counts and heard only; in AviList, with partial dates and no name (ID `t`); and with a name whose ID is taken. Pipit gives the same bytes in all three. Also checked: the suggested name, the trip's problems, one location, drafts, adding to a recorded trip (its name and notes kept, a bird updated in place), one-step undo, and the real window driven by keyboard from Alt+T to save and undo. Editing a recorded trip: the same oracle, given a recorded trip's location and dates, loads it as Scythebill's screen does; four edits of the trip the first case made (`trips.edit_*.scythebill.bsxm`) are byte-identical. The coast trip checks that its dated and elsewhere sightings are left exactly as they were, and `test_edit_a_trips_list` in `tests/ui/test_trips_screen.py` opens a trip with Ctrl+E, changes a count, saves and undoes.
- **Species** (`tests/browse/test_browse_species.py`, `tests/ui/test_species_screen.py`): the taxonomy list (families with species under them, sp. in order, seen-only and all, name filter), a species' sightings (newest first, with the narrower records), single-sighting edits and refusals, and delete with observers restored by undo. The real window is driven by keyboard through filtering, editing a count, undo, showing every species, delete and undo, and opening the sighting's visit.
- **Trips** (`tests/storage/test_trip_ops.py`, `tests/browse/test_browse_trips.py`, `tests/ui/test_trips_screen.py`): `tests/fixtures/bsxm/trips.bsxm` (from `tools/oracle/make_trips_fixture.py`) has trips with dated and undated sightings, inside and outside their location, and trips with partial and year-spanning dates. `tools/oracle/TripOps.java` deletes them, edits them (name, dates, notes, location, clearing notes) and adds new ones (`Trips.newTripBuilder`: with a location and notes, and bare with its ID taken) through Scythebill's own code. Pipit gives the same bytes in all nine cases, each undone in one step, and refuses bad edits without changing anything. Also: which sightings belong to a trip, the dates of undated trip sightings, the ported partial-date rules, and the real window driven by keyboard through choosing, editing, moving, deleting and undoing, and through a new trip (Insert, Tab, Ctrl+P, Enter, undo; Esc; a refused one; the first trip of a list without any).
- **Custom checklists** (`tests/storage/test_checklist_ops.py`, `tests/ui/test_checklist_editor.py`): `tests/fixtures/bsxm/checklists.bsxm` (from `tools/oracle/make_checklists_fixture.py`) has a 152-entry checklist with every status, a sp. and a subspecies entry. `tools/oracle/ChecklistOps.java` re-saves it through Scythebill's editor (unchanged in Clements and AviList, edited, a small list grown, one deleted). Pipit gives the same bytes in each case, so Java `HashMap` order is reproduced, and one undo restores each. The Java hash functions are checked against known values. The real window is driven by keyboard through status digits, Delete, adding by typing, Ctrl+S, undo, discarding with Esc, deleting, and starting a checklist. A checklist from your sightings (`checklist_from_sightings`, `CreateChecklistPanel.yourSightings` copied into `ChecklistOps.java` as `sightings:LOC`, then its editor's OK) is byte-identical in eight cases: on `tests/fixtures/bsxm/checklist_sightings.bsxm` (from `tools/oracle/make_checklist_sightings_fixture.py`: subspecies replacing a species' status, a group, a sp. and a hybrid, a sp. of two subspecies, statuses that decide nothing, three observers, sightings outside) for Bay Area in both taxonomies, Lake Merritt, California and an edited one; and on `queries.bsxm` for a state, a country and a site. Lake Merritt's three entries caught Guava 33's `Maps.capacity` (`ceil(n / 0.75)`, not `n / 0.75 + 1`), which decides the saved order of 3, 6, 12, 24... entries. `test_start_a_checklist_from_your_sightings` drives Ctrl+L, the choice, the filled editor, Ctrl+S and undo.
- **Queries** (`tests/query/`): the expected results in `tests/fixtures/oracle/queries.*.jsonl` and `regions.clements.species.jsonl` come from Scythebill's own query path (`tools/oracle/QueryOracle.java`, run by `tools/oracle/run.sh`, which also builds Scythebill's ui module and the seeded `queries.bsxm`). Every total and the ordered, countable-marked taxa must be equal for 30 reference queries in Clements and AviList at species, group and subspecies depth, and for every synthetic region. Queries Scythebill refuses are refused. See docs/QUERIES.md, which also records the check on Eric's list.
- **Special reports** (`tests/special/`, `tests/ui/test_special_screen.py`): the family report's locations and each order's, family's and genus's seen and total species must equal Scythebill's (`tools/oracle/PrintOracle.java`'s family mode) for 22 cases on `tests/fixtures/bsxm/trip_report.bsxm`; the checklist status report must list the same locations and species in the same order for every status in both taxonomies (14 cases on `tests/fixtures/bsxm/checklist_status.bsxm`); splits and lumps must give the same lists, names and counts for every version in both taxonomies (54 runs on `tests/fixtures/bsxm/queries.bsxm`); the year comparison must give every species' years, half years, dates, drawn days and first year ever, and the species per year, as Scythebill (12 cases on the same list); the timeline must give the same lifers, years, days, decades and milestones (8 cases on it and `trip_report.bsxm`); total ticks must give the same totals, each species' locations, the locations in the list's order, and the map's counts, zero regions and country groups for countries, states and counties (10 cases on those lists and `ticks.bsxm`). The lifers map must give the same potential lifers and statuses in every region code, the same counts on every region drawn (world and states), the same total and the same Russian and Indonesian halves (48 cases on `checklist_status.bsxm` and `queries.bsxm`); in the real window, its countries' counts, drilling into the US and Malaysia, the list of locations by keyboard, and families. The ticks map is driven in the real window: its regions and counts, choosing a location from the map and the map from the list, and Ctrl+M. `tests/maps/` checks the stored outlines' format and the projection. The real window is driven through grouping, sorting, choosing a group, switching reports, and showing a species' location on Locations. See docs/SPECIAL.md.

## Your own list

```bash
PIPIT_PRIVATE_BSXM=~/Projects/scythebill-birdlist/List-Eric.bsxm .venv/bin/python -m pytest -m private
```

This imports, exports, re-imports and re-exports the file in a temporary folder, and requires a fixed point. Set `PIPIT_PRIVATE_EXPECTED` to Scythebill's re-save of the same file (see the end of `tools/oracle/run.sh`) to also require Scythebill's exact output. The file is only read; nothing derived from it is kept.

To check everything else against your list too (print, spreadsheets, trip reports, eBird and
Scythebill CSV exports, saved reports, imports, and every special report: family, year
comparison, timeline, total ticks and its map, lifers map, splits and lumps, checklist
status), rebuild Scythebill's own output for it with
`tools/oracle/private_checks.sh` (after `tools/oracle/run.sh` has built Scythebill once). It
makes cases from the list itself (everything, each saved report, each country it has
sightings in), runs every oracle mode into `~/.cache/pipit-private` (readable only by you;
nothing goes in the repository), and prints the `pytest -m private` command with every
`PIPIT_PRIVATE_*` folder set. About fifteen minutes, then five for the tests.

## Markers

| Marker | Meaning |
|---|---|
| `ui` | Launches the Qt/QML interface offscreen. |
| `private` | Needs Eric's real `.bsxm` through `PIPIT_PRIVATE_BSXM`. Never runs in CI, never copies the file. |
| `scythebill` | Needs a Scythebill checkout: `PIPIT_SCYTHEBILL`, or `~/Projects/scythebill-birdlist`. Builds a data pack once per session (about 10 s). Skipped when there is no checkout. |

## Screenshots

Hidden flags render the window without a display, for checking against the design system:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pipit --size 1920x1080 --screen enter --screenshot enter.png
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pipit --size 1920x1080 --overlay palette --palette-query ensi --screenshot palette.png
```

Tests and screenshots never read or write the user's `settings.toml`.
