# Pipit

A birding list app that reads and writes Scythebill lists. This glossary names the concepts the code and the docs share.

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

## Reports

**Query draft**:
The query being built on the Reports screen, row by row, until it's saved as a report or changed again. The Special screen's reports count the same one. It is not an **Entry**'s **Draft**: nothing saves it between runs.
_Avoid_: current query, builder state

## Checklist status

**Problem**:
A sighting whose species has the chosen status (not found, rarity, extinct and so on) on its location's checklist. A location with problems is listed in the checklist status report.
_Avoid_: issue, error, mismatch

**Resolved location**:
The location being viewed in the checklist status report once its last **Problem** is fixed. It stays listed, marked Resolved, until another location is picked or the status or taxonomy changes. Not to be confused with Resolve splits or resolving an import's locations.
_Avoid_: fixed location, cleared location
