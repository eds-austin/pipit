# Special reports (Ctrl+7)

The Special screen holds Scythebill's analytical reports. The report list on the left shows
them (Alt+1 to Alt+7 switch between them).

They run in the taxonomy chosen on Taxonomies (Ctrl+8): AviList, eBird/Clements, or one of the
list's own, such as mammals. In a list's own taxonomy only its sightings count, with
checklists from each taxon's own codes, and Scythebill's rules apply: splits and lumps are
for the birds only, and the lifers map and checklist status need the taxonomy to have
checklists. Checked against Scythebill on the made-up mammals of `queries_mammals.bsxm`
(`tools/oracle/make_mammal_cases.py`): 5 family reports, 7 year comparisons, 5 timelines, 5
total ticks lists and maps, 8 lifers maps and the 7 checklist status choices, all identical.

**Saved reports.** Below the report list, every report but checklist status (which doesn't
count the query) lists the saved reports it can load (Scythebill's `RememberedReportsPicker`,
on each of those panels). A click or Enter (Ctrl+L goes into the list) loads the report's
query into Reports, and so into every report here; a total ticks report also sets total
ticks' kind while total ticks is shown (`TotalTicksPanel.restoreRememberedReport`). The list
is hidden when there's none to load.

## How the screen runs its reports

**One runner, one object per report.** `pipit.ui.backend.special_backend.SpecialBackend` is
the runner: it knows which report is shown, which reports are stale, and when to count. Each
report is its own object in `pipit.ui.backend.special_reports` (QML: `special.family`,
`special.status`, `special.splits`, `special.years`, `special.timeline`, `special.ticks`,
`special.lifers`), built on `SpecialReport` (`base.py`). Only the report shown is counted, only
while the screen is shown, and 150 ms after the last change. Changing the Reports query makes
every report that counts it stale (all but checklist status); any change to the list makes them
all stale; a report's own option (the ticks kind, the splits version, the year range) makes
just that report stale (`invalidate()`).

**What every run does.** `SpecialReport.run` takes the same steps for each report: no data
pack, nothing to show; the report's own `check` (splits are for the birds; the lifers map needs
map regions and checklists) gives its reason as `error`; otherwise it counts, by default the
Reports query through the list session, and a refused query gives its message as `error`;
then the report shows the result. Every report has the same `error`, and its results notify on
its own `updated` signal. Reports run on the main thread.

**The maps' geography.** What the total ticks and lifers maps draw comes from
`pipit.maps.geography.MapGeography` (no Qt), one per data pack (`app.map_geography`, None
without a pack): each tier's regions and outlines, read from the pack once and kept (list edits
don't change them); the region codes as `MapBoundaries` lists them (`tiers()`); region names
(the list's location with that code, then the built-in location's, then Natural Earth's);
and which regions each map draws (`ticks_drawn(kind)`, `lifers_drawn(country)`).

The map item (`pipit.ui.map_view.ChoroplethMap`) lets go of its layer and drawings when it's
destroyed, since PySide keeps the Python half of an item QML created, and the layer leads to the
geography and its open data pack.

## Family report

How many of each order's, family's or genus's species you've seen, out of the species
possible. This is Scythebill's family report (`FamilyReportPanel`), ported in
`pipit.special.family` (screen: `special_reports/family.py`).

- **The query is the Reports screen's.** In Scythebill the family report has its own query
  panel. Pipit counts the query you've built on the Reports screen ("Edit query" or
  Ctrl+Shift+Q goes there). It counts again when the query or the list changes, but only
  while the Special screen is shown.
- **What's possible.** The checklist comes from the query's locations:
  - One location uses its own checklist.
  - Several locations use their checklists merged (synthesized from the built-in checklists'
    codes, as `ChecklistSynthesizer` does).
  - A location without a checklist (a park, say) uses the nearest built-in checklist above it,
    and the report names that location.
  - With no location, every species in the world counts.

  A species counts as possible if you've seen it (countably, by the query). Otherwise it has
  to meet three conditions:
  - It's on the checklist, with a status the counting preferences don't leave out (only
    escaped species are left out by default).
  - It isn't undescribed (extinct species are shown).
  - The query's family and IUCN-status rows accept it, as `QueryPanel.getTaxonEligibilityPredicate`
    combines them: rows of one kind join with "or", and "never" rows exclude.
- **Grouping and sorting.** Group by order, family or genus (Ctrl+G cycles). Sort by
  taxonomic order, species seen, fraction seen, species unseen or total species, highest or
  lowest first. Ties fall back to the other count, then to taxonomic order, as in
  `FamilyReportTotals.sorted`.
- **A group's species.** Choosing a group (Ctrl+R, then Up/Down) lists its possible species
  in taxonomic order, with the seen ones checked. Right goes into the species (Up/Down choose
  one), and Left or Esc goes back to the groups. Scythebill opens a species browser with their
  sightings here; Pipit only lists the species for now.
- **Jump to species.** Ctrl+F finds a species by name and chooses its group, then the species
  in it. As in Scythebill, it offers only species the report counts as possible
  (`FamilyReportTotals.isPossible`), so a species off the checklist isn't offered.
- **Group by keeps the species.** With a species chosen, changing Group by chooses it again
  under its new order, family or genus, as Scythebill does since `dc7085014`.

Defaults are Scythebill's: introduced species count, undescribed species don't, and extinct
species are shown. Pipit has no settings for these yet.

### Checked against Scythebill

PrintOracle's family mode (`tools/oracle/PrintOracle.java`, run from `tools/oracle/run.sh`)
runs Scythebill's own computation: `resolveScope`, `seenSpeciesIds`, `speciesFilter`, and
`FamilyReportTotals.compute` at all three levels. It runs on
`tests/fixtures/bsxm/trip_report.bsxm`, for 11 queries in Clements and AviList
(`make_family_cases.py`):
- the world
- a country, a state, and a park
- a country and a state together
- family "is in", "is not in", and "never"
- two families joined with "or"
- an IUCN status "or worse"
- a date range

