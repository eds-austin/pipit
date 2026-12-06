// The year comparison's Save as spreadsheet (YearComparisonPanel.saveSpreadsheet): whether to
// split each year in two, remembered between uses, then where to save the .xlsx; it opens
// once written, as in Scythebill. Enter goes on to choosing the file.
import QtCore
import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import Pipit

PDialog {
    id: root
    objectName: "yearsSpreadsheetDialog"
    heading: qsTr("Save as spreadsheet")
    width: Math.min(Theme.grid(480), parent ? parent.width - 2 * Theme.s7 : Theme.grid(480))

    function show() {
        split.checked = special.years.splitSpreadsheet
        open()
        split.forceActiveFocus()
    }
    function accept() {
        fileDialog.split = split.checked
        fileDialog.selectedFile = fileDialog.currentFolder + "/" + special.years.spreadsheetFileName()
        close()
        fileDialog.open()
    }

    FileDialog {
        id: fileDialog
        property bool split: false
        title: qsTr("Save as spreadsheet")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "xlsx"
        nameFilters: [qsTr("Spreadsheets (*.xlsx)")]
        currentFolder: StandardPaths.writableLocation(StandardPaths.DocumentsLocation)
        onAccepted: special.years.saveSpreadsheet(split, selectedFile)
    }

    Shortcut { enabled: root.visible && !special.years.savingSpreadsheet; sequences: ["Return", "Enter"]; onActivated: root.accept() }

    ColumnLayout {
        width: parent.width
        spacing: Theme.s3
        PLabel {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: qsTr("A row for each species, with its first and last dates and number of sightings in each year, and over all the years.")
        }
        PCheckBox {
            id: split
            objectName: "yearsSplitSpreadsheet"
            text: qsTr("Split years in two (January–June, July–December)")
        }
        PLabel {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            kind: "caption"
            color: Theme.textMuted
            text: qsTr("Splitting each year gives separate first and last dates for each half, which is more useful for migrants. The spreadsheet opens once saved.")
        }
    }
    footerItem: [
        PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: root.close() },
        PButton {
            objectName: "yearsSpreadsheetSave"
            variant: "primary"
            text: qsTr("Save…")
            enabled: !special.years.savingSpreadsheet
            onClicked: root.accept()
        }
    ]
}
