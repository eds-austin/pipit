// 4px bar: surface3 track, accent (or given tone) fill.
import QtQuick

Rectangle {
    id: root
    property real value: 0      // 0..1
    property color tone: Theme.accent
    // The fill slides to a new value. Turn it off in a list's rows: a ListView reuses a row for
    // another one and a model reset refills the rows, so the slide would start from some other
    // row's value (#69).
    property bool animated: true
    implicitHeight: Theme.progressH
    radius: height / 2
    color: Theme.surface3
    Rectangle {
        width: Math.max(0, Math.min(1, root.value)) * parent.width
        height: parent.height
        radius: parent.radius
        color: root.tone
        Behavior on width { enabled: root.animated; NumberAnimation { duration: 150 } }
    }
}
