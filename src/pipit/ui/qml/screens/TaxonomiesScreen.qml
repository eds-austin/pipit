// Taxonomies (Scythebill's Manage taxonomies, and its choice of the current taxonomy): the
// two bird taxonomies and the list's own (mammals, say). The one chosen is what Species and
// Locations browse; AviList or eBird/Clements is also how birds show everywhere else.
// Resolve splits, after a taxonomy upgrade, is a view here. Keyboard map (also in F1):
//   Up/Down         choose a taxonomy
//   Enter           browse it
//   Delete          delete one of the list's own taxonomies, with its sightings (Ctrl+Z undoes)
//   Ctrl+I          add a taxonomy from a .btxm or .csv file (or replace one with its newer
//                   version)
//   Ctrl+S          save the chosen list taxonomy as a .btxm file
//   Ctrl+Shift+S    save it as a CSV file, to edit in a spreadsheet
//   Ctrl+D          download world taxonomies from releases.scythebill.com (only when asked)
//   Ctrl+R          Resolve splits, when an upgrade left any
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Dialogs
import QtQuick.Layouts
import Pipit
import "taxonomies"

Item {
    id: root
    objectName: "taxonomiesScreen"
    readonly property bool shown: shell.currentKey === "taxonomies"
    readonly property bool working: app.hasList
    readonly property bool canResolve: app.hasList && app.taxaReady && upgrade.hasPending
    property string view: "overview"  // or "resolve"
    property int index: Math.max(0, taxonomies.keys.indexOf(taxonomies.current))
    readonly property var chosen: taxonomies.describe(taxonomies.keys[index] || "")

    function showOverview() { view = "overview"; Qt.callLater(() => list.forceActiveFocus()) }
    function showResolve() { if (canResolve) { view = "resolve"; resolve.start() } }
    function choose(i) { index = Math.max(0, Math.min(taxonomies.keys.length - 1, i)) }
    onShownChanged: {
        if (!shown) return
        if (taxonomies.takeResolveRequest() && canResolve) showResolve()
        else if (view === "overview") Qt.callLater(() => list.forceActiveFocus())
    }
    onCanResolveChanged: if (!canResolve && view === "resolve") showOverview()
    Connections {
        target: taxonomies
        function onChanged() { root.index = Math.max(0, Math.min(root.index, taxonomies.keys.length - 1)) }
    }

    Shortcut { enabled: root.shown && root.view === "overview" && root.canResolve; sequence: "Ctrl+R"; onActivated: root.showResolve() }
    Shortcut { enabled: root.shown && root.working && !app.readOnly; sequence: "Ctrl+I"; onActivated: importDialog.open() }
    Shortcut { enabled: root.shown && root.chosen.kind === "list"; sequence: "Ctrl+S"; onActivated: root.saveAs(exportDialog, ".btxm") }
    Shortcut { enabled: root.shown && root.chosen.kind === "list"; sequence: "Ctrl+Shift+S"; onActivated: root.saveAs(csvExportDialog, ".csv") }
    Shortcut { enabled: root.shown && root.working && !app.readOnly && !downloadDialog.visible; sequence: "Ctrl+D"; onActivated: taxonomies.startDownload() }

    // Scythebill's suggestion: the taxonomy's ID.
    function saveAs(dialog, suffix) {
        dialog.selectedFile = dialog.currentFolder + "/" + root.chosen.key + suffix
        dialog.open()
    }

    FileDialog {
        id: importDialog
        title: qsTr("Add a taxonomy")
        nameFilters: [qsTr("Taxonomies (*.btxm *.csv)"), qsTr("Scythebill taxonomies (*.btxm)"),
                      qsTr("CSV files (*.csv)")]
        onAccepted: taxonomies.importTaxonomy(selectedFile)
    }
    FileDialog {
        id: exportDialog
        title: qsTr("Save %1").arg(root.chosen.name || "")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "btxm"
        nameFilters: [qsTr("Scythebill taxonomies (*.btxm)")]
        onAccepted: taxonomies.exportTaxonomy(root.chosen.key, selectedFile)
    }
    FileDialog {
        id: csvExportDialog
        title: qsTr("Save %1 as CSV").arg(root.chosen.name || "")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "csv"
        nameFilters: [qsTr("CSV files (*.csv)")]
        onAccepted: taxonomies.exportTaxonomyCsv(root.chosen.key, selectedFile)
    }
    ReplaceDialog { id: replaceDialog; onClosed: list.forceActiveFocus() }
    DownloadDialog { id: downloadDialog; onClosed: if (!replaceDialog.visible) list.forceActiveFocus() }

    EmptyState {
        anchors.centerIn: parent
        visible: !root.working
        iconName: "list-tree"
        title: qsTr("Open or import a list")
        text: qsTr("Ctrl+O opens a Pipit list. “Import Scythebill list” in Ctrl+K brings in a .bsxm file.")
    }

    ResolveSplits {
        id: resolve
        anchors.fill: parent
        visible: root.working && root.view === "resolve"
        onBack: root.showOverview()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.windowPad
        spacing: Theme.sectionGap
        visible: root.working && root.view === "overview"

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            Item { Layout.fillWidth: true }
            PButton {
                objectName: "exportTaxonomy"
                visible: root.chosen.kind === "list"
                text: qsTr("Save as .btxm…")
                variant: "secondary"
                onClicked: root.saveAs(exportDialog, ".btxm")
            }
            KeyHint { keys: "Ctrl+S"; visible: root.chosen.kind === "list" }
            PButton {
                objectName: "exportTaxonomyCsv"
                visible: root.chosen.kind === "list"
                text: qsTr("Save as CSV…")
                variant: "secondary"
                onClicked: root.saveAs(csvExportDialog, ".csv")
            }
            KeyHint { keys: "Ctrl+Shift+S"; visible: root.chosen.kind === "list" }
            PButton {
                objectName: "downloadTaxonomies"
                text: qsTr("Download world taxonomies…")
                iconName: "download"
                variant: "secondary"
                enabled: !app.readOnly
                onClicked: taxonomies.startDownload()
            }
            KeyHint { keys: "Ctrl+D" }
            PButton {
                objectName: "importTaxonomy"
                text: qsTr("Add a taxonomy…")
                variant: "secondary"
                enabled: !app.readOnly
                onClicked: importDialog.open()
            }
            KeyHint { keys: "Ctrl+I" }
        }

        PLabel {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            color: Theme.textMuted
            text: qsTr("Enter sightings, Species, Locations, Reports and Special reports work in the taxonomy you choose here. That can be one of your list's own taxonomies, such as mammals; Home and Trips always show the birds, in AviList or eBird/Clements.")
        }

        // After an upgrade
        Card {
            Layout.fillWidth: true
            visible: root.canResolve
            RowLayout {
                anchors.fill: parent
                spacing: Theme.s3
                PIcon { name: "split"; size: Theme.iconMd; color: Theme.info }
                PLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                    text: upgrade.pendingSightings === 1
                          ? qsTr("1 sighting became a “sp.” in the taxonomy upgrade.")
                          : qsTr("%1 sightings became a “sp.” in the taxonomy upgrade.").arg(upgrade.pendingSightings)
                }
                KeyHint { keys: "Ctrl+R" }
                PButton {
                    objectName: "openResolveSplits"
                    text: qsTr("Resolve splits")
                    variant: "primary"
                    onClicked: root.showResolve()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            Layout.fillHeight: true
            padV: Theme.s2
            padH: 0
            ListView {
                id: list
                objectName: "taxonomyList"
                anchors.fill: parent
                clip: true
                model: taxonomies.rows
                currentIndex: root.index
                keyNavigationEnabled: false
                boundsBehavior: Flickable.StopAtBounds
                B.ScrollBar.vertical: B.ScrollBar {}
                Accessible.name: qsTr("Taxonomies")
                section.property: "kind"
                section.delegate: Item {
                    required property string section
                    width: ListView.view.width
                    height: Theme.grid(40)
                    PLabel {
                        anchors.left: parent.left
                        anchors.leftMargin: Theme.s4
                        anchors.bottom: parent.bottom
                        anchors.bottomMargin: Theme.s2
                        kind: "overline"
                        text: section === "birds" ? qsTr("Birds") : qsTr("In this list")
                    }
                }
                footer: Item {
                    width: ListView.view.width
                    height: taxonomies.kinds.indexOf("list") < 0 ? Theme.grid(96) : 0
                    visible: height > 0
                    PLabel {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.margins: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        wrapMode: Text.WordWrap
                        elide: Text.ElideNone
                        color: Theme.textMuted
                        text: qsTr("This list has no other taxonomies. Add one from a .btxm file (Ctrl+I), such as the mammal taxonomies Scythebill offers.")
                    }
                }
                Keys.onPressed: event => {
                    switch (event.key) {
                    case Qt.Key_Up: root.choose(root.index - 1); break
                    case Qt.Key_Down: root.choose(root.index + 1); break
                    case Qt.Key_Home: root.choose(0); break
                    case Qt.Key_End: root.choose(count - 1); break
                    case Qt.Key_Return:
                    case Qt.Key_Enter: taxonomies.browse(taxonomies.keys[root.index]); break
                    case Qt.Key_Delete:
                        if (root.chosen.kind === "list" && !app.readOnly) deleteDialog.open()
                        break
                    default: return
                    }
                    event.accepted = true
                }
                delegate: Rectangle {
                    id: row
                    required property int index
                    required property string key
                    required property string kind
                    required property string name
                    required property string detail
                    required property int species
                    required property int sightings
                    required property string credits
                    required property bool current
                    readonly property bool selected: index === root.index
                    width: ListView.view.width
                    height: Theme.grid(68)
                    color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                         : hover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface)
                         : "transparent"
                    Rectangle {
                        visible: row.selected
                        width: 2
                        height: parent.height
                        color: list.activeFocus ? Theme.accent : Theme.borderStrong
                    }
                    HoverHandler { id: hover }
                    TapHandler {
                        onTapped: { root.index = row.index; list.forceActiveFocus() }
                        onDoubleTapped: taxonomies.browse(row.key)
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s4
                        anchors.rightMargin: Theme.s4
                        spacing: Theme.s3
                        PIcon {
                            name: row.kind === "birds" ? "bird" : "paw-print"
                            size: Theme.iconMd
                            color: row.current ? Theme.accent : Theme.textMuted
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0
                            spacing: 0
                            RowLayout {
                                spacing: Theme.s2
                                PLabel { text: row.name; font.weight: Font.DemiBold }
                                StatusChip { visible: row.current; kind: "info"; text: qsTr("Browsing") }
                            }
                            PLabel {
                                Layout.fillWidth: true
                                kind: "caption"
                                text: row.kind === "birds" ? row.detail
                                      : [qsTr("%1 species").arg(row.species),
                                         row.sightings === 1 ? qsTr("1 sighting") : qsTr("%1 sightings").arg(row.sightings),
                                         row.credits, row.detail].filter(part => part !== "").join(" · ")
                            }
                        }
                        PButton {
                            visible: !row.current
                            text: qsTr("Browse")
                            variant: "secondary"
                            onClicked: taxonomies.browse(row.key)
                        }
                        PIconButton {
                            visible: row.kind === "list"
                            enabled: !app.readOnly
                            iconName: "trash-2"
                            tip: qsTr("Delete this taxonomy and its sightings (Delete)")
                            onClicked: { root.index = row.index; deleteDialog.open() }
                        }
                    }
                }
            }
        }
    }

    PDialog {
        id: deleteDialog
        objectName: "deleteTaxonomyDialog"
        heading: qsTr("Delete %1?").arg(root.chosen.name || "")
        onOpened: confirmDelete.forceActiveFocus()
        onClosed: list.forceActiveFocus()
        PLabel {
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: root.chosen.sightings === 1
                  ? qsTr("The taxonomy and its 1 sighting leave the list. Ctrl+Z undoes this.")
                  : qsTr("The taxonomy and its %1 sightings leave the list. Ctrl+Z undoes this.").arg(root.chosen.sightings || 0)
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: deleteDialog.close() },
            PButton {
                id: confirmDelete
                objectName: "confirmDeleteTaxonomy"
                text: qsTr("Delete")
                variant: "danger"
                onClicked: { taxonomies.deleteTaxonomy(root.chosen.key); deleteDialog.close() }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }
}
