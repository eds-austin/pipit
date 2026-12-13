// Importing an eBird "My Data" file: the backend (imports) walks through Scythebill's
// questions, one page each — only the new dates?, names Pipit didn't know, who saw them (a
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
    width: Math.min(Theme.grid(680), parent ? parent.width - 2 * Theme.s7 : Theme.grid(680))
    readonly property string stage: imports.stage
    readonly property var d: imports.details || ({})

    function show() { open(); focusPage() }
    function focusPage() {
        if (stage === "names") nameField.forceActiveFocus()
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
        if (stage === "taxonomies") imports.answerTaxonomies("download")
        else if (stage === "dates") imports.answerDates(true)
        else if (stage === "allDates") imports.importAnyway()
        else if (stage === "duplicates") imports.answerDuplicates(d.all ? "importAll" : "drop")
        else if (stage === "observers") imports.chooseObservers()
        else if (stage === "locationsDiffer") imports.answerLocations("separate")
        else if (stage === "observersDiffer") imports.answerObservers("mergeObservers")
        else if (stage === "review") imports.confirm()
        else if (stage === "failed") reject()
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
    // the page's main answer; on the names page the species field takes Enter itself.
    Shortcut {
        enabled: root.visible && root.stage !== "names"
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

    footerItem: [
        PButton {
            id: closeButton
            text: root.stage === "failed" ? qsTr("Close") : qsTr("Cancel")
            variant: "ghost"
            enabled: root.stage !== "storing" && root.stage !== "downloading"
            onClicked: root.reject()
        },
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
