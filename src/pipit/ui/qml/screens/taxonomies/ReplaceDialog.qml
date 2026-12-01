// Replacing one of the list's own taxonomies with a newer version: the sightings are mapped by
// name into it. For each taxon whose sightings couldn't be, a species of the new version is
// asked for (or they're left out, Ctrl+L); then a review, and Replace (after a snapshot, one
// undo step). Closing at any point changes nothing.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

PDialog {
    id: root
    objectName: "replaceTaxonomyDialog"
    readonly property string stage: taxonomies.replaceStage
    readonly property var r: taxonomies.replacement || ({})
    heading: qsTr("Replace %1").arg(r.from || "")
    width: Math.min(Theme.grid(640), parent ? parent.width - 2 * Theme.s7 : Theme.grid(640))

    function sync() {
        if (stage !== "idle" && !opened) open()
        else if (stage === "idle" && visible) close()
        Qt.callLater(focusPage)
    }
    function focusPage() {
        if (stage === "names") nameField.forceActiveFocus()
        else if (stage === "review") replaceButton.forceActiveFocus()
    }
    Connections { target: taxonomies; function onReplaceChanged() { root.sync() } }
    onRejected: taxonomies.cancelReplace()

    ColumnLayout {
        width: parent.width
        spacing: Theme.s4

        PLabel {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: qsTr("%1 replaces %2. Your sightings are matched to it by name: %3 of %4 found their species.")
                  .arg(root.r.to || "").arg(root.r.from || "").arg(root.r.mapped || 0).arg(root.r.sightings || 0)
        }

        // One taxon that couldn't be matched
        ColumnLayout {
            Layout.fillWidth: true
            visible: root.stage === "names"
            spacing: Theme.s2
            PLabel { kind: "overline"; text: qsTr("Not in the new version (%1 of %2)").arg((root.r.index || 0) + 1).arg(root.r.taxa || 0) }
            PLabel { text: root.r.common || ""; font.weight: Font.DemiBold }
            PLabel { text: root.r.scientific || ""; font.italic: true; color: Theme.textMuted }
            Repeater {
                model: (root.r.where || []).slice(0, 4)
                PLabel { required property var modelData; kind: "caption"; text: modelData }
            }
            PLabel {
                visible: (root.r.where || []).length > 4
                kind: "caption"
                text: qsTr("and %1 more").arg((root.r.where || []).length - 4)
            }
            SuggestField {
                id: nameField
                objectName: "replaceNameField"
                Layout.fillWidth: true
                placeholderText: qsTr("Which species is it now? Type part of a name, Enter picks it")
                suggestions: taxonomies.matches
                primaryRole: "name"
                secondaryRole: "scientific"
                onQueryEdited: q => taxonomies.searchNew(q)
                onChosen: index => { taxonomies.pickMatch(index); text = "" }
                onEscaped: if (text === "") root.reject()
            }
            PLabel {
                kind: "caption"
                text: qsTr("Leave them out (Ctrl+L) to delete these sightings with the old version.")
            }
        }

        // Review
        ColumnLayout {
            Layout.fillWidth: true
            visible: root.stage === "review"
            spacing: Theme.s2
            Flow {
                Layout.fillWidth: true
                spacing: Theme.s2
                StatusChip { kind: "positive"; text: qsTr("%1 matched").arg(root.r.mapped || 0) }
                StatusChip { kind: "info"; visible: (root.r.chosen || 0) > 0; text: qsTr("%1 given a species").arg(root.r.chosen || 0) }
                StatusChip { kind: "warning"; visible: (root.r.leftOut || 0) > 0; text: qsTr("%1 left out").arg(root.r.leftOut || 0) }
            }
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                color: Theme.textMuted
                text: qsTr("A backup is made first, and Ctrl+Z undoes the replacement.")
            }
        }
    }

    Shortcut { enabled: root.visible && root.stage === "names"; sequence: "Ctrl+L"; onActivated: taxonomies.leaveOut() }
    Shortcut { enabled: root.visible && root.stage !== "idle"; sequence: "Alt+Left"; onActivated: taxonomies.previousName() }
    Shortcut {
        enabled: root.visible && root.stage === "review"
        sequences: ["Return", "Enter"]
        onActivated: taxonomies.confirmReplace()
    }

    footerItem: [
        PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: root.reject() },
        PButton {
            visible: root.stage === "review" && (root.r.taxa || 0) > 0
            text: qsTr("Back")
            variant: "ghost"
            onClicked: taxonomies.previousName()
        },
        PButton {
            objectName: "replaceLeaveOut"
            visible: root.stage === "names"
            text: qsTr("Leave out")
            variant: "secondary"
            onClicked: taxonomies.leaveOut()
        },
        PButton {
            id: replaceButton
            objectName: "confirmReplaceTaxonomy"
            visible: root.stage === "review"
            text: qsTr("Replace")
            variant: "primary"
            onClicked: taxonomies.confirmReplace()
        }
    ]
}
