# Queries

M5's first slice: Scythebill's query engine, ported so that a stored query gives exactly
Scythebill's totals and taxa. The Reports screen, Home figures and outputs build on it.

## What a query is

A stored query is Scythebill's JSON, kept in the list's preferences and read unchanged:
`{"fields": [{"type", "value", "bool"}]}` (older files have one top-level "type" in location
of each field's "bool"). Fields combine as in Scythebill's `CompositeQueryDefinition`:
every ALL field must match; at least one ANY field must match; a NEVER field excludes
every taxon it ever matches; the NEVER_ALL fields together exclude the taxa they all match
at once.

Every field type is supported, read exactly as Scythebill's Gson reads it:

| Type | What it tests |
|---|---|
| LOCATION | in, not in, is, is not, nearer than (km or miles, haversine), not set; also Scythebill's 28 synthetic regions (`***aba***` and so on) |
| DATE | during, between (including "December to February" across the year), after, before, this year, today, not during, not set; a trip sighting without a date uses its trip's dates |
| ALLOW_HEARD_ONLY | heard only or not |
| PHOTOGRAPHED | has a photo, or a favorite photo, or not |
| SIGHTING_STATUS | is or is not a status |
| SPECIES_STATUS | IUCN status is, is not, or is at least as threatened (introduced, domestic and undescribed never match) |
| SIGHTING_NOTES, VISIT_COMMENTS | contains, doesn't contain, is exactly, starts with a word; case-sensitive or not |
| BREEDING_CODE | is, is not, is at least (Scythebill's level order) |
| SP_OR_HYBRID | is or is not a sp., hybrid, or neither (at the query's depth) |
| SEX_AGE | male, female, adult, immature |
| SUBSPECIES_ALLOCATED | assigned to a subspecies, or not |
| FIRST_SIGHTINGS | lifers (first sightings) highlighted or only them, optionally within a nested query (such as a location) |
| TIMES_SIGHTED | exactly, at most, at least, fewer or more than N countable sightings |
| FAMILY | in or not in a family or order |
| USER | includes, doesn't include, is only an observer, or has none |

A query Scythebill refuses (an unknown location, observer, status or field) is refused.

## Counting

Which sightings count is Scythebill's `QueryPreferences`, with its defaults: introduced,
provisionally introduced and heard-only birds count; restrained birds and undescribed forms don't;
escapes, uncertain IDs, unsatisfactory views, dead birds, signs only, domestic birds and
birds not seen by you never count. A query with its own status field drops the status
rule; one with its own heard-only field sets the heard-only rule.

The totals are those of Scythebill's Reports screen (`QueryResults`): species, species
plus sp. entries that add a species, groups, subspecies, spuhs, families and sightings, at
the query's depth (species, group or subspecies) and in the display taxonomy (AviList or
Clements). The taxa come in Scythebill's order, with a family heading before each family
and a sp. right after the last of its taxa.

## Checked against Scythebill

`tools/oracle/QueryOracle.java` runs a stored query through Scythebill's own headless path
(`StoredQueries.restore`, `CompositeQueryDefinition.forValues`, the countable predicate,
`QueryProcessor` as the Reports screen calls it) and prints every total and the ordered
taxa with their countability. Pipit must match each one exactly:

- 30 reference queries (`tests/fixtures/oracle/queries.txt`, covering every field type and
  operation) on a seeded 6,000-sighting list (`tools/oracle/make_queries_fixture.py`), in
  Clements and AviList, at species, group and subspecies depth: 120 results, all equal;
- every synthetic region (`regions.txt`) on a list with real built-in locations;
- the same queries in a list's own taxonomy (`queries_mammals.txt`, with mammal families and
  orders for the birds' ones, and a few more), on the test list plus a made-up mammal taxonomy
  and 1,200 sightings of it (`tools/oracle/make_mammals_fixture.py`), at species and
  subspecies depth: 68 results, all equal. Only that taxonomy's sightings count
  (`TaxonUtils.areCompatible`), resolved in it;
- Eric's list (private, never stored): his three stored queries, one of them ABA, and the
  20 reference queries that don't depend on the test list, in Clements and AviList: all
  equal.

Two sp. entries that complete at the same taxon (in the mammals, sp. of species in different
families) are listed in Scythebill's `HashMap` order of the query's sp. and hybrids, which
Pipit reproduces.

Scythebill itself fails on a sighting AviList can't map (its `QueryProcessor` dereferences
a null), so the test list leaves those out; Pipit skips them.

## Speed

On Eric's list (23,813 sightings): loading the list for queries takes 0.17 s; after the
first query (which fills the caches, up to 0.15 s), each query takes 20 to 96 ms, about
25 ms on average. Sightings are resolved into the display taxonomy once and cached per
depth; the taxa list is ordered by sorting on precomputed taxonomy positions.

## List session

The screens query the open list through one `ListSession` (`pipit/query/session.py`,
reached as `AppController.list_session`). It loads the list and its observers (their IDs,
and their names and abbreviations for reports that name them) once and keeps, until the
list changes:

- an engine context per (taxonomy, depth, list's own taxonomy), with its resolver's cache;
- one `Checklists`, and the places' display names (both need the data pack, so they're
  `None` without one).

`AppController` calls `invalidate()` just before it emits `listChanged`, `dataChanged` or
`taxaReadyChanged`, so a screen that counts again on one of those signals never sees the
list as it was. The session isn't connected to the signals itself.

A query runs through `session.run(context, query_json, compute, label)`. It parses the query
against the list and hands `compute` the context, the query and the checklists. Whatever
Pipit can't run (`QueryJsonError`, `UnsupportedQueryError`, `ValueError`, `KeyError`), from
parsing to counting, comes back as `Refused(message)` and is logged under `label`. It isn't
raised, so each screen shows the message its own way. `session.parse(query_json)` gives the
query or `Refused` without running anything or logging.

A SQLite connection stays on the thread that opened it, so a worker thread opens its own
session: `with ListSession.open_readonly(list_path, pack_path) as session:` reads the list
as last committed and closes the connection (and the pack, if one was given) on leaving.
Print, Save as spreadsheet, Save as Scythebill CSV, Save for eBird, trip reports and Home's
figures each count this way.

## Exports

Print, Save as spreadsheet, Save for eBird, Save as Scythebill CSV, trip reports and a trip
report saved as Word are jobs in `pipit/output/export_jobs.py`. Each is a frozen record of
what it needs, made when you choose the command, whose `run()` writes from a read-only
session and returns what to tell you. That module doesn't import Qt, so its tests
(`tests/output/test_export_jobs.py`) run without a window.

`ExportRunner` (`pipit/ui/backend/export_runner.py`) runs them on worker threads. Each kind
of export has its own busy flag, so saving for eBird doesn't hold up Save as Scythebill CSV;
starting a kind that's still running does nothing. A failure reaches you as the kind's own
words and the error ("Could not save for eBird: …").

## The Reports screen (Ctrl+6)

Three panes: the query, the species it finds, and the sightings of the chosen one.

- **Query.** One card per condition: And, Or, Never or Never All; the field (in
  Scythebill's menu order); its comparison; and what it needs: a location (with the synthetic
  regions) or family or observer picked by typing, dates as partial dates ("2024",
  "2024-05", "M12"), a status, a text, a count, or a distance. A new list starts with one
  Location condition; "Add condition" (Ctrl+Shift+A) adds the first field not used yet,
  as Scythebill does. "Show" chooses species, groups or subspecies.
- **Results.** The query reruns 150 ms after any change. The heading is Scythebill's own
  totals line ("Total species: 3,495 (8 "sp.")", with groups and ssps at those depths),
  then families and sightings. Families head their species; taxa with no countable
  sighting are gray and marked; lifers are marked when the query highlights them. Ctrl+R
  goes into the results; Up and Down skip the headings.
- **Sightings** of the chosen taxon, newest first, with location, count, flags, status and
  notes.

The query is kept as the very JSON Scythebill stores: each field's type, value and bool
in that order, each value's keys in its Scythebill class's order, numbers as Gson writes
them, so a saved query reads back in Scythebill unchanged. A query Scythebill would
refuse (an unknown location, say) shows why instead of a total.

## Saved reports

Scythebill's stored queries, shared both ways: a report saved in either app shows in the
other, with the same name, location in the list, and JSON.

- **Where they live.** The list's preferences (`<prefs>` in the .bsxm), under
  `StoredReportSetQueriesPreferences.storedQueries`: a JSON array of `{name, json, type}`
  kept as a string. Pipit reads it as `StoredQueries.restoreFromPreferences` does (a
  missing type is a report unless the JSON starts `COUNTRY/`, `STATE/` or `COUNTY/`; each
  query canonicalized, legacy top-level "type" pushed down to each field's "bool"). Saving
  rewrites only that key, as `ReportPreferencesManager.save` does: Gson's pretty printing,
  its HTML-safe escapes (`=` as `=` and so on), and every other preference written
  back as Gson writes what it read.
- **On the Reports screen.** "Saved reports" heads the query pane. Enter (or the play
  button) loads one into the query; the loaded one is marked, and "Edited" once the query
  differs. Ctrl+S saves the query under a name (a taken name replaces that report in
  location, as in Scythebill); F2 renames; Delete deletes after asking; Alt+Up/Down moves;
  H (or the house button) takes it off Home, or puts it back. Each is one undo. A total
  ticks report (Scythebill's `StoredQueriesPanel.openReport`) loads its query and opens
  total ticks, counting by its kind; it isn't shown on Home. Total ticks' Ctrl+S saves one,
  as "COUNTRY/" (or the kind) plus the query, as `addTotalTicksQuery` does.
- **Checked against Scythebill.** `tools/oracle/StoredQueriesOracle.java` runs Scythebill's
  own `StoredQueries` (restore, add, replace, total ticks, remove, rename, move) on a list
  with stored queries in every form (`make_stored_queries_fixture.py`): Pipit restores the
  same queries and, after the same edits, writes the same file byte for byte (nine cases).
  On Eric's list (private), his stored queries restore identically, an added one gives
  Scythebill's exact file, and each loads into the query builder and writes back
  unchanged.

Scythebill's own restore writes the queries back without their type (but doesn't mark the
list changed), which is why older lists have none; Pipit writes the type, as Scythebill's
saving does.

## Home (Ctrl+1)

- **Figures.** The life list, this year, then the saved reports in their saved order (up to
  twelve): each a real query with the Reports screen's counting (species and families, in
  the display taxonomy). Arrows choose one; Enter or a click opens it in Reports (a saved
  report loads as itself). A report Pipit can't run shows a dash and says so; total-ticks
  reports aren't figures.
- **Which reports.** Every saved report shows unless you take it off Home on the Reports
  screen (H on it in the saved reports, or the house button); it then says "Not on Home"
  there, and H puts it back. New reports show. This is Pipit's own setting, not
  Scythebill's: it's kept in the list database (`meta`, `home_hidden_reports`,
  `pipit.storage.home_reports`) and never written to the `.bsxm`, so the file Scythebill
  reads doesn't change. Renaming a report keeps its setting; deleting it forgets it; each
  change is one undo.
- **Recent visits.** The eight newest location, date and time groups of sightings; Ctrl+R goes
  in, Enter edits the visit in Enter Sightings.
- **Backups.** When the newest backup was made, and how they are kept.

Figures are counted on a worker thread with its own read-only connection and query
context, so Home never holds up the window: on Eric's list the window waits about 15 ms
and the figures follow about half a second later. Home only counts while it is showing;
changes made elsewhere are counted when it next shows.

## Print (Ctrl+P on the Reports screen)

Print works as Scythebill's does: a dialog with Scythebill's options, then the page, written
to a temporary file named after the report (browsers print the file's address in their
footer), opens in the browser, which prints it. The options are remembered (app settings).

- **What data?** Compact (three columns), scientific names, families, threatened status.
- **Which species?** Omit uncountable sightings, omit sp. and hybrids, and the species
  order: taxonomic, newest additions, longest since seen, day of year (either way), or
  number recorded. The date orders number the species, counting down to 1.
- **Which sightings?** How many per species (0 to 100) and their order. These, and
  families, apply only where Scythebill applies them (not compact, taxonomic order).

The page is Scythebill's exactly (`pipit/output/print_html.py`, a port of `HtmlOutput`,
`PrintHtml` and `PrintAction`, with Scythebill's own stylesheets and print script): the
heading is the query's name as Scythebill makes it ("Washington", "never Oregon", else the
list's file name), the summary line has the totals, and badges mark checklist statuses and
IUCN statuses, with a legend for those used. Lifers are bold.

Badges and family totals ("12/34", "Families: 80 of 249") need the checklist of the
report's location, so Pipit now has Scythebill's checklist lookup (`pipit/query/checklists.py`,
`Checklists.getChecklist`): built-in checklists from the data pack; world regions,
synthetic regions, the US outside North America, the Caribbean Netherlands, Great Britain
and St Helena as unions of built-in ones (`TransposedChecklistSynthesizer`, native species
found nowhere else promoted to endemic); otherwise the list's own checklist.

Which sightings are printed comes from Guava's `Ordering.greatestOf`, ported exactly
(`pipit/query/ordering.py`), because among sightings that tie under the order it keeps
the ones its quickselect leaves, not the first ones.

- **Checked against Scythebill.** `tools/oracle/PrintOracle.java` drives Scythebill's own
  `HtmlOutput` as `PrintAction` does, on 122 cases (`make_print_cases.py`): the 30
  reference queries, and every option, sort, names order, taxonomy and depth on four of
  them. Every page is byte-identical (the fixture keeps each page's size and SHA-256). Its
  checklists mode lists the checklist Scythebill finds for each location and synthetic region,
  in both taxonomies: all 220 equal. On Eric's list (private), all 1,404 checklists
  (including his 18 own) and 16 pages (life list in both taxonomies and at subspecies,
  three synthetic regions, highlighted lifers, sorts, compact, his saved reports) are
  identical.
- **Dates** are written as Scythebill writes them in US English ("11/25/26").

The page is built on a worker thread with its own read-only connections, so the window
doesn't wait.

### In a list's own taxonomy

Printed in one of the list's own taxonomies (mammals, say), a report uses that taxonomy's
checklists: Scythebill builds them from each taxon's own checklist codes
(`ExtendedTaxonomyChecklists`: a lone native code is endemic, an extinct species extinct
everywhere, "ID" and "RU" split in two), and a region's from those
(`TransposedChecklistSynthesizer`); a place has no custom checklist there. Checked on 120
pages of the made-up mammals (`cases.mammals.jsonl`) and the checklist of every place in
use and every synthetic region: all identical.

## Save as spreadsheet (Ctrl+E on the Reports screen)

Save as spreadsheet works as Scythebill's does: a dialog with Scythebill's options, then
where to save (it suggests Scythebill's name, "report-Washington.xlsx", else
"report.xlsx"), then the .xlsx is written on a worker thread and opened. The options are
remembered (app settings, `xlsx_*`).

- **What data?** Scientific names, families, threatened status, notes (notes, number, and
  a "Y" column each for heard only, adult, immature, female and male), subspecies in their
  own column (when showing groups or subspecies), and observers (names, abbreviations,
  both; only offered when the list has observers).
- **Which species?** As for Print: omit uncountable, omit sp. and hybrids, the species
  order (the date orders get a "#" column, counting down to 1).
- **Which sightings?** How many per species (0 to 100, used in every order) and their
  order (taxonomic order only).

The workbook has the same content as Scythebill's (`pipit/output/xlsx_report.py`, a port of
`ReportXlsOutput` and `SaveAsXlsAction`): one sheet named after the taxonomy, a bold header
row, family rows (merged over two columns, with "seen / on the checklist" totals unless the
query restricts species status) after a blank row, a row per species and one more per extra
sighting, full dates as real dates (`[$-0409]M/d/yy;@`) and partial ones as text, lifer
columns when the query highlights lifers, and the totals after a blank row. Column widths
are Scythebill's, including the autosized "#" column. Scythebill's quirks are kept: without
notes, the observer columns land one column further on when the sighting has a status. Bold
is written as a bare `<b/>`, as Scythebill's `SpreadsheetFonts` does for macOS Numbers.

- **Checked against Scythebill.** PrintOracle's xlsx mode runs `ReportXlsOutput` as
  `SaveAsXlsAction` does on 154 cases (`make_xlsx_cases.py`): the 30 reference queries,
  and every option, sort, names order, observer column, taxonomy and depth (with and
  without the subspecies column) on a few of them. The files are POI's and openpyxl's, so
  they're compared by content: `summarize_xlsx.py` reduces each to its cells (value, bold,
  italic, number format), merges and column widths, and the fixture keeps each snapshot's
  SHA-256. All 154 are equal. On Eric's list (private, `PIPIT_PRIVATE_XLSX`), 545 workbooks
  (his saved reports with five option sets, and every country in two taxonomies, which
  covers endemics and checklist family totals) are all equal.
