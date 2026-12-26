import QtQuick

// The bottom of the sidebar, on every page (dock.py): two buttons that are one switch, and the list of the chosen one above them, unless it is folded away.
Item {
    id: dock
    required property var hub
    required property real room                 // the height of the whole sidebar: the tiles need some of it too
    property real spare: 0                      // what the tiles and the tools leave free of it
    property int current: -1
    readonly property var source: hub.dock
    readonly property bool low: room < 700
    signal picked(int index)
    objectName: "dock"
    visible: source.tiles.length > 0
    width: 268
    height: visible ? buttons.y + buttons.height : 0

    PlacesBox {
        id: list
        objectName: "dockList"
        visible: dock.source.chosen !== ""
        title: dock.source.title; rows: dock.source.rows; active: dock.source.active; current: dock.current
        rowHeight: 30           // low: nine rows of Business leave the tools above them in view
        height: Math.min(full, Math.max(92, Math.max(dock.room * 0.55, dock.spare) - buttons.height - 8))
        onHinted: text => dock.hub.set_hint(text)
        onPicked: index => { dock.picked(index); dock.source.open(index, false) }
    }
    Rectangle {
        id: buttons
        y: list.visible ? list.height + 8 : 0
        width: parent.width; height: dock.low ? 38 : 46; radius: 8
        color: Theme.raised
        border { width: 1; color: Theme.line }
        Row {
            anchors { fill: parent; margins: 4 }
            spacing: 4
            Repeater {
                id: tiles
                model: dock.source.tiles
                Rectangle {
                    id: tile
                    required property var modelData
                    readonly property bool on: dock.source.chosen === modelData.key
                    objectName: "tile_" + modelData.key
                    width: (parent.width - 4 * (tiles.count - 1)) / tiles.count; height: parent.height; radius: 5
                    color: on ? Theme.picked : area.containsMouse ? Theme.hover : "transparent"
                    Row {
                        anchors.centerIn: parent
                        spacing: 7
                        Glyph { id: mark; anchors.verticalCenter: parent.verticalCenter; text: tile.modelData.icon; size: 18; color: tile.on ? Theme.tint(tile.modelData.color) : Theme.muted }
                        Text { anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, tile.width - mark.width - 13); elide: Text.ElideRight
                               text: tile.modelData.name; color: tile.on ? Theme.fg : Theme.muted; font { pixelSize: 13; bold: true } }
                    }
                    MouseArea {
                        id: area
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        function hint() { dock.hub.set_hint(tile.on ? "Fold its list away" : "Shortcut: " + tile.modelData.shortcut) }
                        onEntered: hint()
                        onExited: dock.hub.set_hint("")
                        onClicked: m => { if (m.button === Qt.RightButton) dock.source.openSettings(tile.modelData.key); else { dock.source.press(tile.modelData.key); hint() } }
                    }
                }
            }
        }
    }
}