For all 22 cases, Pipit's locations, checklist, and each group's seen and total species are
identical (`tests/special/test_family_against_scythebill.py`). On Eric's list (private), 18
cases are identical:
- the world, the US, California, Costa Rica, and North America
- the hummingbirds and Near Threatened-or-worse species
- the US without passerines
- the US or Costa Rica

Each case runs in under 0.4 s.

## Checklist status

Your sightings at locations with a checklist whose status on that checklist is the one you
choose: not on the checklist, rarity, endemic, escaped, extinct, introduced or provisionally
introduced. You check them and fix them right there. This is Scythebill's
`ChecklistStatusReportPanel` as reworked in c4a8d8b62, 5cab0ddca and 1e30fc3fa, ported in
`pipit.special.checklist_status` and `pipit.special.status_browser`.

- **Which locations.** Every location with its own checklist counts: a built-in one, or one you
  made. A sighting counts at its location and at each location above it that has a checklist.
  Checklists merged from others (the US outside North America, a region, a synthetic
  region) are left out, as in Scythebill.
- **Which sightings.** Sightings recorded as uncertain, domestic, not accepted, or
  introduced but not established are left out. A subspecies or group counts as its
  species. A sp. or hybrid of several species is left out.
- **The locations.** A tree of the locations with problems (and the Resolved location, below),
  each with its number of species;
  the locations above them are greyed, there only to place them, and the arrow keys skip
  them. Siblings are sorted by their names as shown, as Scythebill's tree sorts them (case
  ignored, where Scythebill uses a collator). Your own checklists are marked "Yours". The
  first location is chosen to start with. Enter, or a double-click, shows the location on
  the Locations screen.
