// Importing an eBird "My Data" file, or any other the backend (imports) reads: it walks through
// Scythebill's questions, one page each — what a spreadsheet's columns are, only the new
// dates?, names Pipit didn't know, where the locations it couldn't place are, who saw them (a
// list with observers, a file that doesn't say), sightings already in the list (with
// observers: at other places? with other observers?) — then a review of what will change.
// Import stores it as one undo step (after a backup); closing at any point before that
// changes nothing.
import QtQuick
import QtQuick.Layouts
import Pipit
import "screens/entry"

PDialog {
    id: root
    objectName: "importDialog"
    heading: imports.formatName ? qsTr("Import: %1").arg(imports.formatName) : qsTr("Import sightings")
    readonly property int wanted: stage === "columns" ? Theme.grid(920) : Theme.grid(680)
    width: Math.min(wanted, parent ? parent.width - 2 * Theme.s7 : wanted)
    readonly property string stage: imports.stage
    readonly property var d: imports.details || ({})

    function show() { open(); focusPage() }
    function focusPage() {
        if (stage === "names") nameField.forceActiveFocus()
        else if (stage === "places") focusPlace()
        else if (stage === "columns") focusColumns()
        else if (stage === "taxonomies") downloadButton.forceActiveFocus()
        else if (stage === "dates") onlyNew.forceActiveFocus()
        else if (stage === "allDates") anyway.forceActiveFocus()
        else if (stage === "duplicates") (d.all ? importAll : drop).forceActiveFocus()
        else if (stage === "observers") importWho.field.forceActiveFocus()
        else if (stage === "locationsDiffer") separateButton.forceActiveFocus()
        else if (stage === "observersDiffer") mergeObserversButton.forceActiveFocus()
        else if (stage === "review") importButton.forceActiveFocus()
        else if (stage === "failed") closeButton.forceActiveFocus()
        else body.forceActiveFocus()  // working: nothing to press
    }
    onStageChanged: {
        if (stage === "idle" || stage === "done") close()
        else Qt.callLater(focusPage)
    }
    onRejected: imports.cancel()

    ColumnLayout {
        id: body
        width: parent.width
        spacing: Theme.s4
        activeFocusOnTab: false

        PLabel {
            Layout.fillWidth: true
            kind: "caption"
            elide: Text.ElideMiddle
            text: imports.fileName
        }

        // Working
        RowLayout {
            visible: root.stage === "reading" || root.stage === "storing" || root.stage === "downloading"
            spacing: Theme.s3
            PIcon { name: "loader-circle"; size: Theme.iconMd; color: Theme.accent }
            PLabel {
                text: root.stage === "storing" ? qsTr("Saving the import (a backup first)…")
                    : root.stage === "downloading" ? qsTr("Downloading %1…").arg(root.d.name || "")
                    : qsTr("Reading the file…")
            }
        }

        // What each of a spreadsheet's columns is
        ImportColumns {
            id: columnsPage
            visible: root.stage === "columns"
            Layout.fillWidth: true
            onEscaped: root.reject()
        }

        // World taxonomies the file needs: download them first?
        ColumnLayout {
            visible: root.stage === "taxonomies"
            Layout.fillWidth: true
            spacing: Theme.s2
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: qsTr("This file has sightings in world taxonomies your list doesn't have yet:")
            }
            Repeater {
                model: root.stage === "taxonomies" ? (root.d.names || []) : []
                delegate: PLabel {
                    required property var modelData
                    kind: "title"
                    text: modelData
                }
            }
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.textMuted
                text: qsTr("Download them from releases.scythebill.com and add them to your list first? If not, those sightings won't be imported (you can save their rows afterwards).")
            }
        }

        // Only the new dates?
        PLabel {
            visible: root.stage === "dates"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: qsTr("%1 of the %2 dates in this file have no sightings in your list yet (%3 to %4). Import only those dates? The others look like ones you imported before.")
                .arg(root.d.new).arg(root.d.inFile).arg(root.d.first).arg(root.d.last)
        }
        PLabel {
            visible: root.stage === "allDates"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: qsTr("Every date in this file (%1) already has sightings in your list, so it was probably imported before. Import it anyway?").arg(root.d.inFile)
        }

        // Names Pipit didn't know
        ColumnLayout {
            visible: root.stage === "names"
            Layout.fillWidth: true
            spacing: Theme.s3
            readonly property var current: imports.currentName || ({})
            PLabel {
                kind: "overline"
                text: qsTr("Name %1 of %2 Pipit didn't recognize").arg(imports.nameIndex + 1).arg(imports.nameCount)
            }
            Badge {
                // the names are in several taxonomies: this one is searched in its own
                objectName: "importNameTaxonomy"
                visible: (parent.current.taxonomy || "") !== ""
                text: parent.current.taxonomy || ""
                tone: Theme.info
            }
            PLabel { kind: "title"; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: parent.current.common || parent.current.scientific || "" }
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.textMuted
                visible: text !== ""
                text: [parent.current.common ? parent.current.scientific : "", parent.current.subspecies]
                    .filter(t => t).join(" ")
            }
            PLabel {
                Layout.fillWidth: true
                kind: "caption"
                wrapMode: Text.WordWrap
                visible: (parent.current.places || "") !== ""
                text: qsTr("Seen at %1").arg(parent.current.places || "")
            }
            SuggestField {
                id: nameField
                objectName: "importNameField"
                Layout.fillWidth: true
                placeholderText: qsTr("Which species is it? Type part of a name, Enter picks it")
                suggestions: imports.matches
                primaryRole: "name"
                secondaryRole: "scientific"
                onQueryEdited: q => imports.searchSpecies(q)
                onChosen: index => { imports.pickMatch(index); text = "" }
                onEscaped: if (text === "") root.reject()
            }
            PLabel {
                kind: "caption"
                text: qsTr("Leave it out (Ctrl+L) to import everything else; its rows can be saved to a file afterwards.")
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
            }
        }

        // Locations Pipit couldn't place
        ColumnLayout {
            id: placePage
            visible: root.stage === "places"
            Layout.fillWidth: true
            spacing: Theme.s3
            readonly property var current: imports.currentPlace || ({})
            readonly property bool existing: !!current.existing
            readonly property string picked: (existing ? current.chosen : current.parent) || ""
            // Without a name to search for, the nearest existing locations are offered
            readonly property bool offersNearest: existing && !!current.nearby
            // What's typed in the search isn't what was picked: Enter picks, not Next (nor
            // with the nearest locations open, which nothing was typed for)
            readonly property bool searching: placeField.activeFocus && (placeField.text !== picked || placeField.open)
            PLabel {
                kind: "overline"
                text: qsTr("Location %1 of %2 Pipit couldn't place").arg(imports.placeIndex + 1).arg(imports.placeCount)
            }
            PLabel { kind: "title"; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: placePage.current.text || qsTr("A location without a name") }
            PLabel {
                objectName: "importPlaceCoordinates"
                visible: !!placePage.current.coordinates
                kind: "caption"
                text: qsTr("Coordinates in the file: %1").arg(placePage.current.coordinates || "")
            }
            Card {
                Layout.fillWidth: true
                implicitHeight: placeRows.height + 2 * padV
                visible: placeRows.count > 0
                border.color: placeRows.activeFocus ? Theme.accent : Theme.border
                ListView {  // the file's sightings there, by date
                    id: placeRows
                    objectName: "importPlaceRows"
                    width: parent.width
                    height: Math.min(contentHeight, Theme.rowHDense * 5)
                    clip: true
                    activeFocusOnTab: contentHeight > height
                    boundsBehavior: Flickable.StopAtBounds
                    model: placePage.current.dates || []
                    Keys.onUpPressed: contentY = Math.max(originY, contentY - Theme.rowHDense)
                    Keys.onDownPressed: contentY = Math.min(originY + contentHeight - height, contentY + Theme.rowHDense)
                    Accessible.name: qsTr("The file's sightings there")
                    delegate: RowLayout {
                        required property var modelData
                        width: ListView.view.width
                        spacing: Theme.s3
                        PLabel {
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: Theme.grid(88)
                            kind: "num"
                            color: Theme.textMuted
                            text: modelData.date || qsTr("No date")
                        }
                        PLabel { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData.species }
                    }
                }
            }
            RowLayout {
                spacing: Theme.s2
                PButton {
                    objectName: "importPlaceExisting"
                    text: qsTr("Existing location")
                    variant: placePage.existing ? "primary" : "secondary"
                    onClicked: root.setExisting(true)
                }
                PButton {
                    objectName: "importPlaceNew"
                    text: qsTr("New location")
                    iconName: "plus"
                    variant: placePage.existing ? "secondary" : "primary"
                    onClicked: root.setExisting(false)
                }
            }
            PLabel { visible: !placePage.existing; kind: "overline"; text: qsTr("Name") }
            PTextField {
                id: placeName
                objectName: "importPlaceName"
                visible: !placePage.existing
                Layout.fillWidth: true
                placeholderText: qsTr("The new location's name")
                Accessible.name: placeholderText
                onTextEdited: imports.setPlaceName(text)
            }
            PLabel { visible: !placePage.existing; kind: "overline"; text: qsTr("Inside") }
            SuggestField {
                id: placeField
                objectName: "importPlaceField"
                Layout.fillWidth: true
                placeholderText: placePage.existing
                    ? qsTr("Which location is it? Type part of its name, Enter picks it")
                    : qsTr("Inside which location is it? Type part of its name, Enter picks it")
                Accessible.name: placeholderText
                suggestions: imports.placeMatches
                secondaryRole: "distance"
                secondaryNum: true
                onQueryEdited: q => {
                    imports.unpickPlace()
                    imports.searchPlaces(q)
                    if (q === "" && placePage.offersNearest) Qt.callLater(placeField.openSuggestions)
                }
                onChosen: index => { imports.pickPlace(index); text = placePage.picked }
                onEscaped: root.reject()
            }
            PLabel {
                objectName: "importPlaceDistance"
                visible: placePage.existing && !!placePage.current.distance
                kind: "caption"
                text: qsTr("%1 from the coordinates in the file").arg(placePage.current.distance || "")
            }
            PLabel {
                Layout.fillWidth: true
                kind: "caption"
                wrapMode: Text.WordWrap
                text: placePage.existing
                    ? (placePage.offersNearest ? qsTr("Alt+E shows the nearest ones.") + " " : "")
                      + qsTr("Not there yet? Alt+N adds a new location.")
                    : (placePage.current.coordinates
                        ? qsTr("The new location is added with the import, and gets the coordinates.")
                        : qsTr("The new location is added with the import."))
                      + " " + (placePage.current.nearby
                        ? qsTr("Alt+E chooses from the nearest ones.")
                        : qsTr("Alt+E chooses one that's already there."))
            }
        }

        // Who saw them
        ColumnLayout {
            visible: root.stage === "observers"
            Layout.fillWidth: true
            spacing: Theme.s3
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: qsTr("This list has observers, and the file doesn't say who saw these %1 sightings. Choose who did; Enter sightings starts from the same observers next time.").arg(root.d.total)
            }
            ObserverChips {
                id: importWho
                Layout.fillWidth: true
                chips: imports.chosenObservers
                suggestions: imports.observerMatches
                objectPrefix: "importWho"
                placeholderText: imports.chosenObservers.length ? qsTr("Add an observer") : qsTr("No one yet: add an observer")
                accessibleName: qsTr("Who saw them: type an observer's name or abbreviation, Enter adds them, Backspace takes the last one out")
                onQueryEdited: text => imports.findObserver(text)
                onChosen: index => imports.addObserver(index)
                onRemoved: xmlId => imports.removeObserver(xmlId)
                onEscaped: root.reject()
            }
            PLabel { kind: "overline"; text: qsTr("New observer") }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.s2
                PTextField {
                    id: newName
                    objectName: "importNewObserverName"
                    Layout.fillWidth: true
                    placeholderText: qsTr("Name")
                    onTextChanged: { if (!newAbbreviation.typed) newAbbreviation.text = imports.suggestAbbreviation(text); newProblem.text = "" }
                    onAccepted: root.addNewObserver()
                }
                PTextField {
                    id: newAbbreviation
                    objectName: "importNewObserverAbbreviation"
                    property bool typed: false
                    Layout.preferredWidth: Theme.grid(120)
                    num: true
                    placeholderText: qsTr("Abbreviation")
                    Accessible.name: qsTr("Abbreviation: suggested from the name until you type one")
                    onTextEdited: { typed = true; newProblem.text = "" }
                    onAccepted: root.addNewObserver()
                }
                PButton {
                    objectName: "importAddNewObserver"
                    text: qsTr("Add")
                    iconName: "user-plus"
                    variant: "secondary"
                    enabled: newName.text.trim() !== "" || newAbbreviation.text.trim() !== ""
                    onClicked: root.addNewObserver()
                }
            }
            RowLayout {
                visible: newProblem.text !== ""
                spacing: Theme.s2
                PIcon { name: "triangle-alert"; size: Theme.iconSm; color: Theme.warning }
                PLabel { id: newProblem; objectName: "importNewObserverProblem"; kind: "caption" }
            }
        }

        // Sightings already in the list, at other places or with other observers
        PLabel {
            visible: root.stage === "locationsDiffer"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            readonly property var shares: ({ all: qsTr("All"), aFew: qsTr("A few"), many: qsTr("Many"), most: qsTr("Most"), nearlyAll: qsTr("Nearly all") })
            text: qsTr("%1 of the sightings that match ones in your list (same date, time and species) are at other places. Keep them as separate sightings, or treat them as the same ones?").arg(shares[root.d.share] || "")
        }
        PLabel {
            visible: root.stage === "observersDiffer"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: qsTr("Some of these sightings are already in your list (same date, time and species) with other observers. Merge the observers into your list's sightings, replace your list's sightings with these, or keep your list's and leave these out?")
        }

        // Sightings already in the list
        PLabel {
            visible: root.stage === "duplicates"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: root.d.all
                ? qsTr("All %1 sightings are already in your list (same date, time and species).").arg(root.d.total)
                : qsTr("%1 of the %2 sightings are already in your list (same date, time and species).").arg(root.d.duplicates).arg(root.d.total)
        }

        // Review
        ColumnLayout {
            visible: root.stage === "review"
            Layout.fillWidth: true
            spacing: Theme.s4
            RowLayout {
                spacing: Theme.s3
                KpiCard { label: qsTr("Sightings to add"); value: String(root.d.added || 0) }
                KpiCard {
                    label: qsTr("Replaced"); value: String(root.d.removed || 0)
                    sub: qsTr("already in your list")
                    visible: (root.d.removed || 0) > 0
                }
                KpiCard { label: qsTr("New locations"); value: String(root.d.newPlaces || 0) }
                KpiCard {
                    label: qsTr("Checklists"); value: String((root.d.visitsAdded || 0) + (root.d.visitsReplaced || 0))
                    sub: (root.d.visitsReplaced || 0) > 0 ? qsTr("%1 replaced").arg(root.d.visitsReplaced) : ""
                }
            }
            ColumnLayout {
                // several taxonomies: how many sightings go into each
                objectName: "importByTaxonomy"
                visible: (root.d.byTaxonomy || []).length > 0
                spacing: Theme.s1
                PLabel { kind: "overline"; text: qsTr("By taxonomy") }
                Repeater {
                    model: root.d.byTaxonomy || []
                    delegate: PLabel {
                        required property var modelData
                        text: qsTr("%1: %n sightings", "", modelData.count).arg(modelData.name)
                    }
                }
            }
            PLabel { kind: "overline"; text: qsTr("New locations"); visible: placeList.count > 0 }
            ListView {
                id: placeList
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(count, 6) * Theme.rowHDense
                visible: count > 0
                clip: true
                model: root.d.places || []
                delegate: PLabel {
                    required property var modelData
                    width: ListView.view.width
                    height: Theme.rowHDense
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                    text: modelData
                }
            }
            ColumnLayout {
                spacing: Theme.s1
                StatusChip {
                    visible: (root.d.failed || 0) > 0
                    kind: "warning"
                    text: qsTr("%n rows not imported (names left out, or unreadable)", "", root.d.failed || 0)
                }
                StatusChip {
                    objectName: "importMissingTaxonomies"
                    visible: (root.d.inMissingTaxonomies || 0) > 0
                    kind: "warning"
                    text: qsTr("%n rows not imported: the list doesn't have their taxonomies (%1)", "",
                               root.d.inMissingTaxonomies || 0).arg(root.d.missingTaxonomies || "")
                }
                StatusChip {
                    visible: (root.d.updatedPlaces || 0) > 0
                    kind: "info"
                    text: qsTr("%n of your locations get coordinates or an eBird hotspot", "", root.d.updatedPlaces || 0)
                }
                StatusChip {
                    visible: (root.d.spuhsDropped || 0) > 0
                    kind: "neutral"
                    text: qsTr("%n eBird “sp.” rows left out", "", root.d.spuhsDropped || 0)
                }
                StatusChip {
                    visible: (root.d.spToResolve || 0) > 0
                    kind: "info"
                    text: qsTr("%n names fit more than one species there; imported as a “sp.”, to resolve next", "", root.d.spToResolve || 0)
                }
            }
        }

        // Failed
        RowLayout {
            visible: root.stage === "failed"
            Layout.fillWidth: true
            spacing: Theme.s3
            PIcon { name: "octagon-alert"; size: Theme.iconMd; color: Theme.negative; Layout.alignment: Qt.AlignTop }
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: qsTr("The file was not imported: %1").arg(imports.error)
            }
        }
    }

    // The page's main answer (what Enter does unless a button has the focus).
    function primary() {
        if (stage === "columns") imports.acceptColumns()
        else if (stage === "taxonomies") imports.answerTaxonomies("download")
        else if (stage === "dates") imports.answerDates(true)
        else if (stage === "allDates") imports.importAnyway()
        else if (stage === "duplicates") imports.answerDuplicates(d.all ? "importAll" : "drop")
        else if (stage === "places") imports.nextPlace()
        else if (stage === "observers") imports.chooseObservers()
        else if (stage === "locationsDiffer") imports.answerLocations("separate")
        else if (stage === "observersDiffer") imports.answerObservers("mergeObservers")
        else if (stage === "review") imports.confirm()
        else if (stage === "failed") reject()
    }
    // To the sheet, if there are several to choose from, else the first column.
    function focusColumns() { if (stage === "columns") columnsPage.focusFirst() }
    // An unplaced location's page, filled in from its answer so far.
    function loadPlace() {
        const current = imports.currentPlace
        placeName.text = current.name || ""
        placeField.text = placePage.picked
        placeRows.positionViewAtBeginning()
        Qt.callLater(focusPlace)
    }
    // To what's missing: which location (with those of that name, if there are any), or
    // what the new one is inside; else to the name, or the location picked.
    function focusPlace() {
        if (stage !== "places") return
        if (placePage.existing || placePage.picked === "") placeField.forceActiveFocus()
        else placeName.forceActiveFocus()
        if (placePage.existing && placePage.picked === "") {
            placeField.text = imports.currentPlace.name || ""
            placeField.showSuggestions()
        }
        if (placeField.activeFocus) placeField.selectAll()
        else placeName.selectAll()
    }
    function setExisting(existing) {
        placeField.closeSuggestions()
        imports.setPlaceExisting(existing)
        placeField.text = placePage.picked
        focusPlace()
        if (placePage.offersNearest && placePage.picked !== "") {  // what's picked stays until another is
            imports.searchPlaces("")
            placeField.openSuggestions()
        }
    }
    Connections {
        target: imports
        function onPlaceShown() { root.loadPlace() }
        function onColumnsShown() { Qt.callLater(root.focusColumns) }
    }
    function addNewObserver() {
        const problem = imports.newObserver(newName.text, newAbbreviation.text)
        newProblem.text = problem
        if (problem === "") {
            newName.text = ""
            newAbbreviation.text = ""
            newAbbreviation.typed = false
            importWho.field.forceActiveFocus()
        }
    }
    // Enter presses the focused button (in a new observer's fields, adds them), else gives
    // the page's main answer; on the names page the species field takes Enter itself,
    // and so do the searches for a location (an unplaced one, or a column's) while something
    // is typed in them and a column's open list of fields.
    Shortcut {
        enabled: root.visible && root.stage !== "names" && !(root.stage === "places" && placePage.searching)
                 && !(root.stage === "columns" && columnsPage.choosing)
        sequences: ["Return", "Enter"]
        onActivated: {
            const focused = closeButton.Window.activeFocusItem
            if (focused === newName || focused === newAbbreviation) root.addNewObserver()
            else if (focused && focused.clicked && focused.visible && focused.enabled) focused.clicked()
            else root.primary()
        }
    }
    Shortcut { enabled: root.visible && root.stage === "names"; sequence: "Ctrl+L"; onActivated: imports.leaveOut() }
    Shortcut { enabled: root.visible && root.stage === "names"; sequence: "Alt+Left"; onActivated: imports.previousName() }
    Shortcut { enabled: root.visible && root.stage === "places"; sequence: "Alt+Left"; onActivated: imports.previousPlace() }
    Shortcut { enabled: root.visible && root.stage === "places"; sequence: "Alt+E"; onActivated: root.setExisting(true) }
    Shortcut { enabled: root.visible && root.stage === "places"; sequence: "Alt+N"; onActivated: root.setExisting(false) }

    footerItem: [
        PButton {
            id: closeButton
            text: root.stage === "failed" ? qsTr("Close") : qsTr("Cancel")
            variant: "ghost"
            enabled: root.stage !== "storing" && root.stage !== "downloading"
            onClicked: root.reject()
        },
        // columns
        PButton { objectName: "importColumnsNext"; visible: root.stage === "columns"; enabled: !columnsPage.problem; text: qsTr("Next"); variant: "primary"; onClicked: imports.acceptColumns() },
        // taxonomies
        PButton { objectName: "importSkipTaxonomies"; visible: root.stage === "taxonomies"; text: qsTr("Import without them"); variant: "secondary"; onClicked: imports.answerTaxonomies("skip") },
        PButton { id: downloadButton; objectName: "importDownloadTaxonomies"; visible: root.stage === "taxonomies"; text: qsTr("Download"); variant: "primary"; onClicked: imports.answerTaxonomies("download") },
        // dates
        PButton { visible: root.stage === "dates"; text: qsTr("All dates"); variant: "secondary"; onClicked: imports.answerDates(false) },
        PButton { id: onlyNew; objectName: "importOnlyNew"; visible: root.stage === "dates"; text: qsTr("Only new dates"); variant: "primary"; onClicked: imports.answerDates(true) },
        // allDates
        PButton { id: anyway; visible: root.stage === "allDates"; text: qsTr("Import anyway"); variant: "primary"; onClicked: imports.importAnyway() },
        // names
        PButton { visible: root.stage === "names" && imports.nameIndex > 0; text: qsTr("Back"); variant: "ghost"; onClicked: imports.previousName() },
        PButton { objectName: "importLeaveOut"; visible: root.stage === "names"; text: qsTr("Leave out"); variant: "secondary"; onClicked: imports.leaveOut() },
        // places
        PButton { objectName: "importPlaceBack"; visible: root.stage === "places" && imports.placeIndex > 0; text: qsTr("Back"); variant: "ghost"; onClicked: imports.previousPlace() },
        PButton {
            objectName: "importPlaceNext"
            visible: root.stage === "places"
            enabled: !!placePage.current.ready
            text: imports.placeIndex + 1 < imports.placeCount ? qsTr("Next") : qsTr("OK")
            variant: "primary"
            onClicked: imports.nextPlace()
        },
        // duplicates
        PButton { id: drop; objectName: "importDrop"; visible: root.stage === "duplicates" && !root.d.all; text: qsTr("Leave them out"); variant: "primary"; onClicked: imports.answerDuplicates("drop") },
        PButton { visible: root.stage === "duplicates"; text: qsTr("Replace them"); variant: "secondary"; onClicked: imports.answerDuplicates("overwrite") },
        PButton { id: importAll; visible: root.stage === "duplicates"; text: qsTr("Import them too"); variant: root.d.all ? "primary" : "secondary"; onClicked: imports.answerDuplicates("importAll") },
        // observers
        PButton {
            objectName: "importChooseObservers"
            visible: root.stage === "observers"
            enabled: imports.chosenObservers.length > 0
            text: qsTr("Continue")
            variant: "primary"
            onClicked: imports.chooseObservers()
        },
        // locationsDiffer
        PButton { objectName: "importMergeSightings"; visible: root.stage === "locationsDiffer"; text: qsTr("Same sightings"); variant: "secondary"; onClicked: imports.answerLocations("merge") },
        PButton { id: separateButton; objectName: "importSeparateSightings"; visible: root.stage === "locationsDiffer"; text: qsTr("Separate sightings"); variant: "primary"; onClicked: imports.answerLocations("separate") },
        // observersDiffer
        PButton { objectName: "importPreferExisting"; visible: root.stage === "observersDiffer"; text: qsTr("Keep your list's"); variant: "secondary"; onClicked: imports.answerObservers("preferExisting") },
        PButton { objectName: "importPreferImport"; visible: root.stage === "observersDiffer"; text: qsTr("Replace with these"); variant: "secondary"; onClicked: imports.answerObservers("preferImport") },
        PButton { id: mergeObserversButton; objectName: "importMergeObservers"; visible: root.stage === "observersDiffer"; text: qsTr("Merge observers"); variant: "primary"; onClicked: imports.answerObservers("mergeObservers") },
        // review
        PButton {
            objectName: "importSaveFailed"
            visible: root.stage === "review" && ((root.d.failed || 0) > 0 || (root.d.inMissingTaxonomies || 0) > 0)
            text: qsTr("Save rows not imported"); variant: "ghost"; onClicked: imports.saveFailedRows()
        },
        PButton {
            id: importButton
            objectName: "importStore"
            visible: root.stage === "review"
            text: qsTr("Import")
            variant: "primary"
            onClicked: imports.confirm()
        }
    ]
}
