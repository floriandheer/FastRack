import QtQuick

// A few places that belong together, as one switch: Overview and Sandbox at the top of the sidebar, Business and the Data Manager at the bottom.
Rectangle {
    id: bar
    property var tiles: []
    property string chosen                      // the key of the one that is on
    property bool low: false
    signal pressed(string key, bool right)
    signal hinted(var tile)                     // null: the mouse left
    height: low ? 38 : 46; radius: 8
    color: Theme.raised
    border { width: 1; color: Theme.line }
    Row {
        anchors { fill: parent; margins: 4 }
        spacing: 4
        Repeater {
            id: all
            model: bar.tiles
            Rectangle {
                id: tile
                required property var modelData
                readonly property bool on: bar.chosen === modelData.key
                objectName: "tile_" + modelData.key
                width: (parent.width - 4 * (all.count - 1)) / all.count; height: parent.height; radius: 5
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
                    onEntered: bar.hinted(tile.modelData)
                    onExited: bar.hinted(null)
                    onClicked: m => { bar.pressed(tile.modelData.key, m.button === Qt.RightButton); if (m.button === Qt.LeftButton && containsMouse) bar.hinted(tile.modelData) }
                }
            }
        }
    }
}
