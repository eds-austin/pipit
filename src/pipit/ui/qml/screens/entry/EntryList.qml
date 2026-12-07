// The day's species list: the checklist of the day's locations (rarities hidden unless
// shown) and everything entered, in taxonomic order, with one tick column per location
// (A-D). Up/Down choose a species, Left/Right a location. Space ticks the species at the
// active location (or unticks it). Type a count (digits, "~", ">", "x") to set it; Enter
// opens the species' details; Delete unticks; Ctrl+Delete removes an entered species.
// Alt+H heard only, Alt+P photographed, Alt+M male, Alt+F female, Alt+U adult, Alt+J
// immature. Any other letter goes back to the species field.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

Item {
    id: root
    property bool editing: false
    property string seed: ""
    readonly property alias currentIndex: list.currentIndex
    readonly property alias count: list.count
    readonly property var letters: "ABCD".substring(0, entry.slotCount).split("")
    signal typeToSpecies(string text)
    signal openDetails(int index)
    signal pickSubspecies(int index)

    function focusRow(index) {
        list.currentIndex = Math.max(0, Math.min(index, list.count - 1))
        list.positionViewAtIndex(list.currentIndex, ListView.Contain)
        list.forceActiveFocus()
    }
    function showRow(index) {  // select without taking focus (typing continues elsewhere)
        if (index < 0) return
        list.currentIndex = index
        list.positionViewAtIndex(index, ListView.Center)
    }
    function moveSlot(step) {
        const i = letters.indexOf(entry.activeSlot) + step
        if (i >= 0 && i < letters.length) entry.setActiveSlot(letters[i])
    }
    function rowAt(index) {  // the entered row behind a list entry (-1: not entered)
        const item = list.itemAtIndex(index)
        return item ? item.row : -1
    }
    readonly property var flagKeys: ({
        [Qt.Key_H]: "heard_only", [Qt.Key_P]: "photographed", [Qt.Key_M]: "male",
        [Qt.Key_F]: "female", [Qt.Key_U]: "adult", [Qt.Key_J]: "immature"
    })

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Column headers
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.rowHDense
            Layout.leftMargin: Theme.s3
            Layout.rightMargin: Theme.s3
            spacing: Theme.s2
            PLabel { Layout.fillWidth: true; kind: "overline"; text: qsTr("Species") }
            PCheckBox {
                objectName: "showRarities"
                text: qsTr("Show rarities")
                checked: entry.showRarities
                onToggled: entry.setShowRarities(checked)
                focusPolicy: Qt.NoFocus
            }
            Repeater {
                model: root.letters
                PLabel {
                    required property string modelData
                    Layout.preferredWidth: Theme.grid(64)
                    horizontalAlignment: Text.AlignHCenter
                    kind: "overline"
                    text: modelData
                    color: modelData === entry.activeSlot ? Theme.accent : Theme.textMuted
                }
            }
            PLabel { Layout.preferredWidth: Theme.grid(140); kind: "overline"; text: qsTr("Notes") }
        }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }

        ListView {
            id: list
            objectName: "entryList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: entry.list
            keyNavigationEnabled: true
            highlightMoveDuration: 0
            reuseItems: true
            B.ScrollBar.vertical: B.ScrollBar {}
            Accessible.name: qsTr("Species list")

            EmptyState {
                anchors.centerIn: parent
                visible: list.count === 0
                iconName: "map-pin"
                title: qsTr("Choose a location")
                text: qsTr("Its checklist appears here: scroll it and press Space to tick what you saw, or type in the species field above.")
            }

            Keys.onPressed: event => {
                if (root.editing) return
                const alt = event.modifiers & Qt.AltModifier
                const ctrl = event.modifiers & Qt.ControlModifier
                const index = list.currentIndex
                const row = root.rowAt(index)
                if (alt && root.flagKeys[event.key] !== undefined) {
                    if (row >= 0) entry.toggleFlag(row, entry.activeSlot, root.flagKeys[event.key])
                } else if (event.key === Qt.Key_Space && !alt && !ctrl) {
                    if (index >= 0) entry.toggleTick(index)
                } else if (event.key === Qt.Key_Left && !alt) {
                    root.moveSlot(-1)
                } else if (event.key === Qt.Key_Right && !alt) {
                    root.moveSlot(1)
                } else if (event.key === Qt.Key_Delete && ctrl) {
                    if (row >= 0) entry.removeRow(row)
                } else if (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) {
                    if (row >= 0) entry.untick(row, entry.activeSlot)
                } else if (event.key === Qt.Key_S && ctrl && (event.modifiers & Qt.ShiftModifier) && index >= 0) {
                    root.pickSubspecies(index)
                } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !ctrl && index >= 0) {
                    root.openDetails(index)
                } else if (/^[0-9~<>xX]$/.test(event.text) && !alt && !ctrl && index >= 0) {
                    root.seed = event.text
                    root.editing = true
                } else if (/^[a-zA-Z]$/.test(event.text) && !alt && !ctrl) {
                    root.typeToSpecies(event.text)
                } else if (event.key === Qt.Key_Escape || event.key === Qt.Key_Backtab) {
                    root.typeToSpecies("")
                } else {
                    return
                }
                event.accepted = true
            }

            delegate: Rectangle {
                id: item
                required property int index
                required property int row
                required property string name
                required property string scientific
                required property var counts
                required property var details
                required property var badges
                required property string notes
                required property bool ticked
                readonly property bool current: ListView.isCurrentItem
                width: ListView.view.width
                height: Theme.rowHDense
                color: current && list.activeFocus ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                     : current ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface)
                     : hover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface)
                     : "transparent"
                Rectangle {
                    visible: item.current
                    width: 2; height: parent.height; color: Theme.accent
                }
                HoverHandler { id: hover }
                TapHandler {
                    onTapped: { list.currentIndex = item.index; list.forceActiveFocus() }
                    onDoubleTapped: root.openDetails(item.index)
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.s3
                    anchors.rightMargin: Theme.s3
                    spacing: Theme.s2
                    PLabel {
                        text: item.name
                        Layout.maximumWidth: implicitWidth
                        color: item.ticked ? Theme.text : Theme.textMuted
                        font.weight: item.ticked ? Font.DemiBold : Font.Normal
                    }
                    PLabel {
                        text: item.scientific
                        color: Theme.textFaint
                        font.italic: true
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                    Repeater {
                        model: item.badges
                        Badge {
                            required property string modelData
                            text: modelData
                            tone: modelData === "LIFER" ? Theme.positive
                                : modelData.startsWith("ENDEMIC") ? Theme.info : Theme.warning
                            neutral: modelData === "INTRODUCED" || modelData === "PROVISIONALLY INTRODUCED"
                            iconName: modelData === "LIFER" ? "sparkles" : ""
                        }
                    }
                    Repeater {
                        model: root.letters
                        Rectangle {
                            id: cell
                            required property string modelData
                            required property int index
                            readonly property bool active: modelData === entry.activeSlot
                            readonly property string count: item.counts[index]
                            Layout.preferredWidth: Theme.grid(64)
                            Layout.fillHeight: true
                            Layout.topMargin: 2
                            Layout.bottomMargin: 2
                            radius: Theme.radiusSm
                            color: count !== "" ? Theme.soft(Theme.accent) : "transparent"
                            border.width: item.current && active ? 2 : (active ? 1 : 0)
                            border.color: item.current && active ? Theme.accent : Theme.border
                            TapHandler {
                                onTapped: {
                                    entry.setActiveSlot(cell.modelData)
                                    list.currentIndex = item.index
                                    entry.toggleTick(item.index)
                                    list.forceActiveFocus()
                                }
                            }
                            PLabel {
                                anchors.centerIn: parent
                                visible: !(item.current && cell.active && root.editing)
                                kind: "num"
                                text: cell.count === "" ? "·" : cell.count
                                color: cell.count === "" ? Theme.textFaint : Theme.text
                            }
                            PLabel {
                                anchors.right: parent.right
                                anchors.rightMargin: 3
                                anchors.top: parent.top
                                visible: item.details[cell.index] !== ""
                                kind: "caption"
                                text: item.details[cell.index]
                                color: Theme.info
                            }
                            PTextField {
                                anchors.fill: parent
                                visible: item.current && cell.active && root.editing
                                num: true
                                horizontalAlignment: TextInput.AlignHCenter
                                onVisibleChanged: if (visible) {
                                    text = root.seed !== "" ? root.seed : cell.count
                                    forceActiveFocus()
                                    if (root.seed === "") selectAll()
                                }
                                Keys.onReturnPressed: finish(true)
                                Keys.onEnterPressed: finish(true)
                                Keys.onEscapePressed: finish(false)
                                function finish(apply) {
                                    if (apply && !entry.setEntryCount(item.index, cell.modelData, text))
                                        return  // invalid count: keep editing
                                    root.editing = false
                                    focus = false  // else the list's focus scope hands focus back here
                                    list.forceActiveFocus()
                                }
                            }
                        }
                    }
                    PLabel {
                        Layout.preferredWidth: Theme.grid(140)
                        text: item.notes
                        color: Theme.textMuted
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }
}
