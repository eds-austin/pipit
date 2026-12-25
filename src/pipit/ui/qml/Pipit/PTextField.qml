// Input: surface2, strong border, accent focus ring. "num" uses the tabular mono face.
// "clearable" shows an x at the right while there is text; clicking it empties the field,
// keeps the focus in it and emits cleared().
import QtQuick
import QtQuick.Controls.Basic as B

B.TextField {
    id: root
    property bool num: false
    property bool bare: false       // borderless until hovered/focused (inline editing)
    property bool focusRing: true   // false where the container already shows focus
    property bool clearable: false
    property bool invalid: false    // what's in it keeps something from being saved (say why nearby)
    readonly property bool showsClear: clearable && text.length > 0
    signal cleared()
    implicitHeight: Theme.controlH
    color: Theme.text
    placeholderTextColor: Theme.textFaint
    selectionColor: Theme.tint(Theme.accent, 0.4)
    selectedTextColor: Theme.text
    font.family: num ? Theme.fontNum : Theme.fontUi
    font.pixelSize: Theme.sizeBody
    font.features: num ? { "tnum": 1 } : {}
    leftPadding: Theme.s2 + 2
    rightPadding: Theme.s2 + 2 + (showsClear ? clearButton.width + Theme.s1 : 0)
    verticalAlignment: TextInput.AlignVCenter
    hoverEnabled: true
    background: Rectangle {
        radius: Theme.radiusMd
        color: root.bare && (!root.focusRing || !root.activeFocus) && !root.hovered ? "transparent" : Theme.surface2
        border.width: root.activeFocus && root.focusRing ? 2 : (root.bare && !root.hovered ? 0 : 1)
        border.color: root.invalid ? Theme.negative : root.activeFocus ? Theme.accent : Theme.borderStrong
    }
    PIconButton {
        id: clearButton
        objectName: root.objectName ? root.objectName + "Clear" : ""
        anchors.right: parent.right
        anchors.rightMargin: Theme.s1
        anchors.verticalCenter: parent.verticalCenter
        implicitWidth: Theme.grid(20)
        implicitHeight: Theme.grid(20)
        visible: root.showsClear
        focusPolicy: Qt.NoFocus
        iconName: "x"
        tip: qsTr("Clear")
        Accessible.name: tip
        onClicked: {
            root.clear()
            root.cleared()
            root.forceActiveFocus()
        }
    }
}
