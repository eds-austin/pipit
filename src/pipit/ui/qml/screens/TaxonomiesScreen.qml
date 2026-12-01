// Taxonomies. For now: Resolve splits, the sp. a taxonomy upgrade left (Scythebill's
// "Resolve splits" screen), shown while there are any; the rest of the screen comes with 8d.
// Keyboard map (also in F1):
//   Up/Down         choose a sp. (left) or a sighting (right); Enter or Tab into the sightings
//   Space           tick the sighting; Ctrl+A ticks them all
//   1–9             make the ticked sightings (or the chosen one) that species
//   Esc             back to the sp. list
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

Item {
    id: root
    objectName: "taxonomiesScreen"
    readonly property bool shown: shell.currentKey === "taxonomies"
    readonly property bool resolving: app.hasList && app.taxaReady && upgrade.hasPending
    property var ticked: ({})
    property int tickedCount: 0
    property int sightingIndex: 0

    function focusGroups() { groupList.forceActiveFocus() }
    function focusSightings() { if (sightingList.count > 0) sightingList.forceActiveFocus() }
    function clearTicks() { ticked = ({}); tickedCount = 0 }
    function toggle(id) {
        const next = Object.assign({}, ticked)
        if (next[id]) delete next[id]; else next[id] = true
        ticked = next
        tickedCount = Object.keys(next).length
    }
    function tickAll() {
        const next = {}
        for (const id of upgrade.sightingIds) next[id] = true
        ticked = next
        tickedCount = Object.keys(next).length
    }
    function chosenIds() {
        if (tickedCount > 0) return Object.keys(ticked).map(Number)
        const id = upgrade.sightingIds[sightingIndex]
        return id === undefined ? [] : [id]
    }
    function resolveAs(choice) {
        if (app.readOnly || choice >= upgrade.choices.length) return
        const ids = chosenIds()
        if (ids.length === 0) return
        upgrade.resolve(ids, choice)
    }
    onShownChanged: if (shown && resolving) Qt.callLater(focusGroups)
    Connections {
        target: upgrade
        function onSelectionChanged() {
            root.clearTicks()
            root.sightingIndex = Math.min(root.sightingIndex, Math.max(0, upgrade.sightingIds.length - 1))
            if (upgrade.sightingIds.length === 0 && sightingList.activeFocus) root.focusGroups()
        }
    }

    ScreenPlaceholder {
        anchors.fill: parent
        visible: !root.resolving
        screenKey: "taxonomies"
        milestone: "M8"
        planned: ["AviList by default, Clements one click away", "Annual taxonomy updates", "Mammals and other taxonomies"]
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.windowPad
        spacing: Theme.sectionGap
        visible: root.resolving

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s4
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.s1
                PLabel { kind: "title"; text: qsTr("Resolve splits") }
                PLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                    color: Theme.textMuted
                    text: (upgrade.pendingSightings === 1 ? qsTr("The taxonomy upgrade split some species, so 1 sighting is now a “sp.”.")
                           : qsTr("The taxonomy upgrade split some species, so %1 sightings are now a “sp.”.").arg(upgrade.pendingSightings))
                          + " " + qsTr("Choose the species each one was, where you know it. You don't need to finish now: they stay here until you press Done.")
                }
            }
            PButton {
                objectName: "finishResolving"
                text: qsTr("Done")
                variant: "secondary"
                enabled: !app.readOnly
                onClicked: upgrade.finish()
            }
        }

        B.SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal
            handle: Rectangle { implicitWidth: Theme.s3; color: "transparent" }

            // ------------------------------------------------------------ the sp.
            Card {
                B.SplitView.preferredWidth: Theme.grid(340)
                B.SplitView.minimumWidth: Theme.grid(240)
                padV: Theme.s2
                padH: 0
                ColumnLayout {
                    anchors.fill: parent
                    spacing: Theme.s2
                    PLabel {
                        Layout.leftMargin: Theme.s4
                        kind: "overline"
                        text: qsTr("%1 sp.").arg(groupList.count)
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    ListView {
                        id: groupList
                        objectName: "resolveGroups"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: upgrade.groups
                        keyNavigationEnabled: false
                        boundsBehavior: Flickable.StopAtBounds
                        B.ScrollBar.vertical: B.ScrollBar {}
                        Accessible.name: qsTr("Sp. to resolve")
                        readonly property int current: upgrade.groupKeys.indexOf(upgrade.selectedKey)
                        onCurrentChanged: if (current >= 0) positionViewAtIndex(current, ListView.Contain)
                        function choose(index) {
                            const keys = upgrade.groupKeys
                            if (index >= 0 && index < keys.length) upgrade.select(keys[index])
                        }
                        Keys.onPressed: event => {
                            switch (event.key) {
                            case Qt.Key_Up: choose(current - 1); break
                            case Qt.Key_Down: choose(current + 1); break
                            case Qt.Key_Home: choose(0); break
                            case Qt.Key_End: choose(count - 1); break
                            case Qt.Key_Return:
                            case Qt.Key_Enter:
                            case Qt.Key_Tab: root.focusSightings(); break
                            default: return
                            }
                            event.accepted = true
                        }
                        delegate: Rectangle {
                            id: group
                            required property int index
                            required property string key
                            required property string common
                            required property string scientific
                            required property int sightings
                            readonly property bool selected: key === upgrade.selectedKey
                            width: ListView.view.width
                            height: Theme.grid(52)
                            color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                 : groupHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface)
                                 : "transparent"
                            Rectangle {
                                visible: group.selected
                                width: 2
                                height: parent.height
                                color: groupList.activeFocus ? Theme.accent : Theme.borderStrong
                            }
                            HoverHandler { id: groupHover }
                            TapHandler { onTapped: { upgrade.select(group.key); groupList.forceActiveFocus() } }
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: Theme.s4
                                anchors.rightMargin: Theme.s4
                                spacing: Theme.s3
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 0
                                    spacing: 0
                                    PLabel { Layout.fillWidth: true; text: group.common }
                                    PLabel { Layout.fillWidth: true; kind: "caption"; font.italic: true; text: group.scientific }
                                }
                                PLabel { kind: "num"; color: Theme.textMuted; text: String(group.sightings) }
                            }
                        }
                    }
                }
            }

            // ------------------------------------------------------------ its sightings
            Card {
                B.SplitView.fillWidth: true
                B.SplitView.minimumWidth: Theme.grid(420)
                padV: 0
                padH: 0
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 0
                    // The species to choose from
                    Flow {
                        Layout.fillWidth: true
                        Layout.margins: Theme.s4
                        spacing: Theme.s2
                        PLabel {
                            height: Theme.controlH
                            verticalAlignment: Text.AlignVCenter
                            color: Theme.textMuted
                            text: root.tickedCount === 1 ? qsTr("Make the ticked sighting:")
                                 : root.tickedCount > 1 ? qsTr("Make the %1 ticked sightings:").arg(root.tickedCount)
                                 : qsTr("Make this sighting:")
                        }
                        Repeater {
                            model: upgrade.choices
                            PButton {
                                required property var modelData
                                required property int index
                                objectName: "resolveChoice" + index
                                text: (index < 9 ? (index + 1) + "  " : "") + modelData.common
                                variant: "secondary"
                                enabled: !app.readOnly && sightingList.count > 0
                                onClicked: root.resolveAs(index)
                                B.ToolTip.visible: hovered
                                B.ToolTip.delay: 600
                                B.ToolTip.text: modelData.scientific
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    ListView {
                        id: sightingList
                        objectName: "resolveSightings"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: upgrade.sightings
                        keyNavigationEnabled: false
                        boundsBehavior: Flickable.StopAtBounds
                        B.ScrollBar.vertical: B.ScrollBar {}
                        Accessible.name: qsTr("Sightings to resolve")
                        readonly property int rowHeight: Theme.grid(48)
                        function choose(index) {
                            root.sightingIndex = Math.max(0, Math.min(count - 1, index))
                            positionViewAtIndex(root.sightingIndex, ListView.Contain)
                        }
                        Keys.onPressed: event => {
                            const digit = event.key - Qt.Key_1
                            if (digit >= 0 && digit < 9 && !(event.modifiers & Qt.ControlModifier)) {
                                root.resolveAs(digit)
                                event.accepted = true
                                return
                            }
                            switch (event.key) {
                            case Qt.Key_Up: choose(root.sightingIndex - 1); break
                            case Qt.Key_Down: choose(root.sightingIndex + 1); break
                            case Qt.Key_Home: choose(0); break
                            case Qt.Key_End: choose(count - 1); break
                            case Qt.Key_Space: {
                                const id = upgrade.sightingIds[root.sightingIndex]
                                if (id !== undefined) root.toggle(id)
                                break
                            }
                            case Qt.Key_A:
                                if (!(event.modifiers & Qt.ControlModifier)) return
                                root.tickAll()
                                break
                            case Qt.Key_Escape:
                            case Qt.Key_Backtab: root.focusGroups(); break
                            default: return
                            }
                            event.accepted = true
                        }
                        delegate: Rectangle {
                            id: row
                            required property int index
                            required property int sightingId
                            required property string date
                            required property string place
                            required property string count
                            required property string notes
                            readonly property bool current: index === root.sightingIndex
                            readonly property bool isTicked: root.ticked[sightingId] === true
                            width: ListView.view.width
                            height: sightingList.rowHeight
                            color: current ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                 : rowHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface)
                                 : index % 2 ? Theme.tint(Theme.text, 0.02, Theme.surface) : "transparent"
                            Rectangle {
                                visible: row.current
                                width: 2
                                height: parent.height
                                color: sightingList.activeFocus ? Theme.accent : Theme.borderStrong
                            }
                            HoverHandler { id: rowHover }
                            TapHandler { onTapped: { root.sightingIndex = row.index; sightingList.forceActiveFocus() } }
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: Theme.s3
                                anchors.rightMargin: Theme.s4
                                spacing: Theme.s3
                                PCheckBox {
                                    checked: row.isTicked
                                    focusPolicy: Qt.NoFocus
                                    onClicked: root.toggle(row.sightingId)
                                }
                                PLabel { Layout.preferredWidth: Theme.grid(110); kind: "num"; text: row.date }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 0
                                    spacing: 0
                                    PLabel { Layout.fillWidth: true; text: row.place }
                                    PLabel { Layout.fillWidth: true; kind: "caption"; text: row.notes; visible: row.notes !== "" }
                                }
                                PLabel {
                                    Layout.preferredWidth: Theme.grid(56)
                                    horizontalAlignment: Text.AlignRight
                                    kind: "num"
                                    text: row.count !== "" ? row.count : "x"
                                    color: row.count !== "" ? Theme.text : Theme.textFaint
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
