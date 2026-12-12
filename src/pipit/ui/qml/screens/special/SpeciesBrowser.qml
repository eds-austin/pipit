// A report's species browser (Scythebill's ReportsBrowserPanel with visits shown): the
// species of the chosen year, day or place (lifers first) and one species' sightings below,
// the visits they were on and, for the timeline, its trips. A visit or trip opens in Enter
// sightings (double-click or Enter). Up/Down choose a species; Esc or Left go back.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit

ColumnLayout {
    id: root
    spacing: Theme.s1
    //: The backend's SpeciesBrowser
    property QtObject browser
    //: Whether something is chosen to browse
    property bool active: false
    property string title: qsTr("Species")
    property string emptyText: ""
    //: Prefix of the inner lists' object names (tests find them by it)
    property string namePrefix: "browser"
    property string tab: "species"
    //: Esc or Left in a list: back to the list the choice was made in
    signal back()
    //: Into the species (the first chosen if none is): false with none to go to
    function focusSpecies() {
        if (speciesList.count === 0) return false
        tab = "species"
        if (browser.speciesIndex < 0) browser.selectSpecies(0)
        speciesList.forceActiveFocus()
        return true
    }
    SectionHeader {
        Layout.fillWidth: true
        Layout.leftMargin: Theme.s4
        Layout.topMargin: Theme.s3
        text: root.title
    }
    PLabel {
        Layout.fillWidth: true
        Layout.leftMargin: Theme.s4
        Layout.rightMargin: Theme.s4
        visible: !root.active
        kind: "caption"
        wrapMode: Text.WordWrap
        text: root.emptyText
    }
    RowLayout {
        Layout.leftMargin: Theme.s4
        Layout.rightMargin: Theme.s4
        visible: root.active
        spacing: Theme.s1
        Repeater {
            model: [
                { key: "species", label: qsTr("Species"), list: speciesList },
                { key: "visits", label: qsTr("Visits"), list: visitList },
                { key: "trips", label: qsTr("Trips"), list: tripList }
            ].filter(tab => tab.key !== "trips" || root.browser.hasTrips)
            PButton {
                required property var modelData
                objectName: root.namePrefix + "Tab_" + modelData.key
                compact: true
                variant: root.tab === modelData.key ? "primary" : "secondary"
                text: modelData.label + " · " + modelData.list.count
                onClicked: root.tab = modelData.key
            }
        }
    }
    ListView {
        id: speciesList
        objectName: root.namePrefix + "Species"
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.tab === "species" && root.active
        clip: true
        model: root.browser.species
        currentIndex: root.browser.speciesIndex
        highlightMoveDuration: 0
        keyNavigationEnabled: false
        boundsBehavior: Flickable.StopAtBounds
        reuseItems: true
        B.ScrollBar.vertical: B.ScrollBar {}
        Keys.onPressed: event => {
            const index = root.browser.speciesIndex
            if (event.key === Qt.Key_Down) root.browser.selectSpecies(Math.min(count - 1, index + 1))
            else if (event.key === Qt.Key_Up) root.browser.selectSpecies(Math.max(0, index - 1))
            else if (event.key === Qt.Key_Escape || event.key === Qt.Key_Left) root.back()
            else return
            event.accepted = true
        }
        delegate: Rectangle {
            id: speciesRow
            required property int index
            required property string name
            required property bool lifer
            required property int sightings
            readonly property bool selected: index === root.browser.speciesIndex
            width: ListView.view.width
            height: Theme.rowHDense
            color: selected ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                 : speciesHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
            Rectangle { visible: speciesRow.selected; width: 2; height: parent.height; color: speciesList.activeFocus ? Theme.accent : Theme.borderStrong }
            HoverHandler { id: speciesHover }
            TapHandler { onTapped: { root.browser.selectSpecies(speciesRow.index); speciesList.forceActiveFocus() } }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.s4
                anchors.rightMargin: Theme.s4
                spacing: Theme.s2
                PLabel { Layout.fillWidth: true; text: speciesRow.name; elide: Text.ElideRight }
                Badge { visible: speciesRow.lifer; text: qsTr("Lifer"); tone: Theme.positive }
                PLabel { kind: "num"; text: speciesRow.sightings; color: Theme.textMuted }
            }
        }
    }
    Rectangle {
        Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border
        visible: speciesList.visible && root.browser.speciesIndex >= 0
    }
    ListView {
        objectName: root.namePrefix + "Sightings"
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(contentHeight, root.height * 0.4)
        visible: speciesList.visible && root.browser.speciesIndex >= 0
        clip: true
        model: root.browser.sightings
        boundsBehavior: Flickable.StopAtBounds
        B.ScrollBar.vertical: B.ScrollBar {}
        delegate: Item {
            id: sightingRow
            required property string date
            required property string time
            required property string place
            required property string count
            required property string details
            width: ListView.view.width
            height: Theme.grid(48)
            ColumnLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.s4
                anchors.rightMargin: Theme.s4
                spacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    PLabel { kind: "num"; text: sightingRow.date + (sightingRow.time !== "" ? "  " + sightingRow.time : "") }
                    Item { Layout.fillWidth: true }
                    PLabel { kind: "num"; text: sightingRow.count !== "" ? sightingRow.count : "x"; color: Theme.textMuted }
                }
                PLabel { Layout.fillWidth: true; kind: "caption"; elide: Text.ElideRight; text: [sightingRow.place, sightingRow.details].filter(p => p !== "").join(" · ") }
            }
        }
    }
    ListView {
        id: visitList
        objectName: root.namePrefix + "Visits"
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.tab === "visits" && root.active
        clip: true
        model: root.browser.visits
        highlightMoveDuration: 0
        boundsBehavior: Flickable.StopAtBounds
        B.ScrollBar.vertical: B.ScrollBar {}
        function open(index) {
            const visit = root.browser.visitKey(index)
            if (visit.placeId && entry.openVisit(visit.placeId, visit.dateRaw, visit.start)) shell.go("enter")
        }
        Keys.onReturnPressed: open(currentIndex)
        Keys.onEnterPressed: open(currentIndex)
        Keys.onEscapePressed: root.back()
        delegate: Rectangle {
            id: visitRow
            required property int index
            required property string date
            required property string start
            required property string place
            required property int species
            readonly property bool current: visitList.activeFocus && index === visitList.currentIndex
            width: ListView.view.width
            height: Theme.grid(48)
            color: current ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                 : visitHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
            Rectangle { visible: visitRow.current; width: 2; height: parent.height; color: Theme.accent }
            HoverHandler { id: visitHover; cursorShape: Qt.PointingHandCursor }
            TapHandler {
                onTapped: { visitList.currentIndex = visitRow.index; visitList.forceActiveFocus() }
                onDoubleTapped: visitList.open(visitRow.index)
            }
            ColumnLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.s4
                anchors.rightMargin: Theme.s4
                spacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    PLabel { kind: "num"; text: visitRow.date + (visitRow.start !== "" ? "  " + visitRow.start : "") }
                    Item { Layout.fillWidth: true }
                    PLabel {
                        kind: "caption"
                        color: Theme.textMuted
                        text: visitRow.species === 1 ? qsTr("1 species") : qsTr("%1 species").arg(visitRow.species)
                    }
                }
                PLabel { Layout.fillWidth: true; kind: "caption"; elide: Text.ElideRight; text: visitRow.place }
            }
        }
    }
    ListView {
        id: tripList
        objectName: root.namePrefix + "Trips"
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.tab === "trips" && root.active
        clip: true
        model: root.browser.trips
        highlightMoveDuration: 0
        boundsBehavior: Flickable.StopAtBounds
        B.ScrollBar.vertical: B.ScrollBar {}
        function open(index) {
            const trip = root.browser.tripId(index)
            if (trip !== "" && entry.openTrip(trip)) shell.go("enter")
        }
        Keys.onReturnPressed: open(currentIndex)
        Keys.onEnterPressed: open(currentIndex)
        Keys.onEscapePressed: root.back()
        delegate: Rectangle {
            id: tripRow
            required property int index
            required property string name
            required property string dates
            readonly property bool current: tripList.activeFocus && index === tripList.currentIndex
            width: ListView.view.width
            height: Theme.grid(48)
            color: current ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface)
                 : tripHover.hovered ? Theme.tint(Theme.text, Theme.hoverAlpha, Theme.surface) : "transparent"
            Rectangle { visible: tripRow.current; width: 2; height: parent.height; color: Theme.accent }
            HoverHandler { id: tripHover; cursorShape: Qt.PointingHandCursor }
            TapHandler {
                onTapped: { tripList.currentIndex = tripRow.index; tripList.forceActiveFocus() }
                onDoubleTapped: tripList.open(tripRow.index)
            }
            ColumnLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.s4
                anchors.rightMargin: Theme.s4
                spacing: 0
                PLabel { Layout.fillWidth: true; elide: Text.ElideRight; text: tripRow.name }
                PLabel { Layout.fillWidth: true; kind: "caption"; color: Theme.textMuted; text: tripRow.dates }
            }
        }
    }
    PLabel {
        Layout.fillWidth: true
        Layout.leftMargin: Theme.s4
        Layout.rightMargin: Theme.s4
        Layout.bottomMargin: Theme.s2
        visible: root.active && root.tab !== "species"
        kind: "caption"
        color: Theme.textFaint
        wrapMode: Text.WordWrap
        text: qsTr("Double-click or press Enter to open it in Enter sightings.")
    }
    // With nothing chosen the lists are hidden: keep the title and empty text at the top
    Item { Layout.fillHeight: true; visible: !root.active }
}
