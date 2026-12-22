# Entering sightings

Ctrl+2 (or Ctrl+N) opens Enter sightings. A day is a date, up to four locations (A–D), and the birds, each with a count per location. A trip (Alt+T) is a list for a span of dates at one location: see [A trip](#a-trip). The screen opens on a blank entry for today, with the date field ready, unless one is in progress: an entry you've started stays until you save it or discard it, even if you switch screens or close Pipit. Every key below works without the mouse, and F1 shows them in the app.

The screen, top to bottom: Day or Trip, the date and the buttons (Add location, Discard, Save day); a card for each location with its visit details; the species field; and the species list, with the running tally of what you've recorded beside it.

## A day, step by step

1. **Date.** Type `t` (today), `y` (yesterday), `+` or `−` (a day later or earlier), or a date such as `2026-11-20`. A partial date (`2026-11`, `2026`) is allowed for one location without start times.
2. **Location A.** Tab into the location field and type part of a name. The suggestions are your own locations first (most used first), then built-in states, provinces and US counties not yet in your list. Enter (or Tab) picks one and goes on to the species field. The list below fills with the location's checklist: its own, or the nearest one above it.
3. **A new location.** Type its name. When no location has that name, the last suggestion is **Add “…” as a new location**: pick it (Enter, after Down if other suggestions come first). The field then asks which location it is inside and shows your most-used ones; type to find another, then Enter. The parent can be a built-in state, province or county you haven't used yet: saving creates it first. Ctrl+Enter skips the suggestions and adds the name as typed, even when a location elsewhere already has it. The new location gets an ID exactly as Scythebill would give it. With eBird turned on in Settings, the name is then looked up among eBird's hotspots (see below).
4. **Birds, by typing.** In the species field:
   - `mall`, then Enter: Mallard, ticked at the active location.
   - Space records it too, when what you've typed names the bird outright: a species' four-letter banding code (`mall`, `amro`, `bbwd`), its eBird code, or its whole one-word name (`osprey`). Otherwise Space just types a space, so `rock pigeon` or `great blue heron` can be typed in full.
   - `mall 12`: with a count. After Space has recorded the bird, the field takes its count: type `12` (or `a3 b1` for 3 at A and 1 at B), then Enter. `~20` and `>100` work too, and `x` means present without a count.
   - `western grebe/clark's grebe`: a sp. `mall+amblduck`: a hybrid. Every part must match a species. If one doesn't, or is empty, a line in place of the suggestions says so (No species matches “xyzzy”), and nothing is recorded until you put it right.

   The list scrolls to each bird you record. Typing an existing bird again updates it: a bird is never added twice.
5. **Birds, from the list.** Down (or Tab) moves from the species field into the list. It's the checklist of the day's locations in taxonomic order, with a tick column per location; rarities, escapes and extinct birds are left out unless you tick "Show rarities" (or record one by typing it).
   - Up and Down move through it; Space ticks the bird at the active location, and Space again unticks it. A click on a tick cell does the same.
   - Type a count (digits, `~`, `>`, `x`) to set it, then Enter.
   - Left and Right choose the location column. Delete unticks; Ctrl+Delete removes a bird you added that isn't on the checklist.
   - Alt+H heard only, Alt+P photographed, Alt+M male, Alt+F female, Alt+U adult, Alt+J immature.
   - Any letter goes back to the species field, with that letter typed.

   You can switch between typing and the list as often as you like.
6. **Details.** Enter on a bird (or a double-click) opens its details beside the list, for the active location: count, status, breeding code, the six flags and notes. Esc, Enter in the count or notes, or Done goes back to the list.
7. **Visit details.** Alt+V goes to the active location's protocol, a menu (Space opens it, or click it). Or press one letter:

   | Key | Protocol |
   |---|---|
   | T | Traveling |
   | S | Stationary |
   | I | Incidental |
   | H | Historical |
   | A | Area |
   | P | Pelagic |
   | N | Nocturnal |
   | B | Banding |
   | F | Flight calls |
   | R | Random |

   Then Tab through start time (`0730`), duration (`90`, `1h30`), distance in km, party size, Complete (Space) and comments; Tab from comments goes to the species field. Fields the protocol hides are skipped, and fields it requires are marked `*`.

   As in Scythebill, a visit without a start time can only be Historical or Incidental, and the menu offers only those; a new visit starts as Historical. A protocol that needs a start time (all the others) waits for one: its letter or menu choice puts you in Start, and typing the time applies it. A new visit's first start time also brings the last such protocol you saved (Traveling until you've saved one), unless you've chosen a protocol for it. Clearing the start time falls back to Historical and keeps the protocol for when a time comes back (Scythebill's `SingleLocationDetailsPanel`, `DataEntryPreferences.observationType`).
