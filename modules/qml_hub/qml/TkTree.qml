import QtQuick
import QtQuick.Controls

FocusScope {
    id: item
    property var w
    property color fill
    property int ring: 0
    property color ringColor
    property bool hand: false
    property var rows
    property var columns: []
    property bool heads: true
    property bool tree: true
    property int shownRow: -1
    onShownRowChanged: if (shownRow >= 0) list.positionViewAtIndex(shownRow, ListView.Contain)
    activeFocusOnTab: true

    // Tk's column widths: what is left over goes to the columns that stretch.
    readonly property var widths: {
        const all = columns, room = width - 12
        const total = all.reduce((s, c) => s + c.width, 0)
        const grow = all.filter(c => c.stretch).reduce((s, c) => s + c.width, 0)
        return all.map(c => c.stretch && grow ? Math.max(c.least, c.width + (room - total) * c.width / grow) : c.width)
    }

    Keys.onPressed: event => {
        const page = Math.max(1, Math.floor(list.height / 27) - 1), shift = !!(event.modifiers & Qt.ShiftModifier)
        const step = ({[Qt.Key_Up]: -1, [Qt.Key_Down]: 1, [Qt.Key_PageUp]: -page, [Qt.Key_PageDown]: page, [Qt.Key_Home]: -1e6, [Qt.Key_End]: 1e6})[event.key]
        event.accepted = true
        if (step) w.rowMove(step, shift)
        else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) { if (!w.key("Return")) w.rowOpen(selectedRow()) }
        else if (event.key === Qt.Key_Delete) event.accepted = w.key("Delete")
        else event.accepted = w.pressed(event.key, event.modifiers)
    }
    Keys.onReleased: event => { w.released(event.key, event.isAutoRepeat); event.accepted = false }
    function columnAt(x) {
        let right = 5
        for (let i = 0; i < widths.length; i++) { right += widths[i]; if (x < right) return i }
        return widths.length - 1
    }
    function selectedRow() {
        for (let i = 0; i < list.count; i++) if (rows.get(i).sel) return i
        return -1
    }

    Rectangle { anchors.fill: parent; color: Theme.field; radius: 5; border.color: item.activeFocus ? Theme.accent : Theme.line }
    Row {
        id: header
        x: 6; height: visible ? 28 : 0; visible: item.heads
        Repeater {
            model: item.columns
            Item {
                id: head
                required property var modelData
                required property int index
                width: item.widths[index] ?? 0; height: 28
                Text { anchors { fill: parent; leftMargin: 6; rightMargin: 6 } text: head.modelData.text; color: Theme.muted; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
                       horizontalAlignment: item.side(head.modelData.side); font { pixelSize: 12; bold: true } }
                MouseArea { anchors.fill: parent; enabled: head.modelData.sorts; cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor; onClicked: item.w.header(head.index) }
            }
        }
    }
    Rectangle { y: header.height; width: parent.width; height: 1; color: Theme.line; visible: item.heads }
    function side(name) { return ({right: Text.AlignRight, center: Text.AlignHCenter})[name] ?? Text.AlignLeft }

    ListView {
        id: list
        anchors { fill: parent; topMargin: header.height + 1; bottomMargin: 1; leftMargin: 1; rightMargin: 1 }
        clip: true
        model: item.rows
        reuseItems: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        delegate: Rectangle {
            id: row
            required property int index
            required property int depth
            required property var cells
            required property color ink
            required property bool strong
            required property bool slanted
            required property bool sel
            required property bool branch
            required property bool opened
            width: ListView.view.width; height: 27
            color: sel ? Theme.picked : area.containsMouse ? Theme.light ? Theme.hover : Theme.raised : "transparent"
            MouseArea {
                id: area
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onPressed: mouse => {
                    item.forceActiveFocus()
                    if (mouse.button === Qt.RightButton) item.w.rowMenu(row.index)
                    else item.w.row(row.index, !!(mouse.modifiers & Qt.ControlModifier), !!(mouse.modifiers & Qt.ShiftModifier), item.columnAt(mouse.x))
                }
                onDoubleClicked: mouse => { if (mouse.button === Qt.LeftButton) item.w.rowOpen(row.index, item.columnAt(mouse.x)) }
            }
            Row {
                x: 5
                Repeater {
                    model: row.cells
                    Item {
                        id: cell
                        required property string modelData
                        required property int index
                        readonly property int indent: item.tree && index === 0 ? row.depth * 16 + 16 : 0
                        readonly property real room: {      // a long text runs on over the empty cells after it
                            let w = width
                            for (let i = index + 1; i < row.cells.length && !row.cells[i]; i++) w += item.widths[i] ?? 0
                            return w
                        }
                        width: item.widths[index] ?? 0; height: 27
                        Text { x: cell.indent - 12; anchors.verticalCenter: parent.verticalCenter; visible: item.tree && cell.index === 0 && row.branch
                               text: row.opened ? "\u25be" : "\u25b8"; color: Theme.muted; font.pixelSize: 13
                               MouseArea { anchors { fill: parent; margins: -6 } onClicked: item.w.rowToggle(row.index) } }
                        Text { readonly property bool runs: implicitWidth > cell.width - x - 6 && cell.room > cell.width
                               x: 6 + cell.indent; width: (runs ? cell.room : cell.width) - x - 6; height: 27
                               text: cell.modelData.replace(/\n/g, " "); textFormat: Text.PlainText; color: Theme.ink(row.ink); elide: Text.ElideRight
                               verticalAlignment: Text.AlignVCenter; horizontalAlignment: runs ? Text.AlignLeft : item.side((item.columns[cell.index] || {}).side)
                               font { pixelSize: 13; bold: row.strong; italic: row.slanted } }
                    }
                }
            }
        }
    }
}
