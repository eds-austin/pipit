// Locations: the place tree, what was seen in the chosen place (and every place inside
// it), and the place itself with its visits. Keyboard map (also in F1):
//   Ctrl+F or /   filter the tree (typing a letter in the tree starts a filter too)
//   Up/Down       choose a place; Right opens it, Left closes it or goes up
//   Enter, Tab    into the species list; Esc or Shift+Tab back to the tree
//   Insert        a new place inside the chosen one
//   F2            edit the place (name for your own places, coordinates, notes)
//   Ctrl+M        move it into another place; Ctrl+Shift+M merge it into another place
//   Delete        delete it (its sightings and visits move to the place it is in)
//   Ctrl+E        into its visits: Enter opens one in Enter sightings to edit, Esc back;
//                 Space marks visits (here or at other places), T makes a trip of them, or
//                 converts the visit to a trip
//   Ctrl+R        into the trips here or inside it, saved and inferred: Enter opens one, Left
//                 goes to the visits, Ctrl+V files the cut sightings into it (saving an
//                 inferred one)
//   Ctrl+V        (in the tree) move the cut sightings here, species and date kept
//   Ctrl+L        edit its own checklist (or start one: from your sightings there, from text
//                 (Ctrl+Enter finds species, Ctrl+S creates), from eBird, or empty)
// Every change is one step of Ctrl+Z.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit
import "locations"

