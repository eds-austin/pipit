# eBird and CSV (M6)

## Save for eBird (Ctrl+Shift+E on the Reports screen)

`pipit/ebird/record_format.py` is a port of Scythebill's `EBirdCsvExport` and
`EbirdExportAction`: the Reports screen's query, run in Clements (eBird's taxonomy) at group
depth (subspecies become their group or species), written as eBird Record Format CSV, the
19 columns eBird imports, no header. Scythebill's file name is suggested
("eBird-export-Washington.csv", else "eBird-export.csv").

- **Which sightings.** Left out: no location; a location that is a built-in region or private; a
  record not accepted or of uncertain ID. A sighting without a full date is written as a
  "list-building" record: 1/1/1900, Incidental, "life-list building checklist".
- **Order.** Oldest first, then in Clements order. Ties keep the order of Scythebill's
  `getAllSightings()` (`QueryResults.all_sightings()`, Java `HashMap` order).
- **Columns.** Common name (" (hybrid)" added for hybrids), genus and species (a group's
  name after the species'), count ("X" when none), notes (quotes and line breaks replaced,
  a trailing "LL: lat,long" from BirdLasser imports trimmed), the location as eBird groups it
  ("Park--Trail"), coordinates to seven decimals, M/d/yyyy and HH:mm, state and country
  from the nearest locations with eBird codes (with the United Kingdom's hyphenated codes
  split), then the visit's protocol (those eBird can't import swapped: pelagic to
  traveling, banding and nocturnal to historical, flight calls to stationary; one needing
  a start time with none to historical), observers, minutes, complete, distance in miles
  and area in acres (float32, Java's `Float.toString`), checklist comments.
- **Files.** Past 900K the rest go to "name-1.csv" and so on. Scythebill checks the bytes
  that have reached the file, which lag behind its writers' buffers;
  `JavaWriterBytes` models them (a 10,240-character `BufferedWriter`, then a UTF-8
  encoder writing 8K at a time; checked against the JDK on 3,000 lines), so files split
  at the same lines.
- **One difference.** Scythebill's export fails on a sighting with an impossible date
  (February 30, from an old import); Pipit leaves it out and says so.

**Checked against Scythebill.** PrintOracle's ebird mode runs `EbirdExportAction` on the 30
reference queries and everything in queries.bsxm, trip_report.bsxm and edge_cases.bsxm
(without its February 30 sighting): every file is byte-identical. On Eric's list (private,
`PIPIT_PRIVATE_EBIRD`), 269 exports (everything, which splits into four files, his saved
reports and every country) are identical, 281 files in all. Scythebill's own
`EBirdCsvExportTest` cases are ported (`tests/ebird`); its British-names case doesn't
apply, as Pipit writes eBird's English names.

## Save as Scythebill CSV (Ctrl+Shift+C on the Reports screen)

