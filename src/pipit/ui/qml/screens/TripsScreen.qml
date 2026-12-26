// Trips: the trips newest first, the species seen on the chosen one (its own sightings,
// and any inside its place within its dates, as in Scythebill), and the trip to edit.
// Trips inferred from the sightings are listed too, marked "Inferred" (#126); the first
// change to one saves it.
// Keyboard map (also in F1):
//   Ctrl+F or /     filter trips by name or notes (typing in the list starts a filter too)
//   Up/Down         choose a trip; Enter or Tab into its species, Esc back
//   Insert          a new trip: the trip's form, empty; Enter or Ctrl+S adds it, Esc cancels
//   F2              edit the trip: Enter or Ctrl+S saves, Esc puts it back
//   Ctrl+P          choose the trip's place
//   Ctrl+E          edit the trip's list in Enter sightings (its birds at its location with
//                   no date of their own)
//   Ctrl+Delete     delete the trip (its sightings stay; Ctrl+Z undoes); on an inferred one,
//                   "Not a trip" hides it
//   Ctrl+Shift+H    the hidden trips, to show one again
//   Ctrl+Shift+T    create trips automatically from your visits, leaving out places you
//                   choose
//   Space           mark the trip to merge (again to take the mark off)
//   Ctrl+Shift+M    merge the marked trips into one new trip, after a confirmation
//   Ctrl+H          home areas and the local distance (#125)
//   Ctrl+V          (in the list) file the cut sightings into the trip (#38)
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit
import "locations"
import "reports"
import "trips"