Item {
    id: root
    objectName: "locationsScreen"
    readonly property bool shown: shell.currentKey === "locations"
    readonly property bool working: app.hasList
    readonly property var place: locations.details
    readonly property bool has: place.row !== undefined
    readonly property bool dialogOpen: addDialog.visible || editDialog.visible
                                       || pickDialog.visible || deleteDialog.visible
                                       || checklistEditor.visible || deleteChecklistDialog.visible
                                       || startChecklistDialog.visible || textChecklistDialog.visible
                                       || tripDialog.visible
    readonly property bool canChange: root.has && !app.readOnly && !root.dialogOpen

    function focusTree() { tree.forceActiveFocus() }
    function startFilter(text) {
        filter.forceActiveFocus()
        if (text) {
            filter.text = text
            locations.setFilter(text)
        } else {
            filter.selectAll()
        }
    }
    function openAdd() { if (root.canChange) addDialog.show() }
    function openEdit() { if (root.canChange) editDialog.show() }
    function startChecklist() {  // its own checklist, or how to start one
        if (!root.canChange) return
        if (root.place.hasChecklist) checklistEditor.show(root.place.xmlId, root.place.name, false)
        else startChecklistDialog.show()
    }
    function openPick(mode) { if (root.canChange && !root.place.builtIn) pickDialog.show(mode) }
    function openDelete() {
        if (!root.canChange) return
        if (root.place.deleteBlocked !== "") app.message(root.place.deleteBlocked)
        else deleteDialog.open()
    }
    function openTrip(index) {
        if (!root.working || app.readOnly || root.dialogOpen) return
        const plan = locations.tripFromVisits(index)
        if (plan.mode === undefined) {
            app.message(qsTr("Choose a visit (Ctrl+E), or mark some with Space"))
            return
        }
        tripDialog.show(index, plan)
    }
    // Ctrl+V goes to the trip if the trips have the keys, or had them when the palette or a
    // menu took them.
    property bool onTrips: false
    readonly property Item focusItem: Window.activeFocusItem
    onFocusItemChanged: {
        let inTrips = false  // the list gives the keys to its current row
        for (let item = focusItem; item; item = item.parent) {
            if (item === placePane.tripArea) inTrips = true
            if (item === root) { root.onTrips = inTrips; return }
        }
    }
    function paste() {
        if (!root.has || root.dialogOpen) return
        if (root.onTrips) locations.pasteOntoTrip()
        else locations.pasteOnto(root.place.row)
    }
    onShownChanged: { locations.setActive(shown); if (shown && working) Qt.callLater(focusTree) }
    Component.onCompleted: locations.setActive(shown)

    Connections {
        target: shell
        enabled: root.shown && root.working
        function onActionRequested(key) { if (key === "app.paste") root.paste() }
    }

    property int askedVisit: -1
    function showAskedVisit() { placePane.showVisit(askedVisit) }
    Connections {  // a visit asked for from outside (#86)
        target: requests
        function onShown(screen, visit) {
            if (screen !== "locations" || visit < 0) return
            root.askedVisit = visit
            Qt.callLater(root.showAskedVisit)
        }
    }

    Shortcut { enabled: root.shown && root.working && !root.dialogOpen; sequence: "Ctrl+F"; onActivated: root.startFilter("") }
    Shortcut { enabled: root.shown && root.working; sequence: "Ctrl+M"; onActivated: root.openPick("move") }
    Shortcut {
        enabled: root.shown && root.working && app.taxaReady
        sequence: "Ctrl+L"
        onActivated: root.startChecklist()
    }
    Shortcut {
        enabled: root.shown && root.working && !root.dialogOpen
        sequence: "Ctrl+E"
        onActivated: if (!placePane.focusVisits()) app.message(qsTr("No visits recorded at this location itself"))
    }
    Shortcut {
        enabled: root.shown && root.working && !root.dialogOpen
        sequence: "Ctrl+R"
        onActivated: if (!placePane.focusTrips()) app.message(locations.trips.workingOut
                         ? qsTr("Working out your trips: try again in a moment")
                         : qsTr("No trips at this location or inside it"))
    }
    Shortcut { enabled: root.shown && root.working; sequence: "Ctrl+Shift+M"; onActivated: root.openPick("merge") }

    EmptyState {
        anchors.centerIn: parent
        visible: !root.working
        iconName: "map-pin"
        title: qsTr("Open or import a list")
        text: qsTr("Ctrl+O opens a Pipit list. “Import Scythebill list” in Ctrl+K brings in a .bsxm file.")
    }

    B.SplitView {
        anchors.fill: parent
        anchors.margins: Theme.windowPad
        visible: root.working
        orientation: Qt.Horizontal
        handle: Rectangle { implicitWidth: Theme.s3; color: "transparent" }

        // ------------------------------------------------------------ tree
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
                        objectName: "placeFilter"
                        Layout.fillWidth: true
                        implicitHeight: Theme.controlHCompact
                        bare: true
                        placeholderText: qsTr("Filter locations (Ctrl+F)")
                        // Not a binding: filterText is trimmed, so it would take out a space as it's typed.
                        Component.onCompleted: text = locations.filterText
                        onTextEdited: locations.setFilter(text)
                        clearable: true
                        onCleared: locations.setFilter("")
                        Keys.onDownPressed: root.focusTree()
                        Keys.onReturnPressed: root.focusTree()
                        Keys.onEnterPressed: root.focusTree()
                        Keys.onEscapePressed: { text = ""; locations.setFilter(""); root.focusTree() }
                        Connections {  // when the filter changes other than by typing here
                            target: locations
                            function onFilterChanged() {
                                if (filter.text.trim() !== locations.filterText) filter.text = locations.filterText
                            }
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                PlaceTree {
                    id: tree
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    onEnterSpecies: species.focusList()
                    onFilterRequested: text => root.startFilter(text)
                    onAddRequested: root.openAdd()
                    onEditRequested: root.openEdit()
                    onDeleteRequested: root.openDelete()
                    onPasteRequested: root.paste()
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
                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Theme.headerH
                    Layout.leftMargin: Theme.s4
                    Layout.rightMargin: Theme.s4
                    spacing: Theme.s3
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        PLabel { kind: "overline"; text: qsTr("Seen in") }
                        PLabel { Layout.fillWidth: true; kind: "title"; text: root.has ? root.place.name : "" }
                    }
                    Badge { visible: app.taxaReady; text: app.browseTaxonomyName; neutral: true }
                    ColumnLayout {
                        spacing: 0
                        PLabel { Layout.alignment: Qt.AlignRight; kind: "overline"; text: qsTr("Species") }
                        PLabel {
                            objectName: "speciesCount"
                            Layout.alignment: Qt.AlignRight
                            kind: "kpi"
                            text: locations.speciesReady ? locations.speciesCount : "–"
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    SpeciesTable {
                        id: species
                        anchors.fill: parent
                        onBack: root.focusTree()
                    }
                    EmptyState {
                        anchors.centerIn: parent
                        visible: species.count === 0 && locations.speciesReady
                        iconName: "binoculars"
                        title: qsTr("Nothing seen here yet")
                        text: qsTr("Sightings in this location, or in any location inside it, are listed here.")
                    }
                    EmptyState {
                        anchors.centerIn: parent
                        visible: !app.taxaReady
                        iconName: "loader-circle"
                        title: qsTr("Loading the taxonomy…")
                    }
                }
            }
        }

        // ------------------------------------------------------------ the place
        Card {
            B.SplitView.preferredWidth: Theme.grid(280)
            B.SplitView.minimumWidth: Theme.grid(240)
            PlacePane {
                id: placePane
                anchors.fill: parent
                onBack: root.focusTree()
                onVisitChosen: (dateRaw, start) => {
                    if (entry.openVisit(root.place.xmlId, dateRaw, start)) shell.go("enter")
                }
                onAddRequested: root.openAdd()
                onEditRequested: root.openEdit()
                onMoveRequested: root.openPick("move")
                onMergeRequested: root.openPick("merge")
                onDeleteRequested: root.openDelete()
                onChecklistRequested: root.startChecklist()
                onTripRequested: index => root.openTrip(index)
                onPasteRequested: root.paste()
            }
        }
    }

    // Scythebill's Create checklist: from your sightings here (Start with your sightings), from
    // text you paste (copy-and-paste auto-magic), from the species eBird lists here, or empty.
    // Up/Down choose, Enter starts; the editor opens, and nothing is stored until Ctrl+S.
    PDialog {
        id: startChecklistDialog
        objectName: "startChecklistDialog"
        heading: qsTr("Start the checklist of %1").arg(placeName)
        property int speciesFound: 0
        property string placeXmlId: ""
        property string placeName: ""
        property string ebirdRegion: ""
        readonly property var choices: [fromSightings, fromText, fromEBird, empty]
        function show() {
            startChecklistDialog.placeXmlId = root.place.xmlId
            startChecklistDialog.placeName = root.place.name
            startChecklistDialog.speciesFound = checklist.sightingsCount(root.place.xmlId)
            startChecklistDialog.ebirdRegion = checklist.ebirdRegion(root.place.xmlId)
            open()
            // The Tab reason shows the focus ring on the chosen way
            if (startChecklistDialog.speciesFound > 0) fromSightings.forceActiveFocus(Qt.TabFocusReason)
            else fromText.forceActiveFocus(Qt.TabFocusReason)
        }
        function move(from, step) {  // the next way that can be chosen, up or down
            let index = choices.indexOf(from) + step
            while (index >= 0 && index < choices.length && !choices[index].enabled) index += step
            if (index >= 0 && index < choices.length) choices[index].forceActiveFocus(Qt.TabFocusReason)
        }
        function start(useSightings) {
            close()
            checklistEditor.show(startChecklistDialog.placeXmlId, startChecklistDialog.placeName,
                                 useSightings)
        }
        function startText() {
            close()
            textChecklistDialog.show(startChecklistDialog.placeXmlId, startChecklistDialog.placeName)
        }
        onClosed: if (!checklistEditor.visible && !textChecklistDialog.visible && !checklist.ebirdWaiting) root.focusTree()
        Connections {
            target: checklist
            function onEbirdFinished(opened, why) {
                if (opened) {
                    startChecklistDialog.close()
                    checklistEditor.showOpened()
                } else {
                    app.message(why)
                    if (startChecklistDialog.visible) fromEBird.forceActiveFocus(Qt.TabFocusReason)
                }
            }
        }
        ColumnLayout {
            width: parent.width
            spacing: Theme.s1
            PLabel {
                Layout.fillWidth: true
                Layout.bottomMargin: Theme.s2
                color: Theme.textMuted
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                text: qsTr("However it starts, you can change it before saving with Ctrl+S.")
            }
            ActionRow {
                id: fromSightings
                objectName: "startFromSightings"
                Layout.fillWidth: true
                iconName: "binoculars"
                enabled: startChecklistDialog.speciesFound > 0
                text: startChecklistDialog.speciesFound > 0
                      ? qsTr("From your sightings here: %n species", "", startChecklistDialog.speciesFound)
                      : qsTr("From your sightings here: none recorded")
                onClicked: startChecklistDialog.start(true)
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                Keys.onDownPressed: startChecklistDialog.move(fromSightings, 1)
            }
            ActionRow {
                id: fromText
                objectName: "startFromText"
                Layout.fillWidth: true
                iconName: "file-text"
                text: qsTr("From text: paste a species list or trip report")
                onClicked: startChecklistDialog.startText()
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                Keys.onUpPressed: startChecklistDialog.move(fromText, -1)
                Keys.onDownPressed: startChecklistDialog.move(fromText, 1)
            }
            ActionRow {
                id: fromEBird
                objectName: "startFromEBird"
                Layout.fillWidth: true
                iconName: checklist.ebirdWaiting ? "loader-circle" : "external-link"
                enabled: startChecklistDialog.ebirdRegion !== "" && !checklist.ebirdWaiting
                text: checklist.ebirdWaiting ? qsTr("Asking eBird…")
                      : startChecklistDialog.ebirdRegion !== ""
                        ? qsTr("From eBird: every species reported in %1").arg(startChecklistDialog.ebirdRegion)
                        : qsTr("From eBird: needs an eBird code or hotspot")
                onClicked: checklist.startFromEBird(startChecklistDialog.placeXmlId, startChecklistDialog.placeName)
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                Keys.onUpPressed: startChecklistDialog.move(fromEBird, -1)
                Keys.onDownPressed: startChecklistDialog.move(fromEBird, 1)
            }
            ActionRow {
                id: empty
                objectName: "startEmpty"
                Layout.fillWidth: true
                iconName: "list"
                text: qsTr("Empty: add species yourself")
                onClicked: startChecklistDialog.start(false)
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                Keys.onUpPressed: startChecklistDialog.move(empty, -1)
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: startChecklistDialog.close() }
        ]
    }

    // Scythebill's copy-and-paste auto-magic: paste text, Find species (Ctrl+Enter) takes out
    // the species it recognizes; again on what's left, it tries alternate names (Try harder);
    // paste more to add more. Create opens the editor with them, unsaved.
    PDialog {
        id: textChecklistDialog
        objectName: "textChecklistDialog"
        heading: qsTr("Checklist of %1 from text").arg(placeName)
        property string placeXmlId: ""
        property string placeName: ""
        width: Math.min(root.width - 2 * Theme.s8, Theme.grid(640))
        function show(xmlId, name) {
            placeXmlId = xmlId
            placeName = name
            if (!checklist.startText(xmlId)) return
            textArea.setQuietly("")
            open()
            textArea.area.forceActiveFocus()
        }
        function find() {
            if (textArea.text.trim() === "") return
            textArea.setQuietly(checklist.findInText(textArea.text))
        }
        function create() {
            if (checklist.textFound === 0) return
            close()
            if (checklist.openFromText(placeXmlId, placeName)) checklistEditor.showOpened()
        }
        onClosed: if (!checklistEditor.visible) root.focusTree()
        Shortcut {
            enabled: textChecklistDialog.visible
            sequences: ["Ctrl+Return", "Ctrl+Enter"]
            onActivated: textChecklistDialog.find()
        }
        Shortcut {
            enabled: textChecklistDialog.visible
            sequence: "Ctrl+S"
            onActivated: textChecklistDialog.create()
        }
        ColumnLayout {
            width: parent.width
            spacing: Theme.s2
            PLabel {
                Layout.fillWidth: true
                color: Theme.textMuted
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                text: checklist.textTryingHarder
                      ? qsTr("Find species again to look for alternate names in what's left, or paste more text to add species.")
                      : qsTr("Paste a species list or trip report, then Find species (Ctrl+Enter). The species it recognizes are taken out of the text.")
            }
            PLabel {
                Layout.fillWidth: true
                visible: checklist.textLimited
                kind: "caption"
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                text: qsTr("Only species on the checklist of the place it's in are looked for, with their status there.")
            }
            PTextArea {
                id: textArea
                objectName: "checklistText"
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.grid(280)
                placeholderText: qsTr("Canada Goose 14, Mallard, Great Egret…")
                onTextEdited: checklist.textEdited()
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.s2
                PIcon {
                    visible: checklist.textMessage !== ""
                    name: checklist.textFound > 0 ? "circle-check" : "info"
                    size: Theme.iconSm
                    color: checklist.textFound > 0 ? Theme.positive : Theme.textMuted
                }
                PLabel {
                    objectName: "checklistTextMessage"
                    Layout.fillWidth: true
                    text: checklist.textMessage
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                }
                PButton {
                    objectName: "findInText"
                    text: checklist.textTryingHarder ? qsTr("Try harder")
                          : checklist.textFound > 0 ? qsTr("Add more") : qsTr("Find species")
                    enabled: textArea.text.trim() !== ""
                    onClicked: textChecklistDialog.find()
                }
                KeyHint { keys: "Ctrl+Enter"; subtle: true }
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: textChecklistDialog.close() },
            PButton {
                objectName: "createFromText"
                text: checklist.textFound > 0
                      ? (checklist.textFound === 1 ? qsTr("Create with 1 species")
                                                   : qsTr("Create with %1 species").arg(checklist.textFound))
                      : qsTr("Create")
                variant: "primary"
                enabled: checklist.textFound > 0
                onClicked: textChecklistDialog.create()
            }
        ]
    }

    ChecklistEditor {
        id: checklistEditor
        onClosed: root.focusTree()
        onDeleteRequested: deleteChecklistDialog.open()
    }
    PDialog {
        id: deleteChecklistDialog
        objectName: "deleteChecklistDialog"
        heading: qsTr("Delete the checklist of %1?").arg(checklist.placeName)
        onOpened: confirmDeleteChecklist.forceActiveFocus()
        PLabel {
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: qsTr("The location then uses the checklist of the location it is in. Ctrl+Z undoes this.")
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: deleteChecklistDialog.close() },
            PButton {
                id: confirmDeleteChecklist
                objectName: "confirmDeleteChecklist"
                text: qsTr("Delete")
                variant: "danger"
                onClicked: {
                    deleteChecklistDialog.close()
                    if (checklist.deleteChecklist()) checklistEditor.close()
                }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }

    // ---------------------------------------------------------------- dialogs

    // Scythebill's Convert to a trip (one visit: its sightings move into the trip) and
    // Create trip (several visits: a trip over them, the sightings stay as they are).
    PDialog {
        id: tripDialog
        objectName: "tripDialog"
        property int index: -1
        property var plan: ({})
        readonly property bool converting: plan.mode === "convert"
        heading: converting ? qsTr("Convert this visit to a trip?")
                            : qsTr("Make a trip from %1 visits?").arg(plan.visits || 0)
        function show(index, plan) {
            tripDialog.index = index
            tripDialog.plan = plan
            open()
            confirmTrip.forceActiveFocus()
        }
        onClosed: if (!root.dialogOpen) placePane.focusVisits() || root.focusTree()
        ColumnLayout {
            width: parent.width
            spacing: Theme.s2
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                text: tripDialog.converting
                      ? (tripDialog.plan.sightings === 1
                         ? qsTr("Its sighting moves into a new trip on that day at %1, which takes the visit's comments as its notes.")
                         : qsTr("Its %1 sightings move into a new trip on that day at %2, which takes the visit's comments as its notes.").arg(tripDialog.plan.sightings))
                        .arg(root.has ? root.place.name : "")
                      : qsTr("A new trip runs from the first visit to the last, at the place they are all in. Their sightings stay as they are.")
            }
            RowLayout {
                Layout.fillWidth: true
                visible: tripDialog.plan.losesDetails === true
                spacing: Theme.s2
                PIcon { name: "triangle-alert"; size: Theme.iconSm; color: Theme.warning }
                PLabel {
                    objectName: "tripLosesDetails"
                    Layout.fillWidth: true
                    color: Theme.warning
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                    text: qsTr("The sightings lose this visit's checklist details (protocol, effort, complete). Ctrl+Z undoes this.")
                }
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: tripDialog.close() },
            PButton {
                id: confirmTrip
                objectName: "confirmTrip"
                text: tripDialog.converting ? qsTr("Convert") : qsTr("Make trip")
                variant: "primary"
                onClicked: {
                    tripDialog.close()
                    locations.makeTripFromVisits(tripDialog.index)
                }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }

    PDialog {
        id: addDialog
        objectName: "addPlaceDialog"
        heading: qsTr("New location in %1").arg(root.has ? root.place.name : "")
        function show() {
            newName.text = ""
            newType.currentIndex = 0
            locations.findHotspots(root.place.row, "")
            open()
            newName.forceActiveFocus()
        }
        function save(hotspot) {  // hotspot: an index of locations.hotspotMatches, or -1
            if (locations.addPlaceAs(root.place.row, newName.text, newType.currentValue, hotspot)) close()
        }
        Timer {  // ask eBird once typing pauses (as Scythebill's GEOCODE_DELAY_MILLIS)
            id: hotspotTimer
            interval: 500
            onTriggered: locations.findHotspots(root.place.row, newName.text)
        }
        onClosed: root.focusTree()
        ColumnLayout {
            width: parent.width
            spacing: Theme.s3
            PLabel { kind: "caption"; text: qsTr("Name") }
            PTextField {
                id: newName
                objectName: "newPlaceName"
                Layout.fillWidth: true
                onTextEdited: hotspotTimer.restart()
                Keys.onReturnPressed: addDialog.save(-1)
                Keys.onEnterPressed: addDialog.save(-1)
                Keys.onDownPressed: event => {
                    if (hotspots.visible && hotspots.matches.length > 0) hotspots.forceActiveFocus()
                    else event.accepted = false
                }
            }
            HotspotList {
                id: hotspots
                objectName: "newPlaceHotspots"
                Layout.fillWidth: true
                visible: locations.hotspotName !== "" && newName.text.trim() !== ""
                         && (locations.hotspotStatus !== "" || locations.hotspotMatches.length > 0)
                typedName: locations.hotspotName
                matches: locations.hotspotMatches
                status: locations.hotspotStatus
                onPicked: index => addDialog.save(index)
                onKept: addDialog.save(-1)
                onLeftTop: newName.forceActiveFocus()
            }
            PLabel { kind: "caption"; text: qsTr("Kind of location (optional)") }
            PComboBox {
                id: newType
                Layout.fillWidth: true
                model: locations.locationTypes
                displayText: currentText === "" ? qsTr("Not set") : currentText
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: addDialog.close() },
            PButton { text: qsTr("Add location"); variant: "primary"; enabled: newName.text.trim() !== ""; onClicked: addDialog.save(-1) }
        ]
    }

    PDialog {
        id: editDialog
        objectName: "editPlaceDialog"
        heading: qsTr("Edit %1").arg(root.has ? root.place.name : "")
        function show() {
            editName.text = root.place.name
            editLatitude.text = root.place.latitude
            editLongitude.text = root.place.longitude
            editHotspot.text = root.place.hotspot
            editDescription.text = root.place.description
            editPrivate.checked = root.place.private
            open()
            if (root.place.builtIn) editLatitude.forceActiveFocus()
            else editName.forceActiveFocus()
        }
        function save() {
            if (locations.updatePlace(root.place.row, editName.text, editLatitude.text,
                                      editLongitude.text, editDescription.text,
                                      editPrivate.checked, editHotspot.text))
                close()
        }
        onClosed: root.focusTree()
        GridLayout {
            width: parent.width
            columns: 2
            columnSpacing: Theme.s3
            rowSpacing: Theme.s3
            PLabel { kind: "caption"; text: qsTr("Name") }
            PTextField {
                id: editName
                objectName: "editPlaceName"
                Layout.fillWidth: true
                enabled: root.has && !root.place.builtIn
                Keys.onReturnPressed: editDialog.save()
                Keys.onEnterPressed: editDialog.save()
            }
            PLabel { kind: "caption"; text: qsTr("Latitude") }
            PTextField {
                id: editLatitude
                Layout.fillWidth: true
                num: true
                placeholderText: "37.9958"
                Keys.onReturnPressed: editDialog.save()
                Keys.onEnterPressed: editDialog.save()
            }
            PLabel { kind: "caption"; text: qsTr("Longitude") }
            PTextField {
                id: editLongitude
                Layout.fillWidth: true
                num: true
                placeholderText: "-123.0215"
                Keys.onReturnPressed: editDialog.save()
                Keys.onEnterPressed: editDialog.save()
            }
            PLabel { kind: "caption"; text: qsTr("eBird hotspot") }
            PTextField {
                id: editHotspot
                Layout.fillWidth: true
                num: true
                placeholderText: "L123456"
                Keys.onReturnPressed: editDialog.save()
                Keys.onEnterPressed: editDialog.save()
            }
            PLabel { kind: "caption"; text: qsTr("Notes") }
            PTextField {
                id: editDescription
                Layout.fillWidth: true
                Keys.onReturnPressed: editDialog.save()
                Keys.onEnterPressed: editDialog.save()
            }
            Item { implicitWidth: 1 }
            PSwitch { id: editPrivate; text: qsTr("Private") }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: editDialog.close() },
            PButton { text: qsTr("Save"); variant: "primary"; onClicked: editDialog.save() }
        ]
    }

    // Move or merge: choose the other place by typing part of its name.
    PDialog {
        id: pickDialog
        objectName: "pickPlaceDialog"
        property string mode: "move"
        heading: (mode === "move" ? qsTr("Move %1 into…") : qsTr("Merge %1 into…"))
                 .arg(root.has ? root.place.name : "")
        function show(chosenMode) {
            mode = chosenMode
            pickFilter.text = ""
            locations.findPlaces("", root.place.row)
            pickList.currentIndex = 0
            open()
            pickFilter.forceActiveFocus()
        }
        function choose(index) {
            const target = locations.choiceRow(index)
            if (target < 0) return
            const done = mode === "move" ? locations.movePlace(root.place.row, target)
                                         : locations.mergePlace(root.place.row, target)
            if (done) close()
        }
        onClosed: root.focusTree()
        ColumnLayout {
            width: parent.width
            spacing: Theme.s3
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                color: Theme.textMuted
                text: pickDialog.mode === "move"
                      ? qsTr("If the new location already has a location with the same name inside it, the two are merged.")
                      : qsTr("Its sightings, visits and the locations inside it all move to the location you choose, and it is removed.")
            }
            PTextField {
                id: pickFilter
                objectName: "pickFilter"
                Layout.fillWidth: true
                placeholderText: qsTr("Type part of a name")
                onTextEdited: { locations.findPlaces(text, root.place.row); pickList.currentIndex = 0 }
                Keys.onDownPressed: pickList.currentIndex = Math.min(pickList.count - 1, pickList.currentIndex + 1)
                Keys.onUpPressed: pickList.currentIndex = Math.max(0, pickList.currentIndex - 1)
                Keys.onReturnPressed: pickDialog.choose(pickList.currentIndex)
                Keys.onEnterPressed: pickDialog.choose(pickList.currentIndex)
            }
            ListView {
                id: pickList
                objectName: "pickList"
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.rowH * 7
                clip: true
                model: locations.choices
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
                    TapHandler { onTapped: pickDialog.choose(choice.index) }
                }
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: pickDialog.close() },
            PButton {
                text: pickDialog.mode === "move" ? qsTr("Move") : qsTr("Merge")
                variant: "primary"
                enabled: pickList.count > 0
                onClicked: pickDialog.choose(pickList.currentIndex)
            }
        ]
    }

    PDialog {
        id: deleteDialog
        objectName: "deletePlaceDialog"
        heading: qsTr("Delete %1?").arg(root.has ? root.place.name : "")
        onOpened: deleteButton.forceActiveFocus()
        onClosed: root.focusTree()
        PLabel {
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: root.has
                  ? qsTr("Its %n sighting(s) and its visits move to the location it is in. Ctrl+Z undoes this.", "", root.place.sightings)
                  : ""
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: deleteDialog.close() },
            PButton {
                id: deleteButton
                objectName: "confirmDelete"
                text: qsTr("Delete")
                variant: "danger"
                onClicked: { locations.deletePlace(root.place.row); deleteDialog.close() }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }
}
