// The checklist status report (Scythebill's reworked ChecklistStatusReportPanel): the
// locations whose checklist gives sightings the chosen status, as a tree (the locations above
// them greyed, there only to place them); the species with that status at the chosen one; and
// a species' sightings, each of which can be edited or deleted here. Below them, the species'
// information as it stands at the location and, when the status suggests a mistake, its
// possible alternatives: a name shows that species' information to compare (Reset goes
// back), Change re-identifies the sightings as it (all the species' sightings there, or only
// the chosen one when the sightings were last focused). Under the sightings, the range map of
// the species shown, the location outlined (RangeMap.qml); in a short window the sighting's
// details and the map scroll together, and in a narrow one the whole report scrolls sideways
// (SidewaysScroll.qml). A sighting that's fixed stays,
// marked Resolved, as do a species with none left and the location once its last one is
// fixed, until another location is chosen; a deleted one leaves.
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

    // The narrowest the panes go; in less, the screen scrolls the report sideways
    readonly property real neededWidth: browserPane.B.SplitView.minimumWidth
                                        + (sightingsPane.visible ? Theme.s3 + sightingsPane.B.SplitView.minimumWidth : 0)
    signal reveal(Item item)  // the keys moved the focus to it: scroll it into view

    function focusList(list) { list.forceActiveFocus(); root.reveal(list) }
    function focusTree() { if (tree.count > 0) root.focusList(tree) }
    function focusSpecies() { if (speciesList.count > 0) root.focusList(speciesList) }
    function focusSightings() { if (sightingList.count > 0) root.focusList(sightingList); else root.focusSpecies() }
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
    Connections {
        target: shell
        enabled: root.keysOn
        function onActionRequested(key) { if (key === "app.cut") root.status.cutSighting() }
    }
    Shortcut { enabled: root.keysOn; sequence: "Ctrl+E"; onActivated: root.openVisit() }
    Shortcut {
        enabled: root.keysOn && root.status.sighting.sightingId !== undefined && !app.readOnly
                 && !deleteDialog.visible
        sequence: "Ctrl+Del"
        onActivated: deleteDialog.open()
    }

    // ------------------------------------------------------------ locations and species
    Card {
        id: browserPane
        readonly property bool sidewaysPane: true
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
                    visible: !root.status.hasTree
                    iconName: "badge-check"
                    title: qsTr("Nothing to check")
                    text: root.status.summary
                }
                ColumnLayout {
                    anchors.fill: parent
                    visible: root.status.hasTree
                    spacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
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
                        onActiveFocusChanged: if (activeFocus) root.status.setChangeOne(false)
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
                            required property bool resolved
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
                                    color: place.problem || place.resolved ? Theme.text : Theme.textFaint
                                }
                                Badge { visible: place.custom; text: qsTr("Yours"); tone: Theme.info }
                                PLabel { visible: place.problem; kind: "num"; text: String(place.species); color: Theme.textMuted }
                                Badge { visible: place.resolved; text: qsTr("Resolved"); iconName: "check"; tone: Theme.positive }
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
                            Badge {
                                objectName: "statusLocationResolved"
                                visible: root.status.locationResolved
                                text: qsTr("Resolved")
                                iconName: "check"
                                tone: Theme.positive
                            }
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
                            onActiveFocusChanged: if (activeFocus) root.status.setChangeOne(false)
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
                                required property bool resolved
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
                                        visible: !speciesRow.resolved
                                        kind: "num"
                                        color: Theme.textMuted
                                        text: String(speciesRow.sightings)
                                        Accessible.name: speciesRow.sightings === 1 ? qsTr("1 sighting with a problem") : qsTr("%1 sightings with problems").arg(speciesRow.sightings)
                                    }
                                    Badge { visible: speciesRow.resolved; text: qsTr("Resolved"); iconName: "check"; tone: Theme.positive }
                                }
                            }
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }

                // The species' information there, and its possible alternatives
                RowLayout {
                    objectName: "statusInfoStrip"
                    Layout.fillWidth: true
                    Layout.fillHeight: false
                    Layout.preferredHeight: Theme.grid(240)
                    spacing: 0
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 0
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s2
                            Layout.topMargin: Theme.s2
                            spacing: Theme.s2
                            PLabel {
                                Layout.fillWidth: true
                                kind: "overline"
                                color: Theme.textMuted
                                text: qsTr("Species info")
                            }
                            PButton {
                                objectName: "statusInfoCopy"
                                compact: true
                                variant: "ghost"
                                text: qsTr("Copy")
                                enabled: root.status.info !== ""
                                onClicked: root.status.copyInfo()
                            }
                        }
                        PLabel {
                            objectName: "statusInfoName"
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s4
                            Layout.bottomMargin: Theme.s2
                            visible: root.status.previewIndex >= 0
                            kind: "caption"
                            wrapMode: Text.WordWrap
                            text: visible ? qsTr("Showing %1 in place of %2").arg(root.status.infoName).arg(root.status.speciesName) : ""
                        }
                        Flickable {
                            id: infoFlick
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            contentHeight: info.implicitHeight + Theme.s3
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            B.ScrollBar.vertical: B.ScrollBar {}
                            Text {
                                id: info
                                objectName: "statusInfo"
                                x: Theme.s4
                                width: infoFlick.width - Theme.s4 * 2
                                textFormat: Text.RichText
                                wrapMode: Text.Wrap
                                color: Theme.text
                                linkColor: Theme.accent
                                font.family: Theme.fontUi
                                font.pixelSize: Theme.sizeBody
                                text: root.status.info
                                onLinkActivated: link => {
                                    if (link === "http://scythebill.range/") root.status.toggleRange()
                                    else Qt.openUrlExternally(link)
                                }
                                HoverHandler { cursorShape: info.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
                            }
                        }
                    }
                    Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border; visible: root.status.hasAlternatives }
                    ColumnLayout {
                        objectName: "statusAlternativesPane"
                        Layout.preferredWidth: Theme.grid(280)
                        Layout.fillHeight: true
                        visible: root.status.hasAlternatives
                        spacing: Theme.s1
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s2
                            Layout.topMargin: Theme.s2
                            PLabel { Layout.fillWidth: true; kind: "overline"; color: Theme.textMuted; text: qsTr("Possible alternatives") }
                            PButton {
                                objectName: "statusResetPreview"
                                compact: true
                                variant: "ghost"
                                visible: root.status.previewIndex >= 0
                                text: qsTr("Reset")
                                B.ToolTip.visible: hovered
                                B.ToolTip.delay: 500
                                B.ToolTip.text: qsTr("Show the chosen species again")
                                onClicked: root.status.resetPreview()
                            }
                        }
                        PLabel {
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s4
                            kind: "caption"
                            wrapMode: Text.WordWrap
                            elide: Text.ElideNone
                            text: qsTr("Select a name to compare.") + " " + root.status.changeScope
                        }
                        ListView {
                            id: alternativesList
                            objectName: "statusAlternatives"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.topMargin: Theme.s1
                            clip: true
                            model: root.status.alternatives
                            boundsBehavior: Flickable.StopAtBounds
                            B.ScrollBar.vertical: B.ScrollBar {}
                            Accessible.name: qsTr("Possible alternatives")
                            delegate: Rectangle {
                                id: alternative
                                required property int index
                                required property string name
                                required property string scientific
                                required property string status
                                required property string statusLabel
                                required property bool previewed
                                width: ListView.view.width
                                height: Theme.rowH + (statusLabel !== "" ? Theme.s4 : 0)
                                color: previewed ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                     : altHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                                Rectangle { visible: alternative.previewed; width: 2; height: parent.height; color: Theme.accent }
                                HoverHandler { id: altHover }
                                TapHandler { onTapped: root.status.previewAlternative(alternative.index) }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.s4
                                    anchors.rightMargin: Theme.s3
                                    spacing: Theme.s2
                                    PButton {
                                        objectName: "statusChange" + alternative.index
                                        compact: true
                                        variant: "secondary"
                                        text: qsTr("Change")
                                        enabled: !app.readOnly
                                        B.ToolTip.visible: hovered
                                        B.ToolTip.delay: 500
                                        B.ToolTip.text: qsTr("Change to %1").arg(alternative.name)
                                        onClicked: root.status.changeTo(alternative.index)
                                    }
                                    Column {
                                        Layout.fillWidth: true
                                        Layout.alignment: Qt.AlignVCenter
                                        PLabel {
                                            width: parent.width
                                            text: alternative.name
                                            font.weight: alternative.previewed ? Font.DemiBold : Font.Normal
                                            elide: Text.ElideRight
                                            Accessible.name: alternative.name + ", " + alternative.scientific
                                        }
                                        Badge {
                                            visible: alternative.statusLabel !== ""
                                            text: alternative.statusLabel
                                            tone: alternative.status === "ENDEMIC" ? Theme.info
                                                : alternative.status.startsWith("RARITY") ? Theme.warning : Theme.accent
                                        }
                                    }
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
        id: sightingsPane
        readonly property bool sidewaysPane: true
        B.SplitView.preferredWidth: Theme.grid(340)
        B.SplitView.minimumWidth: Theme.grid(300)
        visible: root.status.hasTree
        ColumnLayout {
            id: sightingsColumn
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
                Layout.preferredHeight: Math.min(contentHeight, Theme.grid(220), Math.max(Theme.grid(52), sightingsColumn.height / 3))
                Layout.minimumHeight: Theme.grid(52)
                source: root.status
                onBack: root.focusSpecies()
                onEdit: editor.focusEditor()
                onActiveFocusChanged: if (activeFocus) root.status.setChangeOne(true)
            }
            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
            // The chosen sighting and the range map: they fill the card, and scroll when the
            // window is too short for both
            Item {
                id: detailsArea
                Layout.fillWidth: true
                Layout.fillHeight: true
                Flickable {
                    id: details
                    objectName: "statusDetails"
                    anchors.fill: parent
                    contentHeight: detailsColumn.height
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    // In the card's padding, so it never covers a field; always there when
                    // there's more to see
                    B.ScrollBar.vertical: B.ScrollBar {
                        policy: details.contentHeight > details.height ? B.ScrollBar.AlwaysOn : B.ScrollBar.AlwaysOff
                        parent: detailsArea
                        x: detailsArea.width + (Theme.cardPadH - width) / 2
                        height: detailsArea.height
                    }

                    // Keys that move the focus scroll to it. A click doesn't: what's clicked
                    // is in view already, and mustn't move under the pointer.
                    readonly property Item focusItem: Window.activeFocusItem
                    onFocusItemChanged: showFocus()
                    onHeightChanged: showFocus()
                    function showFocus() {
                        const item = focusItem
                        if (!item || item.focusReason === undefined || item.focusReason === Qt.MouseFocusReason) return
                        for (let above = item; above; above = above.parent) {
                            if (above === rangePane) show(rangePane)  // the map with its buttons
                            if (above === detailsColumn) { show(item); return }
                        }
                    }
                    function show(item) {
                        const top = item.mapToItem(detailsColumn, 0, 0).y
                        const lowest = Math.max(0, contentHeight - height)
                        const bottom = top + item.height + Theme.s2 - height
                        contentY = Math.max(0, Math.min(top - Theme.s2, lowest, Math.max(contentY, bottom)))
                    }

                    ColumnLayout {
                        id: detailsColumn
                        width: details.width
                        height: Math.max(implicitHeight, details.height)
                        spacing: Theme.s2
                        SightingEditor {
                            id: editor
                            objectName: "statusEditor"
                            Layout.fillWidth: true
                            Layout.fillHeight: !root.status.range.shown
                            source: root.status
                            onActiveFocusChanged: if (activeFocus) root.status.setChangeOne(true)
                            onBack: root.focusSightings()
                            onOpenVisit: root.openVisit()
                            onDeleteRequested: deleteDialog.open()
                        }
                        // The range of the species shown (the previewed alternative's, when there's one)
                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border; visible: root.status.range.shown }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: root.status.range.shown
                            spacing: Theme.s2
                            PLabel { kind: "overline"; color: Theme.textMuted; text: qsTr("Range") }
                            PLabel {
                                objectName: "statusRangeName"
                                Layout.fillWidth: true
                                color: Theme.textMuted
                                elide: Text.ElideRight
                                text: root.status.infoName
                            }
                        }
                        RangeMap {
                            id: rangePane
                            objectName: "statusRangePane"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: Theme.grid(160)
                            visible: root.status.range.shown
                            range: root.status.range
                        }
                    }
                }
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
