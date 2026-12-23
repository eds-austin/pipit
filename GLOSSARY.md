# Pipit

A birding list app that reads and writes Scythebill lists. This glossary names the concepts the code and the docs share.

## The data pack

**Data pack**:
The read-only file of everything Pipit knows about the world's birds for one taxonomy release (taxonomies, checklists, mappings, built-in locations, maps). It is built locally from a Scythebill checkout and can't be shipped with the app. Wingbeat reads the same file from the same folders.
_Avoid_: database, taxonomy file

**Pack screen**:
The screen the app stops at when it finds no **Data pack** it can use, saying why, where it looked and how to build one. Nothing else in the app is available until a pack is found. Wingbeat has its own.
_Avoid_: first-run screen, setup, welcome screen

## Entering sightings

**Entry**:
What's being entered on the Enter screen, a day or a trip, until it's saved or discarded. It survives switching screens and restarting, as its **Draft**.
_Avoid_: session, form

**Draft**:
An **Entry**'s saved state between edits. It is not part of the list, so undo doesn't see it.
_Avoid_: autosave, scratch

**Slot**:
One of an **Entry**'s locations, A–D, with its visit details; a trip has one. User-facing text calls it "location A".
_Avoid_: place, column

**Recorded visit** / **Recorded trip**:
A visit or trip already in the list. Opening one for editing loads its sightings into an **Entry**, and saving replaces them.
_Avoid_: existing visit, loaded visit

## Importing

**Column page**:
The first page of a spreadsheet's import, where each of its columns is matched to what it's imported as (a species' common name, a date, a count and so on). Guesses are filled in, and a column can be left out.
_Avoid_: mapping screen, field matching

**Unplaced location**:
A location an import has only as handwritten text that Pipit can't place. The import asks where each one is, after the names and before reading the sightings: a location that's already there, or a new one inside another.
_Avoid_: unresolved location, unknown location, **Resolved location** (that's checklist status)

## Reports

**Query draft**:
The query being built on the Reports screen, row by row, until it's saved as a report or changed again. The Special screen's reports count the same one. It is not an **Entry**'s **Draft**: nothing saves it between runs.
_Avoid_: current query, builder state

## Checklist status

**Problem**:
A sighting whose species has the chosen status (not found, rarity, extinct and so on) on its location's checklist. A location with problems is listed in the checklist status report.
_Avoid_: issue, error, mismatch

**Resolved location**:
The location being viewed in the checklist status report once its last **Problem** is fixed. It stays listed, marked Resolved, until another location is picked or the status or taxonomy changes. Not to be confused with Resolve splits or an import's **Unplaced locations**.
_Avoid_: fixed location, cleared location

## Settings and preferences

**App settings**:
Your choices for Pipit on this computer, whichever list is open: text size, the taxonomy shown, print options, the list to reopen.
_Avoid_: preferences, options, config

**List preferences**:
Choices kept inside a list, so they go wherever the list goes. Those that are Scythebill's (saved reports, say) are in the `.bsxm` too; Pipit's own, such as which reports show on Home, are not.
_Avoid_: settings, list settings