- **Not covered:** the "Ssp. Lifer" column never appears in either list (it needs a
  subspecies lifer that isn't a group lifer).

In one of the list's own taxonomies, too: 182 spreadsheets of the made-up mammals
(`cases.mammals.jsonl`, 48 of them with "show all taxonomies"), all with Scythebill's
content.

## Trip reports (Ctrl+T on the Reports screen)

Trip reports work as Scythebill's Save as trip report does, from the Reports screen's
query: a dialog with Scythebill's options (itinerary, species table, species list,
scientific names, threatened status, lifers in bold), what to show (species, groups or
subspecies; the screen's to start) and the distance unit (miles in the US and UK unless
chosen, as Scythebill's visit preferences). The report is made on a worker thread, copied
to the clipboard (HTML and plain text, to paste into Word or Pages) and opened in the
browser to read, since Qt Quick can't show its HTML faithfully. A dialog then shows its
totals and offers it again: Open again, Copy, and Save as Word… (named after the report,
"trip-report.docx" without a name), which writes the .docx and opens it. Paper is Letter
in the US and a few other countries, A4 elsewhere (from the system locale). The options are
remembered (`trip_*`, `distance_unit`).

From the Trips screen (Ctrl+T, or "Trip report" beside the trip), the report covers the
chosen trip's sightings (a saved trip or an inferred one, see [BROWSING.md](BROWSING.md)), as Scythebill's Trips browser does (`trips_trip_report`): sightings
within the trip's dates (and location), the trip's location as the region (several trips: the
location they share), the checklist for one trip's location (the nearest location up with a
built-in checklist) or else the union of its countries' checklists
(`Checklists.trip_checklist_codes`, `checklist_for_codes`), and a title from the trip's
name. Scythebill fails on a trip with no location that has a sighting with no location (it
looks up the sighting's country); Pipit leaves such sightings out of the checklist lookup.


`pipit/output/trip_report.py` is a port of Scythebill's `TripReportDocOutput` and
`SaveAsTripReportAction`; `trip_stops.py` of `TripStops`; `report_document.py` of
`ReportDocumentWriter`, `ReportPalette`, `HtmlReportDocumentWriter` and
`TeeToPlainTextResponseWriter`. A report is its title (the query's name, or what its trips'
names share; then its dates and region), a row of totals, and optionally an itinerary, a
table of species by day and a species list, with a legend for the markers used. Lifers are
species not seen anywhere in the list before the report's first date; species with no
countable sighting are listed apart as "Not counted".

Details that matter for matching Scythebill:

- The report's visits are those of single taxa's sightings (not sp.s' or hybrids'), plus
  those of matching sightings in other taxonomies (`run_query(include_incompatible=True)`),
  which show in the itinerary with no species counts.
- `QueryResults.all_sightings()` iterates as Scythebill's `getAllSightings()` does: each
  Guava `ArrayListMultimap` by its keys in Java `HashMap` order (`domain/java_hash.py`).
  It decides the order of stops met only through trips, and ties between trips.
- Times are Java's US English short times, with a narrow no-break space ("6:15 AM"); a
  day's distances are summed as `DoubleStream.sum` does and rounded half-even.
- Location names everywhere (Print and spreadsheets too) are Scythebill's display names:
  built-in locations take their name from Scythebill's `locations.properties` (in the data
  pack), so Swaziland is "eSwatini".