`pipit/csvio/scythebill_csv.py` is a port of Scythebill's `FullReportExport` and
`ScythebillCsvExportAction`: every detail of the query's sightings (in the display taxonomy,
at the screen's depth), one line each after a header, sorted by `MoreRecentComparator`
(ties in `getAllSightings()` order). Scythebill's file name is suggested
("export-<list>-<report>.csv", or today's date for a report without a name).

- **Columns.** The taxonomy first (`ScythebillCsvTaxonomyIds`: a bird taxonomy without its
  version, "clements" or "avilist", so the file still imports after the next upgrade; a list's
  own taxonomy as its ID), then names (a group's or subspecies' common name is its group's, then the
  species' scientific name and its own), the taxonomic index (a sp. or hybrid ".5" after its
  last taxon), date and time as stored, count as written, sex and age, status (as
  Scythebill exports it), breeding code, photos ("[* name](uri)" lines), notes, the
  location's coordinates as stored, its description, then region, country, state, county and
  city (display names) and the rest of its locations as "Location 1"... Then the visit's
  details once per visit, observers (abbreviations, then names), and the trip (notes once
  per trip; never an end time: Scythebill's parser keeps none).
- **"Location N" columns.** As many as the deepest location in the list needs, counted after
  Scythebill adds its predefined locations when a file opens (`populated_tree` replays
  `PredefinedLocationPopulator`), so lists with nested built-in locations get the same columns.
- **Excel-compatible** (Scythebill's import preference; `csv_excel_compatible`, off):
  spaces for line breaks.
- **All taxonomies** (Scythebill 72d735d9b, "Scythebill CSV (all taxonomies)"; Ctrl+Alt+C,
  the layers button). Offered when the list has a taxonomy of its own, and enabled when the
  query's sightings are in more than one taxonomy (the birds count as one; queries note the
  other taxonomies they match, as `noteOtherTaxonomyWithMatches` does). The query runs with
  `includeIncompatibleSightings`, and every sighting is written in the bird taxonomy shown
  (Settings' when one of the list's own is shown) if it's a bird, else in its own taxonomy,
  with that taxonomy's names, index and Taxonomy column. The sightings go in
  `getAllSightings()` order, then `getAllIncompatibleSightings()` (every other taxonomy's
  single taxa, then every one's sp.s and hybrids, taxonomies in the order first met)
  before the sort. File name "export-<list>-<report>-all.csv".

`QueryResults.all_sightings()` orders keys as Guava's `ArrayListMultimap` does: it makes
its `HashMap` with `HashMap.newHashMap(12)`, a table of 16 (found when two sp.s on Eric's
list came out swapped; checked against the JDK).

**Checked against Scythebill.** PrintOracle's csv mode: 45 exports on three lists (the 30
reference queries; everything in both taxonomies, at every depth, Excel-compatible) and 76
on `queries_mammals.bsxm` (its 34 queries and everything in its own taxonomy, and 40 as all
taxonomies, from the mammals and from the birds) are byte-identical, and 74 on Eric's list
(private, `PIPIT_PRIVATE_CSV`).

## Importing sightings (Ctrl+K, "Import sightings")

The file eBird's "Download My Data" sends (the .zip, or the `MyEBirdData.csv` in it), read
as Scythebill's `EBirdMyDataImporter` reads it and imported as `ImportController` does
(`src/pipit/imports/`). The dialog asks Scythebill's questions in turn, then shows what will
change before anything is stored. (A spreadsheet's columns are matched first; see Any
spreadsheet below.)
The keys that lead to another screen (Ctrl+1…8, Ctrl+N, Ctrl+K and so on) are off until it closes.

1. **Only the new dates?** My Data holds the whole account, so when some of its dates already
   have sightings in the list, Pipit offers just the others (Enter); if every date has, it
   asks whether to import anyway.
2. **Names Pipit didn't recognize**, one at a time: type a species and Enter picks it (its
   subspecies too, if the file names one there), or Leave out (Ctrl+L). eBird's "sp." rows
   ("duck sp.") are left out without asking, as in Scythebill.
3. **Locations Pipit couldn't place** (handwritten ones in a Scythebill CSV; see Handwritten
   places below), one at a time: an existing location (Alt+E) or a new one inside another
   (Alt+N). Next goes on, and Alt+Left goes back.
4. **Sightings already in the list** (same date, time and species): leave them out, replace
   them, or import them too.
5. **Review**: sightings to add and replace, new locations (listed), checklists, and notes (rows
   not imported, which can be saved next to the file as `<name>-failed.csv`; locations of yours
   given coordinates or a hotspot; sp. rows left out). Import makes a backup snapshot, then
   stores everything as one undo step (Ctrl+Z takes it all back).

How names and locations are matched is Scythebill's: `TaxonResolver` (exact names, near common
names, the genus, alternate names, "A/B" and "A x B"; a doubtful match is kept only if some
checklist where it was seen has it; see Near names below), `LocationShortcuts`, `LocationAliases`
and `ImportedLocation` (state and county codes, built-in counties, "Park--Trail" grouped
names), with every predefined location present as `PredefinedLocationPopulator` leaves them.
Scythebill's tables of location aliases and translated country names are in the data pack.

**Near names** follow Scythebill 21.7 (`NearCommonNames`, `NearScientificNames` and
`EditDistance`, in the `pipit.imports` modules of the same names). A letter added, dropped or
changed, or two adjacent letters swapped, is one edit. A name may have one edit in eBird's
downloads and two in the Record Format, a Scythebill CSV or a spreadsheet.