8. **More locations.** Alt+2, Alt+3 and Alt+4 add locations B, C and D and put you in their location field. Each has its own protocol, times and effort, and its own column in the list. Alt+Shift+2…4 removes one; later locations move up a letter, birds included.
9. **Save.** Ctrl+Enter (or Save day) saves the day. "Before saving" lists anything missing, such as a location or a required start time. The next entry is blank, for today, with the date field ready. Ctrl+Z undoes the whole day in one step.
10. **Discard.** Discard (or Ctrl+Shift+D) throws the entry away, after asking. Nothing already saved changes.

Suggestions are ranked for the location you are at and the date:

1. Exact names, eBird codes and banding codes first. A banding code is the four-letter code worked out from a species' common name by the usual rules (Spotted Nothura `spno`, Red-tailed Hawk `rtha`, Black-bellied Whistling-Duck `bbwd`). It finds species only, not subspecies or groups, and several species can share one (`rtha` is also Rufous-tailed Hawk). With a location chosen, a code counts only for species on its checklist (rarities too), so in California `rock` still starts Rock Pigeon rather than finding Australia's Rockwarbler. The same ranking applies to every species search in Pipit: checklists, imports and taxonomies (#63).
2. Then names you typed the start of, before names matched only by a later word, and the bird's own name before an alternate one.
3. Within those, the birds you're most likely to see there now, as Scythebill ranks them (`LocationTaxonScorer`, in `pipit.entry.scorer`):
   - Each of your sightings at or inside a place that this location is in (or the location itself) scores 3 points, kept by place. Each level nearer to the location is worth ten times more: a sighting in the same county beats ten in the same country.
   - Sightings within two months of the date, counting round the year (January is next to December), multiply their place's points by 64 in the same month, 27 a month away, 8 two months away.
   - At most 3 sightings (or 9 rarity points) count in each place.
   - The checklists of the location and the places it's in count as one sighting of each species there, on the date: 3 points, or 1 for a rarity.
   - A species scores every sighting of it, its subspecies and groups included. A subspecies or group also has its own score.
4. Then species before subspecies, and taxonomic order.

The top suggestion's subspecies or group you've seen most there comes right after it, even if its name doesn't match what you typed. When only one species matches, up to three come after it.

Scores are worked out once for each location, month and taxonomy, and again after you save. A built-in place you haven't used yet counts with its own checklist, as Scythebill adds it to the list to rank. A new place you're adding is ranked by the place it goes in. Scythebill also gives a bonus from OpenBirding's monthly lists, which Pipit doesn't have yet.

The checklist editor's search (Ctrl+L) is ranked the same way, as Scythebill's is: only the built-in checklists of the places above, with no sightings and no date.

All of this is checked against Scythebill: 25 cases give every species' score exactly (`tools/oracle/ScorerOps.java`, which runs Scythebill's scorer as is). The one difference: in AviList, a custom checklist entry that doesn't map into AviList makes Scythebill's ranking fail, and Pipit leaves the entry out.

Badges mark lifers, rarities, endemics and birds not on the checklist.

**What counts as already seen**, for the lifer badges and the search's ranking, is what Scythebill's species list scans (`SingleLocationSpeciesListPanel`):

