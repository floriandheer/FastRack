import QtQuick

// The bottom of the sidebar, on every page (dock.py): two buttons that are one switch, and the list of the chosen one above them.
Item {
    id: dock
    required property var hub
    required property real room                 // the height of the whole sidebar: the tiles need some of it too
    property int current: -1
    readonly property var source: hub.dock
    readonly property bool low: room < 660
    signal picked(int index)
    objectName: "dock"
    visible: source.tiles.length > 0
    width: 268
    height: visible ? list.height + 8 + buttons.height : 0

    PlacesBox {
        id: list
        objectName: "dockList"
        title: dock.source.title; rows: dock.source.rows; active: dock.source.active; current: dock.current
        rowHeight: dock.low ? 30 : 38
        height: Math.min(full, Math.max(92, dock.room * 0.55 - buttons.height - 8))
        onHinted: text => dock.hub.set_hint(text)
        onPicked: index => { dock.picked(index); dock.source.open(index, false) }
    }
    Rectangle {
        id: buttons
        y: list.height + 8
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
                        onEntered: dock.hub.set_hint("Show its list here. " + tile.modelData.shortcut + " opens it")
                        onExited: dock.hub.set_hint("")
                        onClicked: m => { dock.source.choose(tile.modelData.key); if (m.button === Qt.RightButton) dock.source.openSettings(tile.modelData.key) }
                    }
                }
            }
        }
    }
}