- **Common names** are compared word by word. A changed word must start with the same letter. It
  may have one edit if it has 5 letters or more, and two if it has 9 or more; a shorter word may
  only have two letters swapped ("Mute Sawn"). A plural is free, "-er", "-en", "-an" or "-ed" is
  one edit, and words may be run together or apart if nothing else differs. Accents,
  apostrophes, periods and brackets don't matter.
- **Another bird's name isn't a misspelling.** The last word can't change from one real word to
  another, so "Australian Crane" isn't Australian Crake.
- **Exact alternate names come first.** "Phillipine Collared-Dove" is an old name of Sunda
  Collared-Dove, so it's that bird, though it's also near Philippine Collared-Dove. The near one
  is chosen only if a checklist has it and none of the others. Alternate names match whatever
  their hyphens and spaces, without any "- in part".
- **Scientific names.** Within a species, a subspecies or group may have another Latin ending
  ("graellsi"); within a genus, only a species may. A species' epithet may also be misspelled,
  by the same letter counts and starting with the same letter, unless what's written is some
  taxon's real epithet. An old scientific name is looked for in its old genus only within the
  species it names.

A list's own taxonomy uses the same rules when a newer version replaces it.

Scythebill's ways, kept so the list comes out the same:
- The count is read from the fifth column, wherever "Count" is.
- The number of observers is read from the importer's second reading of the columns on (a
  typo skips it once); since it always reads them more than once, party sizes are imported.
- A protocol that needs a start time, on a checklist without one, becomes historical; one
  missing a required field (a stationary count without a duration) too.
- Locations are made for every row, even rows on dates left out; the new ones nothing uses are
  removed again, but built-in locations stay marked as used (saved, empty).
- A location of yours that gets coordinates or a hotspot moves to the end of its parent's locations
  (Scythebill replaces it with a copy).
- Checklist details are added in Java `HashMap` order of their keys.

Where Pipit differs: Scythebill counts duplicates with a Bloom filter (Pipit exactly; only
which question is asked could differ); a file without a "Number of Observers" column makes
Scythebill's import fail (Pipit imports it without party sizes); a name like "Mallard x
Mallard" makes Scythebill's import fail (Pipit imports a Mallard). Lists with observers: see
Observers below.

### Other eBird files

The same command reads the file type from its first row, as Scythebill's
`EBird.chooseImporter` does: a "Checklist Comments" column is My Data; "Row #" with "S/P"
and "LocID" is a life list (with "Countable", the 2023 form). The Record Format has no header,
so it's known by a date in its ninth column. Anything else is a spreadsheet, as every `.xlsx`
and `.xls` is. (Scythebill has a menu item for each kind instead, and takes anything else for
the Record Format.) (eBird's checklist download, which starts "Species", comes with the checklist
download in 6d.)

- **Record Format** (`EBirdImportImporter`; what eBird imports and Save for eBird writes: 19
  columns, no header). Distances are miles and areas acres (converted as Scythebill does, in
  float32); a duration of 0 counts as given (kept in memory, never written); near names
  may have two edits, a subspecies taken from the common name's last brackets or the species
  column's last word. With no country code, the location may name a country or a US or Canadian
  state, and old Birder's Diary files put a location in brackets in the comments. Scythebill
  treats it as a mass export but never narrows it to new dates, so Pipit only asks the "every
  date is in your list already" question. A location with no country Scythebill asks the user to
  locate (and may look up online); Pipit refuses the file for now.
- **Life lists** (`EBird2023LifeListImporter`, `EBirdLifeListImporter`): each species' first
  sighting, dated "05 Mar 2024" (English month names, "Sept" too), with coordinates written
  into location names ("Pond (12.34, -56.78)", "Pond - 12.34x-56.78", "Pond 12.34, -56.78").
  "Exotic" rows are introduced but not established. The older form has one name column, which
  may be the common name, the scientific name, or both ("Mallard - Anas platyrhynchos",
  "Mallard (Anas platyrhynchos)"). No date questions, no checklist details.

