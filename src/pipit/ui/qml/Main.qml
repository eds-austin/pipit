// Main window: sidebar, title strip, the current screen and a status line.
// Opens maximized; every screen and action is reachable from the keyboard.
// Styling comes only from the Pipit theme (design tokens).
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Dialogs
import QtQuick.Layouts
import Pipit

B.ApplicationWindow {
    id: win
    required property string appVersion
    required property bool maximized
    width: 1440
    height: 900
    minimumWidth: 1024
    minimumHeight: 640
    visible: true
    visibility: maximized ? Window.Maximized : Window.Windowed
    title: shell.screens[shell.currentIndex].title + " · Pipit"
    color: Theme.bg
    font.family: Theme.fontUi
    font.pixelSize: Theme.sizeBody

    // Opens the command palette or the shortcut list (also used by screenshots).
    function openOverlay(name, query) {
        if (name === "palette")
            palette.show(query)
        else if (name === "keys")
            keys.open()
    }

    // While a dialog is open the keys that lead to another screen are off: that screen would take
    // the focus, and the dialog would get no keys, not even Esc (#113, #114). The dialogs with
    // steps also have their own Alt+Left: with the window's on too, neither would act.
    Instantiator {
        model: shell.screens
        delegate: Shortcut {
            required property var modelData
            sequence: modelData.shortcut
            context: Qt.ApplicationShortcut
            enabled: app.hasPack && !Dialogs.anyOpen
            onActivated: shell.go(modelData.key)
        }
    }
    Shortcut { sequence: "Ctrl+N"; context: Qt.ApplicationShortcut; enabled: app.hasPack && !Dialogs.anyOpen; onActivated: shell.runCommand("app.new-entry") }
    Shortcut { sequence: "Ctrl+B"; context: Qt.ApplicationShortcut; enabled: app.hasPack; onActivated: shell.toggleSidebar() }
    Shortcut { sequence: "Ctrl+K"; context: Qt.ApplicationShortcut; enabled: app.hasPack && !Dialogs.anyOpen; onActivated: win.openOverlay("palette", "") }
    Shortcut { sequence: "F1"; context: Qt.ApplicationShortcut; enabled: app.hasPack; onActivated: win.openOverlay("keys", "") }
    Shortcut { sequence: "Alt+Left"; context: Qt.ApplicationShortcut; enabled: app.hasPack && !Dialogs.anyOpen; onActivated: shell.back() }
    Shortcut { sequence: "Ctrl+Q"; context: Qt.ApplicationShortcut; onActivated: Qt.quit() }
    Shortcut { sequence: "Ctrl+O"; context: Qt.ApplicationShortcut; enabled: app.hasPack; onActivated: openDialog.open() }
    // Undo/redo of saved changes. Text fields keep Ctrl+Z for their own typing.
    Shortcut { sequences: [StandardKey.Undo]; context: Qt.ApplicationShortcut; enabled: app.hasPack; onActivated: app.undo() }
    Shortcut { sequences: [StandardKey.Redo, "Ctrl+Shift+Z"]; context: Qt.ApplicationShortcut; enabled: app.hasPack; onActivated: app.redo() }

    FileDialog {
        id: openDialog
        title: qsTr("Open a Pipit list")
        nameFilters: [qsTr("Pipit lists (*.pipit)")]
        onAccepted: app.openList(selectedFile)
    }
    FileDialog {
        id: importDialog
        title: qsTr("Import a Scythebill list")
        nameFilters: [qsTr("Scythebill lists (*.bsxm)")]
        onAccepted: app.importScythebill(selectedFile)
    }
    FileDialog {
        id: ebirdFileDialog
        title: qsTr("Import sightings: an eBird download, Scythebill CSV or any spreadsheet")
        nameFilters: [qsTr("Spreadsheets and CSV files (*.csv *.xlsx *.xls *.zip)")]
        onAccepted: { imports.start(selectedFile); ebirdImport.show() }
    }

    Connections {
        target: shell
        function onActionRequested(key) {
            if (key === "app.keyboard")
                win.openOverlay("keys", "")
            else if (key === "app.undo")
                app.undo()
            else if (key === "app.redo")
                app.redo()
            else if (key === "app.clear-cut")
                cut.clear()
            else if (key === "app.paste" && shell.currentKey !== "species"
                     && shell.currentKey !== "locations" && shell.currentKey !== "trips")
                cut.notHere("paste")
            else if (key === "app.cut" && shell.currentKey !== "species"
                     && !(shell.currentKey === "special" && special.report === "status"))
                cut.notHere("cut")
            else if (key === "app.open-list")
                openDialog.open()
            else if (key === "app.import-scythebill")
                importDialog.open()
            else if (key === "app.import-ebird")
                ebirdFileDialog.open()
            else if (key === "app.quit")
                Qt.quit()
        }
    }

    // A sighting, visit or trip asked for from outside (#86) waits while something has the
    // keys, or the upgrade notice is about to
    Binding { target: requests; property: "dialogOpen"; value: Dialogs.anyOpen || palette.visible || upgrade.noticeOpen }

    // Without a data pack only the Pack screen is shown, and no screen is built (#87).
    Loader {
        anchors.fill: parent
        active: !app.hasPack
        sourceComponent: PackScreen {}
    }

    Loader {
        anchors.fill: parent
        active: app.hasPack
        sourceComponent: shellBody
    }

    Component {
        id: shellBody
        RowLayout {
            spacing: 0

            Sidebar { Layout.fillHeight: true }
            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                TitleStrip {
                    Layout.fillWidth: true
                    onPaletteRequested: win.openOverlay("palette", "")
                }
                StackLayout {
                    id: stack
                    objectName: "screenStack"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: shell.currentIndex
                    Repeater {
                        model: shell.screens
                        Loader {
                            required property var modelData
                            required property int index
                            // Screens load on first visit and stay loaded (keeps their state).
                            active: index === shell.currentIndex || status === Loader.Ready
                            source: "screens/" + modelData.key.charAt(0).toUpperCase()
                                    + modelData.key.slice(1) + "Screen.qml"
                        }
                    }
                }
                StatusBar { Layout.fillWidth: true; appVersion: win.appVersion }
            }
        }
    }

    ImportDialog { id: ebirdImport }
    UpgradeNoticeDialog {}
    Connections {
        target: upgrade
        function onShowResolve() { taxonomies.requestResolve(); shell.go("taxonomies") }
    }
    Connections {
        target: imports
        function onShowResolve() { taxonomies.requestResolve(); shell.go("taxonomies") }
    }
    // Every B.ToolTip.text in the app shows in one shared tooltip. The window doesn't take its
    // colours from the application's palette (theme.py), so they're set here (#149). Not in the
    // window's palette: its `dark`, the tooltip's border, also colours pressed scroll bars.
    Item {
        id: tips
        Component.onCompleted: {
            const colors = tips.B.ToolTip.toolTip.palette
            colors.toolTipBase = Theme.surface3
            colors.toolTipText = Theme.text
            colors.dark = Theme.borderStrong
        }
    }
    CommandPalette { id: palette }
    KeyOverlay { id: keys }
}
