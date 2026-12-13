// The species info pop-up (Scythebill's SpeciesInfoPopover, as the lifers map's list shows
// it): the species' names, status, names in the other taxonomy, family, alternate names,
// eBird and Avibase links, range ("more" shows a long one in full), groups or subspecies,
// and taxonomy notes. Its map mode shows the species' range map instead (RangeMap.qml), in
// the same box, larger; "Range:" (when a checklist lists the species) or the map button
// switches to it, and the info button back. Expand makes the map fill the room beside the
// list. It sits beside the list and follows the chosen species, in either mode; the list
// keeps the keyboard (I and M show, switch or hide it, Esc hides it). Each showing starts as
// the text, not expanded. Links open in the browser.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

B.Popup {
    id: root
    objectName: "speciesInfoPopup"
    property string html: ""
    // The range map shown in map mode (a SpeciesRange); none: no map mode
    property var range: null
    // "info" (the text) or "map" (the range map)
    property string mode: "info"
    property bool expanded: false
    // The map's size when expanded (the room beside the list)
    property real expandedWidth: Theme.grid(520)
    property real expandedHeight: Theme.grid(420)
    readonly property bool mapMode: mode === "map" && range !== null
    signal toggleRange()
    signal copy()

    focus: false
    modal: false
    padding: 0
    closePolicy: B.Popup.NoAutoClose
    // Scythebill's 520 × 420, kept within the room beside the list
    readonly property real mapWidth: expanded ? expandedWidth : Math.min(Theme.grid(520), expandedWidth)
    readonly property real mapHeight: expanded ? expandedHeight : Math.min(Theme.grid(420), expandedHeight)
    width: !mapMode ? Theme.grid(380) : mapWidth
    background: Rectangle {
        color: Theme.surface2
        radius: Theme.radiusLg
        border.color: Theme.borderStrong
    }
    onClosed: { mode = "info"; expanded = false }
    onExpandedChanged: if (mapMode) Qt.callLater(rangeMap.resetView)

    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.s4
            Layout.rightMargin: Theme.s2
            Layout.topMargin: Theme.s2
            Layout.bottomMargin: root.mapMode ? Theme.s2 : 0
            spacing: Theme.s1
            PLabel {
                kind: "overline"
                color: Theme.textMuted
                text: root.mapMode ? qsTr("Range map") : qsTr("Species info")
            }
            PLabel {
                objectName: "speciesRangeName"
                Layout.fillWidth: true
                Layout.leftMargin: Theme.s1
                visible: root.mapMode
                elide: Text.ElideRight
                text: root.range !== null ? root.range.name : ""
            }
            Item { Layout.fillWidth: true; visible: !root.mapMode }
            PButton {
                objectName: "speciesInfoCopy"
                visible: !root.mapMode
                compact: true
                variant: "ghost"
                text: qsTr("Copy")
                onClicked: root.copy()
            }
            PIconButton {
                objectName: "speciesInfoShowMap"
                visible: !root.mapMode && root.range !== null
                iconName: "map"
                tip: qsTr("Range map (M)")
                implicitWidth: Theme.controlHCompact
                implicitHeight: Theme.controlHCompact
                onClicked: root.mode = "map"
            }
            PIconButton {
                objectName: "speciesInfoShowInfo"
                visible: root.mapMode
                iconName: "info"
                tip: qsTr("Species info (I)")
                implicitWidth: Theme.controlHCompact
                implicitHeight: Theme.controlHCompact
                onClicked: root.mode = "info"
            }
            PIconButton {
                objectName: "speciesRangeExpand"
                visible: root.mapMode
                iconName: root.expanded ? "minimize-2" : "maximize-2"
                tip: root.expanded ? qsTr("Smaller") : qsTr("Larger")
                implicitWidth: Theme.controlHCompact
                implicitHeight: Theme.controlHCompact
                onClicked: root.expanded = !root.expanded
            }
            PIconButton {
                objectName: "speciesInfoClose"
                iconName: "x"
                tip: root.mapMode ? qsTr("Close (M or Esc)") : qsTr("Close (I or Esc)")
                implicitWidth: Theme.controlHCompact
                implicitHeight: Theme.controlHCompact
                onClicked: root.close()
            }
        }
        Flickable {
            id: flick
            visible: !root.mapMode
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(info.implicitHeight + Theme.s3 * 2, root.parent ? root.parent.height * 0.8 : Theme.grid(480))
            contentHeight: info.implicitHeight + Theme.s3 * 2
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            B.ScrollBar.vertical: B.ScrollBar {}
            Text {
                id: info
                objectName: "speciesInfoText"
                x: Theme.s4
                y: Theme.s2
                width: flick.width - Theme.s4 * 2
                textFormat: Text.RichText
                wrapMode: Text.Wrap
                color: Theme.text
                linkColor: Theme.accent
                font.family: Theme.fontUi
                font.pixelSize: Theme.sizeBody
                text: root.html
                onLinkActivated: link => {
                    if (link === "http://scythebill.range/") root.toggleRange()
                    else if (link.startsWith("http://scythebill.map/")) root.mode = "map"
                    else Qt.openUrlExternally(link)
                }
                HoverHandler { cursorShape: info.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
            }
        }
        RangeMap {
            id: rangeMap
            objectName: "speciesRangePane"
            visible: root.mapMode
            Layout.fillWidth: true
            // Inset, so its square corners stay inside the box's rounded border
            Layout.leftMargin: Theme.s2
            Layout.rightMargin: Theme.s2
            Layout.bottomMargin: Theme.s2
            // The box's height, less the header and the inset
            Layout.preferredHeight: root.mapHeight - Theme.controlHCompact - Theme.s2 * 4
            namePrefix: "speciesRange"
            range: root.range !== null ? root.range : emptyRange
            // Keeps the bindings quiet when there's no range to show
            QtObject {
                id: emptyRange
                readonly property var mapLayer: null
                readonly property string note: ""
                readonly property var legend: []
                readonly property string marked: ""
            }
        }
    }
}