- **Scythebill CSV** (`ScythebillImporter`; Save as Scythebill CSV, or a spreadsheet with
  its headers, found ignoring case and spaces). A checklist's details are gathered from all
  its rows, in file order, "Complete list" true when there's no such column, a duration from
  start and end times when there's none; a location given more than one set of coordinates gets
  them in each sighting's description ("LL:lat,long"); rows without a name are skipped; no
  introduced or domestic status is added; a location that can't be made leaves its rows not
  imported, and a row with no location at all imports without one. A genus and species column
  together count as a scientific name. Taxonomies are covered under "Several taxonomies"
  below. Trips come from the trip columns (`TripImporter`): the existing
  trip holding the row's dates at its location or one above (taking its name if it has none,
  its dates if it's the only one within them, and the row's notes, links and photos), else a
  new one (Scythebill's trip IDs; one without a name is named after its location and dates,
  "Madrona Marsh, 5/2024"); only an undated sighting goes on its trip, as in Scythebill, and
  its Visit comments, when it has no Trip notes, are added to the trip's notes.
  A trip's end time isn't kept. Dates not in Scythebill's own form are read in forms guessed
  from the file (`LocalDateFormatterChooser`, `pipit/imports/date_formats.py`: dates grouped by
  separators, patterns narrowed on each group, ties by month-before-day order); as in
  Scythebill, the header's own "Date" takes part (so a month name alone reads as a month), and
  "05-Mar-2024" reads as March 2024, its "05" taken for a month. Observers come from the
  Observers and Observer Names columns (see Observers below). Places written only as
  location text are placed as below.