- **The species and sightings.** The chosen location's species in taxonomic order, each with
  its expected range and number of sightings; then the chosen species' sightings, newest
  first, and the chosen sighting's details. Those are edited, or the sighting deleted, as on
  the Species screen (`SightingEditor.qml`, `sighting_editing.py`), each one undo step. In a
  window too short for the details and the range map, the two scroll together under the
  sightings, which take at most a third of the card; Tab scrolls to what it reaches (#140).
  Over the map, the wheel zooms and a drag pans, as always.
- **In a narrow window** (#143), the list of reports narrows first. If the report's two cards
  still don't fit, they scroll sideways together (`SidewaysScroll.qml`), by the scroll bar
  under them, a sideways wheel or touchpad, or the keys: moving to a list, or Tab, scrolls to
  what it reaches. A click never scrolls, so nothing moves under the pointer.
- **Species info.** Under the browser, the chosen species' information as Scythebill's
  `SpeciesInfoDescriber` gives it for the location's checklist: right under its names, that
  it isn't on the checklist, or its status there unless native ("A **rarity**, not typically
  found in Costa Rica"). Copy copies it in full; "more" shows a long range in full.
- **Possible alternatives.** For not on the checklist, rarity, extinct and escaped, up to
  five species of the same family on the checklist that the bird was perhaps really
  (`ChecklistAlternatives`: same genus first, then the same last word of the English name,
  then closeness in the family's sequence, then natives before introduced species before
  rarities), each with its status unless native. A name shows that species' information in
  place of the chosen one's, to compare; Reset goes back. Change re-identifies the sightings
  as that species, as one undo step: all the chosen species' sightings at the location when
  the species list (or the tree) was focused last, only the chosen sighting when the
  sightings were. The line under the heading says which. An AviList species is stored as its
  Clements one, as in Scythebill; a species of one of the list's own taxonomies in it.
- **Range map.** Under the sightings, the range of the species shown (the previewed
  alternative's, while there is one): each region in the species' checklist status there,
  the location outlined with a dashed line, so a sighting far outside the range is plain to
  see. The regions are the finest the built-in checklists go: the states of the countries
  with state checklists, Russia as its European and Asian halves, the UK as its four
  countries, every other country whole; a country with state checklists whose only entry for
  the species is the country itself is drawn whole. A country endemic is endemic in each of
  its states where it's native. The view fits the range and the location, at least 20° wide,
  leaving out Alaska and Hawaii unless they're all there is; it fits again when the species
  or location changes, and 0 fits it after panning or zooming. The legend names each colour:
  endemic violet (info), regular green (positive), introduced and provisionally introduced
  blue (accent), rarities yellow (warning), extinct and not established grey (faint); the
  pointer shows a region's name and status. A species no checklist lists says "No range data
  is available". This is Scythebill's `SpeciesRangeMapPanel` and `SpeciesRangeResult` over
  `LifersMapComputation.forSingleTaxon` (`species_range` in `pipit.special.lifers_map`;
  `pipit.special.range_map` for what's drawn), in Pipit's colours. A location without a
  region of its own on the map (a county, say) outlines the nearest one above it; Scythebill
  outlines its country. A location that's a whole country drawn as its states (all of the
  US, say) outlines the country's own border and fits all of it, Alaska included, reading
  across the antimeridian so the Aleutians don't stretch the view around the world.
- **After a change.** Any change to the list counts the report again, keeping what you're
  viewing (Scythebill 1e30fc3fa, `keepInvalidSightingsAfterUpdate`). A sighting an edit
  fixes (Uncertain ID, say) stays listed as it now is, marked Resolved, and can still be
  edited; a deleted one leaves. A species' number counts only the problem sightings left,
  and becomes Resolved when none are; its possible alternatives then hide, and Change
  applies only to sightings still problems. When the location's last problem is fixed it
  stays in the tree, its number replaced by Resolved (a **Resolved location**). If that was
  the last problem in the list, the summary says there are none and the explanation hides,
  but the location stays until the status changes or the report opens fresh. All of this
  lasts until you choose another location, change the status or taxonomy, or open another
  list; leaving the screen and coming back keeps it, and undo brings the problems back.
  After a status or taxonomy change the same location stays chosen if it has problems,
  else the nearest one that does from its row on. Then the same species, or the one now at
  its place; then the same sighting, or the one at its place.
- **What it says.** Not on the checklist explains, with a warning icon, that these may be
  mistakes in your data (or, in one of the list's own taxonomies, gaps in its checklists).
  The other statuses say what the sightings are. Not on the checklist, rarity, extinct and
  escaped add that a wrong sighting can be edited, deleted or changed to one of the
  possible alternatives.

The screen is `screens/special/StatusReport.qml` over `special_reports/status.py`, which
adapts the Qt-free `pipit.special.status_browser`; the range map is
`screens/special/RangeMap.qml`. Keys: Ctrl+R into the tree, Right on to the species and then
the sightings, Left or Esc back; Enter edits a sighting; Ctrl+S saves it, Ctrl+E edits its
visit, Ctrl+Del deletes it, Ctrl+X cuts it to paste on Species (see "Moving sightings" in
BROWSING.md); on the range map, + and − zoom, 0 fits the range, arrows pan.

Pipit's wording differs from Scythebill's. It leaves out the request to mail
support@scythebill.com, and Delete takes the place of Cut for removing a sighting (Ctrl+X
cuts one to move it).

### The reworked report (Scythebill c4a8d8b62)

Scythebill reworked the report into a browser you can edit: a tree of locations with counts,
the sightings at the chosen one, and species the bird was perhaps really. Pipit's port of its
logic is in `pipit.special.checklist_status`; the screen above is built on it, with the range
map.

- **`problems()`** is `ChecklistStatusProblems.compute`. It returns the locations in tree
  order and, at each, its matching sightings (in the list's order) and its species (in the
  order first met, a subspecies counted as its species). `checklist_status()`, which the
  current screen uses, is built on it.
- **`matcher()`** is `ChecklistStatusProblems.matcher`. It tests a sighting inside one
  location afresh each time, so an edited sighting drops out of the list only if the edit
  fixed it.
- **`suggests_misidentification()`**: not on the checklist, rarity, extinct and escaped. Only
  these get alternatives.
- **`alternatives()`** is `ChecklistAlternatives.find`. It lists up to 5 species of the same
  family on the checklist, native, endemic, introduced or a rarity there (never extinct or
  escaped), ranked by:
  1. same genus
  2. same last word of the English name ("Swift", "Xenops")
  3. closeness in the family's sequence
  4. status: native or endemic, then introduced, then rarity

PrintOracle's status mode also calls Scythebill's own `ChecklistStatusProblems` and
`ChecklistAlternatives` (it is compiled into their package). Each line gets the locations
`compute` finds, with their species counts, the sightings at each (as positions in the list),
every sighting the location's `matcher` accepts, and, for the statuses that suggest a
misidentification, each species' alternatives with their statuses. On the fixture all 14 runs
(30 locations, 62 sightings, 40 alternatives) and the 7 on the mammals are identical. On
Eric's list all 21 are identical, covering 159 locations, 3645 sightings and 1442
alternatives for 337 species.

### Checked against Scythebill

PrintOracle's status mode runs `showReport`'s steps for every status in both taxonomies.
It runs on `tests/fixtures/bsxm/checklist_status.bsxm` (`make_checklist_status_fixture.py`),
which is the Costa Rica trip plus:
- your own checklists at Carara (every status, some species left off) and La Selva
- species far from Costa Rica, plain, introduced, and with each skipped status
- a subspecies, and a sp. of two subspecies, of a species not on the checklist
- a sp. of two species, and an extinct species
- a Costa Rica species in California

The report finds every status somewhere in the fixture. All 14 runs are identical: the
locations, their order, built-in or yours, and the species and their order
(`tests/special/test_checklist_status_against_scythebill.py`). On Eric's list (private),
all 14 are identical, covering up to 29 locations.

The first run loads the checklists, which takes about 1.2 s on Eric's list. After that, each
run takes 0.05 s, because the screen keeps the loaded checklists until the list changes.

Scythebill's report fails on a list whose custom checklist names a taxon the taxonomy
doesn't have (`ClementsChecklist.createTaxaMap`). `tests/fixtures/bsxm/checklists.bsxm` has
one such entry. Pipit leaves such entries out.

## Splits and lumps

How the species your query finds would count in another taxonomy version: species gained
by splits, species lost by lumps, and those that might be either. This is Scythebill's
`SplitsAndLumpsProcessor` and the version list of `SplitsAndLumpsPanel`, ported in
`pipit.special.splits_lumps` (screen: `special_reports/splits.py`). Like the family report, it uses the Reports screen's query.

- **Versions.** A Clements list compares against AviList 2026 and every older Clements
  version back to 6.5 (December 2010). An AviList list compares against Clements 2026 and
  AviList 2025.
- **Tables.** Each version's table is Scythebill's `report-<version>.csv`. Each row is one
  "bundle" of old names and current species. The data pack keeps the tables (built from
  Scythebill's app resources). A pack built before they were added says so, and asks for a
  rebuild with `pipit-build-pack`.
- **Counting.** Each countable sighting at species depth is placed in its bundle:
  - A sighting that maps to one old name makes that name known.
  - A sighting that could be several old names makes them possible.

  Comparing the bundle's current species with its known and possible old names gives
  splits, lumps, possible splits, possible lumps, and "unknown" bundles that could be a
  lump, a split, or neither. A sp. whose species all lie in one bundle adds to the range of
  species unresolved sp.'s may stand for. If it's all you have of that bundle, it's listed
  as a split you have only a sp. of.
- **Wording.** The totals line and the sentences are Scythebill's: "Gained", "Lost",
  "is now", "Some or all of ... are now". The totals' parts are separated with " · ".

### Checked against Scythebill

PrintOracle's splits mode runs `SplitsAndLumpsProcessor.process` for every version each
taxonomy offers. It runs on `tests/fixtures/bsxm/queries.bsxm` (6,000 sightings), for the
whole list, one state, and the list without another state, in both taxonomies
(`make_splits_cases.py`). That makes 54 runs (16 Clements versions and 2 AviList versions
per query). Pipit's splits, lumps, possible ones, current species, old names, order and
counts are identical in every run (`tests/special/test_splits_against_scythebill.py`),
with up to 120 splits in one version.

On Eric's list (private), all 36 runs are identical, with up to 106 entries in one version.
All 16 Clements versions take 1.7 s together, about 0.1 s each.

The fixtures have no bundle that may be either a lump or a split.
`tests/special/test_splits_parts.py` checks that case, the fewest species unresolved sp.'s
stand for, and the sentences.

## Year comparison

Each species the query finds, year by year. This is Scythebill's `YearComparisonProcessor`,
with the year range and sorts of `YearComparisonPanel`, ported in
`pipit.special.year_comparison` (screen: `special_reports/years.py`). Like the family report, it uses the Reports screen's query.

- **Years.** The years run from the first sighting with a year to the last, at most a
  century. A sighting counts in a year when both its dates fall in that year. A trip
  sighting without a date of its own takes the trip's dates.
- **From and to.** The fields limit the sightings to a range of years, as Scythebill's
  panel does. A species' first year ever still comes from the whole query, so a species
  seen before the range isn't "new" in its first year within it.
- **The strip** above the grid shows one of two things, remembered between uses:
  - **Year lists** (the default, as in Scythebill: `YearListRaceChart`, ported in
    `pipit.special.year_lists`). Each year is a step line of the species seen so far by
    each day, January to December. The chosen year is drawn in the accent colour over faint
    lines for the others, with its total on the right. The current year's line stops at
    today (but never before its last first sighting). Pointing at a line brightens it and
    says "2024: 312 species (120 by 15 Mar)". Clicking it chooses its year. The scale's
    top is rounded up to a 1, 2 or 5 step (`TimelineChart.niceStep`).
  - **Species per year.** A bar per year, aligned with the grid's columns.

  Both count single species only (sp.'s and hybrids are rows in the grid, but don't
  count). Click a year, or use Left and Right, to choose it. Esc clears it.
- **The grid.** Each species' cells are shaded by Scythebill's buckets: 1 sighting, 2–4,
  5–19, and 20 or more. Pointing at a cell shows that year's sightings and their earliest
  and latest dates.
- **Filters.** With a year chosen, you can show only species new that year (first seen
  ever), or only those missing that year (sp.'s and hybrids are left out of "missing").
- **Sorts.** Most sightings (the default), most years, newest, longest unseen, or
  taxonomic order. Ties keep taxonomic order.

Half years (H1 and H2) and the days each sighting is drawn on are computed and checked,
but not shown yet.

- **Save as spreadsheet** (the sheet button, or Ctrl+E). This is Scythebill's
  `YearComparisonSpreadsheet`, ported in `pipit.output.years_xlsx`. It has a row per
  species, in taxonomic order. For each year it gives the first and last dates seen and the
  number of sightings. With more than one year, the same over all years comes first, each
  date with its year. The first row has the report's place and each column group's species
  count. The dialog's check box splits each year into January–June and July–December, as
  Scythebill's does, and is remembered. The file is written on a worker thread, then opened.

- **The species detail** (`YearComparisonSpeciesDetail`, ported in
  `pipit.special.season`). The pane right of the grid shows the species chosen in it (the
  first row until you click another, or use Up and Down): its years seen and sightings,
  then when in the year it was seen. The "All years" row adds every year together, with a
  tick at the earliest and latest dates in each half of the year (pointing at one gives
  the year). Below it is a row for each year, newest first, on one scale. A month with
  fewer than four sightings shows a dot on each day; a busier month shows a bar for each
  quarter of the month, as sightings per week, its height the square root of the count.
  Days count in a non-leap year, with 29 February on the 28th, so the rows line up.

- **Places to compare** (`PatchSuggestions`, ported in `pipit.special.patch_suggestions`).
  A year comparison works best for somewhere visited often, so while the report covers
  somewhere broad (the world, a region or a country), or one of the suggestions, a banner
  suggests places. They're the site with the most visits (a visit is a place, date and
  start time), then the first two built-in places containing it. With no site above 30
  visits, it's the busiest county, else state, else country, with the places containing
  it. Choosing one points the Reports query's place row at it ("is in"), keeping its other
  rows. "Don't suggest places again" is remembered. Between places with the same number of
  visits, Scythebill's choice depends on hash order; Pipit takes the first in the list.

### Checked against Scythebill

PrintOracle's years mode runs `YearComparisonProcessor.process` with the panel's year range
(`SightingPredicates.afterOrEquals` and `beforeOrEquals`). It runs on
`tests/fixtures/bsxm/queries.bsxm`: forty years of sightings, some dated only by month or
year. There are 12 cases (`make_years_cases.py`):
- the whole list and one state
- a range of years, a start year only, and an end year only
- a state within a range

Each case runs in both taxonomies. For every species, Pipit's years match exactly:
- sightings, earliest and latest dates per whole year and half year
- totals and first year ever
- drawn days

The species counted per year and the first-seen days match too
(`tests/special/test_years_against_scythebill.py`; the recorded results are gzipped).

PrintOracle's patches mode writes `PatchSuggestions`' visit counts and suggestions for 14
lists (`tests/fixtures/oracle/patches/`). Pipit's are identical
(`tests/special/test_patch_suggestions.py`), which covers a busy site, the country when
no site is busy, and none. A busy county or state, which none of the lists has, is checked
on made-up places.

The years mode also writes the detail pane for every 25th species and the ten seen most
(`writeYearDetails`: `SeasonRow`, `tickDay`, `halfLabel` and the panel's texts). Pipit's
summaries, all-years and yearly rows (dots, bars per week, the largest bar), tooltips and
record-date ticks are identical, in all 19 cases.

The years mode also writes Scythebill's spreadsheet for each case, whole years and split,
with the mammals' cases too (38 sheets). Pipit's match cell for cell: values, bold, the
yellow separators' fill and borders, alignment, rotated titles, merged cells, fixed column
widths and frozen panes (`summarize_xlsx.py --styles`; only hashes are kept, in
`sheets.jsonl`). Two things differ on purpose:
- POI writes a count as `2.0` and openpyxl as `2`: the same number, compared as one.
- POI sizes the name and overall date columns with Java's font measurements. Pipit estimates
  them from Calibri's character widths, and the test allows 10%. They come out within 5%.

On Eric's list (private), all 4 cases are identical:
- the whole list, in both taxonomies
- 2015–2024 in AviList
- up to 2010 in Clements

They cover up to 3,509 species rows, and each runs in 0.2–0.7 s.

## Timeline

The life list growing over time, and the biggest years and days. This is Scythebill's
`TimelineData`, with the query and sorts of `TimelinePanel`, ported in
`pipit.special.timeline` (screen: `special_reports/timeline.py`). Like the family report, it uses the Reports screen's query.

- **When a species was first seen.** A species' lifer day is the earliest last possible day
  of its sightings. A sighting dated only by month counts on the month's last day, and one
  dated only by year on 31 December. A trip sighting without its own date takes the trip's
  end. A sp. or hybrid of several species is left out.
- **The chart** (`TimelineChart`, geometry in `pipit.special.timeline_chart`). The life list
  as a step line over whole years, with every 100th species (every 1,000th from 1,000 on) as
  a dot, labeled where the label fits. Behind it, the years or days (whichever the list
  shows) are bars on their own scale, along the bottom 45% of the plot: each bar's lifers
  solid, its other species in a tint. Days narrower than 3 pixels become a skyline: each
  pixel column shows the biggest day in it. The life list's axis fits the span shown, in
  steps of 1, 2 or 5 times a power of ten. The time axis labels days, months or years,
  whichever is finest without the labels running together. Pointing shows the day (the
  month, beyond three years), the milestone pointed at, the life list, the year or day there,
  and the three latest lifers. Clicking chooses the year or day under the pointer, or a
  milestone's day (switching to days).
- **Zooming.** Dragging across the chart zooms to that span (at least 14 days); the list
  then shows only the years or days in it, keeping the chosen one. Double-click, Esc or
  Reset zoom zooms back out.
- **Years and days.** Each year (sightings dated within one year) or day (sightings dated to
  one day) is listed with its species and how many were new. A day also shows the location
  all its sightings share, which is their nearest common ancestor. You can sort by most
  species, most new, or newest first (ties newest first, as in Scythebill; sorted by most
  new, the bars beside each show only its new species). Newest first puts a line for each
  decade between the years, with that decade's species and new ones. Choosing a period lists
  its species, lifers first.
- **Footnotes.** As in Scythebill, the report says when sightings don't count toward any
  year (trips spanning two years) or any day (date ranges), and when species were seen only
  without a date.
- **The chosen year or day** (Scythebill's species browser). Its species, lifers first, each
  with its sightings there; choosing one lists them. Its visits (a place, date and start
  time), newest first, with how many species each had. Its trips, saved and
  inferred, newest first: those that start and end within the year or day, and for a day at
  the place all its sightings share or inside it (`TimelinePanel.tripsIn`; `trips_in` in
  `pipit.browse.trips`). A visit or saved trip opens in Enter sightings, and an inferred trip
  on Trips, where the first edit saves it (see "Inferred trips on the screen" in
  BROWSING.md). Right goes on from the species to the visits and the trips, and Left back.
  Unlike in Scythebill, a trip isn't edited or pasted onto here: Trips and Locations do that. With "Lifers only", only the sightings that put each species on the life
  list, and a year or day with no lifers says so ("No lifers in 2019") instead. As in
  Scythebill, "Lifers only" filters the chosen period's species, not the list of years or
  days.

### Checked against Scythebill

The chart's geometry (span, zoom, axes, bars and skyline, time-axis labels, latest lifers)
follows `TimelineChart` line by line and is unit-tested on made-up timelines
(`tests/special/test_timeline_chart.py`); the screen tests check it on the test list
(`tests/ui/test_special_screen.py`).

PrintOracle's timeline mode runs `TimelineData.fromSightings` on the query's countable
sightings, as `TimelinePanel` does. The cases (`make_timeline_cases.py`) are:
- on `tests/fixtures/bsxm/queries.bsxm`: the whole list, one state, and the list without
  another state
- on `tests/fixtures/bsxm/trip_report.bsxm`: the whole list, which has sightings recorded
  only on a trip of several days

Each case runs in both taxonomies, 8 in all. Pipit matches Scythebill exactly
(`tests/special/test_timeline_against_scythebill.py`) in:
- the lifers in order, and the milestones
- every year and day: its species, shared location, and lifers
- the decades and the undated counts

On Eric's list (private), both taxonomies are identical: 31 years and 774 days, in 0.4 s.

## Total ticks

Each species counted once in every country, state or county it was seen in, then summed.
This is Scythebill's `TotalTicksProcessor`, with the list of `TotalTicksPanel` (its "List"
tab), ported in `pipit.special.total_ticks` (screen: `special_reports/ticks.py`). Like the family report, it uses the Reports
screen's query.

- **Count by.** Country, country with offshore regions separate, state or province, or
  county (Ctrl+G cycles). The total, and
  Scythebill's explanation of it, are shown above the list.
- **Which location a sighting counts in.** Its nearest country, state or county above it, with
  Scythebill's special cases:
  - **Countries.** A country the list has in several regions (the United States, Russia,
    Indonesia) counts once. Locations that Scythebill files as their own country or state count
    in the country they belong to:
    - the Galápagos, Saint Pierre and Miquelon, and San Andrés
    - Svalbard, Norfolk Island, Christmas Island, and the US Minor Outlying Islands
    - England (in the United Kingdom)
    - offshore regions such as Socotra
    - **Offshore regions separate.** A place the map draws as a country of its own (the
    Galápagos, Svalbard, the Canary Islands, Åland, and so on) counts as its own country,
    found by its code among the map's countries; anything else counts as by country, but
    without folding a country's regions together.
- **States.** Offshore regions count in their state (Macquarie Island in Tasmania, Easter
    Island in Valparaíso). If the list doesn't have that state, Scythebill creates it while
    counting, and so does Pipit. England and the like count as states of their own.
- **Which sightings.** Countable sightings, at species depth. A sp. or hybrid of several
  species isn't counted.
- **The list.** Locations with the most species come first. Ties are in Scythebill's order, which
  comes from the `HashMap` it collects the locations in. A country is shown by its name. Other
  locations are shown with the locations above them, as Scythebill's `pathName` writes them
  ("Washington, United States"), starting below the query's location. Choosing a location (Ctrl+R,
  then Up/Down) lists its species in taxonomic order, as Scythebill's species browser does
  (Right goes into them and on to its visits, Left back):
  Right goes into them, and choosing one lists its sightings counted there. The location's
  visits are listed too, and open in Enter sightings. Unlike Scythebill's browser, which
  reruns the query in the location, it lists only the sightings counted (no sp. or hybrid).

- **The map.** As in Scythebill, the map comes first (Ctrl+M switches to the list and back).
  Each country, state or county is filled by its species count, on one blue that runs from
  dark (few) to light (many). The legend gives the lowest and highest counts. Two kinds of
  uncolored land are kept apart, as Scythebill keeps them:
  - "None seen": a region the map draws at this level, with no species.
  - "No map data": a region drawn only as its whole country at this level, such as Japan on
    the county map. Only the US and the UK have counties.

  On the state map, the UK is drawn as England, Scotland, Wales and Northern Ireland. A country
  without states, such as the Faroe Islands, is drawn whole. On the country map, the regions
  counted as part of another country are drawn and outlined with it (the Galápagos with
  Ecuador, Svalbard with Norway, Curaçao with the Caribbean Netherlands when the list has it).
  Pointing at a region shows its name and count. Clicking it chooses the location, and choosing a
  location in the list outlines it on the map. Drag or use the arrows to pan; scroll or use + and -
  to zoom; 0 goes back to the query's locations, or to the whole world without any.
- **The query's locations.** With locations in the query, the map follows them, as Scythebill's
  does (`TotalTicksMapPanel.mapCodesFor`, `pipit.special.ticks_scope`). The total, the list and
  the spreadsheet don't change.
  - **What they cover.** A location's checklist codes, found as on the lifers map, each as the
    region it's drawn as. "Never" a location still covers it, as in Scythebill: a query for
    "never Oregon" draws Oregon, with the count of the rest of the US. Unlike on the lifers map, a
    location row left empty is passed over, and when no location has a code of its own (a park,
    say) the map shows the world.
  - **The view.** It fits the locations, even where nothing was seen
    (`ChoroplethMapPanel.scopedEnvelope`). By country or state, it fits each country in the
    query, whole, even when only some of its states are; by county, it fits the states. By county,
    Scythebill fits only the states, so a query for a whole country can leave the view where it
    was, and one for California and Costa Rica shows only California. Pipit fits those
    countries too. The view goes back
    to the world when the query has no locations.
  - **Part of a country.** By country (both kinds), a country only partly in the query is drawn
    as that part, with its count, and the rest, which has no count and can't be chosen. It's
    drawn as on the lifers map (see "Part of a country" there), by states or along the Western
    Palearctic's edge.
  - **The UK.** Its checklists are for England, Scotland, Wales and Northern Ireland, but its
    states on the map are its counties. Scythebill doesn't match the two up, so by country it
    draws nearly all of the UK as outside a query for the UK or Europe. Pipit counts each
    one's counties as in the query, here and on the lifers map.
  - **By state or county.** The regions of countries outside the query are "No map data", with no
    count, and can't be chosen. Pointing at one says it's outside the query's locations. The
    countries in the query are outlined (`scopedCountryOutlineCodes`), each with all its states,
    even when only some are in the query.
  - **By county, part of a country.** A state outside the query, in a country partly in it, is
    drawn as one outline in place of its counties: with California in the query, Nevada is one
    region without a count. For the UK, that's England, Scotland, Wales or Northern Ireland.
    Scythebill does this to every state of a country wholly in the query too, when only part of
    another country is (the United States and England), so none of the US's counties show.
    Pipit keeps them.
  - **No county map.** Only the US and the UK have counties on the map. By county, with neither in
    the query's locations, a notice stands in for the map (`NO_COUNTY_DATA_CARD`), until the
    kind or the query changes. The list still works.
  - **"Never" by state or county.** As in Scythebill, the map covers the location named, not where
    the ticks are. By county, "never Oregon" draws Oregon's counties and the other states as
    outlines, with no counts, and "never Jamaica" gives the notice. The list and the total have
    the counties counted.
  - **Offshore regions by county.** A region drawn as a country (the Azores), in a query with the US
    or UK, is outlined itself, as the view fits it. Scythebill outlines its country (Portugal).
  - **The Western Palearctic by state.** The six countries its edge cuts (Mauritania, Mali, Niger,
    Chad, Saudi Arabia and Kazakhstan) are drawn as outside it, as in Scythebill, whose codes for
    it leave them out. Ticks there are in the list and the total, but not on the state map.

The map's regions are Scythebill's (see docs/DATA_PACK.md). It is drawn in Pipit's style, not
Scythebill's lime-to-red. Pipit doesn't rescale the colors to the regions in view, doesn't draw
coastlines around uncolored land, and has no Alaska and Hawaii insets.

- **Save as spreadsheet** (the sheet button, or Ctrl+E). This is Scythebill's
  `TotalTicksPanel.saveSpreadsheet`: the locations across the top, most species first, and the
  species down the side in taxonomic order (by common and scientific name), with a 1 where the
  species was counted. The second row sums each location; the last column sums each species.
  The suggested name is "<abbreviation>-ticks-country.xlsx" (or the kind shown), or
  "country-ticks.xlsx" for a query without an abbreviation. The spreadsheet opens once saved.
  With no ticks the button is off, as in Scythebill.
- **Remember** (the save button, or Ctrl+S). This is Scythebill's `rememberQuery`: the query
  and the kind shown, saved as a total ticks report. The suggested name is the query's name
  and the kind's ("Washington Country Total Ticks"). It's listed with the saved reports on
  Reports (docs/QUERIES.md), where loading it comes back here, counting by its kind.
  Scythebill lists it too.

### Checked against Scythebill

PrintOracle's ticks mode runs `TotalTicksProcessor.computeTotalTicks` for countries (with
offshore regions in them and separate), states and counties, and sorts the locations as `TotalTicksPanel.showQueryResults` does. The cases
(`make_ticks_cases.py`) are:
- on `tests/fixtures/bsxm/queries.bsxm`: the whole list, one state, and the list without
  another state
- on `tests/fixtures/bsxm/trip_report.bsxm`: the whole list, with counties of the user's own
- on `tests/fixtures/bsxm/ticks.bsxm` (`make_ticks_fixture.py`): the whole list, which has
  39 locations with one to three species each (many ties), every special case above, and a sp.
  that isn't counted

Each case runs in both taxonomies, 10 in all. Pipit matches Scythebill exactly
(`tests/special/test_ticks_against_scythebill.py`) in:
- each kind's total
- each species' locations, with the species in the same order
- the locations in the list's order, ties included
- the map's numbers (`TotalTicksMapComputation`): the species in each region, the regions that
  are a real zero rather than no data, and the regions counted as another country
- the spreadsheet for each case and kind with ticks (49 sheets): the same cells, formulas,
  bold and frozen panes, and column A's fitted width within 10% (POI measures it with Java's
  fonts; `tools/oracle/summarize_ticks_xlsx.py`)

On Eric's list (private), both taxonomies are identical: 15 countries, 54 states and 69
counties, all three counted in 0.4 s.

## Lifers map

The species you haven't recorded yet, by country and by state, from the built-in checklists.
This is Scythebill's lifers map (`LifersMapPanel`, with `LifersMapComputation` and the list
beside it, `LifersListPanel`), ported in `pipit.special.lifers_map` and
`pipit.ui.backend.special_reports.lifers`. Like the other reports, it uses the Reports screen's query:
the species the query records are the ones you have.

- **What counts as recorded.** The query's countable sightings, at species level (or family
  level with "Families"). Your counting preferences decide what's countable, whatever the
  query's status and heard-only rows say, as in Scythebill.
- **What's a possible lifer.** Any other species that:
  - isn't undescribed
  - is accepted by the query's family and IUCN rows (the same rule as the family report)
  - has a built-in checklist that lists it with an allowed status. Native and endemic always
    count. Introduced and provisionally introduced count when introduced species do (they do by default).
    Rarities count only with "Hide rarities" off; it's on at first, as in Scythebill.
    "Endemics only" keeps endemics alone, and doesn't apply to families.
- **Where it's counted.** Each checklist that lists the species colors the region it's drawn
  as. Scythebill's special cases:
  - The Canary Islands, the Azores and other regions drawn as countries keep their own
    species.
  - The Caribbean Netherlands' checklist also colors Sint Maarten. Midway's colors Hawaii.
  - Russia and Indonesia have one checklist for each half (in Europe and Asia, in Asia and
    Australasia). It colors the half's states unless the species also has a checklist for
    one of them.
  - The UK's four countries, St Helena's three parts and Hawaii count toward their country.
    Other states don't: a state's checklist may accept a rarity the country's doesn't.
  - Peninsular Malaysia has one checklist, drawn as one region. Its states use it everywhere
    a state's checklist is looked up (they have none of their own).
- **The query's locations.** With locations in the query, only their checklists count, and the
  summary says "possibilities" rather than "possible lifers". A location's checklist codes are
  used, or for a region, the codes of the countries in it. Synthetic regions use their
  checklists (the ABA region without Hawaii leaves Hawaii out). "Never" a location still scopes
  the map to it, as Scythebill does. Scythebill's lifers map only lets you choose a region,
  country or state. Pipit shares the Reports query, so a location without a checklist of its own
  (a park, say) leaves nothing in scope. The map says so.
- **The map.** Countries are filled by their count, on the same blue as the ticks map; a
  country with nothing left to find is "None". Pointing at a country shows its count.
  Clicking it lists its species on the right, in taxonomic order. When the list is long and
  most families have several species, it has family headings. Endemics, rarities,
  introduced and provisionally introduced species carry a badge, and so do species that are
  endangered, critically endangered or extinct (in the wild).
- **States.** Double-click a country (or choose it and press Enter) to see its states. This
  works for the countries Scythebill has state checklists for: the US, Canada, Mexico,
  Australia, Indonesia, India, Malaysia, the UK (its four countries), St Helena, Argentina,
  Brazil, Chile, Colombia, Ecuador and Peru. "Back to world" (Backspace) returns.
- **Alaska and Hawaii.** The US view fits the other states, and draws these two in boxes at the
  bottom left, "AK" and "HI", not where they really are, as Scythebill does. A box takes its
  state's shape, up to 18% of the map's width and 20% of its height (`computeInsetBox`), and
  stays put while the map pans and zooms. The state in it is colored, pointed at, clicked and
  outlined like any other; a click elsewhere in the box chooses nothing, never a state
  beneath it. The legend moves to the right of the boxes, which are
  12 px from the map's edges (Scythebill's are 10), Pipit's own spacing. A region is drawn this way when its
  `LayerRegion.inset` has a label (`pipit.ui.map_view`). The ticks and range maps have no
  boxes, as in Scythebill.
