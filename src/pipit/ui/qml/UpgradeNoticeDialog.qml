// After importing a list in an older taxonomy: what the upgrade did (Scythebill's
// TaxonomyUpgradeNotice) and, when checklists can settle some of the new sp., the offer to let
// them (one undo step). Either way, what's left goes to Resolve splits on the Taxonomies screen.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

PDialog {
    id: root
    objectName: "upgradeNotice"
    readonly property var n: upgrade.notice || ({})
    readonly property bool offer: n.checklists === true
    heading: qsTr("Upgraded to %1").arg(n.to || "")
    width: Math.min(Theme.grid(640), parent ? parent.width - 2 * Theme.s7 : Theme.grid(640))
    closePolicy: B.Popup.NoAutoClose
    visible: upgrade.noticeOpen
    // Later: the notice and its visibility change together, so `offer` may not be current yet.
    onOpened: Qt.callLater(() => (root.offer ? useButton : continueButton).forceActiveFocus())

    function finish(useChecklists) { upgrade.finishNotice(useChecklists) }

    ColumnLayout {
        width: parent.width
        spacing: Theme.s4

        PLabel {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: qsTr("This list was kept in %1, so Pipit brought it up to %2 as it imported it. Your Scythebill file hasn't changed.").arg(root.n.from || "").arg(root.n.to || "")
        }

        // Taxa to check by hand
        ColumnLayout {
            Layout.fillWidth: true
            visible: (root.n.warnings || []).length > 0
            spacing: Theme.s2
            RowLayout {
                spacing: Theme.s2
                PIcon { name: "triangle-alert"; size: Theme.iconSm; color: Theme.warning }
                PLabel { kind: "overline"; text: qsTr("Check these by hand") }
            }
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                color: Theme.textMuted
                text: qsTr("Some sightings couldn't be matched to the new taxonomy for certain. Look over your sightings of:")
            }
            NameList { names: root.n.warnings || [] }
        }

        // The new sp.
        ColumnLayout {
            Layout.fillWidth: true
            visible: (root.n.sps || []).length > 0
            spacing: Theme.s2
            PLabel { kind: "overline"; text: root.n.sightings === 1 ? qsTr("1 sighting is now a “sp.”") : qsTr("%1 sightings are now a “sp.”").arg(root.n.sightings || 0) }
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                color: Theme.textMuted
                text: qsTr("These species were split, and the new taxonomy can't tell which one you saw:")
            }
            NameList { names: root.n.sps || [] }
        }

        // The checklist offer
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border; visible: root.offer }
        ColumnLayout {
            Layout.fillWidth: true
            visible: root.offer
            spacing: Theme.s2
            PLabel { kind: "overline"; text: qsTr("Resolve with checklists?") }
            PLabel {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                text: qsTr("Where only some of a sp.'s species are on the checklist for the location, Pipit can choose for you. Of %1 sightings to resolve:").arg(root.n.considered || 0)
            }
            Flow {
                Layout.fillWidth: true
                spacing: Theme.s2
                StatusChip { kind: "positive"; visible: (root.n.resolved || 0) > 0; text: qsTr("%1 resolved").arg(root.n.resolved || 0) }
                StatusChip { kind: "info"; visible: (root.n.narrowed || 0) > 0; text: qsTr("%1 narrowed, still a sp.").arg(root.n.narrowed || 0) }
                StatusChip { kind: "neutral"; visible: (root.n.unchanged || 0) > 0; text: qsTr("%1 left as they are").arg(root.n.unchanged || 0) }
            }
            ListView {
                objectName: "upgradeBecomes"
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(count, 6) * Theme.grid(44)
                clip: true
                model: root.n.becomes || []
                boundsBehavior: Flickable.StopAtBounds
                B.ScrollBar.vertical: B.ScrollBar {}
                delegate: ColumnLayout {
                    required property var modelData
                    width: ListView.view.width
                    height: Theme.grid(44)
                    spacing: 0
                    PLabel { Layout.fillWidth: true; text: modelData.before; color: Theme.textMuted }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s1
                        PIcon { name: "chevron-right"; size: Theme.iconSm; color: Theme.accent }
                        PLabel { Layout.fillWidth: true; text: modelData.after }
                    }
                }
            }
        }

        PLabel {
            Layout.fillWidth: true
            visible: (root.n.sightings || 0) > 0
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            kind: "caption"
            text: qsTr("What's left waits in Resolve splits on the Taxonomies screen (Ctrl+8).")
        }
    }

    component NameList: ListView {
        property var names: []
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(count, 6) * Theme.rowHDense
        clip: true
        model: names
        boundsBehavior: Flickable.StopAtBounds
        B.ScrollBar.vertical: B.ScrollBar {}
        delegate: PLabel {
            required property var modelData
            width: ListView.view.width
            height: Theme.rowHDense
            verticalAlignment: Text.AlignVCenter
            text: modelData
        }
    }

    Shortcut {
        enabled: root.visible
        sequences: ["Return", "Enter"]
        onActivated: {
            const focused = continueButton.Window.activeFocusItem
            if (focused && focused.clicked && focused.visible && focused.enabled) focused.clicked()
            else root.finish(root.offer)
        }
    }

    footerItem: [
        PButton {
            id: continueButton
            objectName: "upgradeContinue"
            text: root.offer ? qsTr("Not now") : qsTr("Continue")
            variant: root.offer ? "ghost" : "primary"
            onClicked: root.finish(false)
        },
        PButton {
            id: useButton
            objectName: "upgradeUseChecklists"
            visible: root.offer
            text: qsTr("Resolve with checklists")
            variant: "primary"
            onClicked: root.finish(true)
        }
    ]
}
