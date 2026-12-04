// Settings: eBird's web service (off until turned on: downloaded checklists' locations and
// hotspots for new locations) and the API key it needs, kept in the system keyring; and the
// open list's observers (Scythebill's Preferences > Observers): turning them on with a first
// observer, adding and editing them in one dialog, which suggests an abbreviation from the
// name until one is typed; deleting one (asking, as Scythebill does, whether sightings only
// they saw are dropped or kept without an observer) and turning them all off. The rest of
// Scythebill's preferences come later.
import QtQuick
import QtQuick.Layouts
import Pipit

Item {
    id: root
    readonly property var screen: shell.screens.find(s => s.key === "settings")

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.windowPad
        spacing: Theme.sectionGap

        PLabel { kind: "caption"; text: root.screen.description }

        Card {
            Layout.fillWidth: true
            Layout.maximumWidth: Theme.grid(720)
            Layout.preferredHeight: ebirdBody.implicitHeight + 2 * Theme.cardPadV
            ColumnLayout {
                id: ebirdBody
                width: parent.width
                spacing: Theme.s4
                SectionHeader { Layout.fillWidth: true; text: qsTr("eBird") }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s4
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s1
                        PLabel { kind: "strong"; text: qsTr("Ask eBird about checklists and hotspots") }
                        PLabel {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            color: Theme.textMuted
                            text: qsTr("A checklist downloaded from its page on eBird doesn't say which state or county it's in, a new location can take its name, coordinates and ID from a matching eBird hotspot, and a location's checklist can start from the species eBird lists there. With this on, Pipit sends your API key to api.ebird.org with the checklist's ID, with the code of the state or county a new location is in, or with a location's eBird code or hotspot ID when you start its checklist from eBird. Nothing else is sent, and nothing at all while this is off.")
                        }
                    }
                    PSwitch {
                        objectName: "ebirdOnline"
                        checked: settings.ebirdOnline
                        onToggled: settings.setEbirdOnline(checked)
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    PTextField {
                        id: keyField
                        objectName: "ebirdKey"
                        Layout.fillWidth: true
                        echoMode: TextInput.Password
                        placeholderText: settings.hasEbirdKey
                            ? qsTr("A key is saved; type a new one to replace it")
                            : qsTr("Your eBird API key (from ebird.org/api/keygen)")
                        onAccepted: if (settings.saveEbirdKey(text)) text = ""
                    }
                    PButton {
                        text: qsTr("Save key")
                        variant: "primary"
                        enabled: keyField.text.trim().length > 0
                        onClicked: if (settings.saveEbirdKey(keyField.text)) keyField.text = ""
                    }
                    PButton {
                        text: qsTr("Forget key")
                        variant: "ghost"
                        visible: settings.hasEbirdKey
                        onClicked: settings.forgetEbirdKey()
                    }
                }
                StatusChip {
                    kind: settings.hasEbirdKey ? "positive" : "neutral"
                    text: settings.hasEbirdKey ? qsTr("Key saved in the system keyring") : qsTr("No key saved")
                }
            }
        }

        Card {
            objectName: "connectionsCard"
            Layout.fillWidth: true
            Layout.maximumWidth: Theme.grid(720)
            Layout.preferredHeight: connectionsBody.implicitHeight + 2 * Theme.cardPadV
            ColumnLayout {
                id: connectionsBody
                width: parent.width
                spacing: Theme.s2
                SectionHeader { Layout.fillWidth: true; text: qsTr("Other connections") }
                PLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: Theme.textMuted
                    text: qsTr("Apart from eBird, Pipit connects only when you ask it to download world taxonomies (Taxonomies, Ctrl+D). It then asks releases.scythebill.com which versions are current, and downloads the ones you choose. Nothing about you or your list is sent, and Pipit never contacts it on its own.")
                }
            }
        }

        Card {
            objectName: "observersCard"
            Layout.fillWidth: true
            Layout.maximumWidth: Theme.grid(720)
            Layout.preferredHeight: observersBody.implicitHeight + 2 * Theme.cardPadV
            ColumnLayout {
                id: observersBody
                width: parent.width
                spacing: Theme.s3
                SectionHeader { Layout.fillWidth: true; text: qsTr("Observers") }
                PLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: Theme.textMuted
                    text: !settings.hasList
                        ? qsTr("Open a list to see its observers. They belong to the list, so Scythebill shows them too.")
                        : settings.observerCount === 0
                            ? qsTr("For a list kept by more than one person: each sighting says who saw it, and Enter sightings asks who was there. This list has no observers yet.")
                            : qsTr("Each sighting says who saw it, and Enter sightings asks who was there. They belong to this list, so Scythebill shows them too.")
                }
                Repeater {
                    model: settings.observers
                    RowLayout {
                        id: observerRow
                        required property string xmlId
                        required property string name
                        required property string abbreviation
                        required property string label
                        Layout.fillWidth: true
                        spacing: Theme.s3
                        PIcon { name: "user"; size: Theme.iconSm; color: Theme.textMuted }
                        PLabel { Layout.fillWidth: true; text: observerRow.name || observerRow.abbreviation; elide: Text.ElideRight }
                        PLabel {
                            visible: observerRow.name !== "" && observerRow.abbreviation !== ""
                            kind: "num"
                            color: Theme.textMuted
                            text: observerRow.abbreviation
                        }
                        PIconButton {
                            objectName: "editObserver_" + observerRow.xmlId
                            iconName: "pencil"
                            tip: qsTr("Edit %1").arg(observerRow.label)
                            onClicked: observerDialog.show("edit", observerRow.xmlId, observerRow.name, observerRow.abbreviation)
                        }
                        PIconButton {
                            objectName: "deleteObserver_" + observerRow.xmlId
                            iconName: "trash-2"
                            tip: qsTr("Delete %1").arg(observerRow.label)
                            onClicked: deleteObserverDialog.ask(observerRow.xmlId, observerRow.name || observerRow.abbreviation)
                        }
                    }
                }
                RowLayout {
                    visible: settings.hasList
                    spacing: Theme.s3
                    PButton {
                        objectName: settings.observerCount === 0 ? "turnOnObservers" : "addObserver"
                        text: settings.observerCount === 0 ? qsTr("Turn on observers…") : qsTr("Add observer…")
                        iconName: "user-plus"
                        onClicked: observerDialog.show(settings.observerCount === 0 ? "on" : "add", "", "", "")
                    }
                    PButton {
                        objectName: "turnOffObservers"
                        visible: settings.observerCount > 0
                        text: qsTr("Turn off observers…")
                        variant: "ghost"
                        iconName: "user-x"
                        onClicked: turnOffDialog.open()
                    }
                }
            }
        }

        Card {
            Layout.fillWidth: true
            Layout.maximumWidth: Theme.grid(720)
            Layout.preferredHeight: laterBody.implicitHeight + 2 * Theme.cardPadV
            ColumnLayout {
                id: laterBody
                width: parent.width
                spacing: Theme.s2
                SectionHeader { Layout.fillWidth: true; text: qsTr("Coming later") }
                Repeater {
                    model: [qsTr("Name display and language"), qsTr("Countability rules"),
                            qsTr("Text size, units and backups")]
                    RowLayout {
                        required property string modelData
                        spacing: Theme.s2
                        PIcon { name: "check"; size: Theme.iconSm; color: Theme.textFaint }
                        PLabel { text: modelData; color: Theme.textMuted }
                    }
                }
            }
        }
        Item { Layout.fillHeight: true }
    }

    PDialog {
        id: deleteObserverDialog
        objectName: "deleteObserverDialog"
        property string xmlId: ""
        property string label: ""
        property int sightings: 0
        property int onlyTheirs: 0
        heading: qsTr("Delete %1?").arg(label)
        // As Scythebill's UserSetPanel.deleteUser: no question for an observer on no sightings
        function ask(xmlId, label) {
            const usage = settings.observerUsage(xmlId)
            deleteObserverDialog.xmlId = xmlId
            deleteObserverDialog.label = label
            sightings = usage.sightings
            onlyTheirs = usage.onlyTheirs
            if (sightings === 0) settings.deleteObserver(xmlId, false)
            else open()
        }
        function finish(drop) {
            if (settings.deleteObserver(xmlId, drop)) close()
        }
        onOpened: (onlyTheirs > 0 ? keepEmpty : confirmDeleteObserver).forceActiveFocus()
        PLabel {
            objectName: "deleteObserverText"
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            readonly property string onSightings: deleteObserverDialog.sightings === 1
                ? qsTr("1 sighting") : qsTr("%1 sightings").arg(deleteObserverDialog.sightings)
            text: deleteObserverDialog.onlyTheirs === 0
                ? qsTr("%1 is taken off %2, which keep any other observers. Ctrl+Z undoes this.")
                    .arg(deleteObserverDialog.label).arg(onSightings)
                : deleteObserverDialog.onlyTheirs === deleteObserverDialog.sightings
                ? qsTr("%1 is the only observer on %2. Drop them, or keep them without an observer? Ctrl+Z undoes this.")
                    .arg(deleteObserverDialog.label).arg(onSightings)
                : qsTr("%1 is on %2, and the only observer on %3 of them. Drop those, or keep them without an observer? Ctrl+Z undoes this.")
                    .arg(deleteObserverDialog.label).arg(onSightings).arg(deleteObserverDialog.onlyTheirs)
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: deleteObserverDialog.close() },
            PButton {
                id: keepEmpty
                objectName: "keepSightingsEmpty"
                visible: deleteObserverDialog.onlyTheirs > 0
                text: qsTr("Keep without observer")
                variant: "secondary"
                onClicked: deleteObserverDialog.finish(false)
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            },
            PButton {
                id: confirmDeleteObserver
                objectName: "confirmDeleteObserver"
                text: deleteObserverDialog.onlyTheirs === 0 ? qsTr("Delete")
                    : deleteObserverDialog.onlyTheirs === 1 ? qsTr("Drop 1 sighting")
                    : qsTr("Drop %1 sightings").arg(deleteObserverDialog.onlyTheirs)
                variant: "danger"
                onClicked: deleteObserverDialog.finish(deleteObserverDialog.onlyTheirs > 0)
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }

    PDialog {
        id: turnOffDialog
        objectName: "turnOffObserversDialog"
        heading: qsTr("Turn off observers?")
        onOpened: confirmTurnOff.forceActiveFocus()
        PLabel {
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: (settings.observerCount === 1
                    ? qsTr("The list's one observer is deleted.")
                    : qsTr("All %1 observers are deleted.").arg(settings.observerCount))
                + " " + qsTr("Your sightings stay, but who saw each one is forgotten. Ctrl+Z undoes this.")
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: turnOffDialog.close() },
            PButton {
                id: confirmTurnOff
                objectName: "confirmTurnOffObservers"
                text: qsTr("Turn off")
                variant: "danger"
                onClicked: if (settings.turnOffObservers()) turnOffDialog.close()
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }

    PDialog {
        id: observerDialog
        objectName: "observerDialog"
        property string mode: "add"        // "on" (the first observer), "add" or "edit"
        property string editing: ""        // the observer being edited
        property bool abbreviationTyped: false
        property bool filling: false
        heading: mode === "on" ? qsTr("Turn on observers")
               : mode === "add" ? qsTr("Add observer") : qsTr("Edit observer")
        readonly property string problem: settings.observerProblem(nameField.text, abbreviationField.text, editing)
        readonly property bool typed: nameField.text.trim() !== "" || abbreviationField.text !== ""
        function show(mode, xmlId, name, abbreviation) {
            observerDialog.mode = mode
            editing = xmlId
            filling = true
            nameField.text = name
            abbreviationField.text = abbreviation
            filling = false
            // As Scythebill's dialog: an abbreviation already there is kept as typed
            abbreviationTyped = abbreviation !== ""
            addToAll.checked = true
            open()
            nameField.forceActiveFocus()
            nameField.selectAll()
        }
        function accept() {
            if (problem !== "") return
            const name = nameField.text, abbreviation = abbreviationField.text
            const saved = mode === "on" ? settings.turnOnObservers(name, abbreviation, addToAll.visible && addToAll.checked)
                        : mode === "add" ? settings.addObserver(name, abbreviation)
                        : settings.editObserver(editing, name, abbreviation)
            if (saved) close()
        }
        ColumnLayout {
            width: parent.width
            spacing: Theme.s2
            PLabel {
                visible: observerDialog.mode === "on"
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.textMuted
                text: qsTr("Start with the first observer, usually you. You can add the others afterwards.")
            }
            PLabel { kind: "caption"; text: qsTr("Name") }
            PTextField {
                id: nameField
                objectName: "observerName"
                Layout.fillWidth: true
                placeholderText: qsTr("Observer name")
                onTextChanged: if (!observerDialog.filling && !observerDialog.abbreviationTyped)
                    abbreviationField.text = settings.suggestAbbreviation(text, observerDialog.editing)
                onAccepted: observerDialog.accept()
            }
            PLabel { kind: "caption"; text: qsTr("Abbreviation") }
            PTextField {
                id: abbreviationField
                objectName: "observerAbbreviation"
                Layout.preferredWidth: Theme.grid(160)
                num: true
                Accessible.name: qsTr("Abbreviation: suggested from the name until you type one")
                onTextEdited: observerDialog.abbreviationTyped = true
                onAccepted: observerDialog.accept()
            }
            PCheckBox {
                id: addToAll
                objectName: "addToAllSightings"
                visible: observerDialog.mode === "on" && settings.sightingCount > 0
                text: settings.sightingCount === 1 ? qsTr("Add them to the 1 sighting in this list")
                    : qsTr("Add them to all %1 sightings in this list").arg(settings.sightingCount)
            }
            RowLayout {
                visible: observerDialog.typed && observerDialog.problem !== ""
                Layout.fillWidth: true
                spacing: Theme.s2
                PIcon { name: "triangle-alert"; size: Theme.iconSm; color: Theme.warning }
                PLabel {
                    objectName: "observerProblem"
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: Theme.warning
                    text: observerDialog.problem
                }
            }
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: observerDialog.close() },
            PButton {
                objectName: "observerSave"
                variant: "primary"
                text: observerDialog.mode === "on" ? qsTr("Turn on")
                    : observerDialog.mode === "add" ? qsTr("Add") : qsTr("Save")
                enabled: observerDialog.problem === ""
                onClicked: observerDialog.accept()
            }
        ]
    }
}