- **The list.** Ctrl+M switches the map for a list of the locations on it, most lifers first.
  Ctrl+R goes into it; Up and Down choose, and Enter opens a country's states.
- **Part of a country.** With locations in the query, the world map draws only the part of a
  country they cover, and the rest of it as out of scope (no count, can't be chosen), as
  Scythebill's `partialCountryGeometry` and `clippedCountryGeometry` do. A country with only
  some of its states in scope (Russia for Europe, the United States for California) is
  drawn as those states; the Western Palearctic's edge cuts Mauritania, Mali, Niger, Chad,
  Saudi Arabia and Kazakhstan along its latitudes and longitudes
  (`SyntheticLocationExtensions.mapBoundaryClipBounds`). Scythebill joins the states into
  one shape with JTS; Pipit has no geometry library at run time, so it draws them as one
  region with no border of its own, outlined by its neighbours' borders, and cuts the
  outlines to the boxes itself (`pipit.maps.clip`).
- **The UK in the query.** Here Pipit differs from Scythebill on purpose, as the ticks map does
  (see "The UK" under Total ticks). The UK's checklists are for England, Scotland, Wales and
  Northern Ireland, but its states on the map are its counties, and Scythebill doesn't match the
  two up: a query for the UK or Europe draws nearly all of the UK as out of scope. Pipit draws
  the UK whole when all four are in the query, or else the counties of those that are
  (`MapCodes.with_uk_counties`). Only the drawing differs: the possible lifers and their counts
  are Scythebill's.
- **Finding a location.** Ctrl+F (or the field beside the options) finds a country, or a
  state of a country the map opens, by name, those starting with what's typed first. Enter
  moves the map there, as Scythebill's location search does: a state opens its country's
  states and is chosen; a country goes back to the world. The query isn't touched. Scythebill
  searches the list's locations (with its built-in ones) that are drawn as one region; Pipit
  searches the regions themselves, by the names the map gives them, which reaches the same
  places. Unlike Scythebill, the field doesn't show the region chosen on the map.
- **Species info.** The info button on a species (or I, in the species list: Right from the
  list of locations goes into it) shows Scythebill's species pop-up (`SpeciesInfoPopover`,
  as `SpeciesInfoDescriber` writes it, `pipit.output.species_info`): the names, the IUCN
  status unless Least Concern, the names in the other built-in taxonomy where they differ,
  the family (when the list has no family headings), alternate names, the eBird and Avibase
  links, the range ("more" shows a long one in full), the groups or subspecies with their
  ranges, and the taxonomy notes. It follows Up and Down; Ctrl+C (or Copy) copies it, as
  HTML and plain text; Esc hides it.
