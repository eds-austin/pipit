// Saved reports on the Special screen (Scythebill's "Remembered reports" picker on each special
// report): choosing one loads its query, which every report here counts. A total ticks report
// also sets total ticks' kind when total ticks is shown. Enter or a click loads; Ctrl+L goes
// into the list. Reports that can't be loaded are left out.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

ColumnLayout {
    id: root
    spacing: Theme.s1
    readonly property int loadable: reports.loadableSavedCount
    function focusList() { if (list.count > 0) { list.forceActiveFocus(); if (list.currentIndex < 0) list.currentIndex = list.firstLoadable() } }
    function load(index) {
        const kind = reports.loadSaved(index)
        if (kind !== "" && special.report === "ticks") special.ticks.setKind(kind)
    }

    RowLayout {
        Layout.fillWidth: true
        SectionHeader { Layout.fillWidth: true; text: qsTr("Saved reports") }
        KeyHint { keys: "Ctrl+L"; subtle: true }
    }
    ListView {
        id: list
        objectName: "specialSavedReports"
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(root.loadable, 6) * Theme.rowHDense
        clip: true
        model: reports.saved
        currentIndex: -1
        highlightMoveDuration: 0
        keyNavigationEnabled: false
        boundsBehavior: Flickable.StopAtBounds
        B.ScrollBar.vertical: B.ScrollBar {}
        function firstLoadable() { return reports.savedLoadableFrom(-1, 1) }
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Down) currentIndex = reports.savedLoadableFrom(currentIndex, 1)
            else if (event.key === Qt.Key_Up) currentIndex = reports.savedLoadableFrom(currentIndex, -1)
            else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && currentIndex >= 0) root.load(currentIndex)
            else return
            positionViewAtIndex(currentIndex, ListView.Contain)
            event.accepted = true
        }
        delegate: Rectangle {
            id: item
            required property int index
            required property string name
            required property string kind
            required property bool loadable
            readonly property bool chosen: ListView.isCurrentItem && list.activeFocus
            readonly property bool current: name === reports.currentSaved
            width: ListView.view.width
            height: loadable ? Theme.rowHDense : 0
            visible: loadable
            radius: Theme.radiusSm
            color: chosen ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                 : hover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
            Rectangle { visible: item.current; width: 2; height: parent.height; color: Theme.accent }
            HoverHandler { id: hover }
            TapHandler { onTapped: { list.currentIndex = item.index; root.load(item.index) } }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.s3
                anchors.rightMargin: Theme.s1
                spacing: Theme.s2
                PLabel { Layout.fillWidth: true; text: item.name; elide: Text.ElideRight }
                Badge { visible: item.kind !== ""; text: qsTr("Ticks"); neutral: true }
            }
        }
    }
}
