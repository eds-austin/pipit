// Total ticks' Save as spreadsheet (TotalTicksPanel.saveSpreadsheet): where to save the
// .xlsx, suggesting "<abbreviation>-ticks-<kind>.xlsx"; it opens once written.
import QtCore
import QtQuick
import QtQuick.Dialogs

FileDialog {
    id: root
    objectName: "ticksSpreadsheetDialog"
    title: qsTr("Save as spreadsheet")
    fileMode: FileDialog.SaveFile
    defaultSuffix: "xlsx"
    nameFilters: [qsTr("Spreadsheets (*.xlsx)")]
    currentFolder: StandardPaths.writableLocation(StandardPaths.DocumentsLocation)
    onAccepted: special.ticks.saveSpreadsheet(selectedFile)

    function show() {
        selectedFile = currentFolder + "/" + special.ticks.spreadsheetFileName()
        open()
    }
}
