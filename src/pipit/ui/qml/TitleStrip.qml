// Top strip: back, current screen title, list status, and the command-palette field.
// When they don't all fit, the field narrows first, then the list's name is cut short (#145).
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

Rectangle {
    id: root
    signal paletteRequested()
    implicitHeight: Theme.titleStripH
    color: Theme.bg

    readonly property string chipText: !app.hasList ? qsTr("No list open")
        : app.readOnly ? qsTr("%1 · read-only") : "%1"
    // What the chip and the search field share: the rest of the strip, less the row's four gaps
    readonly property real room: width - strip.anchors.leftMargin - strip.anchors.rightMargin
        - back.implicitWidth - Math.ceil(title.implicitWidth) - 4 * strip.spacing
    // The field with only its icon and keycap, and at its narrowest: that, for a read-only
    // list, so that "read-only" leaves room for some of the name
    readonly property real searchCompact: 3 * Theme.s2 + Theme.iconSm + hint.implicitWidth + Theme.s1
    readonly property real searchMin: app.readOnly ? Math.ceil(searchCompact) : Theme.grid(140)
    // How much of the list's name has to go, with the field at its narrowest
    readonly property real excess: Math.ceil(fullChip.implicitWidth) - (room - searchMin)
    readonly property bool nameCut: app.hasList && excess > 0

    // Never shown: how wide the chip is with the whole name
    StatusChip {
        id: fullChip
        visible: false
        kind: chip.kind
        text: app.hasList ? root.chipText.arg(app.listName) : root.chipText
    }
    PLabel { id: chipFont; visible: false; kind: "overline" }
    TextMetrics { id: wholeName; font: chipFont.font; text: app.listName }
    TextMetrics {
        id: name
        font: chipFont.font
        text: app.listName
        elide: Text.ElideRight
        elideWidth: Math.max(0, Math.floor(wholeName.advanceWidth - root.excess))
    }

    RowLayout {
        id: strip
        anchors.fill: parent
        anchors.leftMargin: Theme.s3
        anchors.rightMargin: Theme.windowPad
        spacing: Theme.s3

        PIconButton {
            id: back
            iconName: "chevron-left"
            tip: qsTr("Back") + "  Alt+Left"
            enabled: shell.canGoBack
            onClicked: shell.back()
        }
        PLabel {
            id: title
            kind: "title"
            text: shell.screens[shell.currentIndex].title
        }
        StatusChip {
            id: chip
            objectName: "listChip"
            kind: !app.hasList ? "neutral" : app.readOnly ? "warning" : "info"
            text: root.nameCut ? root.chipText.arg(name.elidedText) : fullChip.text
            HoverHandler { id: chipHover }
            B.ToolTip.visible: chipHover.hovered && root.nameCut
            B.ToolTip.text: fullChip.text
            B.ToolTip.delay: 500
        }
        Item { Layout.fillWidth: true }

        // Looks like a search field; opens the palette (Ctrl+K).
        B.AbstractButton {
            id: search
            objectName: "paletteField"
            Layout.preferredWidth: Math.max(root.searchMin,
                Math.min(Theme.grid(360), root.room - Math.ceil(chip.implicitWidth)))
            Layout.preferredHeight: Theme.controlHCompact
            hoverEnabled: true
            focusPolicy: Qt.TabFocus
            Accessible.name: qsTr("Search or run a command")
            onClicked: root.paletteRequested()
            background: Rectangle {
                radius: Theme.radiusMd
                color: search.hovered ? Theme.surface3 : Theme.surface2
                // Not visualFocus, as in PButton: a click never focuses it.
                border.width: search.activeFocus ? 2 : 1
                border.color: search.activeFocus ? Theme.accent : Theme.border
            }
            contentItem: RowLayout {
                spacing: Theme.s2
                PIcon { Layout.leftMargin: Theme.s2; name: "search"; size: Theme.iconSm }
                PLabel {
                    id: prompt
                    visible: search.width - root.searchCompact >= Theme.grid(40)
                    Layout.fillWidth: true
                    text: qsTr("Search or run a command…")
                    color: Theme.textFaint
                }
                Item { visible: !prompt.visible; Layout.fillWidth: true }
                KeyHint { id: hint; Layout.rightMargin: Theme.s1; keys: "Ctrl+K" }
            }
        }
    }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
}
