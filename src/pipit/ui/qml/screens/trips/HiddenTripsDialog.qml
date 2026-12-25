// The trips hidden as "not a trip", newest first: Up/Down choose one, Enter shows it again (one
// Ctrl+Z), Esc closes.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

PDialog {
    id: root
    objectName: "hiddenTripsDialog"
    heading: qsTr("Hidden trips")

    function show() {
        if (trips.hiddenTripCount === 0) {
            app.message(trips.workingOut
                ? qsTr("Still working out your trips: try again in a moment")
                : qsTr("No trips are hidden. Not a trip (Ctrl+Del) hides an inferred one."))
            return
        }
        hiddenList.currentIndex = 0
        open()
        hiddenList.forceActiveFocus()
    }
    function showAgain() { if (trips.showAgain(hiddenList.currentIndex)) close() }

    ColumnLayout {
        width: parent.width
        spacing: Theme.s3
        PLabel {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            color: Theme.textMuted
            text: qsTr("The days of these trips count as local. Showing one again makes it an inferred trip.")
        }
        ListView {
            id: hiddenList
            objectName: "hiddenTripList"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(count, 6) * Theme.grid(52)
            clip: true
            model: trips.hiddenTrips
            highlightMoveDuration: 0
            boundsBehavior: Flickable.StopAtBounds
            B.ScrollBar.vertical: B.ScrollBar {}
            Accessible.name: qsTr("Hidden trips")
            Keys.onReturnPressed: root.showAgain()
            Keys.onEnterPressed: root.showAgain()
            delegate: Rectangle {
                id: item
                required property int index
                required property string name
                required property string dates
                required property string place
                required property int days
                width: ListView.view.width
                height: Theme.grid(52)
                radius: Theme.radiusSm
                color: ListView.isCurrentItem ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface2) : "transparent"
                Rectangle { visible: item.ListView.isCurrentItem; width: 2; height: parent.height; color: hiddenList.activeFocus ? Theme.accent : Theme.borderStrong }
                TapHandler { onTapped: { hiddenList.currentIndex = item.index; hiddenList.forceActiveFocus() } }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.s3
                    anchors.rightMargin: Theme.s3
                    spacing: Theme.s3
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        PLabel { Layout.fillWidth: true; text: item.name; font.weight: Font.DemiBold }
                        PLabel {
                            Layout.fillWidth: true
                            kind: "caption"
                            text: item.place !== "" ? item.dates + " · " + item.place : item.dates
                        }
                    }
                    PLabel { kind: "num"; color: Theme.textMuted; font.pixelSize: Theme.sizeCaption; text: item.days === 1 ? qsTr("1 day") : qsTr("%1 days").arg(item.days) }
                }
            }
        }
    }

    footerItem: [
        PButton { text: qsTr("Close"); variant: "ghost"; onClicked: root.close() },
        PButton {
            objectName: "showTripAgain"
            text: qsTr("Show as a trip again")
            variant: "primary"
            enabled: hiddenList.currentIndex >= 0
            onClicked: root.showAgain()
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
        }
    ]
}
