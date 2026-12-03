// eBird hotspots whose names match a new location's: pick one (Up/Down, Enter, or a click)
// to give the location its name, coordinates and eBird ID, or keep it as typed (the last
// row, or Esc). Shows "Looking up…" (status) until the matches arrive.
import QtQuick
import QtQuick.Layouts

FocusScope {
    id: root
    property var matches: []            // [{name, detail}]
    property string status: ""          // "Looking up eBird hotspots…", or ""
    property string typedName: ""
    property int currentIndex: 0        // matches.length is "keep as typed"
    readonly property int rows: root.matches.length + 1
    signal picked(int index)
    signal kept()
    signal leftTop()                    // Up on the first row
    implicitHeight: column.implicitHeight
    implicitWidth: Theme.grid(420)

    onMatchesChanged: currentIndex = 0

    function activate(index) {
        if (index < root.matches.length) root.picked(index)
        else root.kept()
    }

    Keys.onUpPressed: {
        if (currentIndex === 0) root.leftTop()
        else currentIndex -= 1
    }
    Keys.onDownPressed: currentIndex = Math.min(rows - 1, currentIndex + 1)
    Keys.onReturnPressed: if (!root.status) root.activate(currentIndex)
    Keys.onEnterPressed: if (!root.status) root.activate(currentIndex)
    Keys.onEscapePressed: root.kept()

    ColumnLayout {
        id: column
        width: parent.width
        spacing: Theme.s1

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.s2
            spacing: Theme.s2
            PIcon { name: "map-pin"; size: Theme.iconSm }
            PLabel {
                Layout.fillWidth: true
                color: Theme.textMuted
                text: root.status ? root.status
                    : root.matches.length === 1 ? qsTr("1 eBird hotspot matches “%1”").arg(root.typedName)
                    : qsTr("%1 eBird hotspots match “%2”").arg(root.matches.length).arg(root.typedName)
            }
        }

        Repeater {
            model: root.status ? 0 : root.rows
            Rectangle {
                id: row
                required property int index
                readonly property bool keep: index === root.matches.length
                readonly property bool current: index === root.currentIndex && root.activeFocus
                objectName: "hotspotRow_" + index
                Layout.fillWidth: true
                implicitHeight: Theme.rowHDense
                radius: Theme.radiusSm
                color: current ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface2)
                     : hover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface2) : "transparent"
                HoverHandler { id: hover }
                TapHandler { onTapped: { root.currentIndex = row.index; root.activate(row.index) } }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.s2
                    anchors.rightMargin: Theme.s2
                    spacing: Theme.s2
                    PLabel {
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        text: row.keep ? qsTr("None of these: keep “%1” as typed").arg(root.typedName)
                                       : root.matches[row.index].name
                        color: row.current ? Theme.text : Theme.textMuted
                    }
                    PLabel {
                        visible: !row.keep
                        kind: "num"
                        text: row.keep ? "" : root.matches[row.index].detail
                        color: Theme.textFaint
                    }
                }
            }
        }
    }
}
