// Multi-line input, scrolling: surface2, strong border, accent focus ring (as PTextField).
import QtQuick
import QtQuick.Controls.Basic as B

B.ScrollView {
    id: root
    property alias text: area.text
    property alias placeholderText: area.placeholderText
    property alias area: area
    signal textEdited()  // typed or pasted, not set by setQuietly
    property bool _quiet: false
    function setQuietly(value) {
        _quiet = true
        area.text = value
        _quiet = false
    }
    implicitHeight: Theme.controlH * 6
    clip: true
    B.ScrollBar.horizontal.policy: B.ScrollBar.AlwaysOff
    background: Rectangle {
        radius: Theme.radiusMd
        color: Theme.surface2
        border.width: area.activeFocus ? 2 : 1
        border.color: area.activeFocus ? Theme.accent : Theme.borderStrong
    }
    B.TextArea {
        id: area
        color: Theme.text
        placeholderTextColor: Theme.textFaint
        selectionColor: Theme.tint(Theme.accent, 0.4)
        selectedTextColor: Theme.text
        font.family: Theme.fontUi
        font.pixelSize: Theme.sizeBody
        wrapMode: TextEdit.Wrap
        selectByMouse: true
        padding: Theme.s2 + 2
        background: null
        onTextChanged: if (!root._quiet) root.textEdited()
    }
}
