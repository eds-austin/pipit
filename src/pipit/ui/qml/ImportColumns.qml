// The import dialog's column page: every column of the spreadsheet, with a few of its values
// and what it's imported as. Guesses are filled in; the columns matched come first, then those
// not recognized, then those sightings don't need.
// Up/Down go from column to column, a letter or Space opens a column's list of fields (at the
// first starting with it), Delete stops importing it, and Enter goes on. A workbook with
// several sheets starts on which one to read.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

ColumnLayout {
    id: root
    spacing: Theme.s3
    readonly property var page: imports.columnPage || ({})
    readonly property var answers: imports.columnAnswers || ({})
    readonly property var columns: page.columns || []
    readonly property bool severalSheets: (page.sheets || []).length > 1
    readonly property string problem: answers.problem || ""
    // A list is open: Enter picks from it, and doesn't go on
    property bool choosing: false
    readonly property int nameW: Theme.grid(220)
    readonly property int fieldW: Theme.grid(260)

    function focusFirst() {
        if (severalSheets) sheetBox.forceActiveFocus(Qt.TabFocusReason)
        else focusRow(0)
    }
    function focusRow(index) {
        const row = rows.itemAt(index)
        if (row) row.field.forceActiveFocus(Qt.TabFocusReason)
    }
    function show(row) {  // scroll to it, with its section's heading
        const bottom = row.y + row.height - view.height
        view.contentY = Math.max(0, Math.min(row.y, Math.max(view.contentY, bottom)))
    }

    PLabel {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        text: qsTr("Check what each column is imported as. Only the species is needed; sightings without a date column have no date.")
    }
    RowLayout {
        visible: root.severalSheets
        spacing: Theme.s3
        PLabel { text: qsTr("Sheet") }
        PComboBox {
            id: sheetBox
            objectName: "importSheet"
            Layout.preferredWidth: root.fieldW
            model: root.page.sheets || []
            currentIndex: root.page.sheet ?? -1
            Accessible.name: qsTr("Which sheet to read")
            onActivated: index => imports.chooseSheet(index)
            Binding { target: root; property: "choosing"; value: true; when: sheetBox.popup.visible; restoreMode: Binding.RestoreValue }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: Theme.cardPadH
        Layout.rightMargin: Theme.cardPadH + Theme.s3
        spacing: Theme.s3
        PLabel { kind: "overline"; Layout.preferredWidth: root.nameW; text: qsTr("Column") }
        PLabel { kind: "overline"; Layout.fillWidth: true; text: qsTr("First values") }
        PLabel { kind: "overline"; Layout.preferredWidth: root.fieldW; text: qsTr("Import as") }
    }
    Card {
        Layout.fillWidth: true
        implicitHeight: view.height + 2 * padV
        Flickable {
            id: view
            objectName: "importColumnsView"
            width: parent.width
            // What the rest of the dialog leaves, in a small window
            readonly property real room: root.Window.height - Theme.grid(420)
            height: Math.min(contentHeight, Theme.rowH * 10, Math.max(Theme.rowH * 3, room))
            contentHeight: list.height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            B.ScrollBar.vertical: B.ScrollBar {}
            Column {
                id: list
                width: parent.width
                Repeater {
                    id: rows
                    model: root.columns
                    delegate: ColumnLayout {
                        id: row
                        required property var modelData
                        required property int index
                        readonly property alias field: fieldBox
                        readonly property bool duplicate: !!(root.answers.duplicate || [])[index]
                        readonly property bool startsSection: index === 0 || root.columns[index - 1].section !== modelData.section
                        width: list.width
                        spacing: 0
                        // A warning in it or above it moves it
                        onYChanged: if (field.activeFocus) root.show(row)
                        onHeightChanged: if (field.activeFocus) root.show(row)
                        Connections {
                            target: view
                            function onHeightChanged() { if (fieldBox.activeFocus) root.show(row) }
                        }
                        PLabel {
                            visible: row.startsSection
                            Layout.topMargin: row.index === 0 ? 0 : Theme.s3
                            Layout.bottomMargin: Theme.s1
                            kind: "overline"
                            text: row.modelData.section === "matched" ? qsTr("Matched")
                                : row.modelData.section === "notNeeded" ? qsTr("Not needed")
                                : qsTr("Not recognized: choose a field to import one")
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.rowH
                            Layout.rightMargin: Theme.s3  // clear of the scroll bar
                            spacing: Theme.s3
                            RowLayout {
                                Layout.preferredWidth: root.nameW
                                Layout.maximumWidth: root.nameW
                                spacing: Theme.s2
                                PLabel { kind: "num"; color: Theme.textMuted; Layout.preferredWidth: Theme.grid(28); text: row.modelData.letter }
                                PLabel {
                                    Layout.fillWidth: true
                                    text: row.modelData.header || qsTr("(no header)")
                                    color: row.modelData.header ? Theme.text : Theme.textFaint
                                }
                            }
                            PLabel { Layout.fillWidth: true; Layout.preferredWidth: 0; color: Theme.textMuted; text: row.modelData.examples }
                            PComboBox {
                                id: fieldBox
                                objectName: "importColumn" + row.modelData.letter
                                Layout.preferredWidth: root.fieldW
                                textRole: "label"
                                model: root.page.choices || []
                                currentIndex: (root.answers.chosen || [])[row.index] ?? 0
                                Accessible.name: qsTr("%1 is imported as").arg(row.modelData.header || row.modelData.letter)
                                onActivated: choice => imports.chooseColumn(row.index, choice)
                                onActiveFocusChanged: if (activeFocus) root.show(row)
                                Binding { target: root; property: "choosing"; value: true; when: fieldBox.popup.visible; restoreMode: Binding.RestoreValue }
                                contentItem: PLabel {
                                    text: fieldBox.displayText
                                    color: fieldBox.currentIndex > 0 ? Theme.text : Theme.textFaint
                                    rightPadding: fieldBox.indicator.width + Theme.s2
                                }
                                delegate: B.ItemDelegate {
                                    id: choice
                                    required property var modelData
                                    required property int index
                                    width: ListView.view ? ListView.view.width : 0
                                    height: Theme.controlH
                                    highlighted: fieldBox.highlightedIndex === index
                                    contentItem: RowLayout {
                                        PLabel {
                                            Layout.fillWidth: true
                                            text: choice.modelData.label
                                            color: choice.index === fieldBox.currentIndex ? Theme.accent : Theme.text
                                        }
                                        PLabel { kind: "caption"; text: choice.modelData.group }
                                    }
                                    background: Rectangle {
                                        radius: Theme.radiusSm
                                        color: choice.highlighted ? Theme.surface3 : "transparent"
                                    }
                                }
                                Keys.onPressed: event => {
                                    if (popup.visible) return
                                    event.accepted = true
                                    if (event.key === Qt.Key_Up && !event.modifiers) {
                                        if (row.index > 0) root.focusRow(row.index - 1)
                                        else if (root.severalSheets) sheetBox.forceActiveFocus(Qt.TabFocusReason)
                                    } else if (event.key === Qt.Key_Down && !event.modifiers) {
                                        root.focusRow(row.index + 1)
                                    } else if (event.key === Qt.Key_Delete) {
                                        imports.chooseColumn(row.index, 0)
                                    } else {
                                        // A letter goes on to the list, which looks for it
                                        if (/^[a-z]$/i.test(event.text) && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier)))
                                            popup.open()
                                        event.accepted = false
                                    }
                                }
                            }
                        }
                        RowLayout {
                            visible: row.duplicate
                            Layout.fillWidth: false
                            Layout.alignment: Qt.AlignRight
                            Layout.preferredWidth: root.fieldW
                            Layout.rightMargin: Theme.s3
                            Layout.bottomMargin: Theme.s1
                            spacing: Theme.s1
                            PIcon { name: "triangle-alert"; size: Theme.iconSm; color: Theme.warning }
                            PLabel { Layout.fillWidth: true; kind: "caption"; text: qsTr("Also chosen for another column") }
                        }
                    }
                }
            }
        }
    }
    StatusChip {
        objectName: "importColumnsProblem"
        visible: root.problem !== ""
        kind: "warning"
        text: root.problem === "duplicates" ? qsTr("Two columns are imported as the same thing")
            : qsTr("Choose the species: a common name, a scientific name, or genus and species")
    }
    PLabel {
        Layout.fillWidth: true
        kind: "caption"
        wrapMode: Text.WordWrap
        text: qsTr("Up and Down go from column to column. Space or a letter opens a column's list, and Delete leaves the column out.")
    }
}
