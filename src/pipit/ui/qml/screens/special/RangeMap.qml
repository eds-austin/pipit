// A species' range map (Scythebill's SpeciesRangeMapPanel, as the checklist status report
// and the lifers map's species pop-up show it): each region in the species' checklist status
// there, the location being checked (if any) outlined dashed, and a legend that names every
// colour. The view fits the range and the location (at least 20° wide) each time the species
// or location changes.
// Keys (map focused): + / − zoom, 0 fits the range again, arrows pan.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit
import Pipit.Maps

Item {
    id: root
    // A SpeciesRange: mapLayer, note, legend, marked
    required property var range
    // Starts the parts' objectNames ("statusRange" gives statusRangeMap, statusRangeFit...)
    property string namePrefix: "statusRange"
    function resetView() { map.resetView() }

    ChoroplethMap {
        id: map
        objectName: root.namePrefix + "Map"
        anchors.fill: parent
        visible: root.range.note === ""
        mapLayer: root.range.mapLayer
        categoryColors: Theme.mapStatus
        seaColor: Theme.mapSea
        zeroColor: Theme.mapZero
        noDataColor: Theme.mapNoData
        borderColor: Theme.border
        hoverColor: Theme.textMuted
        selectedColor: Theme.text
        markedColor: Theme.negative
        Accessible.name: qsTr("Range map")
        Keys.onPressed: event => {
            const step = Theme.grid(64)
            if (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal) zoomIn()
            else if (event.key === Qt.Key_Minus) zoomOut()
            else if (event.key === Qt.Key_0) resetView()
            else if (event.key === Qt.Key_Left) pan(-step, 0)
            else if (event.key === Qt.Key_Right) pan(step, 0)
            else if (event.key === Qt.Key_Up) pan(0, -step)
            else if (event.key === Qt.Key_Down) pan(0, step)
            else return
            event.accepted = true
        }
    }

    // No checklist lists the species anywhere
    PLabel {
        objectName: root.namePrefix + "Note"
        anchors.centerIn: parent
        width: parent.width - Theme.s4 * 2
        visible: root.range.note !== ""
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: Theme.textMuted
        text: root.range.note
    }

    // What the pointer is over, and the species' status there
    Rectangle {
        objectName: root.namePrefix + "Hover"
        visible: map.visible && map.hoveredName !== ""
        x: Theme.s3
        y: Theme.s3
        width: Math.min(hoverRow.implicitWidth + Theme.s3 * 2, root.width - Theme.grid(48))
        height: Theme.controlHCompact
        radius: Theme.radiusMd
        color: Theme.surface2
        border.color: Theme.border
        RowLayout {
            id: hoverRow
            anchors.fill: parent
            anchors.leftMargin: Theme.s3
            anchors.rightMargin: Theme.s3
            spacing: Theme.s2
            PLabel { Layout.fillWidth: true; Layout.maximumWidth: implicitWidth; text: map.hoveredName; elide: Text.ElideRight }
            PLabel { kind: "caption"; color: Theme.textMuted; text: map.hoveredLabel !== "" ? map.hoveredLabel : qsTr("Not listed") }
        }
    }

    Column {
        visible: map.visible
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Theme.s3
        spacing: Theme.s1
        PIconButton { iconName: "plus"; tip: qsTr("Zoom in (+)"); onClicked: map.zoomIn() }
        PIconButton { iconName: "minus"; tip: qsTr("Zoom out (−)"); onClicked: map.zoomOut() }
        PIconButton { objectName: root.namePrefix + "Fit"; iconName: "maximize"; tip: qsTr("The whole range (0)"); onClicked: map.resetView() }
    }

    // Every colour named, and the dashed outline
    Rectangle {
        objectName: root.namePrefix + "Legend"
        visible: map.visible && (legend.count > 0 || root.range.marked !== "")
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.margins: Theme.s3
        width: legendColumn.implicitWidth + Theme.s3 * 2
        height: legendColumn.implicitHeight + Theme.s3 * 2
        radius: Theme.radiusMd
        color: Theme.surface2
        border.color: Theme.border
        ColumnLayout {
            id: legendColumn
            anchors.centerIn: parent
            spacing: Theme.s1
            Repeater {
                id: legend
                model: root.range.legend
                RowLayout {
                    required property var modelData
                    spacing: Theme.s2
                    Rectangle {
                        width: Theme.s3
                        height: Theme.s3
                        radius: 2
                        color: Theme.mapStatus[modelData.status]
                        border.color: Theme.borderStrong
                    }
                    PLabel { kind: "caption"; text: modelData.label }
                }
            }
            RowLayout {
                visible: root.range.marked !== ""
                spacing: Theme.s2
                Row {
                    width: Theme.s3
                    spacing: 2
                    Layout.alignment: Qt.AlignVCenter
                    Repeater {
                        model: 2
                        Rectangle { width: 5; height: 2; color: Theme.negative }
                    }
                }
                PLabel { kind: "caption"; text: root.range.marked }
            }
        }
    }
}
