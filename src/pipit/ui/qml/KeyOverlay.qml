// F1: the keyboard shortcuts, everywhere and per screen.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

PDialog {
    id: root
    onOpened: keysView.forceActiveFocus()
    heading: qsTr("Keyboard shortcuts")
    width: Math.min(Theme.grid(720), parent ? parent.width - 2 * Theme.s7 : Theme.grid(720))

    readonly property var globalKeys: [
        ["Ctrl+K", qsTr("Search or run a command")],
        ["Ctrl+N", qsTr("New sightings entry")],
        ["Alt+Left", qsTr("Back")],
        ["Ctrl+B", qsTr("Collapse or expand the sidebar")],
        ["F1", qsTr("Show this list")],
        ["Ctrl+Z", qsTr("Undo the last saved change")],
        ["Ctrl+Shift+Z", qsTr("Redo")],
        ["Ctrl+O", qsTr("Open a list")],
        ["Ctrl+Q", qsTr("Quit")]
    ]
    readonly property var entryKeys: [
        ["t · y · + · −", qsTr("Date: today, yesterday, a day later or earlier")],
        ["Tab", qsTr("Date, location, species field, the list")],
        ["Alt+1…4", qsTr("Location A–D (adds the next one)")],
        ["Alt+Shift+2…4", qsTr("Remove location B–D")],
        ["Alt+V", qsTr("The location's visit details: protocol letter, start, effort…")],
        ["Alt+T", qsTr("A day or a trip (start and end dates, one location, name, start time and notes)")],
        ["Alt+W", qsTr("Who: type an observer, Enter adds them, Backspace takes the last out (lists with observers)")],
        ["Ctrl+Enter", qsTr("In a location field: a new location")],
        ["Ctrl+J", qsTr("Species: “mall 12”, “amro a3 b1”, “a/b” sp., “a+b” hybrid")],
        ["Space", qsTr("Species field: record a code (“mall”), then type its count; list: tick or untick")],
        ["↓ · ← →", qsTr("Into the list; choose a location column")],
        ["0–9 ~ x", qsTr("Type a count in the list (x: present)")],
        ["Enter", qsTr("In the list: the bird's details (Esc back)")],
        ["Ctrl+Shift+S", qsTr("In the list: choose the bird's subspecies")],
        ["Delete", qsTr("Untick (Ctrl+Delete removes a bird you added)")],
        ["Alt+H P M F U J", qsTr("Heard, photo, male, female, adult, immature")],
        ["Ctrl+Shift+D", qsTr("Discard the entry (after asking)")],
        ["Ctrl+Enter", qsTr("Save the day (one visit per location) or the trip")]
    ]
    readonly property var speciesKeys: [
        ["Ctrl+F · /", qsTr("Filter species (or just start typing)")],
        ["Ctrl+Shift+A", qsTr("Every species, or only those seen")],
        ["Enter · Esc", qsTr("Into its sightings; Enter edits one, Esc back")],
        ["Ctrl+S", qsTr("Save the sighting (Enter in a field too)")],
        ["Ctrl+E", qsTr("Edit the sighting's visit")],
        ["Ctrl+Delete", qsTr("Delete the sighting")],
        ["Ctrl+X · Shift+↑↓", qsTr("Cut the sighting (again takes it out); Shift+Up/Down cut as they move")],
        ["Ctrl+V", qsTr("In the species: move the cut sightings to the chosen one; on Locations, to a location; on Trips, into a trip (Clear cut in Ctrl+K)")]
    ]
    readonly property var homeKeys: [
        ["Arrows · Enter", qsTr("Choose a figure; Enter opens it in Reports")],
        ["Ctrl+R", qsTr("Into recent visits; Enter edits the visit")]
    ]
    readonly property var reportKeys: [
        ["Ctrl+Shift+A", qsTr("Add a condition")],
        ["Ctrl+R", qsTr("Into the results; Up/Down choose a species")],
        ["Ctrl+S", qsTr("Save the query as a report (Scythebill sees it too)")],
        ["Ctrl+P", qsTr("Print: options, then your browser prints the page")],
        ["Ctrl+E", qsTr("Save as spreadsheet: options, then where (it opens once saved)")],
        ["Ctrl+T", qsTr("Trip report: copied, opened in your browser, then Save as Word")],
        ["Ctrl+Shift+E", qsTr("Save for eBird: Record Format CSV (split past 900K)")],
        ["Ctrl+Shift+C", qsTr("Save as Scythebill CSV: every detail of the sightings")],
        ["Ctrl+Alt+C", qsTr("Save as Scythebill CSV in every taxonomy (lists with their own)")],
        ["Ctrl+L", qsTr("Saved reports: Enter loads, F2 renames, Delete deletes, Alt+Up/Down move, H shows on Home or takes off")]
    ]
    readonly property var specialKeys: [
        ["Alt+1…7", qsTr("Family report, checklist status, splits and lumps, year comparison, timeline, total ticks, lifers map")],
        ["← · →", qsTr("Year comparison: choose a year (Esc clears it)")],
        ["Ctrl+E", qsTr("Year comparison and total ticks: save as spreadsheet")],
        ["Ctrl+S", qsTr("Total ticks: remember as a saved report")],
        ["→ · ←", qsTr("Family report, timeline, total ticks and the lifers map's list: into the chosen group's, year's, day's or place's species, and back")],
        ["→ · ←", qsTr("From a year's, day's or place's species on to its visits, then a year's or day's trips, and back; Enter opens one")],
        ["I", qsTr("Lifers map's species: species info (Esc hides it; Ctrl+C copies it)")],
        ["M", qsTr("Lifers map's species: the species' range map, in the species info pop-up")],
        ["Ctrl+F", qsTr("Family report: jump to a species; lifers map: find a country or state on the map")],
        ["Ctrl+L", qsTr("Into the saved reports; Enter loads one's query (a total ticks one sets total ticks' kind)")],
        ["Esc", qsTr("Timeline chart: zoom back out (drag across the chart to zoom in)")],
        ["Ctrl+G", qsTr("Family report: group by order, family or genus; total ticks: country, state or county")],
        ["Ctrl+R", qsTr("Into the list; Up/Down choose (a group lists its species)")],
        ["Enter", qsTr("Checklist status: show the location on Locations; lifers map: the country's states")],
        ["→ · ←", qsTr("Checklist status: from a location to its species and their sightings, and back")],
        ["Ctrl+S · Ctrl+E · Ctrl+Del", qsTr("Checklist status: save the sighting, edit its visit, delete it")],
        ["Ctrl+X", qsTr("Checklist status: cut the sighting, to paste on Species, Locations or Trips (Shift+Up/Down cut as they move)")],
        ["Backspace", qsTr("Lifers map: back to the world")],
        ["Ctrl+M", qsTr("Total ticks and lifers map: the map or the list")],
        ["+ · − · 0", qsTr("Maps: zoom in, out, the whole world (or the query's locations, the country, or the range); arrows pan")],
        ["Ctrl+Shift+Q", qsTr("All but checklist status: edit the query (on Reports)")]
    ]
    readonly property var tripKeys: [
        ["Ctrl+F · /", qsTr("Filter trips by name or notes")],
        ["Enter · Esc", qsTr("Into the trip's species, and back")],
        ["Insert", qsTr("New trip: name, dates, location; Enter adds it, Esc cancels")],
        ["F2", qsTr("Edit the trip; Enter or Ctrl+S saves")],
        ["Ctrl+P", qsTr("Choose the trip's location")],
        ["Ctrl+E", qsTr("Edit the trip's list in Enter sightings")],
        ["Ctrl+T", qsTr("Trip report of the trip: copied, opened in your browser")],
        ["Ctrl+Delete", qsTr("Delete the trip, or hide an inferred one")],
        ["Ctrl+Shift+H", qsTr("Hidden trips: Enter shows one again")],
        ["Ctrl+Shift+T", qsTr("Trips from visits: those under a month apart sharing a place become one trip")],
        ["Ctrl+H", qsTr("Home areas and the local distance")],
        ["Space", qsTr("Mark the trip to merge (again takes the mark off)")],
        ["Ctrl+Shift+M", qsTr("Merge the marked trips into one new trip")],
        ["Ctrl+V", qsTr("File the cut sightings into the trip: they take its dates and location (Clear cut in Ctrl+K)")]
    ]
    readonly property var taxonomyKeys: [
        ["Enter", qsTr("Browse the chosen taxonomy on Species and Locations")],
        ["Delete", qsTr("Delete one of the list's own taxonomies, with its sightings")],
        ["Ctrl+I", qsTr("Add a taxonomy from a .btxm or .csv file, or replace one with a newer version")],
        ["Ctrl+S", qsTr("Save the chosen list taxonomy as a .btxm file")],
        ["Ctrl+Shift+S", qsTr("Save it as a CSV file, to edit in a spreadsheet")],
        ["Ctrl+D", qsTr("Download world taxonomies (mammals, butterflies...) from releases.scythebill.com")],
        ["Ctrl+R", qsTr("Resolve splits, after a taxonomy upgrade")]
    ]
    readonly property var resolveKeys: [
        ["Enter · Esc", qsTr("Into a sp.'s sightings, and back")],
        ["Space · Ctrl+A", qsTr("Tick the sighting, or all of them")],
        ["1–9", qsTr("Make the ticked sightings (or the chosen one) that species")]
    ]
    readonly property var locationKeys: [
        ["Ctrl+F · /", qsTr("Filter locations (or just start typing)")],
        ["→ · ←", qsTr("Open a location, or close it and go up")],
        ["Enter · Esc", qsTr("Into the species seen there, and back")],
        ["Insert", qsTr("New location inside the chosen one")],
        ["F2", qsTr("Edit the location")],
        ["Delete", qsTr("Delete it (sightings move up a level)")],
        ["Ctrl+M", qsTr("Move it into another location")],
        ["Ctrl+Shift+M", qsTr("Merge it into another location")],
        ["Ctrl+V", qsTr("Move the cut sightings here; species and date stay (Clear cut in Ctrl+K)")],
        ["Ctrl+E", qsTr("Its visits: Enter opens one to edit, Space marks it, T makes a trip of the marked visits or converts this one")],
        ["Ctrl+R", qsTr("The trips here: Enter opens one, Ctrl+V files the cut sightings into it (← → between visits and trips)")],
        ["Ctrl+L", qsTr("Its own checklist (or start one: from your sightings, from text, from eBird, or empty): 0–7 status, Delete removes")]
    ]

    // Scrolls when the list is taller than the window.
    B.ScrollView {
        id: keysView
        width: parent.width
        height: Math.min(keysGrid.implicitHeight,
                         (root.parent ? root.parent.height : 900) - Theme.grid(200))
        contentWidth: availableWidth
        clip: true
        focus: true
        // Up/Down and PageUp/PageDown scroll it from the keyboard.
        Keys.onPressed: event => {
            const bar = keysView.B.ScrollBar.vertical
            const page = keysView.height / Math.max(1, keysGrid.implicitHeight)
            if (event.key === Qt.Key_Down) bar.increase()
            else if (event.key === Qt.Key_Up) bar.decrease()
            else if (event.key === Qt.Key_PageDown) bar.position = Math.min(1 - bar.size, bar.position + page)
            else if (event.key === Qt.Key_PageUp) bar.position = Math.max(0, bar.position - page)
            else return
            event.accepted = true
        }
        GridLayout {
            id: keysGrid
            width: keysView.availableWidth
            columns: 2
            columnSpacing: Theme.s7
            rowSpacing: Theme.s1

            SectionHeader { text: qsTr("Screens"); Layout.columnSpan: 2 }
            Repeater {
                model: shell.screens
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PIcon { name: modelData.icon; size: Theme.iconSm }
                    PLabel { Layout.fillWidth: true; text: modelData.title }
                    KeyHint { keys: modelData.shortcut }
                }
            }
            SectionHeader { text: qsTr("Enter sightings"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.entryKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Species"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.speciesKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Locations"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.locationKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Home"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.homeKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Reports"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.reportKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Special reports"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.specialKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Trips"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.tripKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Taxonomies"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.taxonomyKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Taxonomies: resolve splits"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.resolveKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
            SectionHeader { text: qsTr("Everywhere"); Layout.columnSpan: 2; Layout.topMargin: Theme.s3 }
            Repeater {
                model: root.globalKeys
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PLabel { Layout.fillWidth: true; text: modelData[1] }
                    KeyHint { keys: modelData[0] }
                }
            }
        }
    }
}
