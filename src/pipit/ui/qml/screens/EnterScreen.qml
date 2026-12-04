// Enter sightings: a date, up to four locations (A-D) each with its own visit details, the
// species field, and the day's species list (the checklist of its locations), with a column
// per location. Opening the screen starts a blank entry for today unless one is in progress.
// Keyboard map (also in F1):
//   date field  "t" today, "y" yesterday, "+"/"-" a day later/earlier, or 2026-11-24
//   Tab         date -> location A -> species field -> the list
//   Alt+1..4    make location A-D active (adds it if it is the next one) and edit its location
//   Alt+Shift+2..4  remove location B-D
//   Alt+V       the active location's visit details (protocol, start, effort, comments)
//   Ctrl+J      species field: "mall 12", "amro a3 b1" (counts per location); Enter records
//               the suggestion, and so does Space when the word names it ("mall")
//   Down        from the species field into the list (see EntryList): Space ticks, Enter
//               opens the species' details
//   Ctrl+Shift+D  discard the entry (after asking)
//   Alt+T       a day or a trip (one location, start and end dates, name, start time and
//               notes; Alt+V then goes to the trip's name)
//   Alt+W       Who (a list with observers): type a name or abbreviation, Enter adds them,
//               Backspace in the empty field takes the last one out; new birds are theirs
//   Ctrl+Enter  save the day (each location becomes its own visit), or the trip; Ctrl+Z
//               undoes it
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit
import "entry"

