// Total ticks' Remember (TotalTicksPanel.rememberQuery): the query and the kind shown, saved
// as a report under a name ("Washington Country Total Ticks" suggested). It's listed with the
// saved reports on Reports, where loading it comes back here; Scythebill lists it too.
import QtQuick
import QtQuick.Layouts
import Pipit

PDialog {
    id: root
    objectName: "ticksRememberDialog"
    heading: qsTr("Remember report")
    width: Math.min(Theme.grid(480), parent ? parent.width - 2 * Theme.s7 : Theme.grid(480))
    readonly property bool taken: reports.nameTaken(name.text.trim())

    function show() {
        name.text = special.ticks.rememberName()
        open()
        name.forceActiveFocus()
        name.selectAll()
    }
    function accept() { if (name.text.trim() !== "" && special.ticks.remember(name.text)) close() }

    ColumnLayout {
        width: parent.width
        spacing: Theme.s2
        PLabel { kind: "caption"; text: qsTr("Name") }
        PTextField {
            id: name
            objectName: "ticksRememberName"
            Layout.fillWidth: true
            onAccepted: root.accept()
        }
        PLabel {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: root.taken ? Theme.warning : Theme.textMuted
            text: root.taken ? qsTr("A report has this name: saving replaces it, in its place.")
                             : qsTr("Saved with the reports on Reports, counting by the kind shown. Scythebill shows it too.")
        }
    }
    footerItem: [
        PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: root.close() },
        PButton {
            objectName: "ticksRememberSave"
            variant: "primary"
            text: root.taken ? qsTr("Replace") : qsTr("Save")
            enabled: name.text.trim() !== ""
            onClicked: root.accept()
        }
    ]
}
