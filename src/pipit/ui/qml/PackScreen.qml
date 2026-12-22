// The Pack screen (#87): with no data pack Pipit can use, the window shows only this. It
// says why the pack isn't shipped, where Pipit looked, and how to build one; Choose a pack
// file… copies one into the user's packs folder and Look again searches again.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Dialogs
import QtQuick.Layouts
import Pipit

Rectangle {
    id: root
    objectName: "packScreen"
    color: Theme.bg

    // Focus starts on the primary action; Return or Enter presses the focused button.
    function focusFirst() { chooseButton.forceActiveFocus() }
    Component.onCompleted: focusFirst()

    // The status bar isn't there without a pack, so the screen shows the app's messages.
    property string status: ""
    Connections {
        target: app
        function onMessage(text) { root.status = text }
    }

    FileDialog {
        id: packDialog
        title: qsTr("Choose a Pipit data pack")
        nameFilters: [qsTr("Pipit data packs (*.sqlite)"), qsTr("All files (*)")]
        onAccepted: app.choosePackFile(selectedFile)
    }

    B.ScrollView {
        id: scroller
        anchors.fill: parent
        contentWidth: availableWidth

        ColumnLayout {
            width: Math.min(scroller.availableWidth - 2 * Theme.windowPad, Theme.grid(640))
            x: (scroller.availableWidth - width) / 2
            spacing: Theme.sectionGap

            Item { Layout.preferredHeight: Theme.s8 }

            EmptyState {
                Layout.alignment: Qt.AlignHCenter
                iconName: "database"
                title: qsTr("Pipit needs its taxonomy data pack")
                text: qsTr("The data pack holds the eBird/Clements and AviList taxonomies, the regional checklists and the maps. The eBird/Clements terms don't allow it to be shipped with Pipit, so you build it once from a Scythebill checkout: a download of about 220 MB, then a few seconds to build.")
            }

            // Why the pack found or chosen can't be used, as text with an icon (not colour
            // alone). With none found at all, the folders below say it.
            Rectangle {
                objectName: "packProblem"
                visible: !app.packMissing && app.packProblem !== ""
                Layout.fillWidth: true
                Layout.topMargin: Theme.s3
                implicitHeight: problemRow.implicitHeight + 2 * Theme.cardPadV
                radius: Theme.radiusMd
                color: Qt.rgba(Theme.warning.r, Theme.warning.g, Theme.warning.b, Theme.softAlpha)
                border.color: Theme.border
                RowLayout {
                    id: problemRow
                    anchors.fill: parent
                    anchors.margins: Theme.cardPadV
                    anchors.leftMargin: Theme.cardPadH
                    anchors.rightMargin: Theme.cardPadH
                    spacing: Theme.s3
                    PIcon {
                        Layout.alignment: Qt.AlignTop
                        name: "triangle-alert"
                        size: Theme.iconMd
                        color: Theme.warning
                    }
                    PLabel {
                        Layout.fillWidth: true
                        text: app.packProblem
                        wrapMode: Text.Wrap
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                implicitHeight: folders.implicitHeight + 2 * padV
                ColumnLayout {
                    id: folders
                    anchors.left: parent.left
                    anchors.right: parent.right
                    spacing: Theme.s2
                    PLabel { kind: "overline"; text: qsTr("Where Pipit looked") }
                    Repeater {
                        model: app.packFolders
                        PLabel {
                            required property string modelData
                            Layout.fillWidth: true
                            font.family: Theme.fontNum
                            text: modelData
                            elide: Text.ElideMiddle
                        }
                    }
                    PLabel {
                        Layout.fillWidth: true
                        color: Theme.textMuted
                        wrapMode: Text.WordWrap
                        text: qsTr("A pack is a file named pipit-pack-<version>.sqlite. Pipit uses the newest one in these folders.")
                    }
                }
            }

            Card {
                Layout.fillWidth: true
                implicitHeight: build.implicitHeight + 2 * padV
                ColumnLayout {
                    id: build
                    anchors.left: parent.left
                    anchors.right: parent.right
                    spacing: Theme.s2
                    RowLayout {
                        Layout.fillWidth: true
                        PLabel { Layout.fillWidth: true; kind: "overline"; text: qsTr("Build one from Scythebill") }
                        PButton {
                            objectName: "copyCommands"
                            variant: "ghost"
                            compact: true
                            iconName: "copy"
                            text: qsTr("Copy")
                            onClicked: app.copyPackCommands()
                            Keys.onReturnPressed: clicked()
                            Keys.onEnterPressed: clicked()
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: commands.implicitHeight + 2 * Theme.s3
                        radius: Theme.radiusMd
                        color: Theme.surface2
                        border.color: Theme.border
                        TextEdit {
                            id: commands
                            anchors.fill: parent
                            anchors.margins: Theme.s3
                            readOnly: true
                            selectByMouse: true
                            wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
                            color: Theme.text
                            selectionColor: Theme.accent
                            selectedTextColor: Theme.textOnAccent
                            font.family: Theme.fontNum
                            font.pixelSize: Theme.sizeBody
                            text: app.packCommands
                        }
                    }
                    PLabel {
                        Layout.fillWidth: true
                        color: Theme.textMuted
                        wrapMode: Text.WordWrap
                        text: qsTr("Then press Look again. To use a pack built on another computer, choose its file: Pipit copies it into your packs folder, where Wingbeat finds it too.")
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: Theme.s2
                spacing: Theme.s2
                PLabel {
                    objectName: "packStatus"
                    Layout.fillWidth: true
                    color: Theme.textMuted
                    elide: Text.ElideRight
                    text: root.status
                }
                PButton {
                    objectName: "lookAgain"
                    iconName: "refresh-cw"
                    text: qsTr("Look again")
                    onClicked: app.lookForPack()
                    Keys.onReturnPressed: clicked()
                    Keys.onEnterPressed: clicked()
                }
                PButton {
                    id: chooseButton
                    objectName: "choosePack"
                    variant: "primary"
                    iconName: "folder-open"
                    text: qsTr("Choose a pack file…")
                    onClicked: packDialog.open()
                    Keys.onReturnPressed: clicked()
                    Keys.onEnterPressed: clicked()
                }
            }

            Item { Layout.preferredHeight: Theme.s8 }
        }
    }
}