- Only countable sightings (`QueryPreferences.getRecordedPredicate`, with Scythebill's default preferences): an uncertain ID, a bird not established, a restrained one, one dead, signs only, a domestic one or one not seen by you doesn't make a species seen. Introduced and heard-only birds do.
- Nothing after the day you're entering: not a later date, nor a later time on the same date (a sighting without a time counts all day). With several places, the latest start time counts, and if one place has no start time, the whole day does. A trip with an end date counts up to its end date. A sighting without a date takes its trip's start date.
- Not the day's own sightings: those at the places you're entering, on that date (Scythebill: "because we're likely editing it").
- Only what the observers in Who saw (below).
- A bird is a lifer only if its own sighting counts too: an uncertain ID of a species you've never seen gets no badge. With several places, one countable sighting of it is enough.

Scythebill's screen has one place; the rules for several places (the latest start time, one countable sighting) are Pipit's.

The session is saved as a draft half a second after every change. If Pipit closes or crashes, the day is still there when you open the list again.

## A trip

A trip list is what you saw over several days somewhere, without a checklist for each day: "Costa Rica, 1–8 July". It's Scythebill's Trip choice (`SingleLocationEdit` with `setTrip`).

1. **Alt+T** (or Trip) turns the entry into a trip, and Alt+T again back into a day. A trip has one location, so locations B–D go, with birds ticked only there.
2. **Start and end.** The date field is the trip's start; the end field follows it (Tab). Both take what the date field takes, and partial dates (`2026-07`) work. The end may not come before the start, compared as Scythebill does: `2026-07` comes before `2026-07-08`, so a trip from the 8th to "July" is refused.
3. **The location**, chosen or added as for a day. The list fills with its checklist.
4. **Name, start time and notes.** Alt+V goes to the trip's name. Until you type one, it follows the location and dates as Scythebill suggests it (`defaultTripName`: "Costa Rica, 7/2026", with `TripUtils.rangeToUserString`); clearing it brings the suggestion back. Tab goes on to the start time (`0630`, as for a visit; it needs a full start date), then the notes, then the species field.
5. **Birds**, exactly as for a day, with counts, flags, status, breeding codes and notes.
6. **Ctrl+Enter** (or Save trip) saves it, and Ctrl+Z undoes it all. The next entry is a day.

Saving creates the trip, after the list's other trips, with an ID made from its name (`Trips.newId`: "Lake Merritt week" is `lamewe`; `t` with no name; a digit added when the ID is taken). Each bird becomes a sighting with the trip's location and the trip, and no date, time or visit record of its own, so it takes the trip's dates. New sightings go at the end of the list in taxonomic order.

A location, start and end that match a recorded trip (`findMatchingTrip`) don't load it. "Before saving" says it's there and how many sightings it has, and saving adds to it: a bird already recorded on that trip at that location (with no date of its own) is updated, everything else is added, and the trip keeps its name, notes and start time.

Four new trips are checked byte for byte against Scythebill (`tests/entry/test_enter_trip.py`, `tools/oracle/EditVisit.java` in trip mode on `trips.bsxm`): with a name, notes, counts and heard only; in AviList, with partial dates and no name; with a name whose ID is taken; and with a start time.

### Editing a recorded trip

Ctrl+E on the Trips screen (or "Edit its list") opens the chosen trip here, marked **Editing recorded trip**: its location, dates, name, start time and notes, and its list (`pipit.entry.existing.load_trip`).

- **What loads** is the trip's list only: its sightings at its location with no date or time of their own, the first of each bird, shown as for a visit. A trip's other sightings (dated, at another location, or a second sighting of a bird) don't load, and "Before saving" says how many stay as they are. Scythebill loads every sighting on the trip, and saving then moves them all to the trip's location without their dates; Pipit leaves them alone. A trip with no location can't be opened: give it one first (Ctrl+P).
- **Saving replaces exactly what loaded**, as for a visit: birds still in the list are saved again at the end of the list, in Scythebill's order, keeping their rows; birds removed are deleted. The trip takes the location, dates, name, start time and notes as they are now (`snapshotTrip`): an empty name, start time or notes is removed, and its links and photos stay. One Ctrl+Z undoes it all.
- **Day** is refused while a recorded trip is open; save or discard it first.

Seven edits are checked byte for byte against Scythebill's own (`EditVisit.java` loading the trip's name, notes, links, photos and times as its screen does): of the trip the first case made, unchanged in Clements and in AviList, edited (a count, a bird removed and one added, a new name, notes cleared), every bird removed, and a start time added; of the timed trip, its start time changed and removed. A trip with dated and elsewhere sightings is checked to leave them exactly as they were.

## eBird hotspots for a new location

With eBird turned on in Settings (and your API key saved there), choosing what a new location is inside asks eBird for the hotspots of that state or county whose names match it, as Scythebill's new-location panel does (`EBirdGeocoder.geocode`). The matches appear below the location, with their county and coordinates:

