// One species' details at the active location, beside the list: count, the six flags,
// status, breeding code and notes. Changes apply as they're made; Esc (or Done) goes back
// to the list.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

ColumnLayout {
    id: root
    property int row: -1                    // the entered row (entry.detailsRow)
    readonly property string letter: entry.activeSlot
    property var d: ({})
    signal done()
    signal moved(int row)                   // the bird became a subspecies (or species) row
    spacing: Theme.s2

    function reload() { d = root.row >= 0 ? entry.sightingDetails(root.row, root.letter) : ({}) }
    function focusCount() { count.forceActiveFocus(); count.selectAll() }
    function hasSubspecies() { return (root.d.subspeciesIds || []).length > 0 }
    function focusSubspecies() { subspecies.forceActiveFocus(); subspecies.popup.open() }
    onRowChanged: reload()
    onLetterChanged: reload()
    Connections { target: entry; function onChanged() { root.reload() } }
    Keys.onEscapePressed: root.done()

    RowLayout {
        Layout.fillWidth: true
        SectionHeader { Layout.fillWidth: true; text: qsTr("Details · location %1").arg(root.letter) }
        KeyHint { keys: "Esc"; subtle: true }
    }
    PLabel { Layout.fillWidth: true; kind: "title"; text: root.d.name || ""; wrapMode: Text.WordWrap }
    PLabel {
        visible: root.d.name === undefined
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        color: Theme.textMuted
        text: qsTr("Not ticked at location %1.").arg(root.letter)
    }

    GridLayout {
        visible: root.d.name !== undefined
        Layout.fillWidth: true
        columns: 2
        columnSpacing: Theme.s3
        rowSpacing: Theme.s2
        PLabel { visible: root.hasSubspecies(); kind: "caption"; text: qsTr("Subspecies") }
        PComboBox {
            id: subspecies
            objectName: "detailsSubspecies"
            visible: root.hasSubspecies()
            Layout.fillWidth: true
            implicitHeight: Theme.controlHCompact
            model: root.d.subspeciesLabels || []
            currentIndex: Math.max(0, root.d.subspecies === undefined ? 0 : root.d.subspecies)
            onActivated: index => {
                const row = entry.chooseSubspecies(root.row, root.letter, root.d.subspeciesIds[index])
                if (row < 0) { currentIndex = Qt.binding(() => Math.max(0, root.d.subspecies)); return }
                root.row = row
                root.moved(row)
            }
            Keys.onEscapePressed: root.done()
        }
        PLabel { kind: "caption"; text: qsTr("Count") }
        PTextField {
            id: count
            objectName: "detailsCount"
            Layout.fillWidth: true
            implicitHeight: Theme.controlHCompact
            num: true
            text: root.d.count || ""
            placeholderText: qsTr("x, 12, ~30, >100")
            function apply() {
                if (root.row >= 0 && text !== (root.d.count || "") && !entry.setCount(root.row, root.letter, text))
                    text = Qt.binding(() => root.d.count || "")
            }
            onEditingFinished: apply()
            Keys.onReturnPressed: { apply(); root.done() }
            Keys.onEnterPressed: { apply(); root.done() }
            Keys.onEscapePressed: { apply(); root.done() }
        }
        PLabel { kind: "caption"; text: qsTr("Status") }
        PComboBox {
            objectName: "detailsStatus"
            Layout.fillWidth: true
            implicitHeight: Theme.controlHCompact
            model: entry.statusLabels
            currentIndex: Math.max(0, entry.statuses.indexOf(root.d.status || "none"))
            onActivated: index => entry.setStatus(root.row, root.letter, entry.statuses[index])
        }
        PLabel { kind: "caption"; text: qsTr("Breeding") }
        PComboBox {
            objectName: "detailsBreeding"
            Layout.fillWidth: true
            implicitHeight: Theme.controlHCompact
            model: entry.breedingCodes.map(code => code === "" ? qsTr("(None)") : code)
            currentIndex: Math.max(0, entry.breedingCodes.indexOf(root.d.breeding || ""))
            onActivated: index => entry.setBreeding(root.row, root.letter, entry.breedingCodes[index])
        }
    }

    Flow {
        visible: root.d.name !== undefined
        Layout.fillWidth: true
        spacing: Theme.s3
        Repeater {
            model: [
                { flag: "heard_only", label: qsTr("Heard only"), key: "Alt+H" },
                { flag: "photographed", label: qsTr("Photographed"), key: "Alt+P" },
                { flag: "male", label: qsTr("Male"), key: "Alt+M" },
                { flag: "female", label: qsTr("Female"), key: "Alt+F" },
                { flag: "adult", label: qsTr("Adult"), key: "Alt+U" },
                { flag: "immature", label: qsTr("Immature"), key: "Alt+J" }
            ]
            PCheckBox {
                required property var modelData
                objectName: "details_" + modelData.flag
                text: modelData.label
                checked: root.d[modelData.flag] === true
                onToggled: entry.toggleFlag(root.row, root.letter, modelData.flag)
                Keys.onEscapePressed: root.done()
            }
        }
    }

    PLabel { visible: root.d.name !== undefined; kind: "caption"; text: qsTr("Notes") }
    PTextField {
        objectName: "detailsNotes"
        visible: root.d.name !== undefined
        Layout.fillWidth: true
        implicitHeight: Theme.controlHCompact
        text: root.d.notes || ""
        onEditingFinished: if (root.row >= 0) entry.setNotes(root.row, root.letter, text)
        Keys.onReturnPressed: { entry.setNotes(root.row, root.letter, text); root.done() }
        Keys.onEnterPressed: { entry.setNotes(root.row, root.letter, text); root.done() }
        Keys.onEscapePressed: { entry.setNotes(root.row, root.letter, text); root.done() }
    }
    PButton {
        Layout.alignment: Qt.AlignRight
        text: qsTr("Done")
        compact: true
        onClicked: root.done()
    }
    Item { Layout.fillHeight: true }
}
