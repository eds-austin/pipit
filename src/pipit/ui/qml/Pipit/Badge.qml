// Uppercase caption on a soft tint (or solid fill); optional leading glyph or icon.
// Status is never colour alone: the text always says it.
// Give it a maxWidth when its text can be long (a name): the text then wraps, and the badge
// grows taller, rather than run past it.
import QtQuick

Rectangle {
    id: root
    property string text
    property color tone: Theme.accent
    property bool neutral: false
    property bool solid: false
    property string iconName: ""
    property real maxWidth: Infinity
    // Rounded up, so that text that fits isn't wrapped by a fraction of a pixel
    readonly property real fullWidth: Math.ceil(label.implicitWidth) + label.x + 2 * Theme.s2
    readonly property bool wraps: fullWidth > maxWidth
    implicitHeight: wraps ? Math.max(Theme.pillH, label.implicitHeight + 2 * Theme.s1) : Theme.pillH
    implicitWidth: wraps ? maxWidth : row.implicitWidth + 2 * Theme.s2
    radius: Theme.radiusSm
    color: solid ? tone : neutral ? Theme.surface3 : Theme.soft(tone)
    Row {
        id: row
        anchors.centerIn: parent
        spacing: Theme.s1
        PIcon {
            visible: root.iconName !== ""
            name: root.iconName
            size: Theme.grid(12)
            anchors.verticalCenter: parent.verticalCenter
            color: label.color
        }
        PLabel {
            id: label
            kind: "overline"
            text: root.text
            width: root.wraps ? Math.max(0, root.maxWidth - x - 2 * Theme.s2) : implicitWidth
            wrapMode: root.wraps ? Text.Wrap : Text.NoWrap
            elide: root.wraps ? Text.ElideNone : Text.ElideRight
            color: root.solid ? Theme.textOnAccent : root.neutral ? Theme.textMuted : root.tone
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
