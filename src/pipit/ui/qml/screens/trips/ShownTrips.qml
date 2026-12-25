// The trips of a place, year or day, newest first, saved and inferred: Locations and the
// species browser list them. Up/Down choose; Enter (or a double click) opens one: a saved trip
// in Enter sightings, an inferred one, which has no list of its own, on Trips; Esc goes back.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

ListView {
    id: root
    //: The backend's TripList
    property QtObject source
    property string emptyText: ""
    signal back()
    //: Ctrl+V on the chosen trip
    signal pasteRequested()
    //: Left: to the list on the left of this one
    signal leftward()
    function focusList() {
        if (count > 0 && source.index < 0) source.select(0)
        forceActiveFocus()
    }
    function open() {
        if (!source || source.index < 0) return
        if (source.chosenInferred) {
            if (trips.showTrip(source.chosenId)) shell.go("trips")
        } else if (entry.openTrip(source.chosenId)) {
            shell.go("enter")
        }
    }
    clip: true
    model: source ? source.rows : null
    currentIndex: source ? source.index : -1
    highlightMoveDuration: 0
    keyNavigationEnabled: false
    boundsBehavior: Flickable.StopAtBounds
    B.ScrollBar.vertical: B.ScrollBar {}
    Accessible.name: qsTr("Trips: Enter opens one")
    onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_V && (event.modifiers & Qt.ControlModifier)) pasteRequested()
        else if (event.key === Qt.Key_Up) source.select(source.index - 1)
        else if (event.key === Qt.Key_Down) source.select(source.index + 1)
        else if (event.key === Qt.Key_Home) source.select(0)
        else if (event.key === Qt.Key_End) source.select(count - 1)
        else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) open()
        else if (event.key === Qt.Key_Escape) back()
        else if (event.key === Qt.Key_Left) leftward()
        else return
        event.accepted = true
    }
    // With no trip chosen, there's no row to show that the list has the keys
    Rectangle {
        parent: root
        anchors.fill: parent
        visible: root.activeFocus && root.currentIndex < 0
        color: "transparent"
        radius: Theme.radiusMd
        border.width: 2
        border.color: Theme.accent
    }
    PLabel {
        parent: root
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: Theme.s4
        y: Theme.s2
        visible: root.count === 0
        color: Theme.textMuted
        wrapMode: Text.WordWrap
        elide: Text.ElideNone
        text: root.source && root.source.workingOut ? qsTr("Working out your trips…") : root.emptyText
    }
    delegate: Rectangle {
        id: row
        required property int index
        required property string name
        required property string dates
        required property string place
        required property bool inferred
        readonly property bool selected: index === root.currentIndex
        width: ListView.view.width
        height: Theme.grid(52)
        color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
             : hover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
        Rectangle { visible: row.selected; width: 2; height: parent.height; color: root.activeFocus ? Theme.accent : Theme.borderStrong }
        HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
        TapHandler {
            onTapped: { root.source.select(row.index); root.forceActiveFocus() }
            onDoubleTapped: root.open()
        }
        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.s4
            anchors.rightMargin: Theme.s4
            spacing: 0
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.s2
                PLabel { Layout.fillWidth: true; text: row.name; elide: Text.ElideRight }
                Badge { visible: row.inferred; neutral: true; text: qsTr("Inferred") }
            }
            PLabel {
                Layout.fillWidth: true
                kind: "caption"
                elide: Text.ElideRight
                text: row.place !== "" ? row.dates + " · " + row.place : row.dates
            }
            Item { Layout.fillHeight: true }
        }
    }
}
