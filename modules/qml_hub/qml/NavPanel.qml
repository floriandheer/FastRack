import QtQuick
import QtQuick.Controls

// The panel on the right: a scrolling column whose buttons the keyboard can walk through. `foot` stays in view under it.
// At its right edge a narrow strip that folds it, which stays where it is, also when the panel is folded.
Item {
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
    implicitWidth: roomy ? (open ? panelWidth : foldWidth) + Theme.gap : 0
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

    // An island beside the page. The panel gets its width in one step, so the page lays itself out once; the island grows and shrinks.
    Rectangle {
        id: island
        objectName: "panelIsland"
        anchors { right: parent.right; rightMargin: Theme.gap; top: parent.top; topMargin: Theme.gap; bottom: parent.bottom; bottomMargin: Theme.gap }
        width: panel.open && panel.roomy ? panel.panelWidth : panel.foldWidth
        Behavior on width { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        radius: Theme.round
        color: Theme.raised
        Item {
            id: sheet
            width: Math.max(0, parent.width - 18); height: parent.height
            clip: true
            visible: panel.open || width > 0
            Rectangle { z: 2; y: Theme.round; width: 3; height: parent.height - 2 * y; radius: 1.5; color: Theme.accent; visible: panel.active }
            Flickable {
                id: flick
                width: panel.panelWidth - 18; height: parent.height - under.height
                clip: true
                contentHeight: column.height + 32
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                Column { id: column; x: 14; y: 14; width: panel.panelWidth - 36; spacing: 10 }
            }
            Rectangle { visible: under.visible; x: 14; y: under.y; width: column.width; height: 1; color: Theme.line }
            Item { id: under; visible: panel.footHeight > 0; y: parent.height - height; width: panel.panelWidth - 18; height: panel.footHeight }
        }
        FoldStrip {
            objectName: "foldPanel"
            anchors.right: parent.right
            height: parent.height
            visible: panel.roomy
            open: panel.open; atLeft: false; what: "this panel  \u00b7  E"
            at: 20                  // level with the heading of the panel
            onHinted: text => panel.hinted(text)
            onClicked: panel.foldAsked()
        }
    }
}
