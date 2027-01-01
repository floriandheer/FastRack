import QtQuick

// A list of places to go to: the pages and tools of Business or the Data Manager. A group of tools is a row that folds open, and a row can have a heading above it. It scrolls when it gets less height than it needs.
Rectangle {
    id: box
    required property string title
    required property var rows
    required property string active
    property int current: -1                    // the row the keyboard is at
    property int rowHeight: 38
    property bool bare                          // in the sidebar, which has the title: only the rows
    readonly property int headHeight: 36
    readonly property int full: list.y + topOf(rows.length) + list.x
    signal picked(int index)
    signal hinted(string text)
    width: 268; height: full
    radius: 8
    color: bare ? "transparent" : Theme.raised
    border { width: bare ? 0 : 1; color: Theme.line }
    function topOf(index) { return index * rowHeight + rows.slice(0, index).filter(r => r.heading).length * headHeight }
    function reveal() { if (current >= 0) list.contentY = Math.max(0, Math.min(list.contentHeight - list.height, Math.max(topOf(current + 1) - list.height, Math.min(list.contentY, topOf(current))))) }
    // A group that folds open: its tools come into view, as far as there is room.
    property var unfolded: []
    onRowsChanged: {
        const open = rows.filter(r => r.open).map(r => r.name), more = open.filter(name => !unfolded.includes(name))
        unfolded = open
        if (more.length === 1) Qt.callLater(unfold, more[0])
    }
    function unfold(group) {
        const at = rows.findIndex(r => r.key === "group-" + group), inside = rows.filter(r => r.group === group).length
        if (inside) list.contentY = Math.max(list.contentY, Math.min(topOf(at), topOf(at + inside + 1) - list.height))
    }
    onCurrentChanged: reveal()
    onHeightChanged: reveal()
    Heading { visible: !box.bare; x: 12; y: 10; text: box.title; topPadding: 0 }
    Flickable {
        id: list
        x: box.bare ? 0 : 8; y: box.bare ? 0 : 32; width: parent.width - 2 * x; height: box.height - y - x
        contentHeight: box.topOf(box.rows.length)
        clip: contentHeight > height
        interactive: clip
        boundsBehavior: Flickable.StopAtBounds
        Column {
            width: parent.width
            Repeater {
                model: box.rows
                Column {
                    id: place
                    required property var modelData
                    required property int index
                    readonly property bool on: box.active === modelData.key
                    readonly property bool here: box.current === index
                    readonly property bool isGroup: modelData.key.startsWith("group-")
                    readonly property int inset: modelData.group ? 20 : 0
                    Text { visible: text !== ""; x: 8; height: box.headHeight; verticalAlignment: Text.AlignBottom; bottomPadding: 6; text: place.modelData.heading || ""; color: Theme.muted; font { pixelSize: 11; bold: true } }
                    Rectangle {
                        objectName: "place-" + place.modelData.key
                        readonly property bool on: place.on
                        readonly property bool here: place.here
                        width: list.width; height: box.rowHeight; radius: 5
                        color: on ? Theme.picked : here || area.containsMouse ? Theme.hover : "transparent"
                        border { width: place.here ? 2 : 0; color: Theme.accent }
                        Glyph { x: 8 + place.inset; anchors.verticalCenter: parent.verticalCenter; text: place.modelData.icon; color: place.on ? Theme.accent : Theme.muted; size: 16 }
                        Text { x: 38 + place.inset; width: parent.width - 84 - place.inset; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; text: place.modelData.name; color: Theme.fg; font.pixelSize: 13 }
                        Text { visible: place.modelData.count > 0; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                               text: "\u25cf " + place.modelData.count; color: Theme.warning; font { pixelSize: 12; bold: true } }
                        Text { visible: place.isGroup; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                               text: place.modelData.open ? "\u25be" : "\u25b8"; color: Theme.muted; font.pixelSize: 13 }
                        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onEntered: box.hinted(place.modelData.hint || ""); onExited: box.hinted(""); onClicked: box.picked(place.index) }
                    }
                }
            }
        }
    }
}