- Scythebill fails on a trip report whose location is a synthetic region (it asks the region
  for its parent); Pipit writes the report, with no region in the subtitle.

Not ported yet: photos in the report (Pipit has no photos yet; sightings' photos online are
still linked as "P"). Other taxonomies' sightings always add their visits (days and places)
to a trip report, as in Scythebill.

### Other taxonomies ("show all taxonomies")

On a list with a taxonomy of its own (mammals, say), the trip report and Save as spreadsheet
dialogs offer Scythebill's "show all taxonomies" (remembered for each): the trip report's
"Other taxonomies too", part of the species list, and the spreadsheet's "All taxonomies (a
sheet each)". The report is still in the taxonomy shown; the query's sightings in the list's
other taxonomies (`includeIncompatibleSightings`) are added:
- **Trip report** (`TripReportDocOutput`): a total for each other taxonomy after the
  endemics, and after the species list, a list for each, with that taxonomy's own lifers
  (by its own sightings and countable rule). The species table stays in the taxonomy shown.
- **Spreadsheet** (`ReportXlsOutput`): a sheet for each other taxonomy with species, written
  as the first (with families as chosen); the lifer columns appear when any sighting of the
  query is a lifer.

`pipit.query.other_taxonomies` gives each other taxonomy its own `QueryResults`
(`getIncompatibleTaxonomies`, `getIncompatibleTaxaAsList`): the birds resolved in
eBird/Clements, as Scythebill resolves a base sighting, a list's own taxonomy in itself.
Scythebill keys them by taxonomy objects that hash by identity, so with more than one other
taxonomy its order changes between runs; Pipit's is the birds, then the list's taxonomies in
order.