- **Any spreadsheet** (`SpreadsheetImporter`: a `.csv`, `.xlsx` or `.xls` with columns of its
  own). The import starts with the column page, then goes on as a Scythebill CSV does: the same
  questions, review, backup and undo step.
  - **The column page** (`ImportColumnsPanel`; `pipit/imports/column_page.py`) lists every
    column with its first values and what it's imported as. The matched ones come first, then
    those not recognized, those with ticks for a location, and those sightings don't need (a
    family, a list number). Up and Down go from column to column, Space or a letter opens a
    column's list of fields, Delete leaves the column out, and Enter goes on. The same field
    can't be chosen for two columns. Only a species is needed: a common name, a scientific name,
    or a genus and species. Without a date column, sightings have no date. A workbook with
    several sheets that aren't empty starts on which one to read; choosing another guesses its
    columns afresh.
  - **Locations seen** (Scythebill's "Place seen"; `SpreadsheetImporter`). A life list often has
    a column of ticks for each of several locations ("Essex", "Spain"). One whose header names a
    built-in location is already filled in, under "Locations seen" (see Guesses); change it or
    leave it out like any other. For the rest, choose Location seen, then type part of the
    location's name in the field below it, and Enter picks it: one of the list's, or a built-in
    one. Up and Down go through that field too. Until a location is picked, the column isn't
    imported. Two columns can't have the same location.
    - **A new location** (Scythebill's "Place not in Scythebill yet"), for a yard list: choose New
      location seen. Its name, filled in from the header, and what it's inside are asked for below
      the field; Enter goes from the name to the search, and picks there. Until it has both, the
      column isn't imported. The location is added when the import runs, so cancelling adds
      none, one that gets no sighting is removed again, and undoing the import takes it back.
      If the same parent already has a location of exactly that name, that one is used (the page
      says so): importing a yard list twice makes one yard. Scythebill's dialog also takes a kind,
      coordinates and notes. Pipit asks only for the name and parent, as for unplaced locations;
      coordinates and notes can be added later on the Locations screen, but not a kind.
    - Each tick (`1`, `x`, `X`, `Y`, `y`, `✓` or `✔`) adds a sighting of the row's species there,
      with no date, after the row's own sighting. Anything else in the column adds nothing.
    - A ticked location adds nothing when the row's own location, or another ticked one, is
      inside it: a row ticked for California and the United States adds only California.
      Built-in locations sharing an eBird code count as one (the United States is in North
      America, the West Indies and the Pacific Ocean). This never depends on the species.
    - **The species is chosen at each location** (`SightingsImporter.chooseTaxon`), from its own
      checklist: a lumped name can be another species there. Red-collared Widowbird ticked for
      South Africa and Ethiopia is Red-collared in South Africa and Red-cowled in Ethiopia. If
      the checklist has several of the species, the sighting is a "sp." of those.
    - **Ticked locations count while names are matched** (`otherLocationIds`). A doubtful name is
      kept if a ticked location's checklist has it, even when the row's own location's doesn't;
      if none has it, Pipit asks. The question lists the ticked locations after the row's own,
      and the species picked is used at all of them.
    - The same species and location is never added twice, even from two rows. A row that isn't
      imported adds none.
    - The sighting gets the row's observers, and its status by the location's checklist
      (introduced, say).
  - **Guesses** (`ColumnGuesser`; `column_guesser.py`): Scythebill's own column names, then
    other names in English, German and Spanish, then locations seen, then contents (Excel
    dates, scientific names). "Species" is the name's second word only beside a genus column. A
    short header like "H" counts only over a column of check marks.
    - **A location seen** (`PlaceHeaders`; `location_headers.py`) is a header that, read as
      handwritten location text (see below), is wholly one built-in location: "Spain",
      "S Africa", "UAE", "Hawai'i". "Kruger, South Africa" and "W Pal" aren't. "British",
      "British list" and "Britain" are the United Kingdom. Guessing adds no locations, and
      never picks one of the list's own.
    - The column must be mostly (80%) ticks, marks for "not seen" (`0`, `N`, `n`, `-`) and the
      ticks' total, so "Spain" over numbers of birds isn't guessed.
    - A header that could be several locations ("Essex", in England and in several US states)
      is settled by the other location columns: it's the one in the country with at least twice
      as many ticks as any other candidate's. With no such country, or two candidates in it, the
      column stays not recognized. England counts as the United Kingdom.
    - When two headers name the same location, the first gets it.
  - **The table** (`SpreadsheetTable`; `spreadsheet.py`): title lines above the header are
    dropped, a CSV may be separated by semicolons or tabs, and a workbook's dates are read as
    dates whatever their format. Other cells are read as the text they show (`sheet_text.py`).
  - **The rows** (`ColumnMapping`; `columns.py`) are written as a Scythebill CSV's, which
    `ScythebillCsvFile` reads. Check marks ("x", "✓") in a yes/no column are Yes. A row with an
    end date after its date is a trip, and its sighting goes on the trip. A Taxonomy column
    isn't read: everything goes into the taxonomy shown. Rows not imported are saved with
    Scythebill's column names, so once corrected they import as a Scythebill CSV.

  Scythebill's way, kept: a trip's dates written as text are read in Scythebill's own form
  (2024-04-13), or a form used by rows that aren't trips. If only trips use the form
  "15.09.2023", those rows aren't imported. Excel's own dates aren't affected.

  Where Pipit differs: a formula is read as the value saved in the file (Scythebill works it
  out again), so one no spreadsheet program has calculated is blank. A CSV that isn't UTF-8 or
  UTF-16 is read as Windows-1252, where Scythebill guesses among many character sets from the
  letters used. Text quoted inside a date's format is shown without its quotes. The United
  States in two of its regions counts as the same location chosen twice; Scythebill lets both
  be chosen, and then a row ticked for both adds neither. Scythebill also takes a US state for
  the country with its two letters (California and Canada are both "CA"; 26 pairs), so a row
  ticked for both adds neither, and one first seen in Indiana adds no sighting for a tick in
  India. Pipit adds them.

- **Several taxonomies** (Scythebill CSV's Taxonomy column, Scythebill 8071a92cd;
  `taxonomy_for_column_value` in `pipit/imports/scythebill_csv.py`). The column holds
  `clements` or `avilist` with no version, or a list's own taxonomy's ID; it's part of a
  row's key, so the same names in two taxonomies are two taxa. The import's taxonomy (the
  bird taxonomy shown) is matched by its exact ID first. A file naming one taxonomy goes into
  the one shown, except that a bird file keeps the bird taxonomy it names (an AviList file
  stays AviList). In a file naming several, bird rows go into the bird taxonomy they name and
  the others into the list's taxonomy with that ID; a row naming none goes into the one shown.
  Each name is read in its row's taxonomy, with that taxonomy's checklists (a mammal at a new
  place in Kenya is checked against the mammals' Kenya checklist). The names left to resolve
  come one taxonomy after another, the one shown first, and each is searched in its own
  taxonomy, with a badge naming it. Repeats on one checklist merge only within a taxonomy,
  and duplicates are compared within each taxonomy. Handwritten places use only the shown
  taxonomy's species as evidence, and sp. to resolve afterwards are only birds'. The review
  counts the sightings in each taxonomy, birds first.
  A row in a taxonomy the list doesn't have isn't imported. It's counted and named in the
  review, and saved with the rows not imported, but it isn't a failure. Before
  importing, Pipit offers to download the world taxonomies the file needs
  (`MissingTaxonomyDownloads`; `pipit_taxonomy.taxa.downloads`). Each one downloaded is added to the
  list as its own undo step, before the import's. One that can't be downloaded is reported,
  and its rows aren't imported.

- **A country that's missing or not recognized** (`ImportedLocation.setCodesUsingLatLong`), in
  a row with some other place column filled in, is taken from the row's coordinates, with the
  state when there is one: "Zzyzxland" at 48.8635, 2.327 is Île-de-France, France. The nearest
  land within about 200 nautical miles counts, and nothing is sent anywhere (see "The country
  and state at coordinates" in [DATA_PACK.md](DATA_PACK.md)). A country Pipit knows stays, even
  if the coordinates are elsewhere.
- **Handwritten places** (Scythebill CSV rows with Location text but no region, country,
  state, county or city: "Lodge Trail, Sabah, Borneo"; `FreeformLocationParser` and
  `FreeformLocationResolver`, in `pipit/imports/freeform.py`). All such rows are placed
  together, after the file's other places, from the text and the rest of the file:
  - **The text.** Its parts, most specific first, are matched to built-in places by name
    (and each name of "Cuzco [Cusco]" or "Madrid, Comunidad de"), alias
    (`location-aliases.csv`: "Lincs.", "Sussex", "Menorca", "Borneo"), code ("CA",
    "W.A."), "S Africa", "Los Angeles Co.", "Aus.", and for the last part a misspelled
    country ("Tiawan"). Accents and strokes don't matter ("Lodzkie" is Łódzkie). "Near",
    "West of", "En route to" and so on are looked through, and
    "Some Site. Peru" is tried when nothing else matches. The most specific part that
    agrees with the parts after it is the built-in place (a place also agrees with one it used
    to be inside: "Hugh Town, Isles of Scilly, Cornwall", `FORMER_PARENT_CODES`); the parts
    before it become
    places of your own inside it, or built-in ones of that name ("San Diego, California" is
    San Diego County). A place of yours from before the import with the same name anywhere
    inside it is reused.
  - **Coordinates.** Text naming no known place goes inside the state or country at its first
    row's coordinates, when there is one there: "Back garden" at 48.8635, 2.327 is in
    Île-de-France, France (`FreeformLocationResolver.placeByLatLong`, with the same lookup as
    a missing country, above).
  - **The rest of the file.** A name of several places ("Kent") is settled by the
    countries the file names elsewhere, then by where it places rows on the nearest days
    within a week, then by which place's surroundings it uses far more. Text the species
    seen there contradict (five or more species with known ranges, more than a few off the
    place's checklists) isn't placed. Text naming no known place, and not placed by its
    coordinates ("Hotel garden"), is placed where two of these agree on a country and none
    disagrees: the nearest days' places, the species' checklists (in countries the file
    names), and the same site written elsewhere with more to it ("Nr Carara" goes beside
    Carara).
  - **Spellings.** Within one place, names one or two letters apart ("Madrona Marssh") and
    written in agreeing paths become one place, under the most used spelling, with "Also
    written as: …" in its description; names differing in a direction, a number or words
    like "Upper" stay apart.

  - **Unplaced locations.** Pipit then asks where each one it couldn't place is
    (`ImportResolveLocationsPanel`; `pipit/imports/unplaced.py`), showing the text as written
    and the file's dates and species there. It starts on an existing location when any
    matches the name (chosen already, if just one is called exactly that), else on a new
    one with the name and any suggested parent filled in. New locations answered on one page
    can be chosen on the others; one with the name of a location already there is that
    location. They're added with the import, so cancelling adds nothing.

    When the location's first row has coordinates, the page shows and uses them:
    - The first page suggests the state or country there as the parent, if the text didn't
      suggest one. Only the first does, as in Scythebill.
    - Existing locations that have coordinates show how far away they are, in km as in
      Scythebill.
    - A location without a name is offered the ten nearest within 50 km instead of matches
      (`ClosestLocations`). The page starts on the nearest if it's closer than 5 km, else on a
      new location. Alt+E shows the nearest. No file Pipit reads has such a location yet:
      handwritten text always gives a name.
    - A new location gets the coordinates. One that's already there keeps its own.
      Where Pipit differs: the coordinates can be changed on Scythebill's page; Pipit only shows them.

- **A checklist downloaded from eBird** (`EBirdChecklistImporter`; "Download" on a
  checklist's page, S123….csv, with headers and dates in any of eBird's languages; durations
  like "1 hour(s), 35 minute(s)", distances in miles or kilometers, areas in acres or
  hectares). The file doesn't say where the checklist was, so — only when eBird access is on
  in Settings, with the user's own API key (kept in the system keyring, never in Pipit's
  settings) — Pipit asks api.ebird.org for the checklist (its state and location) and then the
  location (its county), sending nothing but the checklist and location IDs and the key.
  Scythebill asks through its own server; Pipit asks eBird directly, the same two requests
  (`pipit/ebird/api.py`). Without an answer, Scythebill finds the country from coordinates in
  the location's name or asks where the location is; Pipit refuses the file, saying to turn eBird
  access on.

The same setting and key let a new location take its name, coordinates and ID from a matching eBird hotspot (`pipit/ebird/hotspots.py`, see ENTERING.md): Pipit then sends the key and the code of the state or county the location is in, and nothing else.

Found on the way: Scythebill dates an undated sighting on a trip by the trip's start, for
duplicates too; and when the import's clean-up removes a new location nothing ended up using,
its checklist details move to the location above (`ReportSet.deleteLocation`). Pipit does both.
When an import removes sightings (overwriting duplicates), a trip left without any is
deleted, as Scythebill's mutator does since 7973e567c.

### Observers

Ported from Scythebill's `UserFieldMapper`, `ImportChooseUsersPanel` and
`ImportController.checkDuplicatesWithUsers` (`pipit/imports/observers.py`,
`pipit/imports/session.py`).

- **A file that names observers** (Scythebill CSV's Observers and Observer Names columns):
  the Observers are abbreviations, split on commas, slashes and spaces; each is the list's
  observer with that abbreviation, else a new one with it and the name at the same place in
  Observer Names (one per line), if there is one. With names alone, each is the list's
  observer of that name, else a new one with an abbreviation of its own (as Settings suggests
  one). New observers get IDs from their names as Scythebill gives them, so an observer
  re-imported into another list may get another ID ("Eric W" is `erw`). A name is matched as
  the file writes it, spaces and all, so "Gil   Hart" and "Gil Hart" become two observers, as
  in Scythebill; an abbreviation with a line break in it makes its row fail. A list without
  observers gets them this way.
- **A list with observers, and a file that doesn't say who saw them**: Pipit asks, as
  Scythebill's choose-observers page does. Who starts from the list's chosen observers (Enter
  sightings' Who); add them by typing, as in Who, or type a new observer's name (the
  abbreviation is suggested) and press Enter or Add. Continue needs at least one (Scythebill's
  OK does nothing without one). The choice becomes the list's chosen observers, as in
  Scythebill. Where Pipit differs: the choice and any new observers are stored with the import
  (one undo step), so cancelling the import leaves the list as it was; Scythebill keeps the
  choice once OK is pressed.
- **Sightings the list already has** (same date, time and species), in a list with observers
  (or one the file is giving observers): when every match has the same observers or fewer, the
  usual question; when some have others, Pipit first asks, if some matches are at other places
  (Scythebill says how many: all, a few, many, most, nearly all), whether those are **Separate
  sightings** (the default) or **Same sightings**. Then, unless separating left nothing to ask
  (no matches left, or only ones with the same observers or fewer, which are left out): **Merge
  observers** (the default: the list's sighting gets the imported one's observers too, and
  moves to the end of the list, as Scythebill re-adds it; an identical one is left out),
  **Replace with these** or **Keep your list's**. Each is ported as Scythebill does it,
  including which of several matching sightings counts (the last in the list).

**Checked against Scythebill.** `tools/oracle/ImportOracle.java` runs Scythebill's importer
with the choices made in advance and saves the list. 98 cases on made-up files
(`tools/oracle/make_import_fixtures.py`): My Data (every protocol, groups, forms, subspecies,
sp., slash and hybrid names, repeated rows, an unknown name, built-in counties, a county the
list has under another name, a bad date), the Record Format (a file of edge cases, one with a
location without a country, and `trip_report.bsxm`'s own Save for eBird imported back), both
life lists and Scythebill CSV (files of edge cases and of dates in other forms, and five fixture lists' own Save as
Scythebill CSV via `tools/oracle/export_scythebill_csv.py`, trips included; and files with a
Taxonomy column naming several taxonomies, only AviList and only mammals, into
`visits_mammals.bsxm` and a new list, each duplicate answer and AviList; and undated rows' Visit
comments as trip notes) and checklist downloads (English and German, a hotspot, a personal location,
an area count, and one eBird can't location; eBird's answers recorded in
`tests/fixtures/imports/ebird_api`, which the oracle serves to Scythebill's own API code from a
local server), into a new list and into `trip_report.bsxm` (only new dates, all dates, drop,
replace, AviList), come out byte-identical, with the same counts; each is also stored,
exported and undone. With observers (19 of them): a Scythebill CSV naming observers in every
way above (`observers.scythebill.csv`), into a new list and the trip list with its
observers; `trip_report.bsxm`'s own CSV with observers into a new list, back into itself,
and into the list without observers (other places kept apart or not, each of the three
answers, and in AviList); the CSV without observers into the list with them, observers
chosen (each answer, and AviList); and My Data into it, where the matches are at other
places (separate or same, then merge or keep). Handwritten places (`freeform*.scythebill.csv`):
every rule above into a new list (and in AviList) and into the trip list (reusing its places);
eBird's late-2026 places under their old and new names (`freeform_places_2026`); text placed
by its coordinates (`freeform_coordinates`); and two files Scythebill can't place in full
(one with coordinates), where it lists the same locations, with the same suggested parents,
that Pipit asks about (ImportOracle stops there and lists them, in order, so importing with
the answers is covered by Pipit's own tests; the nearest locations are checked on their own,
by `NearestOracle.java`). Spreadsheets (22 of the
cases; `tools/oracle/make_spreadsheet_fixtures.py`): one sheet as `.csv`, `.xlsx` and `.xls`,
with its columns as guessed (in AviList too) and changed, a second sheet without dates, trips
in a German semicolon CSV, and numbers and dates in 39 formats; and a life list with
ticks for locations inside others (`locations_seen.csv`), into a new list (in AviList too) and
into the trip list, with ticks for its own locations, with and without its observers; and one whose
headers say which locations (`locations_guessed.csv`), with ambiguous ones, as guessed; a yard
list with new locations (`yard_list.csv`); and a life list with lumped names that are other
species at some of the locations ticked (`lumped_names.csv`), in AviList too, and with a name
chosen by hand. The
guesses and the rows made from the columns must equal Scythebill's too.
21 more on files made from Eric's list (private,
`PIPIT_PRIVATE_IMPORT`): My Data (`tools/oracle/my_data_from_list.py`, 8,397 rows), his whole
list through Save for eBird (23,632 rows) and Save as Scythebill CSV, and his life list
(`... life`, 3,546 species), into a
new list, into his own (drop, replace, import all) and into the trip list.
