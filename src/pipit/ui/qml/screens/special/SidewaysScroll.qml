// Holds a report whose panes can't get narrower than the window leaves it (#143). It fills the
// space there is; when that's less than `neededWidth`, it scrolls sideways, by the scroll bar
// under it, a sideways wheel or touchpad, or Tab, which brings what it reaches into view.
// Dragging the content doesn't scroll it: a drag belongs to the panes' handles and maps.
import QtQuick
import QtQuick.Controls.Basic as B
import Pipit

Item {
    id: root
    property real neededWidth: 0
    default property alias content: holder.data
    readonly property bool scrolls: view.contentWidth > view.width

    // Scroll as little as shows all of `item`, or its left edge (and the pane's padding beside
    // it, if that's in view) when it's wider than the view
    function show(item) {
        const left = item.mapToItem(holder, 0, 0).x
        if (item.width > view.width && left >= view.contentX && left <= view.contentX + Theme.cardPadH) return
        const x = Math.min(left, Math.max(view.contentX, left + item.width - view.width))
        view.contentX = Math.max(0, Math.min(x, view.contentWidth - view.width))
    }
    // Show the pane `item` is in, then `item` itself, if the pane is too wide to fit
    function reveal(item) {
        for (let above = item; above; above = above.parent) {
            if (above.sidewaysPane === true) show(above)
            if (above === holder) { show(item); return }
        }
    }

    // A click doesn't scroll: what's clicked mustn't move under the pointer. Lists don't say
    // why they got the focus, so whoever moves it to one by key calls reveal().
    readonly property Item focusItem: Window.activeFocusItem
    onFocusItemChanged: {
        const item = focusItem
        if (item && item.focusReason !== undefined && item.focusReason !== Qt.MouseFocusReason) reveal(item)
    }

    Flickable {
        id: view
        objectName: "sidewaysView"
        anchors.fill: parent
        contentWidth: Math.max(width, root.neededWidth)
        contentHeight: height
        clip: root.scrolls
        interactive: false
        boundsBehavior: Flickable.StopAtBounds
        onWidthChanged: {
            contentX = Math.max(0, Math.min(contentX, contentWidth - width))
            if (root.focusItem) root.reveal(root.focusItem)
        }
        B.ScrollBar.horizontal: B.ScrollBar {
            objectName: "sidewaysBar"
            policy: root.scrolls ? B.ScrollBar.AlwaysOn : B.ScrollBar.AlwaysOff
            parent: root
            y: root.height + (Theme.windowPad - height) / 2  // in the window's padding
            width: root.width
        }
        Item {
            id: holder
            width: view.contentWidth
            height: view.height
        }
    }
    WheelHandler {
        enabled: root.scrolls
        orientation: Qt.Horizontal
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        target: null
        onWheel: event => {
            const by = event.pixelDelta.x !== 0 ? event.pixelDelta.x : event.angleDelta.x / 2
            view.contentX = Math.max(0, Math.min(view.contentX - by, view.contentWidth - view.width))
        }
    }
}