- **Pick one** (Up/Down, then Enter, or a click) and the new location becomes that hotspot: its eBird name, coordinates and hotspot ID. If you put it inside a country or state and the hotspot's county is a built-in location, it goes inside the county instead (`findPreferredParent`): inside a country, first into the hotspot's state, then its county. A county not yet in the list is created on saving. A location you put inside one of your own locations stays there.
- **None of these** (the last row, or Esc) keeps the name as you typed it.

If nothing matches, or eBird can't be reached, the status line says so and the location stays as typed. Pipit asks only for the region the new location is in, the nearest location from its parent up with an eBird code, and keeps each region's list for an hour. It never asks for the whole United States, whose list runs to megabytes; pick a state there.

Pipit asks api.ebird.org directly with your key (`ref/hotspot/{region}?fmt=csv`); Scythebill asks through its own server. Scythebill also fills in a single match on its own, and offers Google's geocoding too; Pipit always lets you choose, and only asks eBird. Matching names follows Scythebill exactly (`normalizeName`, `findByName`): accents, case, periods and apostrophes ignored, hyphens as spaces, "road", "mountain", "mount" and "saint" shortened, and a hotspot matching when its name, with or without its parentheses, is the name, or starts or ends with it as whole words. A whole-name match is the only one offered.

## Observers (Who)

A list kept by more than one person can say who saw each bird. These are Scythebill's observers (its *users*): each has a name, an abbreviation, or both, and they belong to the list, so Scythebill shows them too.

