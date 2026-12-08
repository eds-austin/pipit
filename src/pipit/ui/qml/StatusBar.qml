// Bottom status line: save state on the left, help and version on the right.
import QtQuick
import QtQuick.Layouts
import Pipit

Rectangle {
    id: root
    required property string appVersion
    property string message: ""
    Connections {
        target: app
        function onMessage(text) { root.message = text; clearTimer.restart() }
    }
    Timer { id: clearTimer; interval: 6000; onTriggered: root.message = "" }
    implicitHeight: Theme.statusBarH
    color: Theme.surface

    Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.border }
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.s3
        anchors.rightMargin: Theme.s3
        spacing: Theme.s4
        PIcon { name: "database"; size: Theme.iconSm; color: Theme.textFaint }
        PLabel {
            kind: "caption"
            objectName: "statusMessage"
            text: root.message !== "" ? root.message
                : !app.hasList ? qsTr("No list open · Ctrl+O opens one")
                : qsTr("%1 · %2 sightings · saved as you go%3").arg(app.listName)
                      .arg(app.sightingCount.toLocaleString(Qt.locale(), "f", 0))
                      .arg(app.undoLabel ? qsTr(" · Ctrl+Z undoes “%1”").arg(app.undoLabel) : "")
        }
        Item { Layout.fillWidth: true }
        Badge {
            objectName: "cutCount"
            visible: cut.count > 0
            iconName: "scissors"
            tone: Theme.info
            text: cut.count === 1 ? qsTr("1 sighting cut") : qsTr("%1 sightings cut").arg(cut.count)
        }
        Item {
            objectName: "reportBug"
            implicitWidth: bugRow.implicitWidth
            implicitHeight: bugRow.implicitHeight
            RowLayout {
                id: bugRow
                spacing: Theme.s1
                PIcon { name: "bug"; size: Theme.iconSm; color: bugMouse.containsMouse ? Theme.accent : Theme.textFaint }
                PLabel { kind: "caption"; color: bugMouse.containsMouse ? Theme.accent : Theme.textMuted; text: qsTr("Report a bug") }
            }
            MouseArea {
                id: bugMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: shell.runCommand("app.report-bug")
            }
        }
        PLabel { kind: "caption"; text: qsTr("Keyboard shortcuts") }
        KeyHint { keys: "F1"; subtle: true }
        PLabel { kind: "caption"; color: Theme.textFaint; text: "Pipit " + root.appVersion }
    }
}
