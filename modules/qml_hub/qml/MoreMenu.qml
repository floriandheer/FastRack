import QtQuick
import QtQuick.Controls

// Everything you can do with what is selected: the More button, a right-click and Shift+Enter open it. rows: see panel.py.
Popup {
    id: menu
    property var rows: []
    property int at: 0
    signal chosen(string command, bool other)
    signal hinted(string text)
    signal closedAgain()
    // The same rows come again whenever something else in the panel changes: then nothing is drawn anew.
    function fill(next) {
        if (JSON.stringify(next) === JSON.stringify(rows)) return
        const now = rows[at] ? rows[at].command : ""
        rows = next
        at = Math.max(0, next.findIndex(r => r.command === now))
    }
    function step(d) { if (rows.length) at = (at + d + rows.length) % rows.length }
    function press(i, other) { const row = rows[i]; if (!row) return; close(); chosen(row.command, other && row.other !== "") }
    function openAt(px, py) { at = 0; x = px; y = py; open() }
    onAtChanged: list.positionViewAtIndex(at, ListView.Contain)

    objectName: "moreMenu"
    width: 270; height: Math.min(list.contentHeight + 12, parent ? parent.Window.height - 20 : 600)
    margins: 8; padding: 6
    focus: true
    onClosed: { hinted(""); closedAgain() }
    background: Rectangle { color: Theme.card; radius: 8; border.color: Theme.line }
    contentItem: ListView {
        id: list
        focus: true
        clip: true
        model: menu.rows
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        Keys.onUpPressed: menu.step(-1)
        Keys.onDownPressed: menu.step(1)
        Keys.onPressed: e => {
            if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) { menu.press(menu.at, !!(e.modifiers & Qt.ShiftModifier)); e.accepted = true }
        }
        delegate: Item {
            id: row
            required property var modelData
            required property int index
            readonly property bool apart: modelData.apart && index > 0
            objectName: "more-" + modelData.command
            width: ListView.view.width; height: apart ? 39 : 30
            Rectangle { visible: row.apart; y: 4; width: parent.width; height: 1; color: Theme.line }
            Rectangle {
                anchors { fill: parent; topMargin: row.apart ? 9 : 0 }
                radius: 5; color: menu.at === row.index ? Theme.picked : "transparent"
                Glyph { x: 9; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.icon; color: Theme.muted; size: 13 }
                Text { x: 36; width: parent.width - 44; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText
                       text: row.modelData.text; color: Theme.fg; font.pixelSize: 13 }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onEntered: { menu.at = row.index; menu.hinted(row.modelData.hint + (row.modelData.other ? "  \u00b7  Right-click: " + row.modelData.other : "")) }
                    onExited: menu.hinted("")
                    onClicked: m => menu.press(row.index, m.button === Qt.RightButton)
                }
            }
        }
    }
}