- **Range map.** M (or the map button, or "Range:", a link when a built-in checklist lists
  the species) shows the species' range map in the pop-up instead of the text, as
  Scythebill's pop-up does: the checklist status report's map (see "Range map" there), with
  nothing outlined, in a box 520 by 420. Larger makes it fill the room beside the species
  list, Smaller shrinks it back. It follows Up and Down too; I (or the info button) goes
  back to the text, M hides it, and each showing starts as the text. The map's own + and −
  zoom and its fit button fits the range again. The pop-up's map and the status report's
  are one piece of code (`special_reports/species_range.py`, `RangeMap.qml`).

Not ported yet:
- the itinerary planner ("Plan itinerary…"), and the scarce and rare counts it adds
- the species pop-up's photos, and its eBird and iNaturalist map buttons

### Checked against Scythebill

PrintOracle's lifers mode runs `LifersMapComputation.compute` as `LifersMapPanel` does and
records, for every region code, the potential lifers and their statuses (as a count and a
hash), and for every region the map draws, world and states, what the map shows
(`statusForCountry`). The cases (`make_lifers_cases.py`) are:
- on `tests/fixtures/bsxm/checklist_status.bsxm`, whose Russia and Indonesia are in two
  regions each: the world with the defaults, with rarities, endemics only and families;
  Asia, Europe, Indonesia, the United Kingdom, Hawaii, Ecuador and a park; the ABA region
  with and without Hawaii, the Western Palearctic and the Oriental region; "never" Ecuador;
  two countries; family and IUCN rows; and a date range
- on `tests/fixtures/bsxm/queries.bsxm`: the whole list and one state

Each case runs in both taxonomies, 48 in all. Pipit matches Scythebill exactly
(`tests/special/test_lifers_map_against_scythebill.py`): the same taxa and statuses in every
region code, the same counts on every region drawn, the same total, and the same states in
Russia's and Indonesia's halves. On Eric's list (private), 22 cases (the world and its options,
North America, Texas, Mexico, Asia, the ABA region, the UK and Australia, in both taxonomies)
are identical. The first run takes 1.5 s on his list (loading the checklists); later runs 0.2 s.

The species pop-up's text is checked on its own: PrintOracle's describe mode writes
`SpeciesInfoDescriber.toHtmlAndPlainText`'s plain text (as the lifers list asks for it) for
every 40th species of Clements, AviList and the mammals of `queries_mammals.bsxm`, with and
without the family line, 567 in all. Pipit's is identical
(`tests/output/test_species_info_against_scythebill.py`), the "Range:" link to the range
map included.
