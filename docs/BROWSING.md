# Browsing: species, locations, trips and taxonomies

Species and Locations came with M4; Trips and custom checklists with M4.1; the Taxonomies screen with M8.

## Species (Ctrl+3)

Three panes: the taxonomy being browsed (see Taxonomies) as a list, the chosen species' sightings, and the chosen sighting.

- **List.** Families are headings. Each species shows its number of sightings, bold when seen and italic when not, as in Scythebill. "Seen only" (Ctrl+Shift+A) switches between what you've seen and the whole taxonomy. Filter with Ctrl+F or `/`, or just start typing; it matches common and scientific names. A species' four-letter banding code (`spno` for Spotted Nothura; see "Suggestions are ranked" in ENTERING.md) lists that species first, under a "Banding code" heading, and chooses it; names containing the letters follow (#63). Entries come from the same roll-up as the Locations screen: subspecies and groups count as their species, and a sp., hybrid or genus-level record is its own entry where it falls in taxonomic order. Only that taxonomy's sightings are listed: the birds, or one of the list's own taxonomies (mammals), never both.
- **Sightings.** Newest first, with location, time and count. A caption line shows the record when it is narrower than the entry (a subspecies, or in AviList an AviList subspecies sp.), plus flags, status, trip and notes. In AviList, Scythebill's Andean Duck is listed under Ruddy Duck, because AviList treats it as a sp. of two Ruddy Duck subspecies.
- **The sighting.** Count (empty or "x" for present), status, breeding code, notes and the six flags, with Scythebill's labels. Badges above them show what it was recorded as, when that's narrower than the entry, and its trip; long names wrap inside the pane (#139). Enter or Ctrl+S saves as one undo step and returns to the list. Esc puts the fields back. "Edit its visit" (Ctrl+E) opens the visit in Enter sightings, which is where location, date and species change, as in Scythebill (or move it by cut and paste, below). Ctrl+Delete deletes the sighting (its observers and photos go with it, and Ctrl+Z brings it all back). A trip it was part of that has no sightings left is deleted too, as Scythebill does after any change that removes sightings (`deleteEmptiedTrips`, Scythebill 7973e567c); so is one emptied by editing it in Enter sightings, deleting a taxonomy or an observer's sightings, or an import's overwrite.

Speed on Eric's list (3,495 species seen; 11,650 in AviList): the whole-list roll-up takes 0.15 s after each change, and a filter change 0.13 s. Moving through all 11,650 rows, including a full redraw, stays within 20 ms for each step: End, Home, PageDown, Down.

### Moving sightings (Ctrl+X, Ctrl+V)

Cut and paste moves sightings without reopening their visits (#38, after Scythebill b50890c4f, 1e30fc3fa and 12381920b). There is no drag.

- **Cut.** Ctrl+X in the sightings (here or in the checklist status report) cuts the chosen one, and again takes it out of the cut. Shift+Up/Down cut as they move. Cutting only marks sightings: they're shown faint with a CUT badge, the status bar counts them, and nothing in the list changes until the paste. The cut builds up across species and screens, and ends with the paste. "Clear cut" (Ctrl+K) drops it. Another list clears it, and a cut sighting that's deleted or undone drops out of it. It isn't kept across a restart.
- **Paste onto a species.** Ctrl+V in the species list moves the cut sightings to the chosen species, as one undo step. Location, date and trip stay the same. A sighting already of that species, or a subspecies or group of it, is left as it is (`PastedSightings.isAlreadyOf`). If the sightings that would change are of two or more species, Pipit asks first ("Change 3 sightings of 2 species to Mallard?"). If nothing would change, nothing happens and the cut stays. Sightings of one of the list's own taxonomies only go to a species of that taxonomy. To paste onto a species you haven't seen, turn off "Seen only" (Ctrl+Shift+A).
- **Merging.** A moved sighting going where its species already has one merges into it, as Scythebill's `PastedSightings.plan` does. "Where" means the same visit (location, date and time, whatever trip), or for a sighting with no visit, the same trip and location. The merge follows `Sighting.mergeWith`: flags are combined, heard only stays only if both were, two counts are added (one count is kept), the first breeding code and the most countable status win, notes are joined, and photos (one of each file) and observers are combined. The status bar says how many merged and how many were already there. A trip left with no sightings is deleted, and the status bar names it. Ctrl+Z brings back everything.

- **Paste onto a location.** Ctrl+V in the Locations tree moves the cut sightings to the chosen location, as one undo step. Species, date, time and trip stay the same. A sighting already at that location (not one inside it) is left as it is. One landing on a visit that already has its species merges into it, as above. A visit left with no sightings loses its details (protocol, duration, comments); they don't follow the sightings, unlike Scythebill's drop on a location, which copies them to the new visit when it has none. A trip left with no sightings, such as one whose place the sightings have left, is deleted.
- **Paste onto a trip.** Ctrl+V in the Trips list files the cut sightings into the chosen trip, whatever its dates, as one undo step (Scythebill's `PastedSightings.fileIntoTrip`). Each is attached to the trip, its date and time are cleared so it takes the trip's dates, and it goes to the trip's location if the trip has one (otherwise it keeps its own). Its species stays. A sighting already part of the trip (attached to it, or inside its location within its dates) is left as it is. One landing where its species already has an undated sighting on the trip at that location merges into it, as above. A visit left with no sightings loses its details, and a trip left with no sightings is deleted.

Upstream's drop on a location only adds the moved sightings, without merging; Pipit merges them as every other paste does (#38).


## Locations (Ctrl+4)

Three panes: the location tree, what was seen in the chosen location, and the location itself.

- **Tree.** Every location in list order, with the number of species seen in it and in every location inside it, counted as the Reports screen counts them (countable sightings only, at species level, so an escaped bird or a sp. of two species doesn't count). Continents start open. Filter with Ctrl+F or `/`, or just start typing: matches stay visible with the locations they are in. Adding, renaming, merging or deleting a location keeps the filter, unless it would hide the location that's then chosen; in that case it clears.
- **Seen in.** One row per species in the taxonomy being browsed (AviList, eBird/Clements, or one of the list's own), in taxonomic order, with its number of sightings and the first and latest dates. The species total above it is the tree's number; the list can be a little longer, since it also shows species seen only in sightings that don't count. Subspecies and groups count as their species. A sp. or hybrid row stays its own row and doesn't add to the species total. Browsing one of the list's own taxonomies, the tree counts its species in each location from every sighting (Reports' countability rules are for birds). The pane refreshes 120 ms after the selection settles, so holding an arrow key stays smooth.
- **The location.** Kind, built-in status, eBird code, coordinates, hotspot, notes, the actions with their keys, and its own visits: every date (and start time) with a sighting at the location itself, as Scythebill's `VisitInfoKey`, newest first, with the number of sightings and, for a visit with checklist details, its protocol, effort and a Complete badge (below the date when the pane is too narrow for both on one line). Long coordinates wrap. Ctrl+E goes into the visits, and Enter (or a click) opens one in Enter sightings for editing (see ENTERING.md). Space marks visits for a trip, and T makes it (see "Trips from visits" below). A second tab lists its trips (see "Trips at a location" below).

**New location** (Insert) asks for a name and, optionally, the kind of location. With eBird turned on in Settings, the hotspots matching the name in that state or county are listed as you type: Down goes into them, and Enter adds the location as that hotspot (its name, coordinates and ID), inside the hotspot's county when that's a built-in location, created if need be, all in one undo step. Enter in the name field adds the name as typed. The rules are those of the Enter screen (see "eBird hotspots for a new location" in ENTERING.md).

Keys: Up/Down choose; Right opens a location (again: the first location inside); Left closes it (again: goes up); Enter or Tab into the species list, Esc or Shift+Tab back; Insert new location inside; F2 edit; Delete; Ctrl+M move; Ctrl+Shift+M merge; Ctrl+E into the visits; Ctrl+R into the trips; Left and Right between the two; Ctrl+V pastes cut sightings (see Moving sightings). All are in F1.

### Trips at a location

The Trips tab lists the trips at the location or anywhere inside it, saved and inferred, newest first, as Scythebill's Locations screen does (`LocationBrowsePanel.tripsIn`; `trips_at` in `pipit.browse.trips`). A trip without a location is at none. Inferred trips are marked Inferred (see Inferred trips on the screen). They're worked out in the background while the screen is showing, so the first ones can take a moment to appear, and the trip chosen stays chosen when new ones do.

- **Enter** (or a double click) opens a saved trip in Enter sightings, as it does a visit. An inferred trip has no list of its own, so it opens on Trips, where the first edit saves it.
- **Ctrl+V** on a trip files the cut sightings into it, as on Trips. An inferred trip is saved first, in the same undo step. In the tree, Ctrl+V moves them to the location. Paste in the palette (Ctrl+K) does whichever of the two applies: the trip if the trips had the keys, and otherwise the location. If the chosen trip goes, no other is chosen for it.

Scythebill lists the trips above the species, with each trip's species inside it and its form beside them. Pipit shows a trip's species and form only on Trips, which already has both, so there is one place to edit a trip.

### Changes follow Scythebill's rules

Each change is one undoable action (one Ctrl+Z), using `pipit.storage.location_ops`. Each one was checked against Scythebill's own result on the locations fixture (`tools/oracle/LocationOps.java`, see docs/TESTING.md):

- **Delete** only a location with nothing inside it. Built-in locations with an eBird code can't be deleted, apart from Scythebill's short allowlist. Its sightings move to the location it is in and go to the end of the list, as Scythebill re-adds them. Its visits move too, unless the parent already has a visit at that date and time, in which case they are dropped (as in Scythebill). Its trips move as well, and its own checklist is removed.
- **Merge** moves everything (sightings, visits, trips, locations inside it) into the chosen location. A location inside that has the same name as one already there is merged into it too.
- **Move** into another location. If a location with the same name is already there, the two are merged.
- **Edit** coordinates (both or neither), notes, private flag and eBird hotspot. Only your own locations can be renamed. A new name must not clash with a sibling.
- Built-in locations can't be moved or merged away from the screen. They mirror eBird's regions.

### A location's own checklist (Ctrl+L)

"Edit its checklist" (or "Start a checklist") opens Scythebill's checklist editor: the species in taxonomic order with their status. Up and Down choose a species. Digits 0–7 set its status, in Scythebill's order and words (Regular, Introduced, Provisionally introduced, Not established, Rarity, Rarity from introduced pop., Endemic, Extinct). Delete takes it off. Typing (or Ctrl+J) adds a species, and Enter adds the match. Nothing is stored until Ctrl+S, which saves as one undo step. Esc closes, asking twice if there are unsaved changes. "Delete checklist" removes it, and the location then uses the checklist of the location it is in.

Saved as Scythebill saves them (`EditChecklistPanel`): it rebuilds the checklist as a Java `HashMap` and writes it in that map's order, not the order shown. Pipit reproduces that order (`pipit.domain.java_hash`: Java string and list hashes, Guava's `newHashMapWithExpectedSize`, `HashMap` buckets). Five cases match Scythebill byte for byte (`tools/oracle/ChecklistOps.java`). On Eric's list, re-saving all 18 checklists (7,952 entries, in AviList) unchanged gives exactly Scythebill's file. A new checklist goes after the others.

**Starting a checklist** for a location without one asks how (Up/Down, Enter): **from your sightings there**, with how many species that gives, **from text** you paste, **from eBird**, or **empty**. From your sightings is Scythebill's "Start with your sightings" (`CreateChecklistPanel.yourSightings`): every sighting in the location or inside it, by any observer, in eBird/Clements down to subspecies. Each taxon found gives its species (a sp. or hybrid of several species stays one), with the status of its first sighting that decides one: plain or "better view desired" gives Regular, introduced Introduced, provisionally introduced Provisionally introduced, and "introduced, not established" Not established; uncertain, not accepted, domestic, restrained, poor views, dead, not by me and signs decide nothing. A later subspecies or sp. of the same species replaces the status, as Scythebill's map does. Unlike Scythebill, which saves it at once, the editor opens filled and nothing is stored until Ctrl+S. Saved, it is byte-identical to Scythebill's Create followed by its editor's OK (eight oracle cases, `tools/oracle/ChecklistOps.java` "sightings:LOC").

**From text** is Scythebill's copy-and-paste auto-magic (`CreateChecklistFromTextPanel` and its `FindSpeciesInText`, in `pipit.browse.checklist_sources`). Paste a species list or a trip report and press Find species (Ctrl+Enter). The species it recognizes are taken out of the text, so what's left shows what it missed.

- It reads up to five words at a time, longest name first, so "Black-and-white Hawk-Eagle" isn't taken for a shorter name inside it. Plurals ("Mallards", "Canada Geese") and spellings such as "gray" for "grey" are found. "Great Egret/Snowy Egret" is a sp., and "Snow Goose x Ross's Goose" a hybrid.
- The first press looks for exact common and scientific names in the taxonomy shown. Pressed again on what's left, it tries alternate names, as Scythebill's Try harder does: common names first ("Gray Jay" for Canada Jay, "Brent Goose" for Brant), then scientific names ("Wilsonia pusilla" for Wilson's Warbler). Misspelled names aren't looked for. Typing or pasting more starts again with exact names, and the species found add up.
- A name that several species share is never taken ("Mew Gull" in Clements, "Common Mapwing"), and a one-word alternate ("Oldsquaw") isn't looked for.
- When a location the new checklist's location is inside has a checklist (its own or a built-in one), only that checklist's species are looked for, and each takes its status there, except that endemic there is Regular here. Otherwise every species is Regular.
- Ctrl+S opens the editor with them, unsaved, as above.

Seven oracle cases (`ChecklistOps.java` "text:LOC") match Scythebill byte for byte, along with the text left after each press: real text in Clements and AviList, pressed once, twice, and with more text added; old scientific names; under a custom checklist; and under a one-species one. The cases of Scythebill's own `FindSpeciesInTextTest` that use these searches pass too.

**From eBird** is Scythebill's eBird Species List API (`EBirdSpeciesListApi`). It's offered for a location with an eBird hotspot ID or an eBird region code, and it needs eBird turned on, with your key, in Settings. Pipit asks eBird directly (`product/spplist/{hotspot or region}`), where Scythebill goes through its own server. Each species eBird lists is kept only if the nearest built-in checklist has it, with that checklist's status (endemic included), so rarities and escapes drop out. If there's no built-in checklist above, every species is Regular. The editor then opens with them, unsaved. Two oracle cases (`ChecklistOps.java` "ebird:LOC", with eBird's answer given) match Scythebill byte for byte.



`location_closure` (schema 3) holds every (ancestor, descendant, depth) pair, so "everything in this location" is one join. Triggers keep it current on insert, delete and re-parenting, including while undo and redo replay their statements. It isn't journaled itself. The integrity check on open compares it with a fresh walk of the tree. The location-operations fuzz test checks it after every random add, move, merge, delete and rename, and after every undo and redo.

### Speed (Eric's list: 674 locations, 23,813 sightings)

The tree builds in 8 ms. The largest "seen in" (North America, about 1,100 rows) takes under 0.1 s.

## Trips (Ctrl+5)

Three panes: trips, the species seen on the chosen trip, and the trip itself.

- **Trips** newest first, in Scythebill's order (`comparePartialDates` reversed), with the inferred ones among them, marked Inferred (see Inferred trips on the screen). Filter by name or notes with Ctrl+F or `/`, or just start typing.
- **Species seen on the trip**: its own sightings, plus any sighting inside its location (anywhere, if it has none) within its dates (Scythebill's `isPartOfTrip`, with `afterOrEquals` / `beforeOrEquals` ported). An undated sighting on a trip takes the trip's dates. Elsewhere it shows as "1 Jul 2026 – 8 Jul 2026", as Scythebill's detailed rows do.
- **The trip**: F2 edits name, dates (partial dates such as "2025-05" work) and notes, and Ctrl+P chooses its location. Enter or Ctrl+S saves as one undo step. Ctrl+Delete deletes it.
- **Its list**: Ctrl+E (or "Edit its list") opens it in Enter sightings, to add, change or remove the birds recorded at the trip's location with no date of their own (see ENTERING.md).

Changes follow Scythebill (`tools/oracle/TripOps.java`, nine cases byte-identical, two of them new trips):

- **Edit** (`TripInfoBrowsePanel.save`): the end may not come before the start. Empty notes are removed. A new location moves the trip's sightings at its old location to the new one, at the end of the list. Sightings inside the old location, or elsewhere, stay.
- **Delete** (`ReportSet.deleteTrips`): no sighting is deleted. Each loses the trip and goes to the end of the list. An undated one gets the date the trip's start and end share (`getCommonPartialDate`: 1–8 July 2026 gives "2026-07"), or else the start year. Links and photos go with the trip.

- **New trip** (Insert, or "New trip" on an empty screen): the trip's form, empty. Type the name and dates, Ctrl+P chooses its location, Enter or Ctrl+S adds it, Esc cancels. It needs a name and both dates. It is added after the other trips with an ID from its name and no times, as Scythebill's `Trips.newTripBuilder` makes one (byte-identical on two oracle cases). No sighting changes: the trip shows those inside its location within its dates, and its list can then be entered with Ctrl+E.

A trip can also be made in Enter sightings, with its list (Alt+T, see ENTERING.md).

**Merging trips.** Space marks trips in the list (again takes the mark off; marks stay while you filter), and Ctrl+Shift+M (or Merge trips…) shows the trip they'll make; Enter merges them. The new trip is Scythebill's Merge trips (`TripUtils.mergeTrips`), from the trips in the order you marked them: their names joined with ", " (each once), their notes on separate lines, the earliest start (with its start time; "2010-10" doesn't count as before "2010-10-05") and the latest end, the place they're all in (none if one of them has no place, or they share none), their links, and their photos (each once). It's added after the other trips, with an ID from its name.

Unlike Scythebill, Pipit then deletes the merged trips: Scythebill only adds the new trip (the code that removed the old ones is commented out), so its "merge" leaves three trips where there were two. Their sightings, dated or not, move to the new trip and to the end of the list, as Scythebill's `deleteTrips` with a replacement trip moves them. A trip without a name adds none (Scythebill's merge fails on one). Ctrl+Z undoes the whole merge. Four cases are byte-identical to Scythebill's `mergeTrips` followed by `deleteTrips` (`tools/oracle/TripOps.java` "merge"), and five more with inferred trips, of which nothing is deleted, as they aren't in the list.

**Pasting sightings.** Ctrl+V in the list files the cut sightings into the chosen trip (see Moving sightings).

### Trips from visits

Trips can be made from visits already recorded, with Scythebill's rules (`pipit.storage.visit_trips`; `tools/oracle/TripOps.java` "convert", "group" and "auto", eight cases byte-identical). Each is one undo step, and the status bar names the new trip.

- **Convert to a trip** (Locations, a visit with nothing marked, T): Scythebill's Convert to a trip. A trip on that day at that location, from the visit's start time, named "Lake Merritt, 1/1/26", with the visit's comments as its notes. The visit's sightings become the trip's, with no date or time of their own, and go to the end of the list. The dialog warns when the visit has checklist details beyond its comments (a distance, an area, a complete checklist, or a protocol other than incidental or historical), as Scythebill does. The details stay in the file, as Scythebill keeps them, though no sighting is on the visit any more.
- **Make a trip of marked visits** (Locations, Space on each visit, T): Scythebill's Create trip. Marks stay while you choose other locations, so a trip can take in visits at several. The trip runs from the first visit (its date and start time) to the last, at the location they are all in (none if they share none), and is named "United States, 1/2026-5/2026". No sighting changes: the trip shows those inside its location within its dates.
- **Trips from visits…** (Trips, Ctrl+Shift+T): Scythebill's Automatically create trips. The visits in order become trips: a run of visits less than a month apart that share a location (at any level, up to a country) is one trip, at the location they share, named for it and its dates. Days already on a trip are left alone, and so are your sightings. Type part of a location's name and Enter to leave it out, with every location inside it; the dialog counts the trips as you go, and Enter with nothing typed creates them.

Where Pipit differs from Scythebill, on purpose:

- **Automatic trips stay.** Scythebill removed Automatically create trips when it added inferred trips and Browse by date (`aa4e37b83`, December 2026). Pipit keeps Trips from visits… beside its inferred trips (#122).
- **No end time.** Scythebill gives a trip made from visits an end time (the last visit's start time plus its duration), but its own reader loads a trip's end time as its start time, so the next save would change the trip. Pipit leaves it out, as it does for trips entered in Enter sightings.
- **The last automatic trip.** Scythebill's `AutomaticTripsDialog.buildTrips` never adds the run of visits it is on when the visits end, so the latest trip is never made. Pipit makes it. The oracle has the fix, so the cases still compare byte for byte.

### Inferred trips

`pipit.inference` works out home areas and trips from the sightings, as Scythebill does (its `sighting/inference` package). The home areas dialog (below) shows and edits the home areas, and Trips, Locations and the timeline list the trips. Nothing it finds is stored in the list until you save it.

- **Home areas** (`home_areas.py`): for each month, the most specific place (a country down to a park) holding at least 60% of the days with sightings in the year around it. A place becomes home after six such months in a row. The user's own areas come first, and suggestions fill the months those don't cover.
- **Local days** (`trips.py`): every place seen that day is inside a home area, or within the local distance of the average position of the user's places there. A place that contains the home ("California") says nothing either way.
- **Inferred trips**: the other days, grouped. A trip ends at a local day, a day on a saved trip, or a gap of more than 14 days. Abroad it also ends at a move to another region. In a home country it ends at a jump of more than 500 km, or more than 3 quiet days and then a jump beyond the local distance. A trip needs at least two visits; less is a lone visit.
- **Names** (`trip_names.py`): the place, or pair of places, holding at least 90% of the days: "Sabah, Malaysia", "Peru and Ecuador", or a county in the home state.
- **Where places are** (`places.py`): a location's own coordinates, else the average of those inside it, else a point inside its outline on the map, from the data pack (see [DATA_PACK.md](DATA_PACK.md)), else those of the nearest location around it.
- **Settings** (`settings.py`): the user's home areas, local distance and hidden days, read from the list's preferences, where Scythebill keeps them (`TripInferencePreferences`). Unreadable entries are skipped, and one of the wrong type resets them all, as in Scythebill.

The results are identical to Scythebill's on a made-up list of twelve years, with seven sets of settings (`tools/oracle/InferenceOracle.java`). Two differences, both only with damaged data: an impossible date such as 30 February is ignored, where Scythebill fails; and a local distance that isn't a usable number counts as not set, where Scythebill fails or makes everything local.

### Inferred trips on the screen

Trips lists the inferred trips by date among the saved ones, as Scythebill's Browse by date does (which Pipit doesn't port, #122). Their species, sightings and trip report work as for a saved trip, by their location and dates. They're worked out in the background while Trips, Locations or the timeline is showing, and again after each change to the list or the settings (`ui/backend/inferred_trips.py`). An edit being typed isn't disturbed when new ones arrive, and a dialog open meanwhile keeps the keys, which go back to the list when it closes. A dialog about a trip that has gone closes.

- **Saving.** The first edit saves an inferred trip (`InferredTrips.saveIfInferred`), as one undo step. Its name gets its date ("2019 Malaysia") unless you typed another. Pasting cut sightings onto one saves it too, unless they're all part of it already.
- **Not a trip…** (Ctrl+Delete on an inferred trip) hides its days, which are local from then on. They're saved in the list's preferences as Scythebill saves them (`set_hidden`).
- **Hidden trips…** (Ctrl+Shift+H) lists the trips the hidden days would make, and Enter shows one again.
- **Merging** takes inferred trips as well as saved ones (see Merging trips).
- **Deleting** a saved trip with full dates warns that its days may be inferred as a trip again.
- **Edit its list** is off: no sightings are attached to an inferred trip, so it has no list of its own.

Fifteen cases of saving, hiding, showing again and merging are byte-identical to Scythebill (`tools/oracle/TripOps.java` on `inference.bsxm`), and so are six more of the hidden days alone, beside entries that can't be read (`HomeAreasOracle.java`).

The screen differs from Scythebill's in three ways, none of which changes what a given action saves:

- Hidden trips are listed in a dialog. Scythebill shows their days among its local days, which Pipit's Trips doesn't list. A hidden day that wouldn't be on a trip anyway (near home now, on a saved trip, or a lone visit) isn't listed, as showing it again would show no trip.
- Not a trip hides one trip at a time, where Scythebill's hides all those selected: the Trips screen chooses one trip at a time, and its marks are for merging.
- Saving, hiding or merging an inferred trip just after another change is refused until the trips have been worked out again. Scythebill uses the trip as it was, which the change may have altered or removed.

### Home areas (Trips, Ctrl+H)

Scythebill's Home areas dialog, with the local distance from the strip above its trips browser. One row per home area, newest first: its place, the month it starts, and the month it ends, or empty for the present. The rows' rules are in `pipit.inference.home_area_rows`.

- **Suggested** marks a suggestion. It isn't saved unless it's changed, as it would come back anyway, and so it can't be removed either. Changing one makes it the user's own. If months of the suggestion are left uncovered, they're suggested again.
- **Place**: type part of a name, and Enter chooses one of the list's locations.
- **Months** are typed as 2010-01, from 1900 to this year (or a year the area already had). Up and Down move by a month; an end moved past this month becomes the present.
- **Insert** adds a row. A new row left without a place is ignored.
- **Reset to suggested** shows only the suggestions.
- **Local distance**: Scythebill's choices, in miles or kilometers as for trip reports, and 125 miles or 200 km until one is chosen.
- **Save** (Enter or Ctrl+S) is one undo step, and with nothing changed it saves nothing. A row that isn't complete is outlined, with the reason. Esc closes without saving.

Saving writes the list's preferences byte for byte as Scythebill does (`save_settings`), leaving other preferences as they are (`tools/oracle/HomeAreasOracle.java`, 18 cases). If only the distance changes, home areas that can't be read are kept as they are.

The dialog itself differs from Scythebill's in three ways, none of which changes what a given set of home areas saves:

- Months are typed rather than picked, so a row takes three fields instead of five.
- Reset to suggested waits for Save, where Scythebill's saves at once.
- A new row with a place typed but not chosen is refused, where Scythebill's leaves it out without saying so.

## Taxonomies (Ctrl+8)

Scythebill's Manage taxonomies, with its choice of the current taxonomy. One list, in two parts:

- **Birds.** AviList and eBird/Clements. Sightings are kept in eBird/Clements whichever you
  choose, so switching changes only how birds are shown, on every screen. The choice is saved.
- **In this list.** The list's own taxonomies, such as "Mammal Watching", each with its species,
  sightings and credits. Choosing one browses it on Species, Locations, Reports (the query,
  Print and Save as spreadsheet, with checklists from each taxon's own codes) and Special
  reports (all but splits and lumps, as in Scythebill), and Enter sightings (see
  ENTERING.md), until the list closes; Home and Trips stay on the birds (a trip report made
  on Trips too). On Reports, Save as Scythebill CSV and trip reports are in it as well, with
  lifers counted by its own sightings; Save for eBird is always birds, as in Scythebill. Both
  are identical to Scythebill on the mammal list (36 CSVs; trip reports of everything, its
  trips and the birds, as HTML, text and Word).

Enter browses the chosen taxonomy. Delete deletes one of the list's own, with all its sightings
(`TaxonomyManagementPanel.removeTaxonomy`), as one undo step. It's byte-identical to Scythebill
(`tools/oracle/TaxonomyOps.java` on `tests/fixtures/bsxm/taxonomies.bsxm`). A visit left with no
sightings loses its details, as when Scythebill removes sightings; deleting one sighting on the
Species screen now does the same, also checked against Scythebill.

After a taxonomy upgrade, a card offers Resolve splits (Ctrl+R; see LISTS.md).

### Taxonomy files (.btxm and .csv)

Scythebill's taxonomy files, read and written as its Manage taxonomies does
(`ExtendedTaxonomyXmlImporter`, `ExtendedTaxonomyXmlExporter`, `ExtendedTaxonomyAdder`;
`pipit.bsxm.btxm`, `pipit.storage.taxonomy_ops`):

- **Add a taxonomy (Ctrl+I).** A taxonomy the list doesn't have is added after its others,
  as one undo step. The file can be a .btxm or a CSV file (see below).
- **A newer version** (the same id) replaces the list's own, in its place. Each sighting is
  matched by name into the new version (`resolveTaxon`: the species' common and scientific
  names, and the subspecies' name), and a sp. or hybrid by each of its parts. The matched
  sightings go to the end of the list, as Scythebill's remove-and-add moves them. For each
  taxon whose sightings can't be matched, Pipit asks which species of the new version it is,
  or leaves its sightings out (Ctrl+L). There's then a review, a snapshot
  (`pre-taxonomy-replace`), and one undo step. Alt+Left goes back from the review to the names,
  and from a name to the one before it. The keys that lead to another screen (Ctrl+1…8, Ctrl+N,
  Ctrl+K and so on) are off until the dialog closes. Scythebill instead saves the unmatched rows as
  a CSV file and runs its import wizard on them; Pipit keeps each sighting whole (photos,
  observers and all) and gives it the chosen species, after the matched ones.
- **Save as .btxm (Ctrl+S)** writes the chosen list taxonomy as Scythebill does.
- **Save as CSV (Ctrl+Shift+S)** writes it as Scythebill's spreadsheet form
  (`ExtendedTaxonomyCsvExporter`), to edit and add again.

Checked against Scythebill (`tools/oracle/ExtendedTaxonomyOracle.java`, with the test
mammals and two newer versions from `make_btxm_versions.py`): the saved file, adding the
taxonomy to a list, replacing it when every sighting matches (new IDs, a renamed species found
by its scientific name), and when one doesn't and is left out. All are byte-identical, with
one deliberate difference. When a taxonomy is replaced, Scythebill removes all its sightings
before adding them back, so a visit with only that taxonomy's sightings loses its details
(effort, comments). Pipit keeps them (Scythebill bug #6).

**Regions** (the places a regional taxonomy covers; see LISTS.md) are kept when a taxonomy is
added, and written to both kinds of file. Replacing a taxonomy takes the newer version's regions,
or none if it has none. A CSV's "Regions" line is split on commas or spaces; without one there are
none, even for a taxonomy Scythebill ships. Checked against Scythebill with the files from
`make_regions_fixtures.py` and the `regions_*.csv` files.

**CSV files** (`pipit.bsxm.taxonomy_csv`, a port of `ExtendedTaxonomyCsvImporter` and
`ExtendedTaxonomyCsvExporter`). The file starts with "Taxonomy ID" and "Name" lines (and
optionally "Credits", "Account URL Format", "Account Link Title", "Regions"), then a header with at least
Order, Family and Species, and one line per order, family, species or subspecies. Empty
order, family and genus cells repeat the line above; names are capitalized as Scythebill does
(`CARNIVORA` and `SOME_ORDER` become Carnivora and SomeOrder); without a Genus column the
genus comes from "Genus species"; a common name with "/" holds alternates unless there's an
Alternate Common column; Location Codes take status suffixes such as "(I)". A CSV carries no
IDs: reading one makes them from the names (`TaxonomyImpl.calculateId`), so adding a CSV of
a taxonomy the list has is a newer version, matched by name. A file Scythebill refuses (no
Name line, no Order header, a species twice, a family before any order) is refused with
Scythebill's message. Checked against Scythebill (`tools/oracle/TaxonomyCsvOracle.java`): the
three test-mammal versions exported, those exports read back, and made-up files in
`tests/fixtures/taxonomy_csv` with every column and odd input, compared as the .btxm Scythebill
saves of what it read; all byte-identical, and the five refusals with the same messages.

### Downloading world taxonomies (Ctrl+D)

Scythebill's Download world taxonomies (`DownloadTaxonomiesDialog`; `pipit_taxonomy.taxa.downloads`):
Mammals, Butterflies, Reptiles, Amphibians and Odonates of the World, from
releases.scythebill.com. Only when you open it does Pipit ask for `taxonomy-versions.json`
(each taxonomy's current version name); nothing is sent at any other time, and nothing about
you or the list (Settings says so). Each taxonomy then says whether the list has it ("Already
up to date", which can't be chosen; "Updated version available: ..."), or "Not installed".
Space marks, Enter downloads the marked ones in turn: one the list doesn't have is added (one
undo step each); the first one the list has stops there, and its replacement is asked and
reviewed as from a file, as Scythebill hands it to its upgrade dialog. The dialog then says
what was added and what couldn't be downloaded, and why. If the versions can't be fetched,
every taxonomy is offered without a status, as in Scythebill. Tested against a fake server
(`taxonomy/tests/taxa/test_downloads.py`, `test_download_world_taxonomies` and
`test_download_a_newer_world_taxonomy` in `tests/ui/test_taxonomies_screen.py`); the tests
never touch the network.

Eric's list: "Mammal Watching Sep. 2024" (6,645 species), 180 sightings of 169 species, all
found; browsing it takes 0.2 s.

## Showing something from outside Pipit

Another app, such as Wingbeat, can start Pipit at a sighting, a visit or a trip (#86):

```bash
pipit --list List.pipit --sighting 0b9c3c1e-6c0f-4b0e-9a55-3f1d2c7e8a90
pipit --list List.pipit --visit lakmer 2026-08-08 08:00     # location, date, start time
pipit --list List.pipit --visit muiwoo 2026-09-09 ""        # no start time
pipit --list List.pipit --trip coast
```

The ids are those [LIST_READER.md](LIST_READER.md) gives. Only one of the three can be given, and without `--list` the last list used is meant.

- **Where.** A sighting is selected on Species, a visit on Locations and a trip on Trips, with the keys on it. Nothing is opened for editing.
- **What would hide it.** A filter that hides it is cleared, and one that doesn't is kept. For a sighting in one of the list's own taxonomies, Species changes to that taxonomy, and back for a bird.
- **If Pipit is running with that list open** (through a symlink too), that window shows it and comes forward, and the new `pipit` exits. An unsaved entry in Enter sightings is kept, and if Species changed taxonomy for the sighting, the entry has its own back when you return to it. Details being typed on Species or Trips and not yet saved are lost if another sighting or trip is shown there, as when you choose another yourself. While a dialog or the palette is open, the status bar says to close it, and the sighting, visit or trip is shown then.
- **Otherwise a new window opens**, including when Pipit is running with another list. Without `--sighting`, `--visit` or `--trip`, `pipit` always opens a new window.
- **If it can't be shown**, the status bar says so: it isn't in the list, Species can't list the sighting, or the visit has no sightings (Locations lists only visits with some, so just its location is chosen), or there is no last list to look in. A list that can't be opened gives a message too.

**Coming forward on Wayland** needs an activation token, which the launching app passes in `XDG_ACTIVATION_TOKEN`. Without one, the running window still shows what was asked for, but the desktop may only mark it as wanting attention.

**How a running Pipit is found** (`pipit.show_request`, `ui/backend/show_requests.py`). Each one listens, from the moment it starts, on a socket of its own in `$XDG_RUNTIME_DIR/pipit/<folder>/`, and the new one asks each in turn whether it has the list open. The folder's name comes from the settings and data folders, so a run with its own `XDG_CONFIG_HOME` or `XDG_DATA_HOME` never reaches Eric's Pipit; sandboxed tests and `--screenshot` neither listen nor ask. The socket of a Pipit that crashed refuses the connection and is deleted. One too busy to answer within 5 seconds (still starting, say) is passed over, and a new window opens.

## Next

Trip reports (HTML and Word) come with M5's reports, where Scythebill has them too.