Checked against Scythebill on `queries_mammals.bsxm`, both ways round (the mammals with the
birds, the birds with the mammals): 7 trip reports (species and subspecies, AviList,
scientific names without lifers, a trip, the Trips screen) are identical in HTML, text and
Word, and 48 spreadsheets (four queries, with families off, notes and three sightings, only
countable without sp., sorted by date, subspecies and AviList) are equal.

The Word document (`report_docx.py`, a port of `DocxReportDocumentWriter`) is written as
Apache POI writes it: Pipit builds the package parts itself, and `word/document.xml` the way
XMLBeans serializes it (run properties in the order set, other properties in schema order,
attributes in the order POI sets them, `>` left unescaped in text, POI's quirks kept, such
as a second `vAlign` on rotated headings). Letter paper for the US and a few other
countries, A4 elsewhere; a species table too wide for the page gets landscape pages of its
own, and its date headings run up their columns if it's still too narrow.

- **Checked against Scythebill.** PrintOracle's trip mode writes Scythebill's HTML, plain
  text and Word document for 32 cases (27 from the Reports screen; 5 from the Trips screen,
  as `TripsBrowsePanel.tripsQueryExecutor` runs them, 3 of which Scythebill fails on) (`make_trip_report_cases.py`) on a made-up Costa Rica
  trip (`make_trip_report_fixture.py`, built to reach every part of a report). The HTML,
  text and Word `document.xml` (with its relationships) are byte-identical (the fixtures
  keep their size and SHA-256). On Eric's list (private, `PIPIT_PRIVATE_TRIP`), 534 reports
  (his saved reports, every country in two taxonomies and depths; 18 with landscape tables,
  10 with rotated headings) are identical in all three; Scythebill fails on two (a
  synthetic region).
