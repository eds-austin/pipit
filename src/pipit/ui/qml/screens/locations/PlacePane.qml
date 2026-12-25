// The selected place: what it is, its actions (with their keys), and two tabs, with Left and
// Right between them: its own visits, every date (and start time) with a sighting here, with
// its checklist details when it has some; and the trips here or inside it, saved and inferred.
// In the visits, Space marks one for a trip (marks stay while you choose other places) and
// T makes a trip: from the marked visits, or else converts the current one.
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import Pipit
import "../trips"

ColumnLayout {
    id: root
    readonly property var place: locations.details
    readonly property bool has: place.row !== undefined
    readonly property bool writable: !app.readOnly
    signal addRequested()
    signal editRequested()
    signal moveRequested()
    signal mergeRequested()
    signal deleteRequested()
    signal checklistRequested()
    signal visitChosen(string dateRaw, string start)
    signal tripRequested(int index)  // the visit under the cursor, or -1
    signal pasteRequested()  // onto the chosen trip
    signal back()
    readonly property int currentVisit: visitList.activeFocus ? visitList.currentIndex : -1
    property string tab: "visits"
    readonly property Item tripArea: tripList
    function focusTrips() {
        if (tripList.count === 0) return false
        tab = "trips"
        tripList.focusList()
        return true
    }
    //: A tab, its list with the keys, even if it's empty
    function showTab(key) {
        tab = key
        if (key === "trips") tripList.focusList()
        else if (!focusVisits()) visitList.forceActiveFocus()
    }
    function showVisit(index) {
        visitList.currentIndex = index
        focusVisits()
    }
    function focusVisits() {
        if (visitList.count === 0) return false
        tab = "visits"
        if (visitList.currentIndex < 0) visitList.currentIndex = 0
        visitList.forceActiveFocus()
        return true
    }
    spacing: Theme.s2

    PLabel {
        Layout.fillWidth: true
        kind: "title"
        text: root.has ? root.place.name : qsTr("No location chosen")
        wrapMode: Text.WordWrap
        elide: Text.ElideNone
    }
    PLabel {
        Layout.fillWidth: true
        visible: root.has && root.place.path !== ""
        kind: "caption"
        text: root.has ? root.place.path : ""
        wrapMode: Text.WordWrap
        elide: Text.ElideNone
    }
    Flow {
        Layout.fillWidth: true
        visible: root.has
        spacing: Theme.s1
        Badge { visible: root.has && root.place.kind !== ""; text: root.has ? root.place.kind : ""; neutral: true }
        Badge { visible: root.has && root.place.builtIn; text: qsTr("Built-in"); tone: Theme.info; iconName: "badge-check" }
        Badge { visible: root.has && root.place.code !== ""; text: root.has ? "eBird " + root.place.code : ""; neutral: true }
        Badge { visible: root.has && root.place.private; text: qsTr("Private"); tone: Theme.warning; iconName: "shield-check" }
        Badge { visible: root.has && root.place.hasChecklist; text: qsTr("Own checklist"); tone: Theme.positive; iconName: "check" }
    }

    GridLayout {
        Layout.fillWidth: true
        Layout.topMargin: Theme.s1
        visible: root.has
        columns: 2
        columnSpacing: Theme.s3
        rowSpacing: Theme.s1
        PLabel { kind: "caption"; text: qsTr("Sightings") }
        PLabel { kind: "num"; text: root.has ? Number(root.place.sightings).toLocaleString(Qt.locale("en_US"), "f", 0) : "" }
        PLabel { kind: "caption"; text: qsTr("Coordinates"); visible: root.has && root.place.latitude !== "" }
        PLabel {  // wraps after the comma, or it would widen the whole pane
            Layout.fillWidth: true
            visible: root.has && root.place.latitude !== ""
            kind: "num"
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: root.has ? root.place.latitude + ", " + root.place.longitude : ""
        }
        PLabel { kind: "caption"; text: qsTr("eBird hotspot"); visible: root.has && root.place.hotspot !== "" }
        PLabel { visible: root.has && root.place.hotspot !== ""; kind: "num"; text: root.has ? root.place.hotspot : "" }
    }
    PLabel {
        Layout.fillWidth: true
        visible: root.has && root.place.description !== ""
        text: root.has ? root.place.description : ""
        color: Theme.textMuted
        wrapMode: Text.WordWrap
        elide: Text.ElideNone
        maximumLineCount: 6
    }

    // Actions, each with its key
    ColumnLayout {
        Layout.fillWidth: true
        Layout.topMargin: Theme.s2
        visible: root.has
        spacing: 0
        ActionRow {
            objectName: "editPlaceButton"
            Layout.fillWidth: true
            text: qsTr("Edit")
            iconName: "pencil"
            keys: "F2"
            enabled: root.writable
            onClicked: root.editRequested()
        }
        ActionRow {
            objectName: "addPlaceButton"
            Layout.fillWidth: true
            text: qsTr("New location inside")
            iconName: "plus"
            keys: "Ins"
            enabled: root.writable
            onClicked: root.addRequested()
        }
        ActionRow {
            objectName: "movePlaceButton"
            Layout.fillWidth: true
            text: qsTr("Move into…")
            iconName: "folder-input"
            keys: "Ctrl+M"
            enabled: root.writable && root.has && !root.place.builtIn
            blockedReason: root.has && root.place.builtIn ? qsTr("Built-in locations stay where they are.") : ""
            onClicked: root.moveRequested()
        }
        ActionRow {
            objectName: "mergePlaceButton"
            Layout.fillWidth: true
            text: qsTr("Merge into…")
            iconName: "git-merge"
            keys: "Ctrl+Shift+M"
            enabled: root.writable && root.has && !root.place.builtIn
            blockedReason: root.has && root.place.builtIn ? qsTr("Built-in locations can't be merged away.") : ""
            onClicked: root.mergeRequested()
        }
        ActionRow {
            objectName: "checklistButton"
            Layout.fillWidth: true
            text: root.has && root.place.hasChecklist ? qsTr("Edit its checklist") : qsTr("Start a checklist")
            iconName: "list-tree"
            keys: "Ctrl+L"
            enabled: root.writable && app.taxaReady
            onClicked: root.checklistRequested()
        }
        ActionRow {
            objectName: "deletePlaceButton"
            Layout.fillWidth: true
            text: qsTr("Delete")
            iconName: "trash-2"
            keys: "Del"
            danger: true
            enabled: root.writable && root.has && root.place.deleteBlocked === ""
            blockedReason: root.has ? root.place.deleteBlocked : ""
            onClicked: root.deleteRequested()
        }
    }
    PLabel {
        Layout.fillWidth: true
        visible: root.has && root.place.deleteBlocked !== ""
        kind: "caption"
        text: root.has ? qsTr("Can't delete: %1").arg(root.place.deleteBlocked) : ""
        wrapMode: Text.WordWrap
        elide: Text.ElideNone
    }

    Rectangle { Layout.fillWidth: true; Layout.topMargin: Theme.s2; Layout.preferredHeight: 1; color: Theme.border }
    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.s1
        PButton {
            id: visitsTab
            objectName: "placeTab_visits"
            compact: true
            variant: root.tab === "visits" ? "primary" : "secondary"
            text: qsTr("Visits · %1").arg(visitList.count)
            onClicked: root.showTab("visits")
        }
        PButton {
            id: tripsTab
            objectName: "placeTab_trips"
            compact: true
            variant: root.tab === "trips" ? "primary" : "secondary"
            text: qsTr("Trips · %1").arg(tripList.count)
            onClicked: root.showTab("trips")
        }
        Item { Layout.fillWidth: true }
        KeyHint {
            // Rounded up, as the layout does with each of them
            visible: Math.ceil(visitsTab.implicitWidth) + Math.ceil(tripsTab.implicitWidth)
                     + Math.ceil(implicitWidth) + 3 * Theme.s1 <= root.width
            keys: root.tab === "trips" ? "Ctrl+R" : "Ctrl+E"
            subtle: true
        }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: root.tab === "visits" && (visitList.count > 0 || locations.markedVisits > 0)
        spacing: Theme.s2
        PLabel {
            Layout.fillWidth: true
            kind: "caption"
            color: locations.markedVisits > 0 ? Theme.accent : Theme.textFaint
            text: locations.markedVisits === 0 ? qsTr("Space marks visits for one trip")
                  : locations.markedVisits === 1 ? qsTr("1 visit marked")
                  : qsTr("%1 visits marked").arg(locations.markedVisits)
        }
        PButton {
            visible: locations.markedVisits > 0
            objectName: "clearVisitMarks"
            compact: true
            variant: "ghost"
            text: qsTr("Clear")
            onClicked: locations.clearVisitMarks()
        }
    }
    ActionRow {
        objectName: "tripFromVisits"
        Layout.fillWidth: true
        visible: root.tab === "visits" && (visitList.count > 0 || locations.markedVisits > 0)
        iconName: "route"
        keys: "T"
        enabled: root.writable
        text: locations.markedVisits > 1 ? qsTr("Make a trip of them")
                                         : qsTr("Convert to a trip")
        onClicked: root.tripRequested(visitList.currentIndex)
    }
    PLabel {
        Layout.fillWidth: true
        visible: root.tab === "visits" && visitList.count === 0
        color: Theme.textMuted
        text: qsTr("No visits recorded at this location itself.")
        wrapMode: Text.WordWrap
    }
    ListView {
        id: visitList
        objectName: "visitList"
        visible: root.tab === "visits"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: Theme.s1
        model: locations.visits
        boundsBehavior: Flickable.StopAtBounds
        keyNavigationEnabled: true
        highlightMoveDuration: 0
        B.ScrollBar.vertical: B.ScrollBar {}
        Accessible.name: qsTr("Visits here: Enter opens one for editing, Space marks it for a trip, T makes a trip")
        Keys.onReturnPressed: if (currentItem) currentItem.open()
        Keys.onEnterPressed: if (currentItem) currentItem.open()
        Keys.onEscapePressed: root.back()
        Keys.onRightPressed: root.showTab("trips")
        Keys.onSpacePressed: locations.toggleVisitMark(currentIndex)
        Keys.onPressed: event => {
            if (event.key === Qt.Key_T && event.modifiers === Qt.NoModifier) {
                root.tripRequested(currentIndex)
                event.accepted = true
            }
        }
        Rectangle {  // no visit to show that the list has the keys
            parent: visitList
            anchors.fill: parent
            visible: visitList.activeFocus && visitList.count === 0
            color: "transparent"
            radius: Theme.radiusMd
            border.width: 2
            border.color: Theme.accent
        }
        delegate: Rectangle {
            id: visit
            required property int index
            required property string dateRaw
            function open() { root.visitChosen(visit.dateRaw, visit.start) }
            required property string date
            required property string start
            required property string protocol
            required property string duration
            required property string distance
            required property bool complete
            required property string comments
            required property int sightings
            required property bool hasDetails
            required property bool marked
            width: ListView.view.width
            height: column.implicitHeight + 2 * Theme.s2
            radius: Theme.radiusMd
            readonly property bool current: ListView.isCurrentItem && visitList.activeFocus
            color: current ? Theme.tint(Theme.accent, Theme.selectedAlpha, Theme.surface2)
                 : visit.marked ? Theme.tint(Theme.accent, Theme.rowAlpha, Theme.surface2)
                 : visitHover.hovered ? Theme.surface3 : Theme.surface2
            border.width: current ? 1 : 0
            border.color: Theme.accent
            HoverHandler { id: visitHover }
            TapHandler { onTapped: visit.open() }
            ColumnLayout {
                id: column
                anchors.fill: parent
                anchors.margins: Theme.s2
                anchors.leftMargin: Theme.s3
                anchors.rightMargin: Theme.s3
                spacing: Theme.s1
                //: Room for the Complete badge beside the date; if not, it goes on a line below
                readonly property bool badgeFits:
                    mark.implicitWidth + Math.ceil(when.implicitWidth) + Math.ceil(badge.implicitWidth)
                    + 3 * Theme.s2
                    <= visit.width - 2 * Theme.s3
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s2
                    PIcon {
                        id: mark
                        name: visit.marked ? "square-check" : "square"
                        size: Theme.iconSm
                        color: visit.marked ? Theme.accent : Theme.textFaint
                        TapHandler { onTapped: locations.toggleVisitMark(visit.index) }
                        Accessible.name: visit.marked ? qsTr("Marked for a trip") : qsTr("Not marked")
                    }
                    PLabel { id: when; kind: "num"; text: visit.date + (visit.start !== "" ? "  " + visit.start : "") }
                    Item { Layout.fillWidth: true }
                    Badge {
                        id: badge
                        visible: visit.complete && column.badgeFits
                        text: qsTr("Complete")
                        tone: Theme.positive
                        iconName: "check"
                    }
                }
                Badge {
                    visible: visit.complete && !column.badgeFits
                    text: badge.text
                    tone: badge.tone
                    iconName: badge.iconName
                }
                PLabel {
                    Layout.fillWidth: true
                    kind: "caption"
                    text: [visit.hasDetails ? visit.protocol : qsTr("No checklist details"),
                           visit.duration, visit.distance,
                           visit.sightings === 1 ? qsTr("1 sighting") : qsTr("%1 sightings").arg(visit.sightings)
                          ].filter(part => part !== "").join(" · ")
                }
                PLabel {
                    Layout.fillWidth: true
                    visible: visit.comments !== ""
                    text: visit.comments
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    elide: Text.ElideRight
                    maximumLineCount: 2
                }
            }
        }
    }
    ShownTrips {
        id: tripList
        objectName: "placeTrips"
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.tab === "trips"
        source: locations.trips
        emptyText: qsTr("No trips at this location or inside it.")
        onBack: root.back()
        onPasteRequested: root.pasteRequested()
        onLeftward: root.showTab("visits")
    }
}
