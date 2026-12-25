// Home areas and the local distance, as in Scythebill's Home areas dialog: one row per home
// area, newest first, the suggested ones marked. Nothing is stored until Save (one Ctrl+Z).
//   Tab              through each row's place, months and Remove, then the distance
//   typing, Enter    in a place: part of its name, then the one to choose
//   Up/Down          in a month: a month later or earlier (an end past this month: present)
//   Insert           add a home area
//   Enter, Ctrl+S    save; Esc closes without saving
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

PDialog {
    id: root
    objectName: "homeAreasDialog"
    heading: qsTr("Home areas")
    width: Math.min(Theme.grid(720), parent ? parent.width - 2 * Theme.s7 : Theme.grid(720))
    readonly property int monthW: Theme.grid(100)
    readonly property int badgeW: Theme.grid(100)
    readonly property var problem: homes.problem

    function show() {
        if (!homes.start()) return
        open()
        focusField(0, "place")
    }
    function focusField(row, field) {
        Qt.callLater(() => {
            const item = areaRows.itemAt(Math.min(row, areaRows.count - 1))
            if (item) item.focusField(field)
        })
    }
    function add() { focusField(homes.add(), "place") }
    function remove(index) {
        homes.remove(index)
        if (areaRows.count > 0) focusField(index, "place")
        else addButton.forceActiveFocus()
    }
    function reset() {
        homes.resetToSuggested()
        focusField(0, "place")
    }
    function save() {
        if (homes.save()) close()
        else if (problem.field) focusField(problem.row, problem.field)
    }
    function showItem(item) {  // scroll the rows so the one with the focus is in view
        if (!item) return  // removed since
        areaColumn.forceLayout()  // a row just added has no place yet
        const top = item.y
        if (top < rowsView.contentY) rowsView.contentY = top
        else if (top + item.height > rowsView.contentY + rowsView.height)
            rowsView.contentY = top + item.height - rowsView.height
    }

    Shortcut { enabled: root.visible; sequence: "Ctrl+S"; onActivated: root.save() }
    Shortcut { enabled: root.visible; sequence: "Ins"; onActivated: root.add() }

    component MonthField: PTextField {
        property int row
        property string field
        num: true
        implicitWidth: root.monthW
        invalid: root.problem.row === row && root.problem.field === field
        onTextEdited: homes.setMonth(row, field, text)
        onAccepted: root.save()
        Keys.onUpPressed: text = homes.stepMonth(row, field, 1)
        Keys.onDownPressed: text = homes.stepMonth(row, field, -1)
    }

    ColumnLayout {
        width: parent.width
        spacing: Theme.s3

        PLabel {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            color: Theme.textMuted
            text: qsTr("A home area is a place, not an address: a county, city or town works best. Sightings anywhere in it, or near where you've been in it, are local. Suggested home areas come from where most of your sightings are.")
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            visible: areaRows.count > 0
            PLabel { Layout.fillWidth: true; kind: "overline"; text: qsTr("Home area") }
            PLabel { Layout.preferredWidth: root.monthW; kind: "overline"; text: qsTr("From") }
            PLabel { Layout.preferredWidth: root.monthW; kind: "overline"; text: qsTr("To") }
            Item { Layout.preferredWidth: root.badgeW + Theme.s2 + Theme.controlH }
        }
        Flickable {
            id: rowsView
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(areaColumn.implicitHeight, Theme.grid(300))
            visible: areaRows.count > 0
            contentHeight: areaColumn.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            B.ScrollBar.vertical: B.ScrollBar {}
            Column {
                id: areaColumn
                width: rowsView.width
                spacing: Theme.s2
                Repeater {
                    id: areaRows
                    model: homes.rows
                    delegate: Column {
                        id: area
                        required property int index
                        required property string place
                        required property string path
                        required property string start
                        required property string end
                        required property bool suggested
                        required property bool removable
                        width: areaColumn.width
                        spacing: 0
                        function focusField(field) {
                            const item = field === "start" ? startField : field === "end" ? endField : placeField
                            item.forceActiveFocus()
                            item.selectAll()
                        }
                        RowLayout {
                            width: parent.width
                            spacing: Theme.s2
                            SuggestField {
                                id: placeField
                                objectName: "homeAreaPlace" + area.index
                                Layout.fillWidth: true
                                placeholderText: qsTr("County, city or town")
                                Accessible.name: qsTr("Home area")
                                invalid: root.problem.row === area.index && root.problem.field === "place"
                                suggestions: homes.choices
                                secondaryRole: "where"
                                onQueryEdited: q => homes.typePlace(area.index, q)
                                onChosen: index => text = homes.choosePlace(area.index, index)
                                onAccepted: root.save()
                                onEscaped: root.reject()
                                onActiveFocusChanged: if (activeFocus) { homes.forgetChoices(); Qt.callLater(root.showItem, area) }
                                Component.onCompleted: text = area.place
                            }
                            MonthField {
                                id: startField
                                objectName: "homeAreaStart" + area.index
                                row: area.index
                                field: "start"
                                placeholderText: "2010-01"
                                Accessible.name: qsTr("From month")
                                onActiveFocusChanged: if (activeFocus) Qt.callLater(root.showItem, area)
                                Component.onCompleted: text = area.start
                            }
                            MonthField {
                                id: endField
                                objectName: "homeAreaEnd" + area.index
                                row: area.index
                                field: "end"
                                placeholderText: qsTr("Present")
                                Accessible.name: qsTr("To month, empty for the present")
                                onActiveFocusChanged: if (activeFocus) Qt.callLater(root.showItem, area)
                                Component.onCompleted: text = area.end
                            }
                            Item {
                                Layout.preferredWidth: root.badgeW
                                Layout.preferredHeight: Theme.pillH
                                Badge {
                                    objectName: "homeAreaSuggested" + area.index
                                    visible: area.suggested
                                    neutral: true
                                    text: qsTr("Suggested")
                                    HoverHandler { id: badgeHover }
                                    B.ToolTip.visible: badgeHover.hovered
                                    B.ToolTip.text: qsTr("Suggested from where most of your sightings are. Change it to keep it.")
                                    B.ToolTip.delay: 300
                                }
                            }
                            Item {  // keeps its room, so the columns line up
                                Layout.preferredWidth: Theme.controlH
                                Layout.preferredHeight: Theme.controlH
                                PIconButton {
                                    objectName: "removeHomeArea" + area.index
                                    visible: area.removable
                                    iconName: "trash-2"
                                    tip: qsTr("Remove this home area")
                                    Accessible.name: tip
                                    onClicked: root.remove(area.index)
                                    Keys.onReturnPressed: clicked()
                                    Keys.onEnterPressed: clicked()
                                    onActiveFocusChanged: if (activeFocus) Qt.callLater(root.showItem, area)
                                }
                            }
                        }
                        PLabel {
                            width: placeField.width
                            leftPadding: placeField.leftPadding
                            visible: area.path !== ""
                            kind: "caption"
                            text: area.path
                        }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: root.problem.text !== undefined
            spacing: Theme.s2
            PIcon { name: "octagon-alert"; size: Theme.iconSm; color: Theme.negative }
            PLabel {
                objectName: "homeAreaProblem"
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                color: Theme.negative
                text: root.problem.text || ""
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            PButton {
                id: addButton
                objectName: "addHomeArea"
                compact: true
                iconName: "plus"
                text: qsTr("Add a home area")
                onClicked: root.add()
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
            KeyHint { keys: "Ins"; subtle: true }
            Item { Layout.fillWidth: true }
            PButton {
                objectName: "resetHomeAreas"
                visible: homes.canReset
                compact: true
                variant: "ghost"
                iconName: "undo-2"
                text: qsTr("Reset to suggested")
                onClicked: root.reset()
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        }

        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            PLabel { text: qsTr("Local: within") }
            PComboBox {
                id: distanceBox
                objectName: "localDistance"
                Layout.preferredWidth: Theme.grid(88)
                model: homes.distances
                currentIndex: homes.distanceIndex
                Accessible.name: qsTr("Local distance")
                onActivated: index => homes.setDistance(index)
            }
            PLabel {
                Layout.fillWidth: true
                text: homes.miles ? qsTr("miles of where you go in a home area")
                                      : qsTr("km of where you go in a home area")
            }
        }
    }

    footerItem: [
        PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: root.reject() },
        PButton {
            objectName: "saveHomeAreas"
            text: qsTr("Save")
            variant: "primary"
            onClicked: root.save()
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
        }
    ]
}
