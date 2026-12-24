// How many PDialogs are open, so the main window can turn off the keys that lead to another
// screen: that screen would take the focus, and the dialog would get no keys, not even Esc.
pragma Singleton
import QtQuick

QtObject {
    property int openCount: 0
    readonly property bool anyOpen: openCount > 0
}
