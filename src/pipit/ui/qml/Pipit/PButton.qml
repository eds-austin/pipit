// Button variants: "primary" (accent fill), "secondary" (surface2 + border),
// "ghost" (transparent), "danger" (negative text on soft tint).
import QtQuick
import QtQuick.Controls.Basic as B

B.Button {
    id: root
    property string variant: "secondary"
    property string iconName: ""
    property bool compact: false
    implicitHeight: compact ? Theme.controlHCompact : Theme.controlH
    leftPadding: text ? Theme.s3 + (iconName ? -2 : 0) : Theme.s2
    rightPadding: text ? Theme.s3 : Theme.s2
    font.family: Theme.fontUi
    font.pixelSize: Theme.sizeBody
    font.weight: Font.DemiBold
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    // Not visualFocus: that goes false when the window is activated, at launch or on coming
    // back to it. A click never focuses a button, so any focus here is one to show.
    readonly property bool ringed: activeFocus

    readonly property color fg: !enabled ? Theme.textFaint
        : variant === "primary" ? Theme.textOnAccent
        : variant === "danger" ? Theme.negative
        : variant === "ghost" ? (hovered ? Theme.text : Theme.textMuted)
        : Theme.text

    contentItem: Item {
        // Sized from the label's natural width, so a long label in a narrow button is
        // shortened with an ellipsis instead of running past the button.
        readonly property real iconPart: root.iconName !== "" ? Theme.iconSm + Theme.s2 : 0
        implicitWidth: iconPart + (root.text !== "" ? label.implicitWidth : 0)
        implicitHeight: Math.max(root.text !== "" ? label.implicitHeight : 0, Theme.iconSm)
        PIcon {
            id: icon
            visible: root.iconName !== ""
            name: root.iconName
            size: Theme.iconSm
            color: root.fg
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            id: label
            visible: root.text !== ""
            x: parent.iconPart
            width: Math.max(0, Math.min(implicitWidth, parent.width - parent.iconPart))
            text: root.text
            font: root.font
            color: root.fg
            elide: Text.ElideRight
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    background: Rectangle {
        radius: Theme.radiusMd
        color: {
            if (!root.enabled)
                return root.variant === "primary" ? Theme.surface3 : (root.variant === "ghost" ? "transparent" : Theme.surface2)
            if (root.variant === "primary")
                return root.down ? Qt.darker(Theme.accent, 1.15) : root.hovered ? Qt.lighter(Theme.accent, 1.08) : Theme.accent
            if (root.variant === "danger")
                return root.down ? Theme.tint(Theme.negative, 0.22) : root.hovered ? Theme.tint(Theme.negative, 0.18) : Theme.soft(Theme.negative)
            if (root.variant === "ghost")
                return root.down ? Theme.surface3 : root.hovered ? Theme.surface2 : "transparent"
            return root.down ? Theme.surface3 : root.hovered ? Theme.tint(Theme.text, 0.04, Theme.surface2) : Theme.surface2
        }
        border.width: root.ringed ? 2 : (root.variant === "secondary" ? 1 : 0)
        border.color: root.ringed ? Theme.accent : Theme.borderStrong

        // On the accent fill the ring would not be seen, so a dark gap sets it off
        // (eds-austin/wingbeat#102).
        Rectangle {
            objectName: "focusGap"
            visible: root.ringed && root.variant === "primary"
            anchors.fill: parent
            anchors.margins: parent.border.width
            radius: parent.radius - parent.border.width
            color: "transparent"
            border.width: 2
            border.color: Theme.textOnAccent
        }
    }
}
