// The species info pop-up (Scythebill's SpeciesInfoPopover, as the lifers map's list shows
// it): the species' names, status, names in the other taxonomy, family, alternate names,
// eBird and Avibase links, range ("more" shows a long one in full), groups or subspecies,
// and taxonomy notes. It sits beside the list and follows the chosen species; the list keeps
// the keyboard (I shows or hides it, Esc hides it). Links open in the browser.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

B.Popup {
    id: root
    objectName: "speciesInfoPopup"
    property string html: ""
    signal toggleRange()
    signal copy()

    focus: false
    modal: false
    padding: 0
    closePolicy: B.Popup.NoAutoClose
    width: Theme.grid(380)
    background: Rectangle {
        color: Theme.surface2
        radius: Theme.radiusLg
        border.color: Theme.borderStrong
    }
    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.s4
            Layout.rightMargin: Theme.s2
            Layout.topMargin: Theme.s2
            spacing: Theme.s1
            PLabel { Layout.fillWidth: true; kind: "overline"; color: Theme.textMuted; text: qsTr("Species info") }
            PButton {
                objectName: "speciesInfoCopy"
                compact: true
                variant: "ghost"
                text: qsTr("Copy")
                onClicked: root.copy()
            }
            PIconButton {
                objectName: "speciesInfoClose"
                iconName: "x"
                tip: qsTr("Close (I or Esc)")
                implicitWidth: Theme.controlHCompact
                implicitHeight: Theme.controlHCompact
                onClicked: root.close()
            }
        }
        Flickable {
            id: flick
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(info.implicitHeight + Theme.s3 * 2, root.parent ? root.parent.height * 0.8 : Theme.grid(480))
            contentHeight: info.implicitHeight + Theme.s3 * 2
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            B.ScrollBar.vertical: B.ScrollBar {}
            Text {
                id: info
                objectName: "speciesInfoText"
                x: Theme.s4
                y: Theme.s2
                width: flick.width - Theme.s4 * 2
                textFormat: Text.RichText
                wrapMode: Text.Wrap
                color: Theme.text
                linkColor: Theme.accent
                font.family: Theme.fontUi
                font.pixelSize: Theme.sizeBody
                text: root.html
                onLinkActivated: link => {
                    if (link === "http://scythebill.range/") root.toggleRange()
                    else Qt.openUrlExternally(link)
                }
                HoverHandler { cursorShape: info.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
            }
        }
    }
}
