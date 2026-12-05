// One location of the day (slot A-D): location, protocol, start time, effort, complete,
// comments. Choosing the location (Enter, or Tab) goes on to the species field; the visit
// details are reached with Alt+V or a click, then Tab moves through them (fields the protocol
// hides are skipped, required ones are marked). A name that matches no location ends the
// suggestions with "Add … as a new location"; choosing it (or Ctrl+Enter, whatever the
// suggestions) asks for the location it is inside, from the most-used ones or by typing.
// With eBird turned on (Settings), a new location's name is looked up among the eBird hotspots
// of what it is inside: the matches appear below the field, to pick one or keep it as typed.
// The checklist type is a menu (Space opens it; a letter picks a type). Without a start time
// it offers only Historical and Incidental; a type that needs one waits for it (the focus goes
// to Start), and a new visit's first start time brings the last such type saved (Traveling at
// first), unless a type was chosen.
// On a trip (entry.isTrip) the card is the trip's one location, and its second row holds the
// trip's name (suggested from the location and dates until typed), start time and notes
// instead.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

Card {
    id: root
    required property var slot          // a row of entry.slots
    readonly property string letter: slot.letter
    property string newPlaceName: ""    // non-empty while choosing the parent of a new place
    signal done()                       // Tab past the last field
    signal placeDone()                  // a location chosen (or Tab out of the field)
    raised: slot.active
    implicitHeight: Theme.grid(84)
    padV: Theme.s2
    padH: Theme.s3

    function focusPlace() { place.forceActiveFocus(); place.selectAll() }
    function focusDetails() {
        if (entry.isTrip) { tripName.forceActiveFocus(); tripName.selectAll() }
        else protocol.forceActiveFocus()
    }
    function rebindPlace() { place.text = Qt.binding(() => root.slot.label) }
    function askParent(name) {  // the new location's name is known: ask what it is inside
        root.newPlaceName = name
        place.text = ""
        place.showSuggestions()
    }
    function needs(field) { return root.slot.needs.indexOf(field) >= 0 }
    function hides(field) { return root.slot.hides.indexOf(field) >= 0 }
    function effortField(field) {  // a field of the visit's details row, by its name
        for (let i = 0; i < efforts.count; ++i) {
            const item = efforts.itemAt(i)
            if (item && item.modelData.field === field) return item
        }
        return null
    }

    Rectangle {  // 2px accent bar on the active slot
        visible: root.slot.active
        width: 2; radius: 1; color: Theme.accent
        x: -root.padH; y: Theme.s2 - root.padV
        height: root.height - 2 * Theme.s2
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: Theme.s1

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            Badge { text: root.letter; solid: root.slot.active; tone: Theme.accent }
            SuggestField {
                id: place
                objectName: "placeField_" + root.letter
                Layout.fillWidth: true
                bare: true
                placeholderText: root.newPlaceName
                    ? qsTr("Inside which location is “%1”? Type, then Enter").arg(root.newPlaceName)
                    : qsTr("Location — type to search or to add a new one")
                text: root.slot.label
                suggestions: entry.places
                primaryRole: "label"
                secondaryRole: "kind"
                onQueryEdited: q => entry.searchPlaces(q, !root.newPlaceName)
                onActiveFocusChanged: {
                    if (activeFocus) {
                        entry.setActiveSlot(root.letter)
                    } else if (root.newPlaceName) {  // left before choosing what it is inside
                        root.newPlaceName = ""
                        root.rebindPlace()
                    }
                }
                onChosen: index => {
                    const newName = root.newPlaceName ? "" : entry.newPlaceNameAt(index)
                    if (newName) {
                        root.askParent(newName)
                        return
                    }
                    if (root.newPlaceName) {
                        const added = entry.newPlace(root.letter, root.newPlaceName, index)
                        root.newPlaceName = ""
                        if (added && entry.hotspotLetter === root.letter) {  // eBird is asked
                            root.rebindPlace()
                            hotspotPopup.open()
                            return
                        }
                    } else {
                        entry.choosePlace(root.letter, index)
                    }
                    root.rebindPlace()
                    root.placeDone()
                }
                Keys.onTabPressed: event => {
                    if (open) { event.accepted = false; return }
                    root.newPlaceName = ""
                    root.rebindPlace()
                    root.placeDone()
                    event.accepted = true
                }
                onAlternate: {
                    if (!root.newPlaceName && text.trim().length > 0)
                        root.askParent(text.trim().split(/\s+/).join(" "))
                }
                onEscaped: { root.newPlaceName = ""; root.rebindPlace() }
                Accessible.name: qsTr("Location %1").arg(root.letter)
            }
            B.Popup {
                id: hotspotPopup
                objectName: "hotspotPopup_" + root.letter
                parent: place
                y: place.height + 2
                width: Math.min(place.width, Theme.grid(640))
                padding: Theme.s2
                modal: false
                focus: true
                closePolicy: B.Popup.CloseOnEscape | B.Popup.CloseOnPressOutsideParent
                background: Rectangle {
                    color: Theme.surface2
                    radius: Theme.radiusMd
                    border.color: Theme.borderStrong
                }
                contentItem: HotspotList {
                    id: hotspotList
                    objectName: "hotspotList"
                    focus: true
                    typedName: entry.hotspotName
                    matches: entry.hotspotMatches
                    status: entry.hotspotStatus
                    onPicked: index => { entry.useHotspot(index); hotspotPopup.close() }
                    onKept: { entry.dismissHotspots(); hotspotPopup.close() }
                }
                onOpened: hotspotList.forceActiveFocus()
                onClosed: {
                    if (entry.hotspotLetter === root.letter) entry.dismissHotspots()
                    root.rebindPlace()
                    root.placeDone()
                }
                Connections {  // nothing matched, or eBird couldn't be asked (the status line says)
                    target: entry
                    function onChanged() {
                        if (hotspotPopup.opened && entry.hotspotLetter !== root.letter) hotspotPopup.close()
                    }
                }
            }
            Badge {
                objectName: "editingBadge"
                visible: root.slot.editing >= 0
                text: entry.isTrip ? qsTr("Editing recorded trip") : qsTr("Editing recorded visit")
                tone: Theme.warning
                iconName: "pencil"
            }
            PLabel { kind: "caption"; text: qsTr("%n species", "", root.slot.speciesCount) }
            PIconButton {
                visible: entry.slotCount > 1
                iconName: "x"
                tip: qsTr("Remove location %1").arg(root.letter)
                onClicked: entry.removeSlot(root.letter)
            }
        }

        RowLayout {  // the trip's name, start time and notes
            Layout.fillWidth: true
            spacing: Theme.s2
            visible: entry.isTrip

            PTextField {
                id: tripName
                objectName: "tripNameField"
                Layout.preferredWidth: Theme.grid(320)
                implicitHeight: Theme.controlHCompact
                placeholderText: qsTr("Trip name")
                text: entry.tripName
                color: entry.tripNameSuggested ? Theme.textMuted : Theme.text
                Accessible.name: qsTr("Trip name (suggested from the location and dates until you type one)")
                onEditingFinished: entry.setTripName(text)
                onActiveFocusChanged: if (!activeFocus) text = Qt.binding(() => entry.tripName)
            }
            PTextField {
                id: tripStart
                objectName: "tripStartField"
                Layout.preferredWidth: Theme.grid(72)
                implicitHeight: Theme.controlHCompact
                num: true
                placeholderText: qsTr("Start")
                text: entry.tripStartTime
                Accessible.name: qsTr("Trip start time, such as 0730")
                onEditingFinished: {
                    if (!entry.setTripStartTime(text)) text = Qt.binding(() => entry.tripStartTime)
                }
            }
            PTextField {
                id: tripNotes
                objectName: "tripNotesField"
                Layout.fillWidth: true
                implicitHeight: Theme.controlHCompact
                placeholderText: qsTr("Trip notes")
                text: entry.tripNotes
                onEditingFinished: entry.setTripNotes(text)
                Keys.onTabPressed: event => { entry.setTripNotes(text); root.done(); event.accepted = true }
            }
        }

        RowLayout {  // the visit's details
            Layout.fillWidth: true
            spacing: Theme.s2
            visible: !entry.isTrip

            PComboBox {
                id: protocol
                objectName: "protocolField_" + root.letter
                Layout.preferredWidth: Theme.grid(150)
                implicitHeight: Theme.controlHCompact
                readonly property var choices: root.slot.protocolChoices || []
                model: choices
                textRole: "text"
                valueRole: "id"
                currentIndex: choices.findIndex(choice => choice.id === root.slot.protocol)
                displayText: root.slot.protocolLabel
                popupWidth: Theme.grid(260)
                popupMaxHeight: Theme.controlH * 10 + 8  // every type, without scrolling
                B.ToolTip.visible: hovered && !down
                B.ToolTip.delay: 500
                B.ToolTip.text: root.slot.startTime === ""
                                ? qsTr("Checklist type. Traveling, Stationary and the rest need a start time first.")
                                : qsTr("Checklist type. Space opens the menu; a letter picks one.")
                Accessible.name: qsTr("Checklist type: T traveling, S stationary, I incidental, H historical, A area, P pelagic, N nocturnal, B banding, F flight calls, R random")
                onActivated: index => entry.setProtocol(root.letter, choices[index].id)
                Keys.onPressed: event => {
                    if (event.text.length === 1 && /[a-zA-Z]/.test(event.text)
                            && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier))) {
                        entry.setProtocolKey(root.letter, event.text)
                        event.accepted = true
                    }
                }
                onActiveFocusChanged: if (activeFocus) entry.setActiveSlot(root.letter)
            }
            Connections {
                target: entry
                function onStartTimeNeeded(letter) {
                    if (letter !== root.letter) return
                    const start = root.effortField("startTime")
                    if (start) start.forceActiveFocus()
                }
            }
            Repeater {
                id: efforts
                model: [
                    { field: "startTime", label: qsTr("Start"), need: "start-time", width: 72 },
                    { field: "duration", label: qsTr("Duration"), need: "duration", width: 80 },
                    { field: "distance", label: qsTr("km"), need: "distance", width: 72 },
                    { field: "area", label: qsTr("ha"), need: "area", width: 64 },
                    { field: "party", label: qsTr("Party"), need: "party-size", width: 72 }
                ]
                PTextField {
                    id: effort
                    required property var modelData
                    objectName: modelData.field + "Field_" + root.letter
                    visible: !root.hides(modelData.need)
                    Layout.preferredWidth: Theme.grid(modelData.width)
                    implicitHeight: Theme.controlHCompact
                    num: true
                    placeholderText: modelData.label + (root.needs(modelData.need) ? " *" : "")
                    text: root.slot[modelData.field]
                    Accessible.name: modelData.label
                    onEditingFinished: {
                        if (!entry.setField(root.letter, modelData.field, text))
                            effort.text = Qt.binding(() => root.slot[effort.modelData.field])
                    }
                    onActiveFocusChanged: if (activeFocus) entry.setActiveSlot(root.letter)
                }
            }
            PCheckBox {
                id: complete
                objectName: "completeBox_" + root.letter
                visible: !root.hides("complete")
                text: qsTr("Complete")
                checked: root.slot.complete
                onToggled: entry.toggleComplete(root.letter)
            }
            PTextField {
                objectName: "commentsField_" + root.letter
                Layout.fillWidth: true
                implicitHeight: Theme.controlHCompact
                placeholderText: qsTr("Comments")
                text: root.slot.comments
                onEditingFinished: entry.setField(root.letter, "comments", text)
                Keys.onTabPressed: event => { entry.setField(root.letter, "comments", text); root.done(); event.accepted = true }
            }
        }
    }
}
