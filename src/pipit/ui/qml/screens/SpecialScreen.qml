// Special reports. The family report counts the Reports screen's query by order, family or
// genus against the checklist of its places (the world without one), as Scythebill's does;
// the checklist status report lists species seen where their place's checklist gives them a
// status (not on it, rarity, endemic, ...); splits and lumps shows how the query's species
// would count in another taxonomy version; the year comparison shows each species' sightings
// year by year; the timeline shows the life list growing, and the biggest years and days;
// total ticks counts each species once in every country, state or county it was seen in;
// the lifers map shows the species the query hasn't recorded, by country and state.
// Keyboard map (F1):
//   Alt+1…7         family report, checklist status, splits and lumps, year comparison,
//                   timeline, total ticks, lifers map
//   Ctrl+G          (family) group by order, family, genus (cycles)
//   Ctrl+R          into the list; Up/Down, PageUp/PageDown, Home/End choose
//   Enter           (checklist status) show the species' place on Locations
//   Left/Right      (year comparison) choose a year; Esc clears it
//   Ctrl+E          (year comparison) save as spreadsheet
//   Ctrl+G          (total ticks) country, state or county (cycles)
//   Ctrl+M          (total ticks) the map or the list
//   + / - / 0       (total ticks map) zoom in, out, the whole world; arrows pan
//   Ctrl+M          (lifers map) the map or the list of places
//   Enter           (lifers map) the chosen country's states; Backspace back to the world
//   Ctrl+Shift+Q    (all but checklist status) edit the query (on Reports)
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit
import Pipit.Maps
import "special"

