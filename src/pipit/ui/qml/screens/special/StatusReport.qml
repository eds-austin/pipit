// The checklist status report (Scythebill's reworked ChecklistStatusReportPanel): the
// locations whose checklist gives sightings the chosen status, as a tree (the locations above
// them greyed, there only to place them); the species with that status at the chosen one; and
// a species' sightings, each of which can be edited or deleted here. A sighting an edit fixes
// leaves the report; the same location and species stay chosen where they can.
// Keys (Special screen, F1):
//   Ctrl+R          into the location tree; Up/Down, PageUp/PageDown, Home/End choose
//                   (skipping the greyed locations); Enter or a double-click shows the
//                   location on Locations; Right goes on to its species
//   Right / Left    (species) on to the sightings, back to the locations
//   Enter           (sightings) edit the chosen one; Esc back
//   Ctrl+S          save the sighting's details; Ctrl+E edit its visit; Ctrl+Del delete it
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit
import "../species"

B.SplitView {
    id: root
    objectName: "statusReport"
    readonly property var status: special.status
    readonly property bool shown: special.report === "status"
    readonly property bool keysOn: shown && app.hasList && app.taxaReady

    orientation: Qt.Horizontal
    handle: Rectangle { implicitWidth: Theme.s3; color: "transparent" }

    function focusTree() { if (tree.count > 0) tree.forceActiveFocus() }
    function focusSpecies() { if (speciesList.count > 0) speciesList.forceActiveFocus() }
    function focusSightings() { if (sightingList.count > 0) sightingList.forceActiveFocus(); else root.focusSpecies() }
    function showOnLocations(row) {
        const id = root.status.locationId(row)
        if (id === "") return
        locations.showPlace(id)
        shell.go("locations")
    }
    function openVisit() {
        const s = root.status.sighting
        if (s.sightingId === undefined || !s.canOpenVisit) return
        if (entry.openVisit(s.locationXmlId, s.dateRaw, s.time)) shell.go("enter")
    }

    Shortcut { enabled: root.keysOn; sequence: "Ctrl+S"; onActivated: editor.save() }
    Shortcut { enabled: root.keysOn; sequence: "Ctrl+E"; onActivated: root.openVisit() }
    Shortcut {
        enabled: root.keysOn && root.status.sighting.sightingId !== undefined && !app.readOnly
                 && !deleteDialog.visible
        sequence: "Ctrl+Del"
        onActivated: deleteDialog.open()
    }

    // ------------------------------------------------------------ locations and species
    Card {
        B.SplitView.fillWidth: true
        B.SplitView.minimumWidth: Theme.grid(440)
        padV: 0
        padH: 0
        clip: true
        ColumnLayout {
            anchors.fill: parent
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.headerH
                Layout.leftMargin: Theme.s4
                Layout.rightMargin: Theme.s4
                spacing: Theme.s3
                Column {
                    Layout.fillWidth: true
                    PLabel { width: parent.width; kind: "title"; text: qsTr("Checklist status"); elide: Text.ElideRight }
                    PLabel {
                        objectName: "statusSummary"
                        width: parent.width
                        kind: "caption"
                        elide: Text.ElideRight
                        text: root.status.summary
                    }
                }
                PLabel { kind: "caption"; text: qsTr("Status") }
                PComboBox {
                    objectName: "statusChoice"
                    Layout.preferredWidth: Theme.grid(200)
                    implicitHeight: Theme.controlHCompact
                    model: root.status.choices.map(c => c[1])
                    currentIndex: root.status.choices.findIndex(c => c[0] === root.status.choice)
                    onActivated: i => root.status.setChoice(root.status.choices[i][0])
                }
            }
            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
            // What these sightings are, then what to do about them
            ColumnLayout {
                Layout.fillWidth: true
                Layout.margins: Theme.s4
                Layout.bottomMargin: Theme.s3
                visible: root.status.hasResults
                spacing: Theme.s1
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s2
                    PIcon {
                        Layout.alignment: Qt.AlignTop
                        visible: root.status.explanationIsWarning
                        name: "triangle-alert"
                        size: Theme.iconSm
                        color: Theme.warning
                    }
                    PLabel {
                        objectName: "statusExplanation"
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        elide: Text.ElideNone
                        kind: root.status.explanationIsWarning ? "strong" : "body"
                        text: root.status.explanation
                    }
                }
                PLabel {
                    objectName: "statusHowTo"
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                    color: Theme.textMuted
                    text: root.status.howTo
                }
            }
            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border; visible: root.status.hasResults }
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                EmptyState {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - Theme.s8, Theme.grid(420))
                    visible: !root.status.hasResults
                    iconName: "badge-check"
                    title: qsTr("Nothing to check")
                    text: root.status.summary
                }
                RowLayout {
                    anchors.fill: parent
                    visible: root.status.hasResults
                    spacing: 0

                    // The locations with problems, in a tree
                    ListView {
                        id: tree
                        objectName: "statusTree"
                        Layout.preferredWidth: Theme.grid(260)
                        Layout.fillHeight: true
                        Layout.topMargin: Theme.s2
                        clip: true
                        model: root.status.tree
                        currentIndex: root.status.treeIndex
                        highlightMoveDuration: 0
                        keyNavigationEnabled: false
                        boundsBehavior: Flickable.StopAtBounds
                        reuseItems: true
                        B.ScrollBar.vertical: B.ScrollBar {}
                        Accessible.name: qsTr("Locations")
                        onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                        readonly property int page: Math.max(1, Math.floor(height / Theme.rowH) - 1)
                        Keys.onPressed: event => {
                            switch (event.key) {
                            case Qt.Key_Down: root.status.stepLocation(1); break
                            case Qt.Key_Up: root.status.stepLocation(-1); break
                            case Qt.Key_PageDown: root.status.stepLocation(page); break
                            case Qt.Key_PageUp: root.status.stepLocation(-page); break
                            case Qt.Key_Home: root.status.stepLocation(-count); break
                            case Qt.Key_End: root.status.stepLocation(count); break
                            case Qt.Key_Return:
                            case Qt.Key_Enter: root.showOnLocations(currentIndex); break
                            case Qt.Key_Right:
                            case Qt.Key_Tab: root.focusSpecies(); break
                            default: return
                            }
                            event.accepted = true
                        }
                        delegate: Rectangle {
                            id: place
                            required property int index
                            required property string name
                            required property int depth
                            required property bool problem
                            required property int species
                            required property bool custom
                            readonly property bool selected: index === tree.currentIndex
                            width: ListView.view.width
                            height: Theme.rowH
                            color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                 : placeHover.hovered && problem ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                            Rectangle { visible: place.selected; width: 2; height: parent.height; color: tree.activeFocus ? Theme.accent : Theme.borderStrong }
                            HoverHandler { id: placeHover; enabled: place.problem }
                            TapHandler {
                                enabled: place.problem
                                onTapped: { root.status.chooseRow(place.index); tree.forceActiveFocus() }
                                onDoubleTapped: { root.status.chooseRow(place.index); root.showOnLocations(place.index) }
                            }
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: Theme.s3 + place.depth * Theme.s4
                                anchors.rightMargin: Theme.s3
                                spacing: Theme.s2
                                PLabel {
                                    Layout.fillWidth: true
                                    text: place.name
                                    elide: Text.ElideRight
                                    color: place.problem ? Theme.text : Theme.textFaint
                                }
                                Badge { visible: place.custom; text: qsTr("Yours"); tone: Theme.info }
                                PLabel { visible: place.problem; kind: "num"; text: String(place.species); color: Theme.textMuted }
                            }
                        }
                    }
                    Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }

                    // The chosen location's species
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 0
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s4
                            Layout.topMargin: Theme.s3
                            Layout.bottomMargin: Theme.s2
                            spacing: Theme.s2
                            PIcon { name: "map-pin"; size: Theme.iconSm; color: Theme.textMuted }
                            PLabel {
                                objectName: "statusLocation"
                                Layout.fillWidth: true
                                kind: "strong"
                                text: root.status.locationName
                                elide: Text.ElideRight
                            }
                            Badge { visible: root.status.locationCustom; text: qsTr("Your checklist"); tone: Theme.info }
                        }
                        ListView {
                            id: speciesList
                            objectName: "statusSpecies"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: root.status.species
                            currentIndex: root.status.speciesIndex
                            highlightMoveDuration: 0
                            keyNavigationEnabled: false
                            boundsBehavior: Flickable.StopAtBounds
                            reuseItems: true
                            B.ScrollBar.vertical: B.ScrollBar {}
                            Accessible.name: qsTr("Species")
                            onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                            readonly property int page: Math.max(1, Math.floor(height / (Theme.rowH + Theme.s4)) - 1)
                            Keys.onPressed: event => {
                                const index = currentIndex
                                switch (event.key) {
                                case Qt.Key_Down: root.status.selectSpecies(index + 1); break
                                case Qt.Key_Up: root.status.selectSpecies(index - 1); break
                                case Qt.Key_PageDown: root.status.selectSpecies(index + page); break
                                case Qt.Key_PageUp: root.status.selectSpecies(index - page); break
                                case Qt.Key_Home: root.status.selectSpecies(0); break
                                case Qt.Key_End: root.status.selectSpecies(count - 1); break
                                case Qt.Key_Right:
                                case Qt.Key_Tab:
                                case Qt.Key_Return:
                                case Qt.Key_Enter: root.focusSightings(); break
                                case Qt.Key_Left:
                                case Qt.Key_Backtab:
                                case Qt.Key_Escape: root.focusTree(); break
                                default: return
                                }
                                event.accepted = true
                            }
                            delegate: Rectangle {
                                id: speciesRow
                                required property int index
                                required property string name
                                required property string scientific
                                required property string range
                                required property int sightings
                                readonly property bool selected: index === speciesList.currentIndex
                                width: ListView.view.width
                                height: range !== "" ? Theme.rowH + Theme.s4 : Theme.rowH
                                color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                     : speciesHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                                Rectangle { visible: speciesRow.selected; width: 2; height: parent.height; color: speciesList.activeFocus ? Theme.accent : Theme.borderStrong }
                                HoverHandler { id: speciesHover }
                                TapHandler {
                                    onTapped: { root.status.selectSpecies(speciesRow.index); speciesList.forceActiveFocus() }
                                    onDoubleTapped: { root.status.selectSpecies(speciesRow.index); root.focusSightings() }
                                }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.s4
                                    anchors.rightMargin: Theme.s4
                                    spacing: Theme.s3
                                    Column {
                                        Layout.fillWidth: true
                                        Layout.alignment: Qt.AlignVCenter
                                        spacing: 0
                                        Row {
                                            width: parent.width
                                            spacing: Theme.s2
                                            PLabel { id: common; text: speciesRow.name }
                                            PLabel {
                                                width: Math.max(0, parent.width - common.width - Theme.s2)
                                                text: speciesRow.scientific
                                                color: Theme.textFaint
                                                font.italic: true
                                                elide: Text.ElideRight
                                            }
                                        }
                                        PLabel {
                                            visible: speciesRow.range !== ""
                                            width: parent.width
                                            kind: "caption"
                                            elide: Text.ElideRight
                                            text: qsTr("Expected range: %1").arg(speciesRow.range)
                                        }
                                    }
                                    PLabel {
                                        kind: "num"
                                        color: Theme.textMuted
                                        text: String(speciesRow.sightings)
                                        Accessible.name: speciesRow.sightings === 1 ? qsTr("1 sighting") : qsTr("%1 sightings").arg(speciesRow.sightings)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ the sightings
    Card {
        B.SplitView.preferredWidth: Theme.grid(340)
        B.SplitView.minimumWidth: Theme.grid(300)
        visible: root.status.hasResults
        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.s2
            PLabel {
                Layout.fillWidth: true
                kind: "overline"
                text: qsTr("Sightings")
            }
            SightingList {
                id: sightingList
                objectName: "statusSightings"
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight, Theme.grid(220))
                Layout.minimumHeight: Theme.grid(52)
                source: root.status
                onBack: root.focusSpecies()
                onEdit: editor.focusEditor()
            }
            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
            SightingEditor {
                id: editor
                objectName: "statusEditor"
                Layout.fillWidth: true
                Layout.fillHeight: true
                source: root.status
                onBack: root.focusSightings()
                onOpenVisit: root.openVisit()
                onDeleteRequested: deleteDialog.open()
            }
        }
    }

    PDialog {
        id: deleteDialog
        objectName: "statusDeleteDialog"
        heading: qsTr("Delete this sighting?")
        onOpened: confirmDelete.forceActiveFocus()
        onClosed: root.focusSightings()
        PLabel {
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: root.status.sighting.sightingId !== undefined
                  ? qsTr("%1 on %2 at %3. Ctrl+Z undoes this.").arg(root.status.speciesName)
                        .arg(root.status.sighting.date).arg(root.status.sighting.place)
                  : ""
        }
        footerItem: [
            PButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: deleteDialog.close() },
            PButton {
                id: confirmDelete
                objectName: "statusConfirmDelete"
                text: qsTr("Delete")
                variant: "danger"
                onClicked: { root.status.deleteSighting(root.status.sighting.sightingId); deleteDialog.close() }
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
            }
        ]
    }
}