Item {
    id: root
    objectName: "enterScreen"
    readonly property bool shown: shell.currentKey === "enter"
    readonly property bool working: app.hasList && app.taxaReady && entry.ready

    function focusSpecies(text) {
        species.forceActiveFocus()
        if (text !== undefined && text !== "") {
            species.text = species.text + text
            species.queryEdited(species.text)
        }
    }
    function focusSlot(index) {
        if (index >= entry.slotCount) {
            if (index !== entry.slotCount) return
            entry.addSlot()
        }
        entry.setActiveSlot("ABCD"[index])
        Qt.callLater(() => { const card = slotCards.itemAt(index); if (card) card.focusPlace() })
    }
    function openDetails(index, subspecies) {
        const row = entry.detailsRow(index)
        if (row < 0) return
        details.row = row
        details.reload()
        side.currentIndex = 1
        if (subspecies && !details.hasSubspecies())
            app.message(qsTr("%1 has no subspecies to choose from").arg(details.d.name))
        Qt.callLater(() => subspecies && details.hasSubspecies() ? details.focusSubspecies() : details.focusCount())
    }
    function closeDetails() {
        side.currentIndex = 0
        details.row = -1
        list.focusRow(list.currentIndex)
    }
    function focusVisitDetails() {
        const card = slotCards.itemAt("ABCD".indexOf(entry.activeSlot))
        if (card) card.focusDetails()
    }
    onShownChanged: if (shown && working) {
        entry.prepareEntry()
        side.currentIndex = 0
        Qt.callLater(() => date.forceActiveFocus())
    }

    Shortcut { enabled: root.shown && root.working; sequence: "Ctrl+J"; onActivated: root.focusSpecies() }
    Shortcut {
        enabled: root.shown && root.working
        sequences: ["Ctrl+Return", "Ctrl+Enter"]
        onActivated: entry.finish()
    }
    // A saved day: the next entry starts from the date
    Connections {
        target: entry
        function onSaved() {
            side.currentIndex = 0
            if (root.shown) date.forceActiveFocus()
        }
    }
    Shortcut {
        enabled: root.shown && root.working
        sequence: "Alt+V"
        onActivated: root.focusVisitDetails()
    }
    Shortcut {
        enabled: root.shown && root.working
        sequence: "Alt+T"
        onActivated: root.setTrip(!entry.isTrip)
    }
    Shortcut {
        enabled: root.shown && root.working && entry.hasObservers
        sequence: "Alt+W"
        onActivated: whoField.forceActiveFocus()
    }
    function setTrip(on) {
        // Keep a date being typed: the switch refreshes the fields from the entry
        if (date.activeFocus) date.apply()
        if (endDate.activeFocus) endDate.apply()
        entry.setTrip(on)
        Qt.callLater(() => (on ? endDate : date).forceActiveFocus())
    }
    Shortcut {
        enabled: root.shown && root.working
        sequence: "Ctrl+Shift+D"
        onActivated: discardDialog.open()
    }
    Instantiator {
        model: 4
        delegate: Shortcut {
            required property int index
            enabled: root.shown && root.working && (index === 0 || !entry.isTrip)
            sequence: "Alt+" + (index + 1)
            onActivated: root.focusSlot(index)
        }
    }
    Instantiator {
        model: 3
        delegate: Shortcut {
            required property int index
            enabled: root.shown && root.working
            sequence: "Alt+Shift+" + (index + 2)
            onActivated: entry.removeSlot("BCD"[index])
        }
    }

    // ---------------------------------------------------------------- not ready
    EmptyState {
        anchors.centerIn: parent
        visible: !root.working
        iconName: app.hasList && !app.readOnly ? "loader-circle" : "notebook-pen"
        title: !app.hasList ? qsTr("Open or import a list")
             : app.readOnly ? qsTr("This list is read-only")
             : qsTr("Loading the taxonomy…")
        text: !app.hasList ? qsTr("Ctrl+O opens a Pipit list. “Import Scythebill list” in Ctrl+K brings in a .bsxm file.")
            : app.readOnly ? app.problems.join("\n") : ""
    }

    // ---------------------------------------------------------------- entry
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.windowPad
        spacing: Theme.sectionGap
        visible: root.working

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s3
            Repeater {  // a day or a trip
                model: [{ trip: false, label: qsTr("Day"), icon: "calendar" },
                        { trip: true, label: qsTr("Trip"), icon: "route" }]
                PButton {
                    required property var modelData
                    objectName: modelData.trip ? "tripButton" : "dayButton"
                    compact: true
                    iconName: modelData.icon
                    variant: entry.isTrip === modelData.trip ? "primary" : "secondary"
                    text: modelData.label
                    onClicked: root.setTrip(modelData.trip)
                }
            }
            KeyHint { keys: "Alt+T"; subtle: true }
            PTextField {
                id: date
                objectName: "dateField"
                Layout.preferredWidth: Theme.grid(150)
                num: true
                text: entry.dateText
                placeholderText: entry.isTrip ? qsTr("Start") : qsTr("Date")
                Accessible.name: entry.isTrip ? qsTr("Trip start: t today, y yesterday, + or − a day")
                                              : qsTr("Date: t today, y yesterday, + or − a day")
                function apply() { if (!entry.setDate(text)) text = Qt.binding(() => entry.dateText) }
                onActiveFocusChanged: if (!activeFocus) apply()  // Alt+T or a click away keeps it
                Keys.onReturnPressed: apply()
                Keys.onEnterPressed: apply()
                Keys.onTabPressed: event => {
                    apply()
                    if (entry.isTrip) endDate.forceActiveFocus()
                    else root.focusSlot(0)
                    event.accepted = true
                }
                Keys.onPressed: event => {
                    // Nothing typed to undo: undo the last saved change (a day just saved)
                    if (event.matches(StandardKey.Undo) && !canUndo) { app.undo(); event.accepted = true }
                    else if (event.matches(StandardKey.Redo) && !canRedo) { app.redo(); event.accepted = true }
                }
            }
            PLabel { visible: entry.isTrip; text: "→"; color: Theme.textMuted }
            PTextField {
                id: endDate
                objectName: "endDateField"
                visible: entry.isTrip
                Layout.preferredWidth: Theme.grid(150)
                num: true
                text: entry.endDateText
                placeholderText: qsTr("End")
                Accessible.name: qsTr("Trip end: t today, + or − a day, or a date such as 2026-07")
                function apply() { if (!entry.setEndDate(text)) text = Qt.binding(() => entry.endDateText) }
                onActiveFocusChanged: if (!activeFocus && visible) apply()
                Keys.onReturnPressed: apply()
                Keys.onEnterPressed: apply()
                Keys.onTabPressed: event => { apply(); root.focusSlot(0); event.accepted = true }
                Keys.onBacktabPressed: event => { apply(); date.forceActiveFocus(); event.accepted = true }
            }
            PLabel { kind: "caption"; text: qsTr("t today · y yesterday · + / − a day") }
            Item { Layout.fillWidth: true }
            Badge { text: app.displayTaxonomyName; neutral: true }
            PLabel { kind: "num"; text: entry.summary; color: Theme.textMuted }
            PButton {
                objectName: "addLocationButton"
                visible: entry.slotCount < 4 && !entry.isTrip
                text: qsTr("Add location")
                iconName: "plus"
                compact: true
                onClicked: root.focusSlot(entry.slotCount)
            }
            PButton {
                objectName: "discardButton"
                variant: "danger"
                text: qsTr("Discard")
                compact: true
                leftPadding: Theme.s2
                rightPadding: Theme.s2
                font.pixelSize: Theme.sizeCaption
                onClicked: discardDialog.open()
            }
            PButton {
                objectName: "finishButton"
                variant: "primary"
                text: entry.isTrip ? qsTr("Save trip") : qsTr("Save day")
                iconName: "save"
                enabled: entry.canSave
                implicitHeight: Theme.grid(40)
                Layout.preferredWidth: Math.max(implicitWidth, Theme.grid(160))
                leftPadding: Theme.s4
                rightPadding: Theme.s4
                onClicked: entry.finish()
            }
            KeyHint { keys: "Ctrl+Enter"; subtle: true }
        }

        RowLayout {  // Who saw the birds: on a list with observers
            objectName: "whoRow"
            Layout.fillWidth: true
            spacing: Theme.s2
            visible: entry.hasObservers
            PIcon { name: "users"; size: Theme.iconSm; color: Theme.textMuted }
            PLabel { kind: "caption"; text: qsTr("Who") }
            Repeater {
                model: entry.who
                Rectangle {  // a chip: the observer, and x to take them out
                    id: chip
                    required property var modelData
                    objectName: "whoChip_" + modelData.xmlId
                    implicitHeight: Theme.controlHCompact
                    implicitWidth: chipRow.implicitWidth + Theme.s2 + Theme.s1
                    radius: Theme.radiusSm
                    color: Theme.surface3
                    border.color: Theme.border
                    RowLayout {
                        id: chipRow
                        anchors.verticalCenter: parent.verticalCenter
                        x: Theme.s2
                        spacing: 0
                        PLabel { text: chip.modelData.label }
                        PIconButton {
                            iconName: "x"
                            tip: qsTr("Take %1 out").arg(chip.modelData.label)
                            implicitWidth: Theme.controlHCompact
                            implicitHeight: Theme.controlHCompact
                            onClicked: entry.removeWho(chip.modelData.xmlId)
                        }
                    }
                }
            }
            SuggestField {
                id: whoField
                objectName: "whoField"
                Layout.preferredWidth: Theme.grid(220)
                implicitHeight: Theme.controlHCompact
                placeholderText: entry.who.length ? qsTr("Add an observer") : qsTr("No one: add an observer")
                Accessible.name: qsTr("Who: type an observer's name or abbreviation, Enter adds them, Backspace takes the last one out")
                suggestions: entry.whoChoices
                secondaryRole: "detail"
                onQueryEdited: text => entry.findWho(text)
                onChosen: index => { entry.addWho(index); text = "" }
                onActiveFocusChanged: if (activeFocus) showSuggestions()
                onEmptyBackspace: if (entry.who.length) entry.removeWho(entry.who[entry.who.length - 1].xmlId)
                Keys.onTabPressed: event => { root.focusSpecies(); event.accepted = true }
            }
            KeyHint { keys: "Alt+W"; subtle: true }
            Item { Layout.fillWidth: true }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: Math.min(entry.slotCount, 2)
            columnSpacing: Theme.s2
            rowSpacing: Theme.s2
            Repeater {
                id: slotCards
                model: entry.slots
                SlotCard {
                    required property var model
                    slot: model
                    Layout.fillWidth: true
                    onPlaceDone: root.focusSpecies()
                    onDone: root.focusSpecies()
                }
            }
        }

        // The species field, above the list
        Card {
            Layout.fillWidth: true
            padV: Theme.s1
            padH: Theme.s3
            implicitHeight: Theme.controlH + 2 * Theme.s1
            RowLayout {
                anchors.fill: parent
                spacing: Theme.s2
                PIcon { name: "search" }
                SuggestField {
                    id: species
                    objectName: "speciesField"
                    // After Space records a species, what's typed next may be its count ("mall
                    // 12", "amro a3 b1"): kept for that row (-1: none) while it reads as counts
                    property int countFor: -1
                    property string countName: ""
                    property int lastRow: -1  // the row the last choice recorded
                    Layout.fillWidth: true
                    bare: true
                    placeholderText: countFor >= 0
                        ? qsTr("Count for %1 (12, ~30, a3 b1), then Enter; or the next species").arg(countName)
                        : qsTr("Species: a few letters or a code (“mall”, “amro 3”), then Enter, or Space for a code; Down goes to the list")
                    suggestions: entry.matches
                    primaryRole: "name"
                    secondaryRole: "scientific"
                    tertiaryRole: "status"
                    onQueryEdited: q => {
                        if (countFor >= 0 && entry.isCountText(q)) {
                            entry.searchSpecies("")  // counts, not a search
                            return
                        }
                        countFor = -1
                        entry.searchSpecies(q)
                    }
                    onChosen: index => {
                        const row = entry.chooseSpecies(index)
                        text = ""
                        countFor = -1
                        lastRow = row
                        if (row >= 0) list.showRow(entry.indexOfRow(row))
                    }
                    onEscaped: { text = ""; countFor = -1 }
                    Keys.onSpacePressed: event => {
                        if (countFor < 0 && open && rows() > 0 && (entry.spaceRecords || currentIndex > 0)) {
                            choose(currentIndex)
                            countFor = lastRow
                            countName = lastRow >= 0 ? entry.rowName(lastRow) : ""
                            event.accepted = true
                        } else {
                            event.accepted = false
                        }
                    }
                    function applyCounts(event) {
                        if (countFor >= 0 && entry.isCountText(text)) {
                            entry.applyCounts(countFor, text)
                            text = ""
                            countFor = -1
                            event.accepted = true
                        } else {
                            event.accepted = false
                        }
                    }
                    Keys.onReturnPressed: event => applyCounts(event)
                    Keys.onEnterPressed: event => applyCounts(event)
                    Keys.onDownPressed: event => {
                        if (open) { event.accepted = false; return }
                        list.focusRow(Math.max(0, list.currentIndex))
                    }
                    Keys.onTabPressed: event => {
                        list.focusRow(Math.max(0, list.currentIndex))
                        event.accepted = true
                    }
                    Keys.onBacktabPressed: event => {
                        const card = slotCards.itemAt("ABCD".indexOf(entry.activeSlot))
                        if (card) card.focusPlace()
                        event.accepted = true
                    }
                }
                KeyHint { keys: "Ctrl+J"; subtle: true }
            }
        }

        B.SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal
            handle: Rectangle { implicitWidth: Theme.s2; color: "transparent" }

            Card {
                B.SplitView.fillWidth: true
                padV: 0
                padH: 0
                EntryList {
                    id: list
                    anchors.fill: parent
                    onTypeToSpecies: text => root.focusSpecies(text)
                    onOpenDetails: index => root.openDetails(index, false)
                    onPickSubspecies: index => root.openDetails(index, true)
                }
            }

            Card {
                B.SplitView.preferredWidth: Theme.sidePaneW
                B.SplitView.minimumWidth: Theme.grid(240)
                StackLayout {
                    id: side
                    anchors.fill: parent
                    currentIndex: 0

                    // The running tally, then what's left before saving
                    ColumnLayout {
                        spacing: Theme.s2
                        RowLayout {
                            Layout.fillWidth: true
                            SectionHeader { Layout.fillWidth: true; text: qsTr("Recorded") }
                            PLabel { kind: "num"; text: tallyList.count; color: Theme.accent }
                        }
                        PLabel {
                            visible: tallyList.count === 0
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            color: Theme.textMuted
                            text: qsTr("Species you tick or type appear here.")
                        }
                        ListView {
                            id: tallyList
                            objectName: "tallyList"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: entry.tally
                            B.ScrollBar.vertical: B.ScrollBar {}
                            delegate: Rectangle {
                                id: tallyItem
                                required property string name
                                required property string counts
                                required property string key
                                width: ListView.view.width
                                height: Theme.rowHDense
                                radius: Theme.radiusSm
                                color: tallyHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                                HoverHandler { id: tallyHover }
                                TapHandler { onTapped: list.focusRow(entry.indexOfKey(tallyItem.key)) }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.s2
                                    anchors.rightMargin: Theme.s2
                                    PLabel { Layout.fillWidth: true; text: tallyItem.name; elide: Text.ElideRight }
                                    PLabel { kind: "num"; text: tallyItem.counts; color: Theme.textMuted }
                                }
                            }
                        }
                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                        SectionHeader { text: qsTr("Before saving") }
                        Repeater {
                            model: entry.problems
                            RowLayout {
                                required property string modelData
                                Layout.fillWidth: true
                                spacing: Theme.s2
                                PIcon {
                                    name: modelData.startsWith("Note") ? "info" : "triangle-alert"
                                    size: Theme.iconSm
                                    color: modelData.startsWith("Note") ? Theme.textMuted : Theme.warning
                                }
                                PLabel { Layout.fillWidth: true; text: modelData; wrapMode: Text.WordWrap }
                            }
                        }
                        PLabel {
                            visible: entry.problems.length === 0
                            text: qsTr("Ready to save.")
                            color: Theme.positive
                        }
                    }

                    DetailsPanel {
                        id: details
                        objectName: "detailsPanel"
                        onDone: root.closeDetails()
                        onMoved: row => list.showRow(entry.indexOfRow(row))
                    }
                }
            }
        }
    }

    PDialog {
        id: discardDialog
        objectName: "discardDialog"
        heading: qsTr("Discard this entry?")
        onOpened: confirmDiscard.forceActiveFocus()
        PLabel {
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: qsTr("The species and visit details you've entered here aren't saved, and are thrown away. Nothing you've already saved changes.")
        }
        footerItem: [
            PButton { text: qsTr("Keep entering"); variant: "ghost"; onClicked: discardDialog.close() },
            PButton {
                id: confirmDiscard
                objectName: "confirmDiscard"
                text: qsTr("Discard")
                variant: "danger"
                onClicked: {
                    discardDialog.close()
                    entry.discard()
                    side.currentIndex = 0
                    date.forceActiveFocus()
                }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }
}
