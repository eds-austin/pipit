# Reading a list from another app

`pipit.list_reader` is how another app, such as Wingbeat, reads a Pipit list. It needs Pipit installed, uses no Qt, and works whether or not Pipit has the list open. It only reads: it never changes a list, migrates one or makes Pipit wait. The one thing another app can change is a list's photo links, with `pipit.photo_links` (see [Changing photo links](#changing-photo-links)).

```python
from pipit.list_reader import ListReader, ListReadError, known_lists

for known in known_lists():
    print(known.name, known.path, known.last_used)

try:
    with ListReader(path) as reader:
        contents = reader.read()
        ...
        if reader.has_changed():
            contents = reader.read()
except ListReadError as error:
    print(error)  # fit to show the user
```

## Finding lists

`known_lists()` gives the lists in Pipit's lists folder (`~/.local/share/pipit/lists`), by name, and the last list used, wherever it is. Each file is given once, and the last one used is marked.

- **The id isn't given**, as that takes opening the list. A list that can't be read is still given, and opening it says why.
- **With no Pipit folders or settings**, there are none, and nothing is created.
- **A list kept elsewhere** and not used last isn't found. Let the user choose its file.

## What a list gives

`read()` gives a `ListContents`, all from one moment, as plain values:

| Field | What each has |
|---|---|
| `info` | The list's id, name (its file's, without `.pipit`) and taxonomy, such as `clements2026`. `info()` reads just these |
| `sightings` | Id, taxon, location, date, time, trip, photo links |
| `visits` | Location, date, start time, photo links |
| `trips` | Id, name, start and end dates, photo links |
| `locations` | Id, name, coordinates, and the ids of the locations it's in, nearest first |

- **A taxon** is a kind, one or more taxon ids, and for `ssp` a subspecies name, as the shared `SightingTaxon` has them. The ids are in the list's taxonomy, which can be older or newer than your data pack's.
- **`taxonomy_id` on a sighting** is None for a bird. Otherwise the taxon is in one of the list's own added taxonomies, such as mammals.
- **Dates** are text as Pipit writes them, and can be partial: `2026-05-12`, `2026-05`, `M05-12`. They aren't checked, so `2025-02-30` is possible.
- **Times** are `HH:mm`, or None.
- **A visit's location** may not be in the list. Scythebill keeps such visits, and so does Pipit.
- **Inferred trips** aren't given, as they aren't in the list until they're saved.

Reading a made-up list of 30,000 sightings takes under 0.1 s on Eric's machine.

## How long ids last

| Id | Lasts |
|---|---|
| List, sighting | Permanent, and never given to another. [LISTS.md](LISTS.md) says what keeps each and what makes a new one |
| Location, trip | Kept when it's renamed, edited or moved. Gone when it's deleted, or merged into another. **It can come back as something else:** it's made from the name, so a new location or trip can get the id of a deleted one with the same name |
| Visit | It has none. Its location, date and start time are its key, so changing one of them makes another visit |

Location and trip ids are Scythebill's, so exporting and importing a `.bsxm` keeps them, unlike the list's and the sightings'.

## Showing one in Pipit

`pipit --list <path>` with `--sighting <id>`, `--visit <location> <date> <start>` or `--trip <id>` shows it in Pipit, in the window that has the list open if there is one. See "Showing something from outside Pipit" in [BROWSING.md](BROWSING.md).

## Noticing changes

Keep the reader open and call `has_changed()`. It takes microseconds, and says whether the list may have changed since the last `read()`:

- **False is certain.** True can also mean Pipit saved something `read()` doesn't give, such as the draft of what's being typed on the Enter screen. Compare the new contents with the old (`==`) to be sure.
- **A backup restored in place counts**, and the next `read()` is of the restored file. It can be another list, so check its id.
- **Don't watch the file's modification time.** Pipit's changes go to the `-wal` file beside it first, so the time can stay the same after a save.

A reader belongs to the thread that opened it. Between calls it holds no lock and no read in progress.

## Changing photo links

`pipit.photo_links` adds, changes and removes photo links on sightings, visits and trips, whether or not Pipit has the list open:

```python
from pipit.photo_links import (
    AddLink,
    ChangeLink,
    RemoveLink,
    SightingTarget,
    TripTarget,
    VisitTarget,
    PhotoLinksError,
    save_photo_links,
)

saved = save_photo_links(
    path,
    contents.info.id,
    [
        AddLink(SightingTarget(sighting.id), "file:///home/me/Photos/wren.jpg"),
        ChangeLink(VisitTarget(visit.location_id, visit.date, visit.start_time), old_uri, new_uri),
        RemoveLink(TripTarget(trip.id), uri),
    ],
)
for skipped in saved.not_found:
    print(skipped.change, skipped.missing)  # "target" or "link"
```

- **All or nothing.** The changes are saved together. If the call raises an error, the list is as it was.
- **What's gone is skipped.** If a sighting, visit, trip or link isn't there any more, the rest is still saved, and `not_found` names each change skipped, in order. For a removal there's nothing left to do. For the others, read the list again and compare.
- **Repeating a call is harmless.** Adding a URI the target already has does nothing, and a call with nothing to change doesn't write to the list.
- **Changes name links as they were before the call**, so two links can swap URIs in one call. A link can be named by only one change or removal.
- **New links** have a URI only, and go after the target's others. A changed link keeps its place, name and favourite flag. If its new URI is one the target already has, the target keeps just the other link.
- **Links the call doesn't name are left alone.** If a target has two with the same URI, the one with no name or favourite flag is meant.
- **`file://localhost/x` is stored as `file:/x`**, as in an import, so use `file:///x`, which stays as it is.
- **Pipit's undo leaves these changes out**, so Ctrl+Z only undoes what was done in Pipit. Undoing something in Pipit can still bring back a link as it was then, or take one away with its sighting: compare again when the list changes. [LISTS.md](LISTS.md#links-from-another-app-and-undo) says more.
- **An open Pipit screen** doesn't show the change until it's next refreshed.
- **An import being reviewed in Pipit** keeps links saved meanwhile, except on what it replaces.

It raises a `ListReadError` for a list it can't read (see below), or one of these, all `PhotoLinksError`:

| Error | Why |
|---|---|
| `WrongListError` | The list at the path has another id |
| `InvalidLinkError` | A new URI that Pipit and Scythebill wouldn't keep (no scheme, or a space or control character in it), or two changes to one link |
| `ListBusyError` | Pipit was saving for more than 5 seconds. Try again |
| `ListNotSavedError` | The list can't be written: it's read-only, or the disk is full |

## Lists it refuses

Opening or reading a list raises one of these, all `ListReadError`:

| Error | Why |
|---|---|
| `ListNotFoundError` | There's no file there |
| `NotAListError` | It isn't a Pipit list |
| `ListNeedsUpgradeError` | It's from an older Pipit. Opening it in Pipit upgrades it |
| `NewerListError` | It's from a newer Pipit than the one installed |
| `ListUnreadableError` | It's damaged, locked, or in a folder that can't be read |

## Its version

`INTERFACE_VERSION` is 1. It goes up when a change would break a reader: something removed, renamed, or meaning something else. New fields and calls don't raise it. It covers `pipit.photo_links` too, whose fields `tests/storage/test_photo_links.py` pins.

`tests/storage/test_list_reader.py` pins the fields, and everything the made-up list `edge_cases.bsxm` reads as. If a migration makes it fail, fix the reader so other apps get what they did before. If that can't be done, raise the version and tell Eric that Wingbeat is affected.