Item {
    id: root
    objectName: "tripsScreen"
    readonly property bool shown: shell.currentKey === "trips"
    readonly property bool working: app.hasList && (trips.hasTrips || creating)
    property bool creating: false       // the form is for a new trip (Insert)
    readonly property var current: creating ? ({}) : trips.trip
    readonly property bool has: current.row !== undefined
    readonly property bool inferred: has && current.inferred
    readonly property bool canEditList: has && !inferred && writable && current.placeXmlId !== ""
    readonly property bool writable: !app.readOnly
    readonly property bool dialogOpen: placeDialog.visible || deleteDialog.visible || automaticDialog.visible
                                       || mergeDialog.visible || homeAreasDialog.visible
                                       || notATripDialog.visible || hiddenTripsDialog.visible
                                       || tripReportDialog.visible || tripReportResult.visible
    property bool awaitingTripReport: false
    property var edited: ({})
    readonly property bool dirty: Object.keys(edited).length > 0
    onDirtyChanged: if (dirty) trips.keepChosen()
    onCreatingChanged: if (creating) trips.keepChosen()
    // Inferred trips arriving behind a dialog leave its trip chosen. If that trip is gone, the
    // dialogs about it close, rather than go on about the one now in its place.
    onDialogOpenChanged: if (dialogOpen) trips.keepChosen()
    readonly property var currentRow: current.row
    onCurrentRowChanged: {
        for (const dialog of [placeDialog, deleteDialog, notATripDialog])
            if (dialog.visible) dialog.close()
    }

    function value(name) { return edited[name] !== undefined ? edited[name] : current[name] }
    function set(name, newValue) {
        const copy = Object.assign({}, edited)
        if (newValue === current[name]) delete copy[name]
        else copy[name] = newValue
        edited = copy
    }
    function revert() {
        edited = {}
        for (const field of [nameField, startField, endField, notesField])
            field.text = Qt.binding(() => root.current[field.key] || "")
    }
    function save() {
        if (creating) {
            if (trips.newTrip(value("name") || "", value("start") || "", value("end") || "",
                              value("placeXmlId") || "", value("notes") || "")) {
                creating = false
                edited = {}
                focusList()
            }
            return
        }
        if (!has || !dirty) return
        if (trips.saveTrip(current.row, value("name"), value("start"), value("end"),
                           value("placeXmlId"), value("notes"))) {
            edited = {}
            focusList()
        }
    }
    function focusList() { tripList.forceActiveFocus() }
    function startNew() {
        creating = true
        revert()
        Qt.callLater(() => nameField.forceActiveFocus())
    }
    function cancelEdit() {  // Esc in the form: put it back (a new trip is not made), to the list
        creating = false
        revert()
        focusList()
    }
    Connections {  // choosing a trip leaves a new trip unmade
        target: trips
        function onChosen() { root.creating = false }
    }
    function startFilter(text) {
        filter.forceActiveFocus()
        if (text) { filter.text = text; trips.setFilter(text) } else filter.selectAll()
    }
    onCurrentChanged: revert()
    onShownChanged: { trips.setActive(shown); if (shown && working) Qt.callLater(focusList) }
    Component.onCompleted: trips.setActive(shown)
    // Inferred trips can arrive at any time. The first ones replace the empty screen, and new
    // ones make the list's rows again: a dialog or the palette open meanwhile keeps the keys,
    // but the row they'd go back to when it closes is gone, so the list takes them then.
    readonly property Item focusItem: Window.activeFocusItem
    onFocusItemChanged: if (unfocused()) Qt.callLater(refocus)
    onWorkingChanged: if (working) Qt.callLater(focusFirst)
    function focusIn(container) {
        for (let item = Window.activeFocusItem; item; item = item.parent)
            if (item === container) return true
        return false
    }
    function unfocused() {  // nothing has the keys but the window, or something around this screen
        for (let item = root; item; item = item.parent)
            if (item === Window.activeFocusItem) return true
        return !Window.activeFocusItem
    }
    function refocus() { if (shown && working && !creating && unfocused()) focusList() }
    function focusFirst() { if (shown && working && !creating && !focusIn(B.Overlay.overlay)) focusList() }
    function remove() { if (inferred) notATripDialog.open(); else deleteDialog.open() }

    Connections {  // a trip asked for from outside (#86)
        target: requests
        function onShown(screen) { if (screen === "trips") Qt.callLater(root.focusList) }
    }

    Shortcut { enabled: root.shown && root.working && !root.dialogOpen; sequence: "Ctrl+F"; onActivated: root.startFilter("") }
    Shortcut { enabled: root.shown && root.working && !root.dialogOpen; sequence: "Ctrl+S"; onActivated: root.save() }
    Shortcut { enabled: root.shown && root.working && root.has && root.writable && !root.dialogOpen; sequence: "F2"; onActivated: nameField.forceActiveFocus() }
    Shortcut { enabled: root.shown && root.working && (root.has || root.creating) && root.writable && !root.dialogOpen; sequence: "Ctrl+P"; onActivated: placeDialog.show() }
    Shortcut { enabled: root.shown && app.hasList && root.writable && !root.dialogOpen; sequence: "Ins"; onActivated: root.startNew() }
    Shortcut { enabled: root.shown && root.working && root.has && root.writable && !root.dialogOpen; sequence: "Ctrl+Del"; onActivated: root.remove() }
    Shortcut { enabled: root.shown && root.working && root.has && !root.dialogOpen && !reports.makingTripReport; sequence: "Ctrl+T"; onActivated: root.tripReport() }

    Shortcut { enabled: root.shown && root.working && root.canEditList && !root.dialogOpen; sequence: "Ctrl+E"; onActivated: root.editList() }
    Shortcut { enabled: root.shown && app.hasList && root.writable && !root.dialogOpen; sequence: "Ctrl+Shift+T"; onActivated: automaticDialog.show() }
    Shortcut { enabled: root.shown && app.hasList && root.writable && !root.dialogOpen; sequence: "Ctrl+H"; onActivated: homeAreasDialog.show() }
    Shortcut { enabled: root.shown && app.hasList && root.writable && !root.dialogOpen; sequence: "Ctrl+Shift+H"; onActivated: hiddenTripsDialog.show() }
    Shortcut { enabled: root.shown && root.working && root.writable && !root.dialogOpen; sequence: "Ctrl+Shift+M"; onActivated: mergeDialog.show() }
    function paste() { if (root.has && !root.creating && !root.dialogOpen) trips.pasteOnto(root.current.row) }
    Connections {
        target: shell
        enabled: root.shown && root.working
        function onActionRequested(key) { if (key === "app.paste") root.paste() }
    }
    function editList() {
        if (entry.openTrip(root.current.xmlId)) shell.go("enter")
    }
    function tripReport() { tripReportDialog.show([root.current.xmlId]) }
    // The result opens when a report asked for here is ready.
    Connections {
        target: reports
        function onTripReportChanged() {
            if (root.awaitingTripReport && !reports.makingTripReport) {
                root.awaitingTripReport = false
                if (reports.hasTripReport)
                    tripReportResult.show()
            }
        }
    }

    EmptyState {
        anchors.centerIn: parent
        visible: !root.working
        iconName: "route"
        title: !app.hasList ? qsTr("Open or import a list")
               : trips.workingOut ? qsTr("Working out your trips…") : qsTr("No trips in this list")
        text: app.hasList
              ? qsTr("Insert makes a new trip. A trip's list can also be entered in Enter sightings (Alt+T).")
              : qsTr("Ctrl+O opens a Pipit list. “Import Scythebill list” in Ctrl+K brings in a .bsxm file.")
        PButton {
            objectName: "emptyNewTrip"
            Layout.alignment: Qt.AlignHCenter
            visible: app.hasList && root.writable
            variant: "primary"
            iconName: "plus"
            text: qsTr("New trip")
            onClicked: root.startNew()
        }
        PButton {
            objectName: "emptyHiddenTrips"
            Layout.alignment: Qt.AlignHCenter
            visible: trips.hiddenTripCount > 0 && root.writable
            iconName: "undo-2"
            text: qsTr("Hidden trips…")
            onClicked: hiddenTripsDialog.show()
        }
    }

    B.SplitView {
        anchors.fill: parent
        anchors.margins: Theme.windowPad
        visible: root.working
        orientation: Qt.Horizontal
        handle: Rectangle { implicitWidth: Theme.s3; color: "transparent" }

        // ------------------------------------------------------------ trips
        Card {
            B.SplitView.preferredWidth: Theme.grid(300)
            B.SplitView.minimumWidth: Theme.grid(220)
            padV: Theme.s2
            padH: 0
            ColumnLayout {
                anchors.fill: parent
                spacing: Theme.s2
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.s2
                    Layout.rightMargin: Theme.s2
                    spacing: Theme.s2
                    PIcon { name: "search"; size: Theme.iconSm; Layout.leftMargin: Theme.s1 }
                    PTextField {
                        id: filter
                        objectName: "tripFilter"
                        Layout.fillWidth: true
                        implicitHeight: Theme.controlHCompact
                        bare: true
                        placeholderText: qsTr("Filter trips (Ctrl+F)")
                        // Not a binding: filterText is trimmed, so it would take out a space as it's typed.
                        Component.onCompleted: text = trips.filterText
                        onTextEdited: trips.setFilter(text)
                        clearable: true
                        onCleared: trips.setFilter("")
                        Keys.onDownPressed: root.focusList()
                        Keys.onReturnPressed: root.focusList()
                        Keys.onEnterPressed: root.focusList()
                        Keys.onEscapePressed: { text = ""; trips.setFilter(""); root.focusList() }
                        Connections {  // when the filter changes other than by typing here
                            target: trips
                            function onFilterChanged() {
                                if (filter.text.trim() !== trips.filterText) filter.text = trips.filterText
                            }
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                ListView {
                    id: tripList
                    objectName: "tripList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: trips.trips
                    currentIndex: trips.currentIndex
                    highlightMoveDuration: 0
                    keyNavigationEnabled: false
                    boundsBehavior: Flickable.StopAtBounds
                    B.ScrollBar.vertical: B.ScrollBar {}
                    Accessible.name: qsTr("Trips")
                    onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                    Keys.onPressed: event => {
                        const index = trips.currentIndex
                        if (event.key === Qt.Key_V && (event.modifiers & Qt.ControlModifier)) root.paste()
                        else if (event.key === Qt.Key_Up) trips.selectIndex(index - 1)
                        else if (event.key === Qt.Key_Down) trips.selectIndex(index + 1)
                        else if (event.key === Qt.Key_Home) trips.selectIndex(0)
                        else if (event.key === Qt.Key_End) trips.selectIndex(count - 1)
                        else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Tab)
                            speciesTable.focusList()
                        else if (event.key === Qt.Key_Space && root.writable && index >= 0)
                            trips.toggleMark(index)
                        else if (event.text.length === 1 && /\S/.test(event.text) && !(event.modifiers & Qt.ControlModifier))
                            root.startFilter(event.text === "/" ? "" : event.text)
                        else return
                        event.accepted = true
                    }
                    delegate: Rectangle {
                        id: item
                        required property int row
                        required property string name
                        required property string dates
                        required property string place
                        required property bool marked
                        required property bool inferred
                        readonly property bool selected: row === root.current.row
                        width: ListView.view.width
                        height: Theme.grid(52)
                        color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                             : marked ? Theme.tint(Theme.accent, Theme.rowAlpha, Theme.surface)
                             : hover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                        Rectangle { visible: item.selected; width: 2; height: parent.height; color: tripList.activeFocus ? Theme.accent : Theme.borderStrong }
                        HoverHandler { id: hover }
                        TapHandler { onTapped: { trips.select(item.row); tripList.forceActiveFocus() } }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: Theme.s3
                            anchors.rightMargin: Theme.s3
                            spacing: Theme.s2
                            PIcon {
                                visible: trips.markedTrips > 0
                                name: item.marked ? "square-check" : "square"
                                size: Theme.iconSm
                                color: item.marked ? Theme.accent : Theme.textFaint
                                Accessible.name: item.marked ? qsTr("Marked to merge") : qsTr("Not marked")
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                spacing: 0
                                Item { Layout.fillHeight: true }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.s2
                                    PLabel { Layout.fillWidth: true; text: item.name; font.weight: Font.DemiBold }
                                    Badge { visible: item.inferred; neutral: true; text: qsTr("Inferred") }
                                }
                                PLabel {
                                    Layout.fillWidth: true
                                    kind: "caption"
                                    text: item.place !== "" ? item.dates + " · " + item.place : item.dates
                                }
                                Item { Layout.fillHeight: true }
                            }
                        }
                    }
                }
            }
        }

        // ------------------------------------------------------------ species
        Card {
            B.SplitView.fillWidth: true
            B.SplitView.minimumWidth: Theme.grid(360)
            padV: 0
            padH: 0
            ColumnLayout {
                anchors.fill: parent
                spacing: 0
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Theme.headerH
                    Column {
                        anchors.left: parent.left
                        anchors.leftMargin: Theme.s4
                        anchors.right: figures.left
                        anchors.rightMargin: Theme.s5
                        anchors.verticalCenter: parent.verticalCenter
                        PLabel { width: parent.width; kind: "title"; text: root.creating ? qsTr("New trip") : root.has ? root.current.name : "" }
                        PLabel { width: parent.width; kind: "caption"; text: root.has ? root.current.dates : "" }
                    }
                    RowLayout {
                        id: figures
                        visible: !root.creating
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: Theme.s5
                        ColumnLayout {
                            spacing: 0
                            PLabel { kind: "overline"; text: qsTr("Species") }
                            PLabel { objectName: "tripSpeciesCount"; kind: "kpi"; text: trips.speciesCount }
                        }
                        ColumnLayout {
                            spacing: 0
                            PLabel { kind: "overline"; text: qsTr("Sightings") }
                            PLabel { kind: "kpi"; text: trips.sightingCount }
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                PLabel {
                    Layout.fillWidth: true
                    Layout.margins: Theme.s4
                    visible: root.creating
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                    text: qsTr("Once added, the trip shows the species seen inside its location (anywhere, if it has none) within its dates.")
                }
                Item { Layout.fillHeight: true; visible: root.creating }
                SpeciesTable {
                    id: speciesTable
                    visible: !root.creating
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    source: trips.species
                    onBack: root.focusList()
                }
            }
        }

        // ------------------------------------------------------------ the trip
        Card {
            B.SplitView.preferredWidth: Theme.grid(300)
            B.SplitView.minimumWidth: Theme.grid(260)
            ColumnLayout {
                anchors.fill: parent
                spacing: Theme.s2
                enabled: root.has || root.creating
                SectionHeader { text: root.creating ? qsTr("New trip") : root.inferred ? qsTr("Inferred trip") : qsTr("Trip") }
                PLabel {
                    objectName: "inferredNote"
                    Layout.fillWidth: true
                    visible: root.inferred
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                    text: qsTr("Worked out from your sightings. Edit it to save it, and it won't change on its own.")
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Theme.s3
                    rowSpacing: Theme.s2
                    enabled: root.writable
                    PLabel { kind: "caption"; text: qsTr("Name") }
                    PTextField {
                        id: nameField
                        objectName: "tripName"
                        readonly property string key: "name"
                        Layout.fillWidth: true
                        text: root.current.name || ""
                        onTextEdited: root.set("name", text)
                        Keys.onReturnPressed: root.save()
                        Keys.onEnterPressed: root.save()
                        Keys.onEscapePressed: root.cancelEdit()
                    }
                    PLabel { kind: "caption"; text: qsTr("From") }
                    PTextField {
                        id: startField
                        objectName: "tripStart"
                        readonly property string key: "start"
                        Layout.fillWidth: true
                        num: true
                        placeholderText: "2026-05-01"
                        text: root.current.start || ""
                        onTextEdited: root.set("start", text)
                        Keys.onReturnPressed: root.save()
                        Keys.onEnterPressed: root.save()
                        Keys.onEscapePressed: root.cancelEdit()
                    }
                    PLabel { kind: "caption"; text: qsTr("To") }
                    PTextField {
                        id: endField
                        objectName: "tripEnd"
                        readonly property string key: "end"
                        Layout.fillWidth: true
                        num: true
                        placeholderText: "2026-05-08"
                        text: root.current.end || ""
                        onTextEdited: root.set("end", text)
                        Keys.onReturnPressed: root.save()
                        Keys.onEnterPressed: root.save()
                        Keys.onEscapePressed: root.cancelEdit()
                    }
                    PLabel { kind: "caption"; text: qsTr("Location") }
                    PButton {
                        objectName: "tripPlaceButton"
                        Layout.fillWidth: true
                        compact: true
                        iconName: "map-pin"
                        text: root.edited.placeLabel !== undefined ? root.edited.placeLabel
                              : (root.current.place || qsTr("No location"))
                        onClicked: placeDialog.show()
                    }
                    PLabel { kind: "caption"; text: qsTr("Notes") }
                    PTextField {
                        id: notesField
                        objectName: "tripNotes"
                        readonly property string key: "notes"
                        Layout.fillWidth: true
                        text: root.current.notes || ""
                        onTextEdited: root.set("notes", text)
                        Keys.onReturnPressed: root.save()
                        Keys.onEnterPressed: root.save()
                        Keys.onEscapePressed: root.cancelEdit()
                    }
                }
                PLabel {
                    Layout.fillWidth: true
                    visible: root.has && (root.current.links > 0 || root.current.photos > 0)
                    kind: "caption"
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                    text: root.has ? qsTr("%1 links and %2 photos, kept as they are.")
                                         .arg(root.current.links).arg(root.current.photos) : ""
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s2
                    PButton {
                        objectName: "saveTrip"
                        variant: "primary"
                        text: root.creating ? qsTr("Add trip") : qsTr("Save")
                        enabled: root.writable && root.dirty
                        onClicked: root.save()
                    }
                    KeyHint { keys: "Ctrl+S"; subtle: true }
                    Item { Layout.fillWidth: true }
                    PButton {
                        visible: root.dirty || root.creating
                        variant: "ghost"
                        text: root.creating ? qsTr("Cancel") : qsTr("Revert")
                        onClicked: root.creating ? root.cancelEdit() : root.revert()
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                ActionRow {
                    objectName: "newTripAction"
                    Layout.fillWidth: true
                    text: qsTr("New trip")
                    iconName: "plus"
                    keys: "Ins"
                    enabled: root.writable && !root.creating
                    onClicked: root.startNew()
                }
                ActionRow {
                    objectName: "automaticTripsAction"
                    Layout.fillWidth: true
                    text: qsTr("Trips from visits…")
                    iconName: "wand-sparkles"
                    keys: "Ctrl+Shift+T"
                    enabled: root.writable && !root.creating
                    onClicked: automaticDialog.show()
                }
                ActionRow {
                    objectName: "homeAreasAction"
                    Layout.fillWidth: true
                    text: qsTr("Home areas…")
                    iconName: "house"
                    keys: "Ctrl+H"
                    enabled: root.writable && !root.creating
                    onClicked: homeAreasDialog.show()
                }
                ActionRow {
                    objectName: "hiddenTripsAction"
                    Layout.fillWidth: true
                    text: qsTr("Hidden trips…")
                    iconName: "undo-2"
                    keys: "Ctrl+Shift+H"
                    enabled: root.writable && !root.creating && trips.hiddenTripCount > 0
                    blockedReason: trips.hiddenTripCount === 0 ? qsTr("No trips are hidden.") : ""
                    onClicked: hiddenTripsDialog.show()
                }
                ActionRow {
                    objectName: "mergeTripsAction"
                    Layout.fillWidth: true
                    text: trips.markedTrips > 1 ? qsTr("Merge %1 trips…").arg(trips.markedTrips)
                                                : qsTr("Merge trips…")
                    iconName: "git-merge"
                    keys: "Ctrl+Shift+M"
                    enabled: root.writable && !root.creating && trips.markedTrips > 1
                    blockedReason: trips.markedTrips < 2 ? qsTr("Mark two or more trips with Space.") : ""
                    onClicked: mergeDialog.show()
                }
                ActionRow {
                    objectName: "tripReportAction"
                    Layout.fillWidth: true
                    text: qsTr("Trip report")
                    iconName: "file-text"
                    keys: "Ctrl+T"
                    enabled: root.has && !reports.makingTripReport
                    onClicked: root.tripReport()
                }
                ActionRow {
                    objectName: "editTripListAction"
                    Layout.fillWidth: true
                    text: qsTr("Edit its list")
                    iconName: "notebook-pen"
                    keys: "Ctrl+E"
                    enabled: root.canEditList
                    blockedReason: root.inferred ? qsTr("An inferred trip's sightings all have dates of their own.") : ""
                    onClicked: root.editList()
                }
                ActionRow {
                    Layout.fillWidth: true
                    text: qsTr("Edit the trip")
                    iconName: "pencil"
                    keys: "F2"
                    enabled: root.has && root.writable
                    onClicked: nameField.forceActiveFocus()
                }
                ActionRow {
                    objectName: "deleteTripButton"
                    Layout.fillWidth: true
                    text: root.inferred ? qsTr("Not a trip…") : qsTr("Delete trip")
                    iconName: root.inferred ? "x" : "trash-2"
                    keys: "Ctrl+Del"
                    danger: !root.inferred
                    enabled: root.has && root.writable
                    onClicked: root.remove()
                }
                Item { Layout.fillHeight: true }
            }
        }
    }

    // Merge the marked trips: what the new trip will be, then Enter merges (one undo step).
    PDialog {
        id: mergeDialog
        objectName: "mergeTripsDialog"
        readonly property var preview: trips.mergePreview
        heading: qsTr("Merge %1 trips?").arg(trips.markedTrips)
        function show() {
            if (trips.markedTrips < 2) {
                app.message(qsTr("Mark two or more trips with Space, then merge them."))
                return
            }
            open()
        }
        onOpened: confirmMerge.forceActiveFocus()
        onClosed: root.focusList()
        Column {
            width: parent.width
            spacing: Theme.s3
            PLabel {
                width: parent.width
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                text: (mergeDialog.preview.saved === (mergeDialog.preview.names || []).length
                       ? qsTr("%1 become one new trip, and they're deleted. Their sightings move to it. Ctrl+Z undoes this.")
                       : mergeDialog.preview.saved > 0
                       ? qsTr("%1 become one new saved trip. Those already saved are deleted, and their sightings move to it. Ctrl+Z undoes this.")
                       : qsTr("%1 become one new saved trip. Ctrl+Z undoes this."))
                      .arg((mergeDialog.preview.names || []).join(", "))
            }
            Grid {
                columns: 2
                columnSpacing: Theme.s4
                rowSpacing: Theme.s1
                PLabel { kind: "overline"; text: qsTr("Name") }
                PLabel { objectName: "mergedName"; text: mergeDialog.preview.name || qsTr("(No name)") }
                PLabel { kind: "overline"; text: qsTr("Dates") }
                PLabel { text: mergeDialog.preview.dates || "" }
                PLabel { kind: "overline"; text: qsTr("Place") }
                PLabel { text: mergeDialog.preview.place || qsTr("None (they're in no place in common)") }
                PLabel { kind: "overline"; text: qsTr("Sightings") }
                PLabel { kind: "num"; text: String(mergeDialog.preview.sightings || 0) }
            }
            PLabel {
                width: parent.width
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                kind: "caption"
                text: qsTr("Notes, links and photos are kept together. You can edit the trip afterwards with F2.")
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: mergeDialog.close() },
            PButton {
                id: confirmMerge
                objectName: "confirmMergeTrips"
                text: qsTr("Merge")
                variant: "primary"
                onClicked: { trips.mergeMarked(); mergeDialog.close() }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }

    // The trip's place: type part of a name; "No place" makes it anywhere.
    PDialog {
        id: placeDialog
        objectName: "tripPlaceDialog"
        heading: root.creating ? qsTr("Location of the new trip")
                               : qsTr("Location of %1").arg(root.has ? root.current.name : "")
        function show() {
            placeFilter.text = ""
            trips.findPlaces("")
            placeList.currentIndex = 0
            open()
            placeFilter.forceActiveFocus()
        }
        function choose(index) {
            const xmlId = trips.choiceXmlId(index)
            if (xmlId === "?") return
            const copy = Object.assign({}, root.edited)
            if (xmlId === (root.current.placeXmlId || "")) {
                delete copy.placeXmlId
                delete copy.placeLabel
            } else {
                copy.placeXmlId = xmlId
                copy.placeLabel = xmlId === "" ? qsTr("No location") : trips.choiceLabel(index)
            }
            root.edited = copy
            close()
        }
        onClosed: nameField.forceActiveFocus()
        ColumnLayout {
            width: parent.width
            spacing: Theme.s3
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                color: Theme.textMuted
                visible: !root.creating
                text: qsTr("Sightings on the trip at its present location move to the new one when you save, as in Scythebill.")
            }
            PTextField {
                id: placeFilter
                objectName: "tripPlaceFilter"
                Layout.fillWidth: true
                placeholderText: qsTr("Type part of a name")
                onTextEdited: { trips.findPlaces(text); placeList.currentIndex = 0 }
                Keys.onDownPressed: placeList.currentIndex = Math.min(placeList.count - 1, placeList.currentIndex + 1)
                Keys.onUpPressed: placeList.currentIndex = Math.max(0, placeList.currentIndex - 1)
                Keys.onReturnPressed: placeDialog.choose(placeList.currentIndex)
                Keys.onEnterPressed: placeDialog.choose(placeList.currentIndex)
            }
            ListView {
                id: placeList
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.rowH * 7
                clip: true
                model: trips.choices
                highlightMoveDuration: 0
                B.ScrollBar.vertical: B.ScrollBar {}
                delegate: Rectangle {
                    id: choice
                    required property int index
                    required property string name
                    required property string path
                    width: ListView.view.width
                    height: Theme.rowH
                    radius: Theme.radiusSm
                    color: ListView.isCurrentItem ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface2) : "transparent"
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s3
                        anchors.rightMargin: Theme.s3
                        spacing: 0
                        PLabel { Layout.fillWidth: true; text: choice.name }
                        PLabel { Layout.fillWidth: true; kind: "caption"; text: choice.path; visible: choice.path !== "" }
                    }
                    TapHandler { onTapped: placeDialog.choose(choice.index) }
                }
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: placeDialog.close() },
            PButton { text: qsTr("Choose"); variant: "primary"; enabled: placeList.count > 0; onClicked: placeDialog.choose(placeList.currentIndex) }
        ]
    }

    // Scythebill's Automatically create trips: visits less than a month apart that share a
    // place become one trip, named for the place and dates; days already on a trip are left
    // alone. Type part of a name and Enter to leave a place (and the places inside it) out.
    PDialog {
        id: automaticDialog
        objectName: "automaticTripsDialog"
        heading: qsTr("Create trips automatically")
        function show() {
            trips.startAutomaticTrips()
            excludeFilter.text = ""
            trips.findPlaces("")
            open()
            excludeFilter.forceActiveFocus()
        }
        function confirmTyped() {  // leave out the place typed, or, with nothing typed, create them
            if (excludeFilter.text.trim() !== "") exclude(excludeList.currentIndex)
            else if (createAutomatic.enabled) createAutomatic.clicked()
        }
        function exclude(index) {
            if (excludeFilter.text.trim() === "") return
            trips.excludeChoice(index)
            excludeFilter.text = ""
            excludeList.currentIndex = 0
        }
        onClosed: root.focusList()
        ColumnLayout {
            width: parent.width
            spacing: Theme.s3
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                color: Theme.textMuted
                text: qsTr("Visits less than a month apart that share a place become one trip, named for the place and its dates. Days already on a trip are left as they are, and so are your sightings.")
            }
            SectionHeader { Layout.fillWidth: true; text: qsTr("Leave out") }
            Flow {
                Layout.fillWidth: true
                spacing: Theme.s1
                visible: trips.excludedPlaces.length > 0
                Repeater {
                    model: trips.excludedPlaces
                    delegate: Rectangle {
                        id: chip
                        required property var modelData
                        height: Theme.grid(28)
                        width: chipRow.implicitWidth + 2 * Theme.s2
                        radius: Theme.radiusSm
                        color: Theme.tint(Theme.accent, Theme.softAlpha, Theme.surface2)
                        RowLayout {
                            id: chipRow
                            anchors.centerIn: parent
                            spacing: Theme.s1
                            PLabel { text: chip.modelData.name }
                            PIconButton {
                                implicitWidth: Theme.grid(20)
                                implicitHeight: Theme.grid(20)
                                iconName: "x"
                                tip: qsTr("Include %1 again").arg(chip.modelData.name)
                                Accessible.name: tip
                                onClicked: trips.includePlace(chip.modelData.xmlId)
                            }
                        }
                    }
                }
            }
            PTextField {
                id: excludeFilter
                objectName: "automaticExcludeFilter"
                Layout.fillWidth: true
                placeholderText: qsTr("Type part of a place's name, then Enter to leave it out")
                onTextEdited: { trips.findPlaces(text); excludeList.currentIndex = 0 }
                Keys.onDownPressed: excludeList.currentIndex = Math.min(excludeList.count - 1, excludeList.currentIndex + 1)
                Keys.onUpPressed: excludeList.currentIndex = Math.max(0, excludeList.currentIndex - 1)
                Keys.onReturnPressed: automaticDialog.confirmTyped()
                Keys.onEnterPressed: automaticDialog.confirmTyped()
            }
            ListView {
                id: excludeList
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.rowH * 5
                visible: excludeFilter.text.trim() !== ""
                clip: true
                model: trips.choices
                highlightMoveDuration: 0
                B.ScrollBar.vertical: B.ScrollBar {}
                delegate: Rectangle {
                    id: excludeChoice
                    required property int index
                    required property string name
                    required property string path
                    width: ListView.view.width
                    height: Theme.rowH
                    radius: Theme.radiusSm
                    color: ListView.isCurrentItem ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface2) : "transparent"
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s3
                        anchors.rightMargin: Theme.s3
                        spacing: 0
                        PLabel { Layout.fillWidth: true; text: excludeChoice.name }
                        PLabel { Layout.fillWidth: true; kind: "caption"; text: excludeChoice.path; visible: excludeChoice.path !== "" }
                    }
                    TapHandler { onTapped: automaticDialog.exclude(excludeChoice.index) }
                }
            }
            PLabel {
                objectName: "automaticTripCount"
                Layout.fillWidth: true
                color: trips.automaticTripCount > 0 ? Theme.text : Theme.textMuted
                text: trips.automaticTripCount === 0 ? qsTr("No new trips: every visit is on a trip or left out")
                      : trips.automaticTripCount === 1 ? qsTr("Makes 1 trip")
                      : qsTr("Makes %1 trips").arg(trips.automaticTripCount)
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: automaticDialog.close() },
            PButton {
                id: createAutomatic
                objectName: "createAutomaticTrips"
                text: qsTr("Create trips")
                variant: "primary"
                enabled: trips.automaticTripCount > 0
                onClicked: {
                    automaticDialog.close()
                    trips.createAutomaticTrips()
                }
            }
        ]
    }

    PDialog {
        id: deleteDialog
        objectName: "deleteTripDialog"
        heading: qsTr("Delete %1?").arg(root.has ? root.current.name : "")
        onOpened: confirmDelete.forceActiveFocus()
        onClosed: root.focusList()
        PLabel {
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: qsTr("No sightings are deleted, but the trip's name, notes, links and photos go. Sightings without their own date get the dates the trip's start and end share. Ctrl+Z undoes this.")
                  + (root.has && root.current.mayComeBack
                     ? "\n\n" + qsTr("Its days may still be shown as an inferred trip. If they are, Not a trip hides it.") : "")
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: deleteDialog.close() },
            PButton {
                id: confirmDelete
                objectName: "confirmDeleteTrip"
                text: qsTr("Delete")
                variant: "danger"
                onClicked: { trips.deleteTrip(root.current.row); deleteDialog.close() }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }

    // An inferred trip isn't in the list to delete: its days are hidden instead.
    PDialog {
        id: notATripDialog
        objectName: "notATripDialog"
        heading: qsTr("Not a trip?")
        onOpened: confirmHide.forceActiveFocus()
        onClosed: root.focusList()
        PLabel {
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: qsTr("Hide %1 (%2)? Its days count as local instead, and its sightings stay as they are. Hidden trips… (Ctrl+Shift+H) shows it again.")
                  .arg(root.current.name || qsTr("(No name)")).arg(root.current.dates || "")
                  + "\n\n" + qsTr("If you go there often, add it as a home area instead (Ctrl+H).")
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: notATripDialog.close() },
            PButton {
                id: confirmHide
                objectName: "confirmNotATrip"
                text: qsTr("Hide this trip")
                variant: "primary"
                onClicked: { trips.hideTrip(root.current.row); notATripDialog.close() }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }
    HiddenTripsDialog {
        id: hiddenTripsDialog
        onClosed: root.focusList()
    }
    HomeAreasDialog {
        id: homeAreasDialog
        onClosed: root.focusList()
    }
    TripReportDialog {
        id: tripReportDialog
        onClosed: if (reports.makingTripReport) root.awaitingTripReport = true
    }
    TripReportResult { id: tripReportResult }
}
