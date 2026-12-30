import QtQuick
import QtQuick.Controls

// The panel on the right: a scrolling column whose buttons the keyboard can walk through. `foot` stays in view under it.
// At its right edge a narrow strip that folds it, which stays where it is, also when the panel is folded.
Rectangle {
    id: panel
    default property alias content: column.data
    property alias foot: under.data
    property int footHeight: 0
    property bool open: true
    property bool active: false
    property int panelWidth: 330
    property bool roomy: true               // false: the page has no room for it, open or not
    readonly property int foldWidth: roomy ? 18 : 0
    signal foldAsked()
    signal hinted(string text)
    property var cursor: null
    color: Theme.raised
    implicitWidth: open && roomy ? panelWidth : foldWidth
    onActiveChanged: active ? place(items()[0]) : place(null)

    function items() {
        const found = []
        const walk = item => {
            for (const child of item.children) {
                if (!child.visible) continue
                if (child.navigable === true && child.enabledLook) {
                    const at = child.mapToItem(column, 0, 0)
                    found.push({item: child, x: at.x, y: at.y})
                } else walk(child)
            }
        }
        walk(column)
        return found.sort((a, b) => Math.abs(a.y - b.y) > 8 ? a.y - b.y : a.x - b.x)
    }
    function place(entry) {
        if (cursor) cursor.focused = false
        cursor = entry ? entry.item : null
        if (!cursor) return
        cursor.focused = true
        const top = entry.y + column.y
        if (top < flick.contentY + 10) flick.contentY = Math.max(0, top - 30)
        else if (top + cursor.height > flick.contentY + flick.height - 10)
            flick.contentY = Math.min(flick.contentHeight - flick.height, top + cursor.height - flick.height + 30)
    }
    function move(dx, dy) {
        const all = items()
        const at = all.findIndex(e => e.item === cursor)
        if (at < 0) { place(all[0]); return }
        const here = all[at], sameRow = e => Math.abs(e.y - here.y) <= 8
        if (dx) {
            const next = all[at + dx]
            if (next && sameRow(next)) place(next)
            return
        }
        const rest = dy > 0 ? all.slice(at).filter(e => !sameRow(e)) : all.slice(0, at).filter(e => !sameRow(e)).reverse()
        if (!rest.length) return
        const row = rest.filter(e => Math.abs(e.y - rest[0].y) <= 8)
        place(row.reduce((a, b) => Math.abs(a.x - here.x) <= Math.abs(b.x - here.x) ? a : b))
    }
    function press(right) { if (cursor) right ? cursor.rightClicked() : cursor.clicked() }
    // Its buttons are rebuilt when the project changes: put the cursor back on the panel.
    function repair() { if (active) Qt.callLater(() => { if (panel.active && !items().some(e => e.item === cursor)) { cursor = null; place(items()[0]) } }) }

    // It gets its width in one step, so the page beside it lays itself out once. What is on it slides in and out.
    Rectangle {
        id: sheet
        property real shift: panel.open && panel.roomy ? 0 : panel.panelWidth - 18
        Behavior on shift { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        x: panel.width - panel.panelWidth + shift
        width: panel.panelWidth; height: parent.height
        visible: panel.open || shift < width - 18
        color: panel.color
        Rectangle { z: 2; width: 3; height: parent.height; color: Theme.accent; visible: panel.active }
        Flickable {
            id: flick
            width: panel.panelWidth - 18; height: parent.height - under.height
            clip: true
            contentHeight: column.height + 40
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            Column { id: column; x: 12; y: 18; width: panel.panelWidth - 36; spacing: 10 }
        }
        Rectangle { visible: under.visible; y: under.y; width: panel.panelWidth - 18; height: 1; color: Theme.line }
        Item { id: under; visible: panel.footHeight > 0; y: parent.height - height; width: panel.panelWidth - 18; height: panel.footHeight }
    }
    Rectangle {
        objectName: "foldPanel"
        z: 3
        anchors.right: parent.right
        width: panel.foldWidth; height: parent.height
        visible: panel.roomy
        color: foldArea.containsMouse ? Theme.hover : panel.color
        // Level with the heading of the panel.
        Text { objectName: "foldPanelArrow"; anchors.horizontalCenter: parent.horizontalCenter; y: 24 - height / 2; text: panel.open ? "\u203a" : "\u2039"
               color: foldArea.containsMouse ? Theme.accent : Theme.muted; font { pixelSize: 18; bold: true } }
        MouseArea { id: foldArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: panel.hinted((panel.open ? "Fold away" : "Show") + " this panel  \u00b7  E"); onExited: panel.hinted(""); onClicked: panel.foldAsked() }
    }
}
