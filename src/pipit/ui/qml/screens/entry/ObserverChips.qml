// Observers as chips (Scythebill's UserChipsUi): each with x to take them out, then a field
// that suggests the others as a name or abbreviation is typed. Enter adds the one picked;
// Backspace in the empty field takes the last chip out. Used for Who on the Enter screen
// and for one bird's own observers in its details.
import QtQuick
import QtQuick.Layouts
import Pipit

Flow {
    id: root
    property var chips: []                 // [{xmlId, label}], in chip order
    property alias suggestions: field.suggestions
    property alias placeholderText: field.placeholderText
    property string accessibleName: ""
    property string objectPrefix: "who"    // chips are "<prefix>Chip_<id>", the field "<prefix>Field"
    property real fieldWidth: Theme.grid(220)
    readonly property alias field: field
    signal queryEdited(string text)
    signal chosen(int index)
    signal removed(string xmlId)
    signal tabbed()
    signal escaped()                       // Esc with no suggestions open
    spacing: Theme.s2

    Repeater {
        model: root.chips
        Rectangle {  // a chip: the observer, and x to take them out
            id: chip
            required property var modelData
            objectName: root.objectPrefix + "Chip_" + modelData.xmlId
            implicitHeight: Theme.controlHCompact
            implicitWidth: chipRow.implicitWidth + Theme.s2 + Theme.s1
            radius: Theme.radiusSm
            color: Theme.surface3
            border.color: Theme.border
            RowLayout {
                id: chipRow
                anchors.verticalCenter: parent.verticalCenter
                x: Theme.s2
                spacing: 0
                PLabel { text: chip.modelData.label }
                PIconButton {
                    iconName: "x"
                    tip: qsTr("Take %1 out").arg(chip.modelData.label)
                    implicitWidth: Theme.controlHCompact
                    implicitHeight: Theme.controlHCompact
                    onClicked: root.removed(chip.modelData.xmlId)
                }
            }
        }
    }
    SuggestField {
        id: field
        objectName: root.objectPrefix + "Field"
        width: root.fieldWidth
        implicitHeight: Theme.controlHCompact
        Accessible.name: root.accessibleName
        secondaryRole: "detail"
        onQueryEdited: text => root.queryEdited(text)
        onChosen: index => { root.chosen(index); text = "" }
        onActiveFocusChanged: if (activeFocus) showSuggestions()
        onEmptyBackspace: if (root.chips.length) root.removed(root.chips[root.chips.length - 1].xmlId)
        Keys.onTabPressed: event => { root.tabbed(); event.accepted = true }
        onEscaped: root.escaped()
    }
}
