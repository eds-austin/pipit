// Download world taxonomies (Scythebill's DownloadTaxonomiesDialog): only when opened, Pipit
// asks releases.scythebill.com which versions are current, then offers each of Scythebill's
// world taxonomies (up to date ones can't be chosen). Up/Down choose, Space marks one,
// Enter downloads and adds the marked ones; one the list already has is replaced after its
// review, as from a file. Esc cancels (not while downloading).
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

PDialog {
    id: root
    objectName: "downloadTaxonomiesDialog"
    readonly property string stage: taxonomies.downloadStage
    readonly property var offers: taxonomies.downloadOffers
    readonly property int chosenCount: offers.filter(o => o.chosen).length
    property int current: 0
    heading: qsTr("Download world taxonomies")
    closePolicy: stage === "downloading" ? B.Popup.NoAutoClose : B.Popup.CloseOnEscape

    function sync() {
        if (stage !== "idle" && !opened) open()
        else if (stage === "idle" && visible) close()
        if (stage === "choosing") {
            current = Math.max(0, offers.findIndex(o => o.enabled))
            Qt.callLater(() => offerList.forceActiveFocus())
        } else if (stage === "done") {
            Qt.callLater(() => closeButton.forceActiveFocus())
        }
    }
    Connections {
        target: taxonomies
        function onDownloadChanged() { if (root.stage !== root.lastStage) { root.lastStage = root.stage; root.sync() } }
    }
    property string lastStage: "idle"
    onRejected: taxonomies.cancelDownload()

    ColumnLayout {
        width: parent.width
        spacing: Theme.s4

        PLabel {
            Layout.fillWidth: true
            visible: root.stage === "checking"
            text: qsTr("Checking for updates…")
            color: Theme.textMuted
        }

        PLabel {
            Layout.fillWidth: true
            visible: root.stage === "choosing"
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: taxonomies.downloadMessage
        }

        ListView {
            id: offerList
            objectName: "downloadOfferList"
            Layout.fillWidth: true
            Layout.preferredHeight: contentHeight
            visible: root.stage === "choosing"
            interactive: false
            model: root.offers
            currentIndex: root.current
            Keys.onUpPressed: root.current = Math.max(0, root.current - 1)
            Keys.onDownPressed: root.current = Math.min(root.offers.length - 1, root.current + 1)
            Keys.onSpacePressed: taxonomies.toggleDownload(root.current)
            Keys.onReturnPressed: if (root.chosenCount > 0) taxonomies.downloadChosen()
            Keys.onEnterPressed: if (root.chosenCount > 0) taxonomies.downloadChosen()
            delegate: Rectangle {
                id: row
                required property var modelData
                required property int index
                readonly property bool selected: index === root.current && offerList.activeFocus
                width: ListView.view.width
                height: Theme.grid(48)
                radius: Theme.radiusMd
                color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface2) : "transparent"
                Rectangle {
                    visible: row.selected
                    width: 2; height: parent.height - Theme.s2
                    anchors.verticalCenter: parent.verticalCenter
                    color: Theme.accent
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.s3
                    anchors.rightMargin: Theme.s3
                    spacing: Theme.s3
                    PIcon {
                        name: row.modelData.chosen ? "square-check" : "square"
                        size: Theme.iconSm
                        color: !row.modelData.enabled ? Theme.textFaint
                               : row.modelData.chosen ? Theme.accent : Theme.textMuted
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        PLabel {
                            Layout.fillWidth: true
                            text: row.modelData.name
                            color: row.modelData.enabled ? Theme.text : Theme.textFaint
                        }
                        PLabel {
                            Layout.fillWidth: true
                            visible: row.modelData.status !== ""
                            kind: "caption"
                            text: row.modelData.status
                        }
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: row.modelData.enabled
                    onClicked: { root.current = row.index; taxonomies.toggleDownload(row.index); offerList.forceActiveFocus() }
                }
            }
        }

        PLabel {
            Layout.fillWidth: true
            visible: root.stage === "choosing"
            kind: "caption"
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: qsTr("Space marks a taxonomy, Enter downloads the marked ones from releases.scythebill.com and adds them to this list.")
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: root.stage === "downloading"
            spacing: Theme.s2
            PLabel { objectName: "downloadStatus"; Layout.fillWidth: true; text: taxonomies.downloadStatus }
            PProgressBar { Layout.fillWidth: true; value: taxonomies.downloadProgress }
        }

        Repeater {
            model: root.stage === "done" ? taxonomies.downloadLines : []
            PLabel {
                required property var modelData
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                text: modelData
                color: modelData.startsWith("Could not") ? Theme.negative : Theme.text
            }
        }
    }

    footerItem: [
        PButton {
            visible: root.stage === "checking" || root.stage === "choosing"
            text: qsTr("Cancel")
            variant: "ghost"
            onClicked: root.reject()
        },
        PButton {
            objectName: "downloadChosenTaxonomies"
            visible: root.stage === "choosing" || root.stage === "checking"
            enabled: root.stage === "choosing" && root.chosenCount > 0
            text: qsTr("Download and install")
            variant: "primary"
            onClicked: taxonomies.downloadChosen()
        },
        PButton {
            id: closeButton
            objectName: "closeDownloadTaxonomies"
            visible: root.stage === "done"
            text: qsTr("Close")
            onClicked: root.reject()
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
        }
    ]
}