**On Settings**, the Observers card belongs to the open list (Scythebill's Preferences > Observers):

1. **Turn on observers…** asks for the first one, usually you. On a list with sightings, "Add them to all N sightings" (on unless you clear it) makes every sighting theirs, as Scythebill's "Add to all sightings?" does.
2. **Add observer…** and the pencil on an observer (edit) use the same dialog. The abbreviation follows the name until you type one (`UserSetAbbreviations`: "Mara Quinn" is `MQ`, "Ann Brook" is `AnB` when `AB` is taken); an observer being edited keeps the one it has. An abbreviation can't hold a comma, slash, space or line break, nor be another observer's, and an observer needs a name or an abbreviation. Names have their spaces tidied (`User.Builder.setName`).
3. **The bin on an observer** deletes them, and takes them off every sighting; the sightings keep their other observers. When some sightings have no one else, Pipit asks, as Scythebill's `UserSetPanel.deleteUser` does: **Keep without observer** (the default, Enter) or **Drop N sightings**, which deletes them (a visit left with no sightings loses its details, as when a sighting is deleted). An observer on no sightings goes without a question.
4. **Turn off observers…** deletes every observer and forgets who saw each sighting (`PreferencesPanel.disableMultipleUsers`, `ReportSet.clearUserSet`); the sightings stay. The list then has no default observer and none chosen for entry.
5. Each change is one undo step. (Scythebill warns that deleting can't be undone; in Pipit, Ctrl+Z undoes it.)

A new observer's ID comes from its name, as Scythebill makes it (`UserSet.addUser`: the first two letters of each word, lower case, so "Ann Lee" is `anle`, then `anle1`; the abbreviation when there's no name; `u` if nothing is left). An edited one keeps its ID and its place in the list. Turning observers on also records the first one as the list's default observer (`UserPreferences.PerReportSet`) and, when every sighting became theirs or there were none, as the observers last chosen (`ChosenUsers`), in the list's preferences, as Scythebill does.

**On Enter sightings**, a list with observers has a **Who** row under the date (Alt+W). Type a name or abbreviation and press Enter to add someone; Backspace in the empty field takes the last one out, and so does the × on each. Who is kept in Scythebill's order (by name, then abbreviation).

- A new entry starts with the observers you chose last time (`ChosenUsers`). Saving keeps the ones you used for next time.
- Every bird added is theirs: it takes Who as it is when you tick it (`SingleLocationEdit.getSightingInfo`). A bird already recorded that the entry updates in place (a matching trip, for example) gets its observers added to its own.
- **Each bird has its own observers.** In a bird's details (Enter on it), **Seen by** lists who saw it; add and take out observers there as in Who. They're kept in the same order as Who (Scythebill's `SightingInfoPanel` chips), and Who itself doesn't change.
- **Changing Who changes every bird on the list**, the way Scythebill's species list does when it's shown again (`SingleLocationSpeciesListPanel.shown`): a bird keeps its observers in their order, loses those taken out of Who, and gets those put in after its own. Pipit makes the change when you next tick a bird, open one's details, or save, so several edits to Who in a row count as one: taking Ben out and putting him back leaves every bird as it was.
- A recorded visit or trip opened for editing (from Locations or Trips) brings its observers into Who (`Users.usersForVisitInfoKey`, `usersForTrip`), and each bird its own. Taking someone out of Who takes them off every bird of that visit or trip, and adding someone adds them to every bird. Birds keep their other observers.
- **Lifer badges count only what the observers in Who saw** (Scythebill scans the list with `SightingPredicates.includesAnyOfUsers`): with Ann in Who, a species only Ben has seen is still a lifer, and so is one seen with no observers recorded. With no one in Who, everyone's sightings count. The species search ranks your seen species first on the same terms.
- A draft keeps Who and each bird's observers. A draft saved before birds had their own gives each bird Who when saved, as before.

The rules are checked byte for byte against Scythebill's own code (`tools/oracle/ObserverOps.java` and `EditVisit.java` with `who:`, `shown` and `users:`), see TESTING.md.

## Picking a subspecies

You can enter a group or subspecies directly ("Mallard (Domestic type)", "conboschas"), or enter the species and narrow it down afterwards, as with Scythebill's subspecies column (`SingleLocationSpeciesListPanel.updateSubspeciesOfCurrentItem`):

1. In the list, select the bird and press **Ctrl+Shift+S**. The details open at the active location with the **Subspecies** box open. (Enter opens the same details; the box is at the top.)
2. Choose with Up and Down, then Enter. The box lists "(Unspecified)" (the species), then the species' groups and subspecies in taxonomic order, labelled as Scythebill labels them: a common name less the species' ("alba (Western)"), otherwise `A.a.egretta`, indented under a group. Disabled forms are left out.
3. The bird at that location becomes the one you chose, with its count, flags, status, breeding code and notes. Its other locations keep what they had. In the list it's its own row, under its species.

Choosing a feral form makes the sighting introduced, and a domestic one makes it domestic. Going back from either clears that status. A species with no groups or subspecies, a sp. or a hybrid has no box, and Ctrl+Shift+S says so. If the form you pick is already ticked at that location, nothing changes and the status line says so.

Two cases are checked byte for byte against Scythebill (`EditVisit.java` with an `ssp:OLD:NEW` op that does what the subspecies column does): a recorded visit's Mallard made `conboschas` and its Great Egret the American group in Clements, and a new Mallard made the domestic form in AviList.

## How a day is saved

Each location becomes its own Scythebill visit (`SingleLocationEdit.apply`):

- **Sightings.** Each bird ticked at a location becomes one sighting with that location, the date and the location's start time. New sightings are added in taxonomic order.
- **Visit record.** The protocol and effort become the visit record, keyed by location, date and start time. Fields the protocol hides are dropped. A historical visit with no details is not stored, as in Scythebill.
- **New locations.** Built-in locations are created on first use, with the ID `_scyco_<eBird code>`. Your own new locations get a short ID made from their name. A new location inside a built-in one not yet in the list creates that one first, then the new location inside it.
- **Taxonomy.** Birds are chosen in AviList by default, and stored as Scythebill stores them: the Clements mapping of the AviList bird. An AviList lump becomes a Clements sp.

Everything is one transaction. Scythebill's own load and save leaves an exported list unchanged after entry. That was checked for built-in counties, new locations with coordinates, sp. and hybrid sightings, flags, statuses, breeding codes and every visit field (see TESTING.md).

### A location already recorded that day

Typing a location and date that you've already recorded doesn't load that checklist (unlike Scythebill). "Before saving" says how many sightings are already there, and saving adds to them: a bird already recorded at that visit is updated, and everything else is added.

### Editing a recorded visit

A recorded visit opens for editing from the Locations screen: Ctrl+E then Enter (or a click on a visit) opens it at location A, as does Ctrl+E on a sighting on the Species screen. The card shows **Editing recorded visit**.

- **What loads** (`SingleLocationEdit.snapshotExistingSightings`): sightings at that location and date whose time equals the start time. If there are none, the ones with no time load instead, so you can add a start time to an untimed visit. Each shows in the display taxonomy; in AviList, Ruddy Duck appears as an AviList subspecies, exactly as Scythebill shows it. If two sightings show as the same bird, only the first loads, and the other is left alone. The visit record (protocol, effort, comments) loads too, unless you've already typed visit details.
- **Saving replaces exactly what loaded**, as Scythebill does. Birds still in the grid are saved again at the end of the list, in Scythebill's order (`ResolvedComparator`, ported). Birds you removed are deleted. Each kept bird keeps its database row, so observers and photos stay attached. The status line says how many were removed, and one Ctrl+Z restores everything.
- **Changing the location, date or time** before editing anything swaps in that visit instead. After an edit, the loaded sightings stay, and the "Before saving" list warns that saving moves them.
- Locations that loaded nothing behave as before: a bird already recorded at that visit is updated in place, and everything else is added.

Six cases are checked byte for byte against Scythebill's own edit of the same visit: unchanged re-saves in Clements and AviList, edits in both, adding a time to an untimed visit, and removing every bird (see TESTING.md).

### Entering in a list's own taxonomy (mammals)

Enter sightings works in the taxonomy chosen on Taxonomies (Ctrl+8): AviList, eBird/Clements, or one of the list's own, such as mammals. In a list taxonomy, the species field searches it, the day's checklist comes from its taxa's own codes, "seen" means seen in it, and what you enter is stored in it.

A visit holds sightings of every taxonomy. When it loads, each sighting of another taxonomy (the mammals while you enter birds, the birds while you enter mammals) is shown in its own taxonomy, the birds in eBird/Clements as Scythebill resolves them, and is kept as it is. Saving puts the taxonomy you're entering first and the others after it, each in its own taxonomic order (`SingleLocationEdit.syncTaxa`). Choosing another taxonomy mid-entry keeps the day: bird rows move between AviList and eBird/Clements, and rows of another kind stay in their own taxonomy and save as such.

Six more cases are checked byte for byte against Scythebill (`visits_mammals.bsxm`, `tools/oracle/make_visits_mammals_fixture.py`): a visit of birds and mammals re-saved from the birds (in Clements, and in AviList with a change) and in the mammals (unchanged, and with a mammal removed, one added, a count, heard only and comments), a visit of only mammals, and a new one.

## How the screen keeps an entry

The entry in progress is one module, `Entry` in `pipit/entry/entry.py`, with no Qt. It owns the entry's record (`EntrySession`) and its rules: opening a recorded visit or trip and when that's refused, switching between a day and a trip, choosing another taxonomy, the "Before saving" notes, saving and what the status line then says, and the rows the screen shows (location cards, the list with its badges, the tally). Every change to the entry is one of its actions too: the date and a trip's fields, the location cards and their visit details, each bird's counts, flags, status, breeding code, notes, subspecies and observers, ticking from the list, and Who. Each action returns an outcome: done or not, with a message to show. Being refused is an outcome, not an error, and a read-only list refuses every change without a message. The record itself can be read (the screen's fields show it) but is never changed from outside.

The screen's backend (`pipit/ui/backend/entry_backend.py`) is its adapter. It builds an `Entry` for each open list, copies the rows into the QML models, shows each outcome's message, and keeps the draft: half a second after every change it saves the entry's JSON in the list, and clears it when the entry is saved, discarded or replaced by a blank one. `Entry` never touches settings either. Saving returns the checklist type to remember for the next visit, and the backend stores it.

The rules are tested through `Entry` in `tests/entry/test_entry_lifecycle.py`, without a window. Searching (the species and location fields), the eBird hotspot offer (a `HotspotOffer`, shared with the Locations screen) and the Who pickers stay in the backend: they find what to choose, and the choice goes to the entry through one of its actions.

## Left out on purpose

- A trip's end time (decided 2026-12-04). Scythebill saves it, but its reader puts it into the start time (`XmlReportSetParsers`, kept for compatibility), so after the list is reopened the end time has replaced the start time. Pipit reads it the same way and doesn't offer an end time, so it never writes one, and a list never changes when Scythebill opens it.

## Not yet in this milestone

- A trip's links and photos: they come with photos (see PLAN.md, "Later"). Pipit keeps those a trip already has.
- OpenBirding month-aware lists. The built-in checklists are used.