Item {
    id: root
    objectName: "specialScreen"
    readonly property bool shown: shell.currentKey === "special"
    readonly property bool working: app.hasList && app.taxaReady
    readonly property bool keysOn: shown && working

    onShownChanged: special.setActive(shown)
    Component.onCompleted: special.setActive(shown)

    function cycleGroupBy() {
        const choices = special.family.groupByChoices
        const at = choices.findIndex(c => c[0] === special.family.groupBy)
        special.family.setGroupBy(choices[(at + 1) % choices.length][0])
    }
    function focusGroups() { if (groups.count > 0) { groups.forceActiveFocus(); if (special.family.selectedIndex < 0) special.family.select(0) } }

    readonly property bool family: special.report === "family"
    function focusStatus() { if (statusList.count > 0) { statusList.forceActiveFocus(); if (statusList.currentIndex < 0) statusList.moveTo(0, 1) } }

    Shortcut { enabled: root.keysOn; sequence: "Alt+1"; onActivated: special.setReport("family") }
    Shortcut { enabled: root.keysOn; sequence: "Alt+2"; onActivated: special.setReport("status") }
    Shortcut { enabled: root.keysOn; sequence: "Alt+3"; onActivated: special.setReport("splits") }
    Shortcut { enabled: root.keysOn; sequence: "Alt+4"; onActivated: special.setReport("years") }
    Shortcut {
        enabled: root.keysOn && special.report === "years" && special.years.hasResult
                 && !special.years.savingSpreadsheet && !yearsSpreadsheetDialog.visible
        sequence: "Ctrl+E"
        onActivated: yearsSpreadsheetDialog.show()
    }
    Shortcut { enabled: root.keysOn; sequence: "Alt+5"; onActivated: special.setReport("timeline") }
    Shortcut { enabled: root.keysOn; sequence: "Alt+6"; onActivated: special.setReport("ticks") }
    Shortcut { enabled: root.keysOn; sequence: "Alt+7"; onActivated: special.setReport("lifers") }
    readonly property var lifers: special.lifers
    property bool lifersMapShown: true
    Shortcut { enabled: root.keysOn && special.report === "lifers"; sequence: "Ctrl+M"; onActivated: root.lifersMapShown = !root.lifersMapShown }
    Shortcut { enabled: root.keysOn && special.report === "lifers" && root.lifers.country !== ""; sequence: "Backspace"; onActivated: root.lifers.back() }
    function focusLifers() {
        if (root.lifersMapShown) { lifersMap.forceActiveFocus(); return }
        if (lifersPlaces.count > 0) { lifersPlaces.forceActiveFocus(); if (root.lifers.selectedIndex < 0) root.lifers.selectIndex(0) }
    }
    Shortcut { enabled: root.keysOn && root.family; sequence: "Ctrl+G"; onActivated: root.cycleGroupBy() }
    Shortcut { enabled: root.keysOn && special.report === "ticks"; sequence: "Ctrl+G"; onActivated: root.cycleTicksKind() }
    function cycleTicksKind() {
        const kinds = special.ticks.kinds
        const at = kinds.findIndex(k => k[0] === special.ticks.kind)
        special.ticks.setKind(kinds[(at + 1) % kinds.length][0])
    }
    property bool ticksMapShown: true
    Shortcut { enabled: root.keysOn && special.report === "ticks"; sequence: "Ctrl+M"; onActivated: root.ticksMapShown = !root.ticksMapShown }
    function focusTicks() {
        if (root.ticksMapShown) { ticksMap.forceActiveFocus(); return }
        if (ticksPlaces.count > 0) { ticksPlaces.forceActiveFocus(); if (special.ticks.selected < 0) special.ticks.select(0) }
    }
    Shortcut {
        enabled: root.keysOn
        sequence: "Ctrl+R"
        onActivated: special.report === "family" ? root.focusGroups()
                   : special.report === "status" ? root.focusStatus()
                   : special.report === "timeline" ? root.focusPeriods()
                   : special.report === "ticks" ? root.focusTicks()
                   : special.report === "lifers" ? root.focusLifers() : undefined
    }
    function focusPeriods() { if (periods.count > 0) { periods.forceActiveFocus(); if (special.timeline.selected < 0) special.timeline.step(-1, 1) } }
    Shortcut { enabled: root.keysOn && special.report !== "status"; sequence: "Ctrl+Shift+Q"; onActivated: shell.go("reports") }

    EmptyState {
        anchors.centerIn: parent
        visible: !root.working
        iconName: app.hasList ? "loader-circle" : "sparkles"
        title: app.hasList ? qsTr("Loading the taxonomy…") : qsTr("Open or import a list")
        text: app.hasList ? "" : qsTr("Ctrl+O opens a Pipit list. “Import Scythebill list” in Ctrl+K brings in a .bsxm file.")
    }

    B.SplitView {
        anchors.fill: parent
        anchors.margins: Theme.windowPad
        visible: root.working
        orientation: Qt.Horizontal
        handle: Rectangle { implicitWidth: Theme.s3; color: "transparent" }

        // ------------------------------------------------------------ the reports
        Card {
            B.SplitView.preferredWidth: Theme.grid(232)
            B.SplitView.minimumWidth: Theme.grid(160)
            ColumnLayout {
                anchors.fill: parent
                spacing: Theme.s1
                SectionHeader { Layout.fillWidth: true; text: qsTr("Reports") }
                Repeater {
                    model: [
                        { key: "family", title: qsTr("Family report"), icon: "list-tree", ready: true },
                        { key: "status", title: qsTr("Checklist status"), icon: "badge-check", ready: true },
                        { key: "splits", title: qsTr("Splits and lumps"), icon: "git-merge", ready: true },
                        { key: "years", title: qsTr("Year comparison"), icon: "chart-column", ready: true },
                        { key: "timeline", title: qsTr("Timeline"), icon: "calendar", ready: true },
                        { key: "ticks", title: qsTr("Total ticks"), icon: "map-pin", ready: true },
                        { key: "lifers", title: qsTr("Lifers map"), icon: "map", ready: true }
                    ]
                    Rectangle {
                        id: reportItem
                        required property var modelData
                        required property int index
                        readonly property bool selected: modelData.key === special.report
                        objectName: "specialReport_" + modelData.key
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.rowH
                        radius: Theme.radiusMd
                        color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                             : reportHover.hovered && modelData.ready ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                        HoverHandler { id: reportHover; enabled: reportItem.modelData.ready }
                        TapHandler { enabled: reportItem.modelData.ready; onTapped: special.setReport(reportItem.modelData.key) }
                        Rectangle { visible: reportItem.selected; width: 2; height: parent.height - Theme.s2; anchors.verticalCenter: parent.verticalCenter; color: Theme.accent }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: Theme.s3
                            anchors.rightMargin: Theme.s2
                            spacing: Theme.s2
                            PIcon { name: reportItem.modelData.icon; size: Theme.iconSm; color: reportItem.modelData.ready ? Theme.text : Theme.textFaint }
                            PLabel {
                                Layout.fillWidth: true
                                text: reportItem.modelData.title
                                color: reportItem.modelData.ready ? Theme.text : Theme.textFaint
                                elide: Text.ElideRight
                            }
                            Badge { visible: !reportItem.modelData.ready; text: qsTr("Soon"); neutral: true }
                            KeyHint { visible: reportItem.modelData.ready; keys: "Alt+" + (reportItem.index + 1); subtle: true }
                        }
                    }
                }
                Item { Layout.fillHeight: true }
            }
        }

        StackLayout {
            B.SplitView.fillWidth: true
            B.SplitView.minimumWidth: Theme.grid(560)
            currentIndex: ["family", "status", "splits", "years", "timeline", "ticks", "lifers"].indexOf(special.report)

            B.SplitView {
                orientation: Qt.Horizontal
                handle: Rectangle { implicitWidth: Theme.s3; color: "transparent" }

                // ------------------------------------------------------------ the family report
                Card {
                    B.SplitView.fillWidth: true
                    B.SplitView.minimumWidth: Theme.grid(560)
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
                            spacing: Theme.s2
                            Column {
                                Layout.fillWidth: true
                                PLabel { width: parent.width; kind: "title"; text: qsTr("Family report"); elide: Text.ElideRight }
                                PLabel {
                                    objectName: "familyChecklist"
                                    width: parent.width
                                    kind: "caption"
                                    elide: Text.ElideRight
                                    text: special.family.error !== "" ? special.family.error
                                        : special.family.checklistName !== "" ? qsTr("Checklist: %1").arg(special.family.checklistName)
                                        : qsTr("Every species in the world")
                                    color: special.family.error !== "" ? Theme.warning : Theme.textMuted
                                }
                            }
                            PButton {
                                compact: true
                                variant: "ghost"
                                iconName: "sliders-horizontal"
                                text: qsTr("Edit query")
                                onClicked: shell.go("reports")
                            }
                        }
                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }

                        // Summary and options
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: Theme.s4
                            spacing: Theme.s3
                            KpiCard {
                                objectName: "familySpecies"
                                Layout.fillWidth: true
                                Layout.minimumWidth: Theme.grid(112)
                                Layout.maximumWidth: Theme.grid(200)
                                label: qsTr("Species seen")
                                value: special.family.ready ? Number(special.family.seenSpecies).toLocaleString(Qt.locale("en_US"), "f", 0) : ""
                                sub: special.family.ready ? qsTr("of %1 · %2%").arg(Number(special.family.totalSpecies).toLocaleString(Qt.locale("en_US"), "f", 0))
                                                                         .arg(Math.floor(special.family.speciesFraction * 100)) : ""
                            }
                            KpiCard {
                                objectName: "familyGroups"
                                Layout.fillWidth: true
                                Layout.minimumWidth: Theme.grid(112)
                                Layout.maximumWidth: Theme.grid(200)
                                label: qsTr("%1 seen").arg(special.family.groupsLabel)
                                value: special.family.ready ? Number(special.family.seenGroups).toLocaleString(Qt.locale("en_US"), "f", 0) : ""
                                sub: special.family.ready ? qsTr("of %1").arg(Number(special.family.totalGroups).toLocaleString(Qt.locale("en_US"), "f", 0)) : ""
                            }
                            Item { Layout.fillWidth: true }
                            GridLayout {
                                columns: 2
                                columnSpacing: Theme.s2
                                rowSpacing: Theme.s2
                                PLabel { kind: "caption"; text: qsTr("Group by") }
                                PComboBox {
                                    objectName: "familyGroupBy"
                                    Layout.preferredWidth: Theme.grid(136)
                                    implicitHeight: Theme.controlHCompact
                                    model: special.family.groupByChoices.map(c => c[1])
                                    currentIndex: special.family.groupByChoices.findIndex(c => c[0] === special.family.groupBy)
                                    onActivated: i => special.family.setGroupBy(special.family.groupByChoices[i][0])
                                }
                                PLabel { kind: "caption"; text: qsTr("Sort by") }
                                RowLayout {
                                    spacing: Theme.s1
                                    PComboBox {
                                        objectName: "familySort"
                                        Layout.preferredWidth: Theme.grid(136)
                                        implicitHeight: Theme.controlHCompact
                                        model: special.family.sortChoices.map(c => c[1])
                                        currentIndex: special.family.sortChoices.findIndex(c => c[0] === special.family.sort)
                                        onActivated: i => special.family.setSort(special.family.sortChoices[i][0])
                                    }
                                    PIconButton {
                                        objectName: "familyDirection"
                                        enabled: special.family.sort !== "TAXONOMIC"
                                        iconName: "arrow-up-down"
                                        tip: special.family.descending ? qsTr("Highest first (click for lowest)") : qsTr("Lowest first (click for highest)")
                                        implicitWidth: Theme.controlHCompact
                                        implicitHeight: Theme.controlHCompact
                                        onClicked: special.family.setDescending(!special.family.descending)
                                    }
                                }
                            }
                        }
                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }

                        // Column headings
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.preferredHeight: Theme.rowHDense
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s4
                            spacing: Theme.s3
                            PLabel { Layout.fillWidth: true; kind: "overline"; text: special.family.groupBy === "ORDER" ? qsTr("Order") : special.family.groupBy === "GENUS" ? qsTr("Genus") : qsTr("Family") }
                            PLabel { Layout.preferredWidth: Theme.grid(120); kind: "overline"; text: qsTr("Seen") }
                            PLabel { Layout.preferredWidth: Theme.grid(84); kind: "overline"; text: qsTr("Species"); horizontalAlignment: Text.AlignRight }
                            PLabel { Layout.preferredWidth: Theme.grid(44); kind: "overline"; text: "%"; horizontalAlignment: Text.AlignRight }
                        }
                        ListView {
                            id: groups
                            objectName: "familyGroupsList"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: special.family.groups
                            currentIndex: special.family.selectedIndex
                            highlightMoveDuration: 0
                            keyNavigationEnabled: false
                            boundsBehavior: Flickable.StopAtBounds
                            reuseItems: true
                            B.ScrollBar.vertical: B.ScrollBar {}
                            onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                            readonly property int page: Math.max(1, Math.floor(height / Theme.rowH) - 1)
                            Keys.onPressed: event => {
                                const index = special.family.selectedIndex
                                if (event.key === Qt.Key_Down) special.family.selectStep(index, 1)
                                else if (event.key === Qt.Key_Up) special.family.selectStep(index, -1)
                                else if (event.key === Qt.Key_PageDown) special.family.selectStep(index, page)
                                else if (event.key === Qt.Key_PageUp) special.family.selectStep(index, -page)
                                else if (event.key === Qt.Key_Home) special.family.select(0)
                                else if (event.key === Qt.Key_End) special.family.select(count - 1)
                                else return
                                event.accepted = true
                            }
                            delegate: Rectangle {
                                id: group
                                required property int index
                                required property string name
                                required property string scientific
                                required property int seen
                                required property int total
                                required property string percent
                                required property real fraction
                                required property string counts
                                readonly property bool selected: index === special.family.selectedIndex
                                width: ListView.view.width
                                height: Theme.rowH
                                color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                     : hover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                                Rectangle { visible: group.selected; width: 2; height: parent.height; color: groups.activeFocus ? Theme.accent : Theme.borderStrong }
                                HoverHandler { id: hover }
                                TapHandler { onTapped: { special.family.select(group.index); groups.forceActiveFocus() } }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.s4
                                    anchors.rightMargin: Theme.s4
                                    spacing: Theme.s3
                                    Row {
                                        Layout.fillWidth: true
                                        spacing: Theme.s2
                                        clip: true
                                        PLabel { text: group.name; color: group.seen > 0 ? Theme.text : Theme.textMuted }
                                        PLabel { text: group.scientific; color: Theme.textFaint; font.italic: true; visible: text !== "" }
                                    }
                                    PProgressBar {
                                        Layout.preferredWidth: Theme.grid(120)
                                        value: group.fraction
                                        tone: group.seen === group.total ? Theme.positive : Theme.accent
                                    }
                                    PLabel { Layout.preferredWidth: Theme.grid(84); kind: "num"; text: group.counts; horizontalAlignment: Text.AlignRight }
                                    PLabel {
                                        Layout.preferredWidth: Theme.grid(44)
                                        kind: "num"
                                        text: group.percent
                                        horizontalAlignment: Text.AlignRight
                                        color: group.seen === group.total ? Theme.positive : Theme.textMuted
                                    }
                                }
                            }
                        }
                    }
                }

                // ------------------------------------------------------------ one group's species
                Card {
                    B.SplitView.preferredWidth: Theme.grid(280)
                    B.SplitView.minimumWidth: Theme.grid(200)
                    padH: 0
                    ColumnLayout {
                        anchors.fill: parent
                        spacing: Theme.s2
                        SectionHeader {
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s4
                            text: special.family.selectedName !== "" ? special.family.selectedName : qsTr("Species")
                        }
                        PLabel {
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s4
                            visible: special.family.selectedIndex < 0
                            kind: "caption"
                            wrapMode: Text.WordWrap
                            text: qsTr("Choose a group to see its species: those seen, and those still to find.")
                        }
                        ListView {
                            objectName: "familySpeciesList"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: special.family.species
                            boundsBehavior: Flickable.StopAtBounds
                            reuseItems: true
                            B.ScrollBar.vertical: B.ScrollBar {}
                            delegate: Item {
                                id: speciesItem
                                required property string name
                                required property string scientific
                                required property bool seen
                                width: ListView.view.width
                                height: Theme.rowHDense
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.s4
                                    anchors.rightMargin: Theme.s4
                                    spacing: Theme.s2
                                    PIcon {
                                        name: speciesItem.seen ? "circle-check" : "circle"
                                        size: Theme.iconSm
                                        color: speciesItem.seen ? Theme.positive : Theme.textFaint
                                    }
                                    PLabel {
                                        Layout.fillWidth: true
                                        text: speciesItem.name
                                        elide: Text.ElideRight
                                        color: speciesItem.seen ? Theme.text : Theme.textMuted
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // ------------------------------------------------------------ checklist status
            Card {
                objectName: "statusReport"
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
                                text: special.status.summary
                            }
                        }
                        PLabel { kind: "caption"; text: qsTr("Status") }
                        PComboBox {
                            objectName: "statusChoice"
                            Layout.preferredWidth: Theme.grid(200)
                            implicitHeight: Theme.controlHCompact
                            model: special.status.choices.map(c => c[1])
                            currentIndex: special.status.choices.findIndex(c => c[0] === special.status.choice)
                            onActivated: i => special.status.setChoice(special.status.choices[i][0])
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    PLabel {
                        Layout.fillWidth: true
                        Layout.margins: Theme.s4
                        Layout.bottomMargin: 0
                        visible: special.status.note !== ""
                        wrapMode: Text.WordWrap
                        color: Theme.warning
                        text: special.status.note
                    }
                    ListView {
                        id: statusList
                        objectName: "statusList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.topMargin: Theme.s2
                        clip: true
                        model: special.status.rows
                        currentIndex: -1
                        highlightMoveDuration: 0
                        keyNavigationEnabled: false
                        boundsBehavior: Flickable.StopAtBounds
                        reuseItems: true
                        B.ScrollBar.vertical: B.ScrollBar {}
                        onCountChanged: currentIndex = -1
                        onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                        readonly property int page: Math.max(1, Math.floor(height / Theme.rowH) - 1)
                        // Chooses the species row at or past ``target`` in direction ``dir`` (headings
                        // are skipped), or the nearest one back the other way.
                        function moveTo(target, dir) {
                            target = Math.max(0, Math.min(count - 1, target))
                            for (let i = target; i >= 0 && i < count; i += dir)
                                if (!special.status.isHeading(i)) { currentIndex = i; return }
                            for (let i = target; i >= 0 && i < count; i -= dir)
                                if (!special.status.isHeading(i)) { currentIndex = i; return }
                        }
                        function open() {
                            if (currentIndex < 0) return
                            locations.showPlace(special.status.place(currentIndex))
                            shell.go("locations")
                        }
                        Keys.onPressed: event => {
                            const index = currentIndex
                            if (event.key === Qt.Key_Down) moveTo(index + 1, 1)
                            else if (event.key === Qt.Key_Up) moveTo(index - 1, -1)
                            else if (event.key === Qt.Key_PageDown) moveTo(index + page, 1)
                            else if (event.key === Qt.Key_PageUp) moveTo(index - page, -1)
                            else if (event.key === Qt.Key_Home) moveTo(0, 1)
                            else if (event.key === Qt.Key_End) moveTo(count - 1, -1)
                            else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) open()
                            else return
                            event.accepted = true
                        }
                        delegate: Rectangle {
                            id: statusRow
                            required property int index
                            required property bool heading
                            required property string name
                            required property string scientific
                            required property string range
                            required property bool custom
                            readonly property bool selected: index === statusList.currentIndex
                            width: ListView.view.width
                            height: heading ? Theme.rowH + Theme.s2 : (range !== "" ? Theme.rowH + Theme.s4 : Theme.rowH)
                            color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                 : rowHover.hovered && !heading ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                            Rectangle { visible: statusRow.selected; width: 2; height: parent.height; color: statusList.activeFocus ? Theme.accent : Theme.borderStrong }
                            HoverHandler { id: rowHover; enabled: !statusRow.heading }
                            TapHandler {
                                enabled: !statusRow.heading
                                onTapped: { statusList.currentIndex = statusRow.index; statusList.forceActiveFocus() }
                                onDoubleTapped: { statusList.currentIndex = statusRow.index; statusList.open() }
                            }
                            RowLayout {
                                visible: statusRow.heading
                                anchors.left: parent.left
                                anchors.leftMargin: Theme.s4
                                anchors.right: parent.right
                                anchors.rightMargin: Theme.s4
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: Theme.s1
                                spacing: Theme.s2
                                PIcon { name: "map-pin"; size: Theme.iconSm; color: Theme.textMuted }
                                PLabel { kind: "strong"; text: statusRow.name }
                                Badge { visible: statusRow.custom; text: qsTr("Your checklist"); tone: Theme.info }
                                Item { Layout.fillWidth: true }
                            }
                            Column {
                                visible: !statusRow.heading
                                anchors.left: parent.left
                                anchors.leftMargin: Theme.s4 + Theme.s5
                                anchors.right: parent.right
                                anchors.rightMargin: Theme.s4
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 0
                                Row {
                                    spacing: Theme.s2
                                    PLabel { text: statusRow.name }
                                    PLabel { text: statusRow.scientific; color: Theme.textFaint; font.italic: true }
                                }
                                PLabel {
                                    visible: statusRow.range !== ""
                                    width: parent.width
                                    kind: "caption"
                                    elide: Text.ElideRight
                                    text: qsTr("Expected range: %1").arg(statusRow.range)
                                }
                            }
                        }
                    }
                }
            }

            // ------------------------------------------------------------ splits and lumps
            Card {
                objectName: "splitsReport"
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
                            PLabel { width: parent.width; kind: "title"; text: qsTr("Splits and lumps"); elide: Text.ElideRight }
                            PLabel {
                                objectName: "splitsTotals"
                                width: parent.width
                                kind: "caption"
                                elide: Text.ElideRight
                                text: special.splits.error !== "" ? special.splits.error : special.splits.totals
                                color: special.splits.error !== "" ? Theme.warning : Theme.textMuted
                            }
                        }
                        PLabel { kind: "caption"; text: qsTr("Compare") }
                        PComboBox {
                            objectName: "splitsVersion"
                            Layout.preferredWidth: Theme.grid(260)
                            implicitHeight: Theme.controlHCompact
                            model: special.splits.versions.map(v => v[1])
                            currentIndex: special.splits.versions.findIndex(v => v[0] === special.splits.version)
                            onActivated: i => special.splits.setVersion(special.splits.versions[i][0])
                        }
                        PButton {
                            compact: true
                            variant: "ghost"
                            iconName: "sliders-horizontal"
                            text: qsTr("Edit query")
                            onClicked: shell.go("reports")
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    ListView {
                        id: splitsList
                        objectName: "splitsList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.topMargin: Theme.s2
                        clip: true
                        model: special.splits.rows
                        boundsBehavior: Flickable.StopAtBounds
                        B.ScrollBar.vertical: B.ScrollBar {}
                        delegate: Item {
                            id: splitsRow
                            required property bool heading
                            required property string text
                            width: ListView.view.width
                            height: line.implicitHeight + (heading ? Theme.s5 : Theme.s3)
                            PLabel {
                                id: line
                                anchors.left: parent.left
                                anchors.leftMargin: splitsRow.heading ? Theme.s4 : Theme.s4 + Theme.s3
                                anchors.right: parent.right
                                anchors.rightMargin: Theme.s4
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: splitsRow.heading ? Theme.s1 : Theme.s1
                                kind: splitsRow.heading ? "overline" : "body"
                                textFormat: splitsRow.heading ? Text.PlainText : Text.StyledText
                                wrapMode: Text.WordWrap
                                text: splitsRow.text
                            }
                        }
                    }
                }
            }

            // ------------------------------------------------------------ year comparison
            Card {
                id: yearsCard
                objectName: "yearsReport"
                padV: 0
                padH: 0
                clip: true
                readonly property var span: special.years.span
                readonly property int nameWidth: Theme.grid(240)
                readonly property real cellWidth: span.length === 0 ? 0
                    : Math.max(4, Math.min(Theme.grid(28), (yearsMain.width - nameWidth - Theme.s4 * 2 - Theme.s3) / span.length))
                readonly property int detailWidth: Theme.grid(300)
                readonly property int selectedIndex: special.years.selectedYear === 0 ? -1 : span.indexOf(special.years.selectedYear)
                property string hoverText: ""
                function bucketColor(level) {
                    return level === 1 ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.5)
                         : level === 2 ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.75)
                         : level === 3 ? Theme.accent
                         : level >= 4 ? Qt.tint(Theme.accent, Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, 0.35)) : "transparent"
                }
                Keys.onPressed: event => {
                    if (span.length === 0) return
                    if (event.key === Qt.Key_Left || event.key === Qt.Key_Right) {
                        const step = event.key === Qt.Key_Left ? -1 : 1
                        const at = selectedIndex < 0 ? (step < 0 ? span.length - 1 : 0)
                                                     : Math.max(0, Math.min(span.length - 1, selectedIndex + step))
                        special.years.selectYear(span[at])
                        event.accepted = true
                    } else if (event.key === Qt.Key_Escape && selectedIndex >= 0) {
                        special.years.selectYear(0)
                        event.accepted = true
                    } else if ((event.key === Qt.Key_Up || event.key === Qt.Key_Down) && special.years.rowCount > 0) {
                        // The species in the detail pane
                        const step = event.key === Qt.Key_Up ? -1 : 1
                        const at = Math.max(0, Math.min(special.years.rowCount - 1, special.years.selectedRow + step))
                        special.years.selectRow(at)
                        yearsGrid.positionViewAtIndex(at, ListView.Contain)
                        event.accepted = true
                    }
                }
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 0
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.headerH
                        Layout.leftMargin: Theme.s4
                        Layout.rightMargin: Theme.s4
                        spacing: Theme.s2
                        Column {
                            Layout.fillWidth: true
                            PLabel { width: parent.width; kind: "title"; text: qsTr("Year comparison"); elide: Text.ElideRight }
                            PLabel {
                                objectName: "yearsSummary"
                                width: parent.width
                                kind: "caption"
                                elide: Text.ElideRight
                                text: special.years.error !== "" ? special.years.error : special.years.summary
                                color: special.years.error !== "" ? Theme.warning : Theme.textMuted
                            }
                        }
                        PLabel { kind: "caption"; text: qsTr("From") }
                        PTextField {
                            id: fromYear
                            objectName: "yearsFrom"
                            num: true
                            Layout.preferredWidth: Theme.grid(72)
                            implicitHeight: Theme.controlHCompact
                            placeholderText: qsTr("Year")
                            text: special.years.fromYear
                            validator: IntValidator { bottom: 1; top: 9999 }
                            onEditingFinished: if (!special.years.setRange(fromYear.text, toYear.text)) fromYear.text = special.years.fromYear
                        }
                        PLabel { kind: "caption"; text: qsTr("to") }
                        PTextField {
                            id: toYear
                            objectName: "yearsTo"
                            num: true
                            Layout.preferredWidth: Theme.grid(72)
                            implicitHeight: Theme.controlHCompact
                            placeholderText: qsTr("Year")
                            text: special.years.toYear
                            validator: IntValidator { bottom: 1; top: 9999 }
                            onEditingFinished: if (!special.years.setRange(fromYear.text, toYear.text)) toYear.text = special.years.toYear
                        }
                        PLabel { kind: "caption"; text: qsTr("Sort"); Layout.leftMargin: Theme.s2 }
                        PComboBox {
                            objectName: "yearsSort"
                            Layout.preferredWidth: Theme.grid(160)
                            implicitHeight: Theme.controlHCompact
                            model: special.years.sorts.map(s => s[1])
                            currentIndex: special.years.sorts.findIndex(s => s[0] === special.years.sort)
                            onActivated: i => special.years.setSort(special.years.sorts[i][0])
                        }
                        PIconButton {
                            objectName: "yearsSaveSpreadsheet"
                            enabled: special.years.hasResult && !special.years.savingSpreadsheet
                            iconName: "sheet"
                            tip: qsTr("Save as spreadsheet (Ctrl+E)")
                            implicitWidth: Theme.controlHCompact
                            implicitHeight: Theme.controlHCompact
                            onClicked: yearsSpreadsheetDialog.show()
                        }
                        PButton {
                            compact: true
                            variant: "ghost"
                            iconName: "sliders-horizontal"
                            text: qsTr("Edit query")
                            onClicked: shell.go("reports")
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    // Places to compare (PatchSuggestions), while the report covers somewhere broad
                    Rectangle {
                        objectName: "yearsPlaces"
                        Layout.fillWidth: true
                        Layout.preferredHeight: placesRow.implicitHeight + Theme.s2 * 2
                        visible: special.years.placeSuggestions.length > 0
                        color: Theme.tint(Theme.info, 0.12, Theme.surface)
                        RowLayout {
                            id: placesRow
                            anchors.fill: parent
                            anchors.leftMargin: Theme.s4
                            anchors.rightMargin: Theme.s4
                            spacing: Theme.s2
                            PIcon { name: "map-pin"; color: Theme.info; size: Theme.iconSm }
                            PLabel {
                                kind: "caption"
                                color: Theme.text
                                text: qsTr("Year comparisons work best for a place you visit often. Try:")
                            }
                            Repeater {
                                model: special.years.placeSuggestions
                                PButton {
                                    required property var modelData
                                    objectName: "yearsPlace_" + modelData.id
                                    compact: true
                                    variant: "secondary"
                                    enabled: !modelData.current
                                    text: modelData.name
                                    onClicked: special.years.comparePlace(modelData.id)
                                }
                            }
                            Item { Layout.fillWidth: true }
                            PButton {
                                objectName: "yearsPlacesHide"
                                compact: true
                                variant: "ghost"
                                text: qsTr("Don't suggest places again")
                                onClicked: special.years.hidePlaceSuggestions()
                            }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border
                        visible: special.years.placeSuggestions.length > 0
                    }
                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                ColumnLayout {
                    id: yearsMain
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.right: yearsDetail.left
                    spacing: 0

                    // The strip: year lists (each year's species by day, as lines), or species per
                    // year (a bar for each year, aligned with the grid's columns)
                    Item {
                        id: strip
                        objectName: "yearsStrip"
                        Layout.fillWidth: true
                        Layout.preferredHeight: yearLists ? Theme.grid(176) : Theme.grid(112)
                        readonly property bool yearLists: special.years.stripMode === "YEAR_LISTS"
                        readonly property var counts: special.years.speciesPerYear
                        readonly property int most: counts.length ? Math.max.apply(null, counts) : 0
                        property string lineText: ""
                        Row {
                            x: Theme.s4
                            y: Theme.s3
                            spacing: Theme.s1
                            Repeater {
                                model: [["YEAR_LISTS", qsTr("Year lists")], ["SPECIES_PER_YEAR", qsTr("Species per year")]]
                                PButton {
                                    required property var modelData
                                    objectName: "yearsStrip_" + modelData[0]
                                    compact: true
                                    variant: special.years.stripMode === modelData[0] ? "primary" : "ghost"
                                    text: modelData[1]
                                    onClicked: special.years.setStripMode(modelData[0])
                                }
                            }
                        }
                        PLabel {
                            x: Theme.s4
                            y: Theme.s3 + Theme.controlHCompact + Theme.s3
                            width: yearsCard.nameWidth - Theme.s3
                            kind: "caption"
                            wrapMode: Text.WordWrap
                            visible: special.years.selectedYear === 0 && strip.lineText === ""
                            text: strip.yearLists
                                  ? qsTr("Click a year's line (or use Left and Right) to see what was new or missing.")
                                  : qsTr("Click a year (or use Left and Right) to see what was new or missing.")
                        }
                        PLabel {
                            x: Theme.s4
                            y: Theme.s3 + Theme.controlHCompact + Theme.s3
                            kind: "kpi"
                            visible: special.years.selectedYear !== 0 && strip.lineText === ""
                            text: yearsCard.selectedIndex >= 0 ? special.years.selectedYear + ": " + strip.counts[yearsCard.selectedIndex] : ""
                        }
                        PLabel {
                            objectName: "yearsLineText"
                            x: Theme.s4
                            y: Theme.s3 + Theme.controlHCompact + Theme.s3
                            width: yearsCard.nameWidth - Theme.s3
                            kind: "caption"
                            color: Theme.text
                            wrapMode: Text.WordWrap
                            visible: strip.lineText !== ""
                            text: strip.lineText
                        }

                        // Year lists (YearListRaceChart): faint lines for every year, the line
                        // under the pointer brighter, the chosen year in the accent
                        Canvas {
                            id: raceChart
                            objectName: "yearListsChart"
                            visible: strip.yearLists
                            x: Theme.s4 + yearsCard.nameWidth
                            y: Theme.s3
                            width: strip.width - x - Theme.s4
                            height: strip.height - Theme.s3 - Theme.s2
                            readonly property var lines: special.years.yearLines
                            readonly property var scale: special.years.yearListsScale
                            readonly property int selectedYear: special.years.selectedYear
                            property int hoveredYear: 0
                            readonly property real labelWidth: Theme.grid(40)
                            readonly property real plotLeft: labelWidth
                            readonly property real plotRight: width - Theme.grid(120)
                            readonly property real plotTop: Theme.s2
                            readonly property real plotBottom: height - Theme.s5
                            function xOf(fraction) { return plotLeft + (plotRight - plotLeft) * fraction }
                            function yOf(count) { return plotBottom - Math.round((plotBottom - plotTop) * count / scale[0]) }
                            function number(n) { return Number(n).toLocaleString(Qt.locale("en_US"), "f", 0) }
                            onLinesChanged: requestPaint()
                            onSelectedYearChanged: requestPaint()
                            onHoveredYearChanged: requestPaint()
                            onVisibleChanged: {
                                if (!visible) { hoveredYear = 0; strip.lineText = "" }  // no leave event once hidden
                                requestPaint()
                            }
                            onWidthChanged: requestPaint()
                            onHeightChanged: requestPaint()
                            function drawLine(ctx, line) {
                                const points = line.points
                                ctx.beginPath()
                                ctx.moveTo(xOf(points[0][0]), yOf(points[0][1]))
                                for (let i = 1; i < points.length; i++)
                                    ctx.lineTo(xOf(points[i][0]), yOf(points[i][1]))
                                ctx.stroke()
                            }
                            onPaint: {
                                const ctx = getContext("2d")
                                ctx.reset()
                                if (lines.length === 0 || plotRight <= plotLeft)
                                    return
                                ctx.font = Theme.sizeCaption + "px '" + Theme.fontNum + "'"
                                // Gridlines at each step, with their counts
                                ctx.lineWidth = 1
                                ctx.textAlign = "right"
                                for (let value = 0; value <= scale[0]; value += scale[1]) {
                                    const y = yOf(value) + 0.5
                                    ctx.strokeStyle = Theme.border
                                    ctx.beginPath(); ctx.moveTo(plotLeft, y); ctx.lineTo(plotRight, y); ctx.stroke()
                                    ctx.fillStyle = Theme.textFaint
                                    ctx.fillText(number(value), plotLeft - Theme.s2, y + 4)
                                }
                                // Month initials, in the middle of each month
                                ctx.textAlign = "center"
                                ctx.fillStyle = Theme.textMuted
                                const starts = [1, 32, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335, 366]
                                const initials = "JFMAMJJASOND"
                                for (let m = 0; m < 12; m++) {
                                    const middle = (starts[m] + starts[m + 1]) / 2
                                    ctx.fillText(initials[m], xOf((middle - 1) / 364), height - 2)
                                }
                                // The lines: others faint, then the one pointed at, then the chosen year
                                ctx.lineJoin = "round"
                                ctx.lineCap = "round"
                                let hovered = null, chosen = null
                                ctx.strokeStyle = Qt.rgba(Theme.textMuted.r, Theme.textMuted.g, Theme.textMuted.b, 0.43)
                                ctx.lineWidth = 1
                                for (const line of lines) {
                                    if (line.year === selectedYear) { chosen = line; continue }
                                    if (line.year === hoveredYear) { hovered = line; continue }
                                    drawLine(ctx, line)
                                }
                                if (hovered !== null) {
                                    ctx.strokeStyle = Theme.text
                                    ctx.lineWidth = 1.5
                                    drawLine(ctx, hovered)
                                }
                                if (chosen !== null) {
                                    ctx.strokeStyle = Theme.accent
                                    ctx.lineWidth = hoveredYear === selectedYear ? 3 : 2
                                    drawLine(ctx, chosen)
                                    // Its total, always right of the plot
                                    ctx.fillStyle = Theme.text
                                    ctx.textAlign = "left"
                                    ctx.fillText(qsTr("%1: %2 species").arg(chosen.year).arg(number(chosen.count)),
                                                 plotRight + Theme.s2, yOf(chosen.count) + 4)
                                }
                            }
                            // The line under the pointer: the closest within a few pixels (the
                            // chosen year wins ties, as it's drawn on top)
                            function yearAt(px, py) {
                                if (px < plotLeft || px > plotRight || lines.length === 0)
                                    return 0
                                const counts = special.years.lineCounts((px - plotLeft) / (plotRight - plotLeft))
                                let closest = 0, distance = 6
                                for (let i = 0; i < counts.length; i++) {
                                    if (counts[i] < 0)
                                        continue
                                    const d = Math.abs(yOf(counts[i]) - py)
                                    if (d < distance || (d === distance && lines[i].year === selectedYear)) {
                                        distance = d
                                        closest = lines[i].year
                                    }
                                }
                                return closest
                            }
                            HoverHandler {
                                id: raceHover
                                cursorShape: raceChart.hoveredYear !== 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onPointChanged: {
                                    const year = raceChart.yearAt(point.position.x, point.position.y)
                                    raceChart.hoveredYear = year
                                    strip.lineText = year === 0 ? ""
                                        : special.years.lineText(year, (point.position.x - raceChart.plotLeft) / (raceChart.plotRight - raceChart.plotLeft))
                                }
                                onHoveredChanged: if (!hovered) { raceChart.hoveredYear = 0; strip.lineText = "" }
                            }
                            TapHandler {
                                onTapped: (eventPoint) => {
                                    const year = raceChart.yearAt(eventPoint.position.x, eventPoint.position.y)
                                    if (year !== 0) {
                                        special.years.selectYear(year === special.years.selectedYear ? 0 : year)
                                        yearsCard.forceActiveFocus()
                                    }
                                }
                            }
                        }
                        Repeater {
                            model: yearsCard.span.length
                            Item {
                                id: bar
                                required property int index
                                readonly property bool chosen: index === yearsCard.selectedIndex
                                visible: !strip.yearLists
                                x: Theme.s4 + yearsCard.nameWidth + index * yearsCard.cellWidth
                                y: Theme.s3
                                width: yearsCard.cellWidth
                                height: strip.height - Theme.s3 - Theme.s5
                                Rectangle {
                                    anchors.bottom: parent.bottom
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    width: Math.max(2, parent.width - 2)
                                    height: strip.most > 0 ? Math.max(1, parent.height * strip.counts[bar.index] / strip.most) : 0
                                    radius: 2
                                    color: bar.chosen ? Theme.accent : barHover.hovered ? Theme.borderStrong : Theme.surface3
                                }
                                HoverHandler { id: barHover }
                                TapHandler {
                                    onTapped: {
                                        special.years.selectYear(bar.chosen ? 0 : yearsCard.span[bar.index])
                                        yearsCard.forceActiveFocus()
                                    }
                                }
                                PLabel {
                                    anchors.top: parent.bottom
                                    anchors.topMargin: 2
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    kind: "caption"
                                    font.family: Theme.fontNum
                                    visible: bar.chosen || (yearsCard.selectedIndex < 0 && (bar.index === 0 || bar.index === yearsCard.span.length - 1
                                             || (yearsCard.span[bar.index] % 10 === 0 && bar.index > 1 && bar.index < yearsCard.span.length - 2)))
                                    color: bar.chosen ? Theme.text : Theme.textMuted
                                    text: yearsCard.span[bar.index]
                                }
                            }
                        }
                    }

                    // All, or new or missing in the chosen year
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.leftMargin: Theme.s4
                        Layout.rightMargin: Theme.s4
                        Layout.bottomMargin: Theme.s2
                        spacing: Theme.s2
                        Repeater {
                            model: [
                                { key: "ALL", label: qsTr("All species") },
                                { key: "NEW", label: special.years.selectedYear ? qsTr("New in %1").arg(special.years.selectedYear) : qsTr("New in the year") },
                                { key: "MISSING", label: special.years.selectedYear ? qsTr("Missing in %1").arg(special.years.selectedYear) : qsTr("Missing in the year") }
                            ]
                            PButton {
                                required property var modelData
                                objectName: "yearsFilter_" + modelData.key
                                compact: true
                                enabled: modelData.key === "ALL" || special.years.selectedYear !== 0
                                variant: special.years.filter === modelData.key ? "primary" : "secondary"
                                text: modelData.label
                                onClicked: special.years.setFilter(modelData.key)
                            }
                        }
                        Item { Layout.fillWidth: true }
                        PLabel {
                            kind: "caption"
                            text: qsTr("%1 rows").arg(Number(special.years.rowCount).toLocaleString(Qt.locale("en_US"), "f", 0))
                        }
                        // Legend: Scythebill's buckets
                        Repeater {
                            model: [[1, "1"], [2, "2–4"], [3, "5–19"], [4, "20+"]]
                            Row {
                                required property var modelData
                                spacing: Theme.s1
                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: Theme.s3; height: Theme.s3; radius: 2
                                    color: yearsCard.bucketColor(modelData[0])
                                }
                                PLabel { kind: "caption"; text: modelData[1] }
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    ListView {
                        id: yearsGrid
                        objectName: "yearsGrid"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: special.years.rows
                        boundsBehavior: Flickable.StopAtBounds
                        reuseItems: true
                        B.ScrollBar.vertical: B.ScrollBar {}
                        // The chosen year's column
                        Rectangle {
                            visible: yearsCard.selectedIndex >= 0
                            x: Theme.s4 + yearsCard.nameWidth + yearsCard.selectedIndex * yearsCard.cellWidth
                            y: 0
                            z: -1
                            width: yearsCard.cellWidth
                            height: yearsGrid.height
                            color: Theme.tint(Theme.accent, Theme.rowAlpha, Theme.surface)
                        }
                        delegate: Item {
                            id: yearsRow
                            required property int index
                            required property string name
                            required property var buckets
                            required property int total
                            width: ListView.view.width
                            height: Theme.rowHDense
                            readonly property bool current: index === special.years.selectedRow
                            Rectangle {
                                anchors.fill: parent
                                color: yearsRow.current ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                     : rowHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                            }
                            Rectangle {
                                visible: yearsRow.current
                                width: 2; height: parent.height
                                color: Theme.accent
                            }
                            TapHandler {
                                onTapped: { special.years.selectRow(yearsRow.index); yearsCard.forceActiveFocus() }
                            }
                            HoverHandler {
                                id: rowHover
                                onPointChanged: {
                                    const column = Math.floor((point.position.x - Theme.s4 - yearsCard.nameWidth) / yearsCard.cellWidth)
                                    yearsCard.hoverText = column >= 0 && column < yearsCard.span.length
                                        ? special.years.cellText(yearsRow.index, column) : yearsRow.name
                                }
                                onHoveredChanged: if (!hovered) yearsCard.hoverText = ""
                            }
                            PLabel {
                                x: Theme.s4
                                width: yearsCard.nameWidth - Theme.s3
                                anchors.verticalCenter: parent.verticalCenter
                                text: yearsRow.name
                                elide: Text.ElideRight
                            }
                            Repeater {
                                model: yearsRow.buckets
                                Rectangle {
                                    required property int index
                                    required property int modelData
                                    x: Theme.s4 + yearsCard.nameWidth + index * yearsCard.cellWidth + 1
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: Math.max(2, yearsCard.cellWidth - 2)
                                    height: Math.min(width, Theme.rowHDense - Theme.s2)
                                    radius: 2
                                    color: modelData > 0 ? yearsCard.bucketColor(modelData) : "transparent"
                                    border.width: modelData > 0 ? 0 : 1
                                    border.color: Qt.rgba(Theme.border.r, Theme.border.g, Theme.border.b, 0.6)
                                }
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    PLabel {
                        objectName: "yearsHover"
                        Layout.fillWidth: true
                        Layout.leftMargin: Theme.s4
                        Layout.rightMargin: Theme.s4
                        Layout.preferredHeight: Theme.rowHDense
                        verticalAlignment: Text.AlignVCenter
                        kind: "caption"
                        elide: Text.ElideRight
                        text: yearsCard.hoverText !== "" ? yearsCard.hoverText
                            : qsTr("Point at a year to see its sightings and dates.")
                    }
                }

                // The species detail (YearComparisonSpeciesDetail): when in the year the chosen
                // species was seen, over all years (with its record dates in each half) and
                // in each year, newest first
                Item {
                    id: yearsDetail
                    objectName: "yearsDetail"
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: yearsCard.detailWidth
                    readonly property var detail: special.years.detail
                    readonly property bool showing: detail.name !== undefined
                    readonly property real labelWidth: Theme.grid(40)
                    readonly property real plotLeft: Theme.s4 + labelWidth
                    readonly property real plotWidth: width - plotLeft - Theme.s4
                    readonly property real barWidth: Math.max(1, Math.floor(plotWidth * 7 / 365) - 2)
                    function xOf(fraction) { return plotLeft + plotWidth * fraction }
                    // Dots, and bars standing on the baseline
                    function drawRow(ctx, row, baseline, plotHeight) {
                        ctx.fillStyle = Theme.accent
                        for (const x of row.dots) {
                            ctx.beginPath(); ctx.arc(xOf(x), baseline - 2.5, 2.5, 0, 2 * Math.PI); ctx.fill()
                        }
                        for (const bar of row.bars) {
                            const h = Math.max(2, bar[1] * plotHeight)
                            ctx.fillRect(Math.round(xOf(bar[0]) - barWidth / 2), baseline - h, barWidth, h)
                        }
                    }
                    function drawDivider(ctx, top, bottom) {
                        const x = Math.round(xOf(181 / 365)) + 0.5   // 1 July
                        ctx.strokeStyle = Theme.textFaint
                        ctx.lineWidth = 1
                        ctx.setLineDash([2, 3])
                        ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, bottom); ctx.stroke()
                        ctx.setLineDash([])
                    }
                    Rectangle { width: 1; height: parent.height; color: Theme.border }
                    PLabel {
                        objectName: "yearsDetailEmpty"
                        visible: !yearsDetail.showing
                        x: Theme.s4; y: Theme.s4
                        width: parent.width - Theme.s4 * 2
                        wrapMode: Text.WordWrap
                        kind: "caption"
                        text: qsTr("Select a species to see when you saw it each year.")
                    }
                    ColumnLayout {
                        visible: yearsDetail.showing
                        anchors.fill: parent
                        anchors.topMargin: Theme.s3
                        anchors.leftMargin: 1
                        spacing: 0
                        PLabel {
                            objectName: "yearsDetailName"
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            Layout.rightMargin: Theme.s4
                            kind: "title"
                            elide: Text.ElideRight
                            text: yearsDetail.detail.name || ""
                        }
                        PLabel {
                            objectName: "yearsDetailSummary"
                            Layout.fillWidth: true
                            Layout.leftMargin: Theme.s4
                            kind: "caption"
                            color: Theme.textMuted
                            text: yearsDetail.detail.summary || ""
                        }
                        // Pinned: the halves, the months, and all years with the record dates
                        Canvas {
                            id: seasonHeader
                            objectName: "seasonHeader"
                            Layout.fillWidth: true
                            Layout.topMargin: Theme.s3
                            Layout.preferredHeight: Theme.grid(150)
                            readonly property real allTop: Theme.grid(34)
                            readonly property real allBaseline: Theme.grid(92)
                            property var tickBoxes: []
                            onWidthChanged: requestPaint()
                            Connections { target: yearsDetail; function onDetailChanged() { seasonHeader.requestPaint() } }
                            onPaint: {
                                const ctx = getContext("2d")
                                ctx.reset()
                                const detail = yearsDetail.detail
                                if (detail.name === undefined)
                                    return
                                const left = yearsDetail.plotLeft, right = left + yearsDetail.plotWidth
                                const july = yearsDetail.xOf(181 / 365)
                                ctx.font = Theme.sizeCaption + "px '" + Theme.fontUi + "'"
                                ctx.textAlign = "center"
                                ctx.fillStyle = Theme.text
                                ctx.fillText(qsTr("Jan–Jun"), (left + july) / 2, Theme.sizeCaption)
                                ctx.fillText(qsTr("Jul–Dec"), (july + right) / 2, Theme.sizeCaption)
                                ctx.fillStyle = Theme.textMuted
                                const starts = [1, 32, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335, 366]
                                const initials = "JFMAMJJASOND"
                                for (let m = 0; m < 12; m++)
                                    ctx.fillText(initials[m], yearsDetail.xOf((starts[m] - 1 + (starts[m + 1] - starts[m]) / 2) / 365), Theme.sizeCaption * 2 + 4)
                                yearsDetail.drawDivider(ctx, Theme.sizeCaption * 2 + 8, height)
                                ctx.textAlign = "left"
                                ctx.fillStyle = Theme.text
                                ctx.fillText(qsTr("All years"), Theme.s4, allTop + Theme.sizeCaption)
                                yearsDetail.drawRow(ctx, detail.allYears, allBaseline, allBaseline - allTop - Theme.sizeCaption - 4)
                                // The record dates: a tick each, labeled on the first line that's free
                                const baseline = allBaseline
                                const tickBottom = baseline + 5
                                const ends = [-1e9, -1e9]
                                const boxes = []
                                ctx.strokeStyle = Theme.text
                                ctx.lineWidth = 1
                                for (const tick of detail.ticks) {
                                    const x = Math.round(yearsDetail.xOf(tick.x)) + 0.5
                                    ctx.beginPath(); ctx.moveTo(x, baseline + 1); ctx.lineTo(x, tickBottom); ctx.stroke()
                                    const w = ctx.measureText(tick.label).width
                                    const lx = Math.max(0, Math.min(x - w / 2, width - w))
                                    const line = lx >= ends[0] + 6 ? 0 : lx >= ends[1] + 6 ? 1 : -1
                                    let box = { x: x - 4, y: baseline, w: 8, h: tickBottom - baseline, text: tick.tooltip }
                                    if (line >= 0) {
                                        const top = tickBottom + 2 + line * (Theme.sizeCaption + 4)
                                        ctx.fillText(tick.label, lx, top + Theme.sizeCaption)
                                        ends[line] = lx + w
                                        box = { x: Math.min(box.x, lx), y: baseline, w: Math.max(box.x + box.w, lx + w) - Math.min(box.x, lx),
                                                h: top + Theme.sizeCaption + 4 - baseline, text: tick.tooltip }
                                    }
                                    boxes.push(box)
                                }
                                tickBoxes = boxes
                            }
                            HoverHandler {
                                onPointChanged: {
                                    let text = ""
                                    for (const box of seasonHeader.tickBoxes)
                                        if (point.position.x >= box.x && point.position.x <= box.x + box.w
                                                && point.position.y >= box.y && point.position.y <= box.y + box.h)
                                            text = box.text.replace("\n", " · ")
                                    yearsCard.hoverText = text
                                }
                                onHoveredChanged: if (!hovered) yearsCard.hoverText = ""
                            }
                        }
                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                        // The years, newest first, on one scale
                        ListView {
                            id: seasonYears
                            objectName: "seasonYears"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: yearsDetail.detail.years || []
                            boundsBehavior: Flickable.StopAtBounds
                            B.ScrollBar.vertical: B.ScrollBar {}
                            onModelChanged: positionViewAtBeginning()   // a new species starts at the newest year
                            delegate: Item {
                                id: seasonRow
                                required property var modelData
                                width: ListView.view.width
                                height: Theme.grid(24)
                                PLabel {
                                    x: Theme.s4
                                    anchors.bottom: parent.bottom
                                    anchors.bottomMargin: 2
                                    kind: "caption"
                                    font.family: Theme.fontNum
                                    color: seasonRow.modelData.seen ? Theme.text : Theme.textFaint
                                    text: seasonRow.modelData.year
                                }
                                Canvas {
                                    anchors.fill: parent
                                    onWidthChanged: requestPaint()
                                    Component.onCompleted: requestPaint()
                                    onPaint: {
                                        const ctx = getContext("2d")
                                        ctx.reset()
                                        yearsDetail.drawDivider(ctx, 0, height)
                                        yearsDetail.drawRow(ctx, seasonRow.modelData, height - 4, height - 6)
                                    }
                                }
                                HoverHandler {
                                    onHoveredChanged: yearsCard.hoverText = hovered ? seasonRow.modelData.tooltip : ""
                                }
                            }
                        }
                    }
                }
                    }
                }
            }

            // ------------------------------------------------------------ timeline
            Card {
                id: timelineCard
                objectName: "timelineReport"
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
                        spacing: Theme.s2
                        Column {
                            Layout.fillWidth: true
                            PLabel { width: parent.width; kind: "title"; text: qsTr("Timeline"); elide: Text.ElideRight }
                            PLabel {
                                objectName: "timelineSummary"
                                width: parent.width
                                kind: "caption"
                                elide: Text.ElideRight
                                text: special.timeline.error !== "" ? special.timeline.error : special.timeline.summary
                                color: special.timeline.error !== "" ? Theme.warning : Theme.textMuted
                            }
                        }
                        PButton {
                            compact: true
                            variant: "ghost"
                            iconName: "sliders-horizontal"
                            text: qsTr("Edit query")
                            onClicked: shell.go("reports")
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }

                    // The life list growing: a step line, milestones as dots
                    Canvas {
                        id: lifeChart
                        objectName: "lifeChart"
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.grid(200)
                        readonly property var points: special.timeline.lifeListPoints
                        readonly property var milestones: special.timeline.milestonePoints
                        readonly property var years: special.timeline.years
                        readonly property real plotLeft: Theme.s4 + Theme.grid(40)
                        readonly property real plotRight: width - Theme.s4
                        readonly property real plotTop: Theme.s4
                        readonly property real plotBottom: height - Theme.s5 - Theme.s2
                        readonly property real spanX: points.length ? Math.max(1, points[points.length - 1][0]) : 1
                        readonly property real spanY: points.length ? Math.max(1, points[points.length - 1][1]) : 1
                        function xOf(x) { return plotLeft + (plotRight - plotLeft) * x / spanX }
                        function yOf(y) { return plotBottom - (plotBottom - plotTop) * y / spanY }
                        onPointsChanged: requestPaint()
                        onWidthChanged: requestPaint()
                        onHeightChanged: requestPaint()
                        onPaint: {
                            const ctx = getContext("2d")
                            ctx.reset()
                            if (points.length === 0)
                                return
                            // Gridlines at quarter heights, labeled with the life list
                            ctx.strokeStyle = Theme.border
                            ctx.fillStyle = Theme.textFaint
                            ctx.lineWidth = 1
                            ctx.font = Theme.sizeCaption + "px '" + Theme.fontNum + "'"
                            ctx.textAlign = "right"
                            for (let i = 0; i <= 4; i++) {
                                const value = Math.round(spanY * i / 4)
                                const y = Math.round(yOf(value)) + 0.5
                                ctx.beginPath(); ctx.moveTo(plotLeft, y); ctx.lineTo(plotRight, y); ctx.stroke()
                                ctx.fillText(value.toLocaleString(Qt.locale("en_US"), "f", 0), plotLeft - Theme.s2, y + 4)
                            }
                            // Area under the line: the accent at the soft tint
                            ctx.beginPath()
                            ctx.moveTo(xOf(0), yOf(0))
                            let lastY = 0
                            for (const point of points) {
                                ctx.lineTo(xOf(point[0]), yOf(lastY))
                                ctx.lineTo(xOf(point[0]), yOf(point[1]))
                                lastY = point[1]
                            }
                            ctx.lineTo(xOf(spanX), yOf(lastY))
                            ctx.lineTo(xOf(spanX), yOf(0))
                            ctx.closePath()
                            ctx.fillStyle = Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.12)
                            ctx.fill()
                            // The line
                            ctx.beginPath()
                            ctx.moveTo(xOf(0), yOf(0))
                            lastY = 0
                            for (const point of points) {
                                ctx.lineTo(xOf(point[0]), yOf(lastY))
                                ctx.lineTo(xOf(point[0]), yOf(point[1]))
                                lastY = point[1]
                            }
                            ctx.lineTo(xOf(spanX), yOf(lastY))
                            ctx.strokeStyle = Theme.accent
                            ctx.lineWidth = 2
                            ctx.stroke()
                            // Milestones
                            ctx.fillStyle = Theme.info
                            ctx.textAlign = "left"
                            for (const milestone of milestones) {
                                const x = xOf(milestone[0])
                                const y = yOf(milestone[1])
                                ctx.beginPath(); ctx.arc(x, y, 4, 0, 2 * Math.PI); ctx.fill()
                            }
                            // First and last years
                            ctx.fillStyle = Theme.textMuted
                            ctx.textAlign = "left"
                            ctx.fillText(String(years[0]), plotLeft, height - Theme.s2)
                            ctx.textAlign = "right"
                            ctx.fillText(String(years[1]), plotRight, height - Theme.s2)
                        }
                        // Pointing shows the life list on that day, or a milestone
                        HoverHandler {
                            id: chartHover
                            onPointChanged: {
                                const points = lifeChart.points
                                if (points.length === 0) { chartText.text = ""; return }
                                const x = (point.position.x - lifeChart.plotLeft) / (lifeChart.plotRight - lifeChart.plotLeft) * lifeChart.spanX
                                let near = ""
                                for (const milestone of lifeChart.milestones) {
                                    if (Math.abs(lifeChart.xOf(milestone[0]) - point.position.x) < 6
                                            && Math.abs(lifeChart.yOf(milestone[1]) - point.position.y) < 10)
                                        near = qsTr("Species #%1: %2, %3").arg(milestone[1].toLocaleString(Qt.locale("en_US"), "f", 0)).arg(milestone[2]).arg(milestone[3])
                                }
                                if (near !== "") { chartText.text = near; return }
                                let count = 0
                                for (const p of points) { if (p[0] <= x) count = p[1]; else break }
                                chartText.text = qsTr("Life list: %1").arg(count.toLocaleString(Qt.locale("en_US"), "f", 0))
                            }
                            onHoveredChanged: if (!hovered) chartText.text = ""
                        }
                        PLabel {
                            id: chartText
                            x: lifeChart.plotLeft + Theme.s2
                            y: lifeChart.plotTop
                            kind: "caption"
                            color: Theme.text
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.margins: Theme.s3
                        Layout.leftMargin: Theme.s4
                        Layout.rightMargin: Theme.s4
                        spacing: Theme.s2
                        Repeater {
                            model: [{ key: "YEARS", label: qsTr("Years") }, { key: "DAYS", label: qsTr("Days") }]
                            PButton {
                                required property var modelData
                                objectName: "timelineMode_" + modelData.key
                                compact: true
                                variant: special.timeline.mode === modelData.key ? "primary" : "secondary"
                                text: modelData.label
                                onClicked: special.timeline.setMode(modelData.key)
                            }
                        }
                        PLabel { kind: "caption"; text: qsTr("Sort"); Layout.leftMargin: Theme.s3 }
                        PComboBox {
                            objectName: "timelineSort"
                            Layout.preferredWidth: Theme.grid(160)
                            implicitHeight: Theme.controlHCompact
                            model: special.timeline.sorts.map(s => s[1])
                            currentIndex: special.timeline.sorts.findIndex(s => s[0] === special.timeline.sort)
                            onActivated: i => special.timeline.setSort(special.timeline.sorts[i][0])
                        }
                        PCheckBox {
                            objectName: "timelineLifersOnly"
                            text: qsTr("Lifers only")
                            checked: special.timeline.lifersOnly
                            onToggled: special.timeline.setLifersOnly(checked)
                        }
                        Item { Layout.fillWidth: true }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 0
                        ListView {
                            id: periods
                            objectName: "timelinePeriods"
                            Layout.fillWidth: true
                            Layout.minimumWidth: Theme.grid(320)
                            Layout.fillHeight: true
                            clip: true
                            model: special.timeline.rows
                            currentIndex: special.timeline.selected
                            highlightMoveDuration: 0
                            keyNavigationEnabled: false
                            boundsBehavior: Flickable.StopAtBounds
                            reuseItems: true
                            B.ScrollBar.vertical: B.ScrollBar {}
                            onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                            readonly property int page: Math.max(1, Math.floor(height / Theme.rowH) - 1)
                            Keys.onPressed: event => {
                                const index = special.timeline.selected
                                if (event.key === Qt.Key_Down) special.timeline.step(index, 1)
                                else if (event.key === Qt.Key_Up) special.timeline.step(index, -1)
                                else if (event.key === Qt.Key_PageDown) special.timeline.step(index, page)
                                else if (event.key === Qt.Key_PageUp) special.timeline.step(index, -page)
                                else if (event.key === Qt.Key_Home) special.timeline.step(-1, 1)
                                else if (event.key === Qt.Key_End) special.timeline.step(count, -1)
                                else return
                                event.accepted = true
                            }
                            delegate: Rectangle {
                                id: periodRow
                                required property int index
                                required property bool heading
                                required property string label
                                required property string place
                                required property int count
                                required property int lifers
                                required property real fraction
                                readonly property bool selected: index === special.timeline.selected
                                width: ListView.view.width
                                height: Theme.rowH
                                color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                     : periodHover.hovered && !heading ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                                Rectangle { visible: periodRow.selected; width: 2; height: parent.height; color: periods.activeFocus ? Theme.accent : Theme.borderStrong }
                                HoverHandler { id: periodHover; enabled: !periodRow.heading }
                                TapHandler { enabled: !periodRow.heading; onTapped: { special.timeline.select(periodRow.index); periods.forceActiveFocus() } }
                                PLabel {
                                    visible: periodRow.heading
                                    anchors.left: parent.left
                                    anchors.leftMargin: Theme.s4
                                    anchors.bottom: parent.bottom
                                    anchors.bottomMargin: Theme.s1
                                    kind: "caption"
                                    font.weight: Font.DemiBold
                                    text: periodRow.label
                                }
                                RowLayout {
                                    visible: !periodRow.heading
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.s4
                                    anchors.rightMargin: Theme.s4
                                    spacing: Theme.s3
                                    PLabel {
                                        Layout.preferredWidth: special.timeline.mode === "DAYS" ? Theme.grid(104) : Theme.grid(48)
                                        kind: "num"
                                        text: periodRow.label
                                    }
                                    PLabel {
                                        Layout.fillWidth: true
                                        kind: "caption"
                                        elide: Text.ElideRight
                                        text: periodRow.place
                                    }
                                    PProgressBar {
                                        Layout.preferredWidth: Theme.grid(160)
                                        value: periodRow.fraction
                                    }
                                    PLabel {
                                        Layout.preferredWidth: Theme.grid(48)
                                        kind: "num"
                                        horizontalAlignment: Text.AlignRight
                                        text: periodRow.count.toLocaleString(Qt.locale("en_US"), "f", 0)
                                    }
                                    Item {
                                        Layout.preferredWidth: Theme.grid(72)
                                        Layout.preferredHeight: Theme.pillH
                                        Badge {
                                            anchors.right: parent.right
                                            anchors.verticalCenter: parent.verticalCenter
                                            visible: periodRow.lifers > 0
                                            tone: Theme.positive
                                            text: "+" + periodRow.lifers.toLocaleString(Qt.locale("en_US"), "f", 0) + " " + qsTr("new")
                                        }
                                    }
                                }
                            }
                        }
                        Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }
                        ColumnLayout {
                            Layout.preferredWidth: Theme.grid(260)
                            Layout.minimumWidth: Theme.grid(260)
                            Layout.maximumWidth: Theme.grid(260)
                            Layout.fillHeight: true
                            spacing: Theme.s1
                            SectionHeader {
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.s4
                                Layout.topMargin: Theme.s3
                                text: special.timeline.selectedLabel !== "" ? special.timeline.selectedLabel : qsTr("Species")
                            }
                            PLabel {
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.s4
                                Layout.rightMargin: Theme.s4
                                visible: special.timeline.selected < 0
                                kind: "caption"
                                wrapMode: Text.WordWrap
                                text: qsTr("Choose a year or day to see its species, lifers first.")
                            }
                            ListView {
                                objectName: "periodSpecies"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                model: special.timeline.periodSpecies
                                boundsBehavior: Flickable.StopAtBounds
                                reuseItems: true
                                B.ScrollBar.vertical: B.ScrollBar {}
                                delegate: Item {
                                    id: periodSpeciesRow
                                    required property string name
                                    required property bool lifer
                                    width: ListView.view.width
                                    height: Theme.rowHDense
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: Theme.s4
                                        anchors.rightMargin: Theme.s4
                                        spacing: Theme.s2
                                        PLabel { Layout.fillWidth: true; text: periodSpeciesRow.name; elide: Text.ElideRight }
                                        Badge { visible: periodSpeciesRow.lifer; text: qsTr("Lifer"); tone: Theme.positive }
                                    }
                                }
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border; visible: footnote.text !== "" }
                    PLabel {
                        id: footnote
                        objectName: "timelineFootnote"
                        visible: text !== ""
                        Layout.fillWidth: true
                        Layout.margins: Theme.s2
                        Layout.leftMargin: Theme.s4
                        Layout.rightMargin: Theme.s4
                        kind: "caption"
                        wrapMode: Text.WordWrap
                        text: special.timeline.footnote
                    }
                }
            }

            // ------------------------------------------------------------ total ticks
            Card {
                id: ticksCard
                objectName: "ticksReport"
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
                        spacing: Theme.s2
                        Column {
                            Layout.fillWidth: true
                            PLabel { width: parent.width; kind: "title"; text: qsTr("Total ticks"); elide: Text.ElideRight }
                            PLabel {
                                objectName: "ticksSummary"
                                width: parent.width
                                kind: "caption"
                                elide: Text.ElideRight
                                text: special.ticks.error !== "" ? special.ticks.error : special.ticks.summary
                                color: special.ticks.error !== "" ? Theme.warning : Theme.textMuted
                            }
                        }
                        PButton {
                            compact: true
                            variant: "ghost"
                            iconName: "sliders-horizontal"
                            text: qsTr("Edit query")
                            onClicked: shell.go("reports")
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.margins: Theme.s3
                        Layout.leftMargin: Theme.s4
                        Layout.rightMargin: Theme.s4
                        spacing: Theme.s2
                        PLabel { kind: "caption"; text: qsTr("Count by") }
                        Repeater {
                            model: special.ticks.kinds
                            PButton {
                                required property var modelData
                                objectName: "ticksKind_" + modelData[0]
                                compact: true
                                variant: special.ticks.kind === modelData[0] ? "primary" : "secondary"
                                text: modelData[1]
                                onClicked: special.ticks.setKind(modelData[0])
                            }
                        }
                        KeyHint { keys: "Ctrl+G"; subtle: true }
                        Item { Layout.fillWidth: true }
                        Repeater {
                            model: [{ map: true, label: qsTr("Map"), icon: "map" }, { map: false, label: qsTr("List"), icon: "list" }]
                            PButton {
                                required property var modelData
                                objectName: "ticksView_" + (modelData.map ? "map" : "list")
                                compact: true
                                iconName: modelData.icon
                                variant: root.ticksMapShown === modelData.map ? "primary" : "secondary"
                                text: modelData.label
                                onClicked: root.ticksMapShown = modelData.map
                            }
                        }
                        KeyHint { keys: "Ctrl+M"; subtle: true }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.margins: Theme.s3
                        Layout.leftMargin: Theme.s4
                        Layout.rightMargin: Theme.s4
                        spacing: Theme.s4
                        KpiCard {
                            objectName: "ticksTotal"
                            Layout.preferredWidth: Theme.grid(160)
                            label: qsTr("Total ticks")
                            value: special.ticks.total !== "" ? special.ticks.total : "–"
                        }
                        PLabel {
                            Layout.fillWidth: true
                            kind: "caption"
                            wrapMode: Text.WordWrap
                            text: special.ticks.explanation
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 0
                        StackLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: Theme.grid(320)
                            Layout.fillHeight: true
                            currentIndex: root.ticksMapShown ? 0 : 1
                            Item {
                                id: ticksMapView
                                ChoroplethMap {
                                    id: ticksMap
                                    objectName: "ticksMap"
                                    anchors.fill: parent
                                    focus: true
                                    mapLayer: special.ticks.mapLayer
                                    selectedCode: special.ticks.selectedCode
                                    ramp: Theme.mapRamp
                                    seaColor: Theme.mapSea
                                    zeroColor: Theme.mapZero
                                    noDataColor: Theme.mapNoData
                                    borderColor: Theme.border
                                    hoverColor: Theme.textMuted
                                    selectedColor: Theme.text
                                    onRegionClicked: code => special.ticks.selectCode(code)
                                    Keys.onPressed: event => {
                                        const step = Theme.grid(64)
                                        if (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal) zoomIn()
                                        else if (event.key === Qt.Key_Minus) zoomOut()
                                        else if (event.key === Qt.Key_0) resetView()
                                        else if (event.key === Qt.Key_Left) pan(-step, 0)
                                        else if (event.key === Qt.Key_Right) pan(step, 0)
                                        else if (event.key === Qt.Key_Up) pan(0, -step)
                                        else if (event.key === Qt.Key_Down) pan(0, step)
                                        else return
                                        event.accepted = true
                                    }
                                }
                                // What the pointer is over
                                Rectangle {
                                    objectName: "ticksMapHover"
                                    visible: ticksMap.hoveredName !== ""
                                    x: Theme.s3
                                    y: Theme.s3
                                    width: hoverRow.implicitWidth + Theme.s3 * 2
                                    height: Theme.controlHCompact
                                    radius: Theme.radiusMd
                                    color: Theme.surface2
                                    border.color: Theme.border
                                    RowLayout {
                                        id: hoverRow
                                        anchors.centerIn: parent
                                        spacing: Theme.s2
                                        PLabel { text: ticksMap.hoveredName }
                                        PLabel {
                                            kind: ticksMap.hoveredCount >= 0 ? "num" : "caption"
                                            color: Theme.textMuted
                                            text: ticksMap.hoveredCount < 0 ? qsTr("No data")
                                                : ticksMap.hoveredCount === 1 ? qsTr("1 species")
                                                : qsTr("%1 species").arg(ticksMap.hoveredCount.toLocaleString(Qt.locale("en_US"), "f", 0))
                                        }
                                    }
                                }
                                // Zoom
                                Column {
                                    anchors.right: parent.right
                                    anchors.top: parent.top
                                    anchors.margins: Theme.s3
                                    spacing: Theme.s1
                                    PIconButton { objectName: "ticksMapZoomIn"; iconName: "plus"; tip: qsTr("Zoom in (+)"); onClicked: ticksMap.zoomIn() }
                                    PIconButton { objectName: "ticksMapZoomOut"; iconName: "minus"; tip: qsTr("Zoom out (−)"); onClicked: ticksMap.zoomOut() }
                                    PIconButton { iconName: "maximize"; tip: qsTr("The whole world (0)"); onClicked: ticksMap.resetView() }
                                }
                                // Legend: the count ramp, then the two kinds of uncolored land
                                Rectangle {
                                    objectName: "ticksMapLegend"
                                    anchors.left: parent.left
                                    anchors.bottom: parent.bottom
                                    anchors.margins: Theme.s3
                                    width: legend.implicitWidth + Theme.s3 * 2
                                    height: legend.implicitHeight + Theme.s3 * 2
                                    radius: Theme.radiusMd
                                    color: Theme.surface2
                                    border.color: Theme.border
                                    ColumnLayout {
                                        id: legend
                                        anchors.centerIn: parent
                                        spacing: Theme.s2
                                        PLabel { kind: "overline"; text: qsTr("Species") }
                                        Rectangle {
                                            Layout.preferredWidth: Theme.grid(180)
                                            Layout.preferredHeight: Theme.s2
                                            radius: 2
                                            visible: special.ticks.mapLayer.maximumCount > 0
                                            gradient: Gradient {
                                                orientation: Gradient.Horizontal
                                                GradientStop { position: 0.0; color: Theme.mapRamp[0] }
                                                GradientStop { position: 0.25; color: Theme.mapRamp[1] }
                                                GradientStop { position: 0.5; color: Theme.mapRamp[2] }
                                                GradientStop { position: 0.75; color: Theme.mapRamp[3] }
                                                GradientStop { position: 1.0; color: Theme.mapRamp[4] }
                                            }
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            visible: special.ticks.mapLayer.maximumCount > 0
                                            PLabel { kind: "num"; color: Theme.textMuted; text: special.ticks.mapLayer.minimumCount.toLocaleString(Qt.locale("en_US"), "f", 0) }
                                            Item { Layout.fillWidth: true }
                                            PLabel { kind: "num"; color: Theme.textMuted; text: special.ticks.mapLayer.maximumCount.toLocaleString(Qt.locale("en_US"), "f", 0) }
                                        }
                                        RowLayout {
                                            spacing: Theme.s2
                                            Rectangle { width: Theme.s3; height: Theme.s3; radius: 2; color: Theme.mapZero; border.color: Theme.borderStrong }
                                            PLabel { kind: "caption"; text: qsTr("None seen") }
                                            Rectangle { Layout.leftMargin: Theme.s2; width: Theme.s3; height: Theme.s3; radius: 2; color: Theme.mapNoData; border.color: Theme.border }
                                            PLabel { kind: "caption"; text: qsTr("No map data") }
                                        }
                                    }
                                }
                            }
                            ListView {
                                id: ticksPlaces
                                objectName: "ticksPlaces"
                                clip: true
                                model: special.ticks.rows
                                currentIndex: special.ticks.selected
                                highlightMoveDuration: 0
                                keyNavigationEnabled: false
                                boundsBehavior: Flickable.StopAtBounds
                                reuseItems: true
                                B.ScrollBar.vertical: B.ScrollBar {}
                                onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                                readonly property int page: Math.max(1, Math.floor(height / Theme.rowH) - 1)
                                Keys.onPressed: event => {
                                    const index = special.ticks.selected
                                    if (event.key === Qt.Key_Down) special.ticks.step(index, 1)
                                    else if (event.key === Qt.Key_Up) special.ticks.step(index, -1)
                                    else if (event.key === Qt.Key_PageDown) special.ticks.step(index, page)
                                    else if (event.key === Qt.Key_PageUp) special.ticks.step(index, -page)
                                    else if (event.key === Qt.Key_Home) special.ticks.select(0)
                                    else if (event.key === Qt.Key_End) special.ticks.select(count - 1)
                                    else return
                                    event.accepted = true
                                }
                                EmptyState {
                                    anchors.centerIn: parent
                                    visible: ticksPlaces.count === 0 && special.ticks.error === "" && special.ticks.summary !== ""
                                    iconName: "map-pin"
                                    title: qsTr("Nothing to count")
                                    text: special.ticks.summary
                                }
                                delegate: Rectangle {
                                    id: ticksRow
                                    required property int index
                                    required property string name
                                    required property int count
                                    required property real fraction
                                    readonly property bool selected: index === special.ticks.selected
                                    width: ListView.view.width
                                    height: Theme.rowH
                                    color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                         : ticksHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                                    Rectangle { visible: ticksRow.selected; width: 2; height: parent.height; color: ticksPlaces.activeFocus ? Theme.accent : Theme.borderStrong }
                                    HoverHandler { id: ticksHover }
                                    TapHandler { onTapped: { special.ticks.select(ticksRow.index); ticksPlaces.forceActiveFocus() } }
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: Theme.s4
                                        anchors.rightMargin: Theme.s4
                                        spacing: Theme.s3
                                        PLabel {
                                            Layout.fillWidth: true
                                            elide: Text.ElideRight
                                            text: ticksRow.name
                                        }
                                        PProgressBar {
                                            Layout.preferredWidth: Theme.grid(160)
                                            value: ticksRow.fraction
                                        }
                                        PLabel {
                                            Layout.preferredWidth: Theme.grid(48)
                                            kind: "num"
                                            horizontalAlignment: Text.AlignRight
                                            text: ticksRow.count.toLocaleString(Qt.locale("en_US"), "f", 0)
                                        }
                                    }
                                }
                            }
                        }
                        Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }
                        ColumnLayout {
                            Layout.preferredWidth: Theme.grid(260)
                            Layout.minimumWidth: Theme.grid(260)
                            Layout.maximumWidth: Theme.grid(260)
                            Layout.fillHeight: true
                            spacing: Theme.s1
                            SectionHeader {
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.s4
                                Layout.topMargin: Theme.s3
                                text: special.ticks.selectedName !== "" ? special.ticks.selectedName : qsTr("Species")
                            }
                            PLabel {
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.s4
                                Layout.rightMargin: Theme.s4
                                visible: special.ticks.selected < 0
                                kind: "caption"
                                wrapMode: Text.WordWrap
                                text: qsTr("Choose a location to see the species counted there.")
                            }
                            ListView {
                                objectName: "ticksSpecies"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                model: special.ticks.species
                                boundsBehavior: Flickable.StopAtBounds
                                reuseItems: true
                                B.ScrollBar.vertical: B.ScrollBar {}
                                delegate: Item {
                                    id: ticksSpeciesRow
                                    required property string name
                                    required property string scientific
                                    width: ListView.view.width
                                    height: Theme.rowHDense
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: Theme.s4
                                        anchors.rightMargin: Theme.s4
                                        spacing: Theme.s2
                                        PLabel { Layout.fillWidth: true; text: ticksSpeciesRow.name; elide: Text.ElideRight }
                                        PLabel {
                                            Layout.maximumWidth: Theme.grid(100)
                                            visible: ticksSpeciesRow.scientific !== ""
                                            kind: "caption"
                                            font.italic: true
                                            elide: Text.ElideRight
                                            text: ticksSpeciesRow.scientific
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            // ------------------------------------------------------------ the lifers map
            Card {
                id: lifersCard
                objectName: "lifersReport"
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
                        spacing: Theme.s2
                        PButton {
                            objectName: "lifersBack"
                            visible: root.lifers.country !== ""
                            compact: true
                            variant: "secondary"
                            iconName: "chevron-left"
                            text: qsTr("Back to world")
                            onClicked: root.lifers.back()
                        }
                        Column {
                            Layout.fillWidth: true
                            PLabel {
                                width: parent.width
                                kind: "title"
                                elide: Text.ElideRight
                                text: root.lifers.country !== "" ? qsTr("Lifers map: %1").arg(root.lifers.countryName) : qsTr("Lifers map")
                            }
                            PLabel {
                                objectName: "lifersSummary"
                                width: parent.width
                                kind: "caption"
                                elide: Text.ElideRight
                                text: root.lifers.error !== "" ? root.lifers.error : root.lifers.summary
                                color: root.lifers.error !== "" ? Theme.warning : Theme.textMuted
                            }
                        }
                        PButton {
                            compact: true
                            variant: "ghost"
                            iconName: "sliders-horizontal"
                            text: qsTr("Edit query")
                            onClicked: shell.go("reports")
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.margins: Theme.s3
                        Layout.leftMargin: Theme.s4
                        Layout.rightMargin: Theme.s4
                        spacing: Theme.s4
                        PCheckBox {
                            objectName: "lifersHideRarities"
                            text: qsTr("Hide rarities")
                            checked: root.lifers.hideRarities
                            onToggled: root.lifers.setHideRarities(checked)
                        }
                        PCheckBox {
                            objectName: "lifersEndemicsOnly"
                            text: qsTr("Endemics only")
                            enabled: !root.lifers.families
                            checked: root.lifers.endemicsOnly && !root.lifers.families
                            onToggled: root.lifers.setEndemicsOnly(checked)
                        }
                        PCheckBox {
                            objectName: "lifersFamilies"
                            text: qsTr("Families")
                            checked: root.lifers.families
                            onToggled: root.lifers.setFamilies(checked)
                        }
                        Item { Layout.fillWidth: true }
                        Repeater {
                            model: [{ map: true, label: qsTr("Map"), icon: "map" }, { map: false, label: qsTr("List"), icon: "list" }]
                            PButton {
                                required property var modelData
                                objectName: "lifersView_" + (modelData.map ? "map" : "list")
                                compact: true
                                iconName: modelData.icon
                                variant: root.lifersMapShown === modelData.map ? "primary" : "secondary"
                                text: modelData.label
                                onClicked: root.lifersMapShown = modelData.map
                            }
                        }
                        KeyHint { keys: "Ctrl+M"; subtle: true }
                    }
                    Rectangle {
                        objectName: "lifersNote"
                        Layout.fillWidth: true
                        Layout.preferredHeight: noteText.implicitHeight + Theme.s3 * 2
                        visible: root.lifers.note !== ""
                        color: Theme.soft(Theme.warning)
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: Theme.s4
                            anchors.rightMargin: Theme.s4
                            spacing: Theme.s2
                            PIcon { name: "triangle-alert"; color: Theme.warning; size: Theme.grid(16) }
                            PLabel {
                                id: noteText
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                text: root.lifers.note
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 0
                        StackLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: Theme.grid(320)
                            Layout.fillHeight: true
                            currentIndex: root.lifersMapShown ? 0 : 1
                            Item {
                                ChoroplethMap {
                                    id: lifersMap
                                    objectName: "lifersMap"
                                    anchors.fill: parent
                                    focus: true
                                    mapLayer: root.lifers.mapLayer
                                    selectedCode: root.lifers.selectedCode
                                    ramp: Theme.mapRamp
                                    seaColor: Theme.mapSea
                                    zeroColor: Theme.mapZero
                                    noDataColor: Theme.mapNoData
                                    borderColor: Theme.border
                                    hoverColor: Theme.textMuted
                                    selectedColor: Theme.text
                                    onRegionClicked: code => root.lifers.select(code)
                                    onRegionDoubleClicked: code => root.lifers.drill(code)
                                    Keys.onPressed: event => {
                                        const step = Theme.grid(64)
                                        if (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal) zoomIn()
                                        else if (event.key === Qt.Key_Minus) zoomOut()
                                        else if (event.key === Qt.Key_0) resetView()
                                        else if (event.key === Qt.Key_Left) pan(-step, 0)
                                        else if (event.key === Qt.Key_Right) pan(step, 0)
                                        else if (event.key === Qt.Key_Up) pan(0, -step)
                                        else if (event.key === Qt.Key_Down) pan(0, step)
                                        else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) root.lifers.drill(root.lifers.selectedCode)
                                        else return
                                        event.accepted = true
                                    }
                                }
                                // What the pointer is over, and whether it opens
                                Rectangle {
                                    objectName: "lifersMapHover"
                                    visible: lifersMap.hoveredName !== ""
                                    x: Theme.s3
                                    y: Theme.s3
                                    width: lifersHoverRow.implicitWidth + Theme.s3 * 2
                                    height: Theme.controlHCompact
                                    radius: Theme.radiusMd
                                    color: Theme.surface2
                                    border.color: Theme.border
                                    RowLayout {
                                        id: lifersHoverRow
                                        anchors.centerIn: parent
                                        spacing: Theme.s2
                                        PLabel { text: lifersMap.hoveredName }
                                        PLabel {
                                            kind: "caption"
                                            color: Theme.textMuted
                                            text: lifersMap.hoveredCount > 0 ? root.lifers.countText(lifersMap.hoveredCount) : qsTr("None")
                                        }
                                        PLabel {
                                            visible: root.lifers.drillable(lifersMap.hoveredCode)
                                            kind: "caption"
                                            color: Theme.textFaint
                                            text: qsTr("Double-click for states")
                                        }
                                    }
                                }
                                Column {
                                    anchors.right: parent.right
                                    anchors.top: parent.top
                                    anchors.margins: Theme.s3
                                    spacing: Theme.s1
                                    PIconButton { iconName: "plus"; tip: qsTr("Zoom in (+)"); onClicked: lifersMap.zoomIn() }
                                    PIconButton { iconName: "minus"; tip: qsTr("Zoom out (−)"); onClicked: lifersMap.zoomOut() }
                                    PIconButton {
                                        iconName: "maximize"
                                        tip: root.lifers.country !== "" ? qsTr("The whole country (0)") : qsTr("The whole world (0)")
                                        onClicked: lifersMap.resetView()
                                    }
                                }
                                Rectangle {
                                    objectName: "lifersMapLegend"
                                    anchors.left: parent.left
                                    anchors.bottom: parent.bottom
                                    anchors.margins: Theme.s3
                                    width: lifersLegend.implicitWidth + Theme.s3 * 2
                                    height: lifersLegend.implicitHeight + Theme.s3 * 2
                                    radius: Theme.radiusMd
                                    color: Theme.surface2
                                    border.color: Theme.border
                                    ColumnLayout {
                                        id: lifersLegend
                                        anchors.centerIn: parent
                                        spacing: Theme.s2
                                        PLabel { kind: "overline"; text: root.lifers.families ? qsTr("Families") : root.lifers.scoped ? qsTr("Possibilities") : qsTr("Possible lifers") }
                                        Rectangle {
                                            Layout.preferredWidth: Theme.grid(180)
                                            Layout.preferredHeight: Theme.s2
                                            radius: 2
                                            visible: root.lifers.mapLayer.maximumCount > 0
                                            gradient: Gradient {
                                                orientation: Gradient.Horizontal
                                                GradientStop { position: 0.0; color: Theme.mapRamp[0] }
                                                GradientStop { position: 0.25; color: Theme.mapRamp[1] }
                                                GradientStop { position: 0.5; color: Theme.mapRamp[2] }
                                                GradientStop { position: 0.75; color: Theme.mapRamp[3] }
                                                GradientStop { position: 1.0; color: Theme.mapRamp[4] }
                                            }
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            visible: root.lifers.mapLayer.maximumCount > 0
                                            PLabel { kind: "num"; color: Theme.textMuted; text: root.lifers.mapLayer.minimumCount.toLocaleString(Qt.locale("en_US"), "f", 0) }
                                            Item { Layout.fillWidth: true }
                                            PLabel { kind: "num"; color: Theme.textMuted; text: root.lifers.mapLayer.maximumCount.toLocaleString(Qt.locale("en_US"), "f", 0) }
                                        }
                                        RowLayout {
                                            spacing: Theme.s2
                                            Rectangle { width: Theme.s3; height: Theme.s3; radius: 2; color: Theme.mapZero; border.color: Theme.borderStrong }
                                            PLabel { kind: "caption"; text: qsTr("None") }
                                        }
                                    }
                                }
                            }
                            ListView {
                                id: lifersPlaces
                                objectName: "lifersPlaces"
                                clip: true
                                model: root.lifers.places
                                currentIndex: root.lifers.selectedIndex
                                highlightMoveDuration: 0
                                keyNavigationEnabled: false
                                boundsBehavior: Flickable.StopAtBounds
                                reuseItems: true
                                B.ScrollBar.vertical: B.ScrollBar {}
                                onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                                readonly property int page: Math.max(1, Math.floor(height / Theme.rowH) - 1)
                                Keys.onPressed: event => {
                                    const index = root.lifers.selectedIndex
                                    if (event.key === Qt.Key_Down) root.lifers.stepIndex(index, 1)
                                    else if (event.key === Qt.Key_Up) root.lifers.stepIndex(index, -1)
                                    else if (event.key === Qt.Key_PageDown) root.lifers.stepIndex(index, page)
                                    else if (event.key === Qt.Key_PageUp) root.lifers.stepIndex(index, -page)
                                    else if (event.key === Qt.Key_Home) root.lifers.selectIndex(0)
                                    else if (event.key === Qt.Key_End) root.lifers.selectIndex(count - 1)
                                    else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) root.lifers.drill(root.lifers.selectedCode)
                                    else return
                                    event.accepted = true
                                }
                                EmptyState {
                                    anchors.centerIn: parent
                                    visible: lifersPlaces.count === 0 && root.lifers.ready
                                    iconName: "map"
                                    title: qsTr("Nothing left to find")
                                    text: root.lifers.summary
                                }
                                delegate: Rectangle {
                                    id: lifersRow
                                    required property int index
                                    required property string code
                                    required property string name
                                    required property int count
                                    required property real fraction
                                    required property bool drillable
                                    readonly property bool selected: index === root.lifers.selectedIndex
                                    width: ListView.view.width
                                    height: Theme.rowH
                                    color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                                         : lifersRowHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
                                    Rectangle { visible: lifersRow.selected; width: 2; height: parent.height; color: lifersPlaces.activeFocus ? Theme.accent : Theme.borderStrong }
                                    HoverHandler { id: lifersRowHover }
                                    TapHandler {
                                        onTapped: { root.lifers.select(lifersRow.code); lifersPlaces.forceActiveFocus() }
                                        onDoubleTapped: root.lifers.drill(lifersRow.code)
                                    }
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: Theme.s4
                                        anchors.rightMargin: Theme.s4
                                        spacing: Theme.s3
                                        PLabel { Layout.fillWidth: true; elide: Text.ElideRight; text: lifersRow.name }
                                        PIconButton {
                                            visible: lifersRow.drillable
                                            iconName: "chevron-right"
                                            tip: qsTr("Its states (Enter)")
                                            onClicked: root.lifers.drill(lifersRow.code)
                                        }
                                        PProgressBar { Layout.preferredWidth: Theme.grid(160); value: lifersRow.fraction }
                                        PLabel {
                                            Layout.preferredWidth: Theme.grid(56)
                                            kind: "num"
                                            horizontalAlignment: Text.AlignRight
                                            text: lifersRow.count.toLocaleString(Qt.locale("en_US"), "f", 0)
                                        }
                                    }
                                }
                            }
                        }
                        Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }
                        ColumnLayout {
                            Layout.preferredWidth: Theme.grid(300)
                            Layout.minimumWidth: Theme.grid(300)
                            Layout.maximumWidth: Theme.grid(300)
                            Layout.fillHeight: true
                            spacing: Theme.s1
                            SectionHeader {
                                objectName: "lifersSelected"
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.s4
                                Layout.rightMargin: Theme.s4
                                Layout.topMargin: Theme.s3
                                text: root.lifers.selectedTitle !== "" ? root.lifers.selectedTitle : root.lifers.families ? qsTr("Families") : qsTr("Species")
                            }
                            PLabel {
                                Layout.fillWidth: true
                                Layout.leftMargin: Theme.s4
                                Layout.rightMargin: Theme.s4
                                visible: root.lifers.selectedCode === ""
                                kind: "caption"
                                wrapMode: Text.WordWrap
                                text: qsTr("Click a country or state on the map to see its possible lifers here.")
                            }
                            ListView {
                                objectName: "lifersSpecies"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                model: root.lifers.species
                                boundsBehavior: Flickable.StopAtBounds
                                reuseItems: true
                                B.ScrollBar.vertical: B.ScrollBar {}
                                delegate: Item {
                                    id: lifersSpeciesRow
                                    required property bool heading
                                    required property string name
                                    required property string scientific
                                    required property string status
                                    required property string tone
                                    required property string iucn
                                    width: ListView.view.width
                                    height: heading ? Theme.rowH : Theme.rowHDense
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: Theme.s4
                                        anchors.rightMargin: Theme.s4
                                        spacing: Theme.s2
                                        PLabel {
                                            Layout.fillWidth: !lifersSpeciesRow.heading
                                            Layout.maximumWidth: lifersSpeciesRow.width - Theme.s4 * 2
                                            Layout.alignment: lifersSpeciesRow.heading ? Qt.AlignBottom : Qt.AlignVCenter
                                            kind: lifersSpeciesRow.heading ? "overline" : "body"
                                            color: lifersSpeciesRow.heading ? Theme.textMuted : Theme.text
                                            elide: Text.ElideRight
                                            text: lifersSpeciesRow.name
                                        }
                                        PLabel {
                                            Layout.maximumWidth: Theme.grid(100)
                                            visible: !lifersSpeciesRow.heading && lifersSpeciesRow.scientific !== "" && lifersSpeciesRow.status === "" && lifersSpeciesRow.iucn === ""
                                            kind: "caption"
                                            font.italic: true
                                            elide: Text.ElideRight
                                            text: lifersSpeciesRow.scientific
                                        }
                                        Badge {
                                            visible: lifersSpeciesRow.iucn !== ""
                                            text: lifersSpeciesRow.iucn
                                            tone: Theme.negative
                                        }
                                        Badge {
                                            visible: lifersSpeciesRow.status !== ""
                                            text: lifersSpeciesRow.status
                                            neutral: lifersSpeciesRow.tone === "neutral"
                                            tone: lifersSpeciesRow.tone === "warning" ? Theme.warning : Theme.info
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
    YearsSpreadsheetDialog { id: yearsSpreadsheetDialog }
}
