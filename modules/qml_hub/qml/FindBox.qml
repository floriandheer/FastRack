import QtQuick
import QtQuick.Controls

// Ctrl+K: one box to find and start anything (finder.py). A few letters and Enter; nothing typed yet, it has the last jobs.
Popup {
    id: box
    required property var hub
    readonly property var finder: hub.finder
    signal chosen(string panel)         // something was started; panel: where the keys go on, "" for where they were

    function take(row, other) {
        if (row < 0 || row >= list.count) return
        close()                         // first, so that a question or a form gets the keys
        Qt.callLater(() => box.chosen(finder.run(row, other)))
    }
    function step(by) { list.currentIndex = Math.max(0, Math.min(list.count - 1, list.currentIndex + by)); list.positionViewAtIndex(list.currentIndex, ListView.Contain) }

    objectName: "findBox"
    parent: Overlay.overlay
    x: parent ? Math.round((parent.width - width) / 2) : 0; y: 56
    width: Math.min(720, parent ? parent.width - 40 : 720)
    padding: 10
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { color: Theme.card; radius: 8; border.color: Theme.line }
    onAboutToShow: { field.text = ""; finder.start(); list.currentIndex = 0; list.positionViewAtBeginning() }
    onOpened: field.forceActiveFocus()

    contentItem: Column {
        spacing: 8
        Field {
            id: field
            objectName: "find"
            width: parent.width; height: 38
            font.pixelSize: 15
            placeholderText: "A project, tool, folder or setting"
            onTextEdited: { box.finder.search(text); list.currentIndex = 0; list.positionViewAtBeginning() }
            Keys.onPressed: event => {
                event.accepted = true
                switch (event.key) {
                    case Qt.Key_Down: box.step(1); break
                    case Qt.Key_Up: box.step(-1); break
                    case Qt.Key_PageDown: box.step(8); break
                    case Qt.Key_PageUp: box.step(-8); break
                    case Qt.Key_Tab: case Qt.Key_Backtab: break
                    case Qt.Key_Return: case Qt.Key_Enter: box.take(list.currentIndex, !!(event.modifiers & Qt.ShiftModifier)); break
                    default: event.accepted = false
                }
            }
        }
        ListView {
            id: list
            objectName: "found"
            readonly property var here: count && currentIndex >= 0 ? model.get(currentIndex) : null
            width: parent.width
            height: Math.min(count * 36 + Math.max(0, box.finder.headings * 28 - 4), box.parent ? Math.min(11 * 36, box.parent.height - 220) : 396)
            clip: true
            model: box.finder.rows
            boundsBehavior: Flickable.StopAtBounds
            highlightMoveDuration: 0
            ScrollBar.vertical: ScrollBar {}
            delegate: Item {
                id: row
                required property int index
                required property string name
                required property string about
                required property string icon
                required property color tint
                required property string kind
                required property string heading
                width: ListView.view.width; height: heading ? (index ? 64 : 60) : 36
                Heading { visible: !!row.heading; x: 10; y: row.index ? 9 : 4; width: parent.width - 20; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.heading; topPadding: 0 }
                Rectangle {
                    objectName: "foundRow"
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                    height: 36; radius: 5
                    color: row.ListView.isCurrentItem ? Theme.picked : "transparent"
                    Glyph { id: mark; x: 10; anchors.verticalCenter: parent.verticalCenter; text: row.icon; color: Theme.tint(row.tint); size: 16 }
                    Text { id: title; x: 42; anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, kind.x - 60)
                           elide: Text.ElideRight; textFormat: Text.PlainText; text: row.name; color: Theme.fg; font.pixelSize: 14 }
                    Text { anchors { left: title.right; leftMargin: 10; right: kind.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                           elide: Text.ElideRight; textFormat: Text.PlainText; text: row.about; color: Theme.muted; font.pixelSize: 12 }
                    Text { id: kind; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                           textFormat: Text.PlainText; text: row.kind; color: Theme.dim; font.pixelSize: 12 }
                    MouseArea {
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        property point last: Qt.point(-1, -1)
                        // Only when the mouse moves: not when the list changes under it.
                        onPositionChanged: m => { const at = mapToGlobal(m.x, m.y); if (last.x >= 0 && (at.x !== last.x || at.y !== last.y)) list.currentIndex = row.index; last = at }
                        onExited: last = Qt.point(-1, -1)
                        onClicked: m => box.take(row.index, m.button === Qt.RightButton)
                    }
                }
            }
        }
        Text { visible: list.count === 0; x: 10; text: "Nothing found"; color: Theme.muted; font.pixelSize: 13 }
        Item {
            width: parent.width; height: 20
            Text { id: keys; anchors { right: parent.right; rightMargin: 10 } text: list.here ? Theme.keys(list.here.keys) : ""; color: Theme.muted; font.pixelSize: 12 }
            Text { anchors { left: parent.left; leftMargin: 10; right: keys.left; rightMargin: 16 }
                   elide: Text.ElideRight; textFormat: Text.PlainText; text: list.here ? Theme.keys(list.here.text) : ""; color: Theme.dim; font.pixelSize: 12 }
        }
    }
}
