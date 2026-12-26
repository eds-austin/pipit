// Bottom status line: save state on the left, help and version on the right.
// When they don't all fit, "Keyboard shortcuts" goes first, then the words "Report a bug", then
// the list's name is cut short, and last the end of the message (#147).
import QtQuick
import QtQuick.Controls.Basic as B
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

    readonly property bool showsList: message === "" && app.hasList
    // The message, with %1 for the list's name when it shows the list
    readonly property string pattern: message !== "" ? message
        : !app.hasList ? qsTr("No list open · Ctrl+O opens one")
        : qsTr("%1 · %2 sightings · saved as you go%3")
    function withName(name) {
        return !showsList ? pattern
            : pattern.arg(name).arg(app.sightingCount.toLocaleString(Qt.locale(), "f", 0))
                     .arg(app.undoLabel ? qsTr(" · Ctrl+Z undoes “%1”").arg(app.undoLabel) : "")
    }
    // What the message can take when the right-hand items are at their narrowest
    readonly property real room: width - strip.anchors.leftMargin - strip.anchors.rightMargin
        - listIcon.implicitWidth - bugIcon.implicitWidth - f1.implicitWidth - Math.ceil(version.implicitWidth)
        - (cutBadge.visible ? Math.ceil(cutBadge.implicitWidth) + strip.spacing : 0) - 4 * strip.spacing
    readonly property real spare: room - Math.ceil(whole.implicitWidth)
    readonly property real bugWords: Math.ceil(bugLabel.implicitWidth) + bugRow.spacing
    readonly property real keysWords: Math.ceil(keysLabel.implicitWidth) + strip.spacing
    readonly property bool showBugWords: spare >= bugWords
    readonly property bool showKeysWords: spare >= bugWords + keysWords
    readonly property bool nameCut: showsList && spare < 0

    // Never shown: how wide the message is in full
    PLabel { id: whole; visible: false; kind: "caption"; text: root.withName(app.listName) }
    TextMetrics { id: wholeName; font: whole.font; text: app.listName }
    TextMetrics {
        id: shortName
        font: whole.font
        text: app.listName
        elide: Text.ElideRight
        elideWidth: Math.max(Theme.grid(80), Math.floor(wholeName.advanceWidth + root.spare))
    }

    Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.border }
    RowLayout {
        id: strip
        anchors.fill: parent
        anchors.leftMargin: Theme.s3
        anchors.rightMargin: Theme.s3
        spacing: Theme.s4
        PIcon { id: listIcon; name: "database"; size: Theme.iconSm; color: Theme.textFaint }
        PLabel {
            id: status
            kind: "caption"
            objectName: "statusMessage"
            Layout.fillWidth: true
            text: root.nameCut ? root.withName(shortName.elidedText) : whole.text
            HoverHandler { id: statusHover }
            B.ToolTip.visible: statusHover.hovered && (root.nameCut || status.truncated)
            B.ToolTip.text: whole.text
            B.ToolTip.delay: 500
        }
        Badge {
            id: cutBadge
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
                PIcon { id: bugIcon; name: "bug"; size: Theme.iconSm; color: bugMouse.containsMouse ? Theme.accent : Theme.textFaint }
                PLabel { id: bugLabel; visible: root.showBugWords; kind: "caption"; color: bugMouse.containsMouse ? Theme.accent : Theme.textMuted; text: qsTr("Report a bug") }
            }
            MouseArea {
                id: bugMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                B.ToolTip.visible: containsMouse && !root.showBugWords
                B.ToolTip.text: bugLabel.text
                B.ToolTip.delay: 500
                onClicked: shell.runCommand("app.report-bug")
            }
        }
        PLabel { id: keysLabel; visible: root.showKeysWords; kind: "caption"; text: qsTr("Keyboard shortcuts") }
        KeyHint {
            id: f1
            keys: "F1"
            subtle: true
            HoverHandler { id: f1Hover }
            B.ToolTip.visible: f1Hover.hovered && !root.showKeysWords
            B.ToolTip.text: keysLabel.text
            B.ToolTip.delay: 500
        }
        PLabel { id: version; kind: "caption"; color: Theme.textFaint; text: "Pipit " + root.appVersion }
    }
}
