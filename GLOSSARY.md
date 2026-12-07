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
