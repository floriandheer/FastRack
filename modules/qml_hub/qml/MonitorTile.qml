import QtQuick

// One thing of a few that a tool works on, such as a monitor: its name, its file and how it is.
Rectangle {
    id: tile
    required property var tile_
    property bool enabledLook: true
    signal clicked()
    objectName: "toolTile-" + tile_.key
    implicitHeight: 72; radius: 8
    opacity: enabledLook ? 1 : 0.5
    color: tile_.on ? Theme.picked : area.containsMouse ? Theme.hover : Theme.card
    border.color: tile_.on ? Theme.accent : Theme.line
    Column {
        anchors { left: parent.left; right: parent.right; leftMargin: 14; rightMargin: 12; verticalCenter: parent.verticalCenter }
        spacing: 3
        Item {
            width: parent.width; height: called.height
            Text { id: called; width: Math.min(implicitWidth, parent.width); elide: Text.ElideRight; textFormat: Text.PlainText; text: tile.tile_.name; color: Theme.fg; font { pixelSize: 13; weight: Font.DemiBold } }
            Text { anchors { left: called.right; leftMargin: 10; right: parent.right; baseline: called.baseline } elide: Text.ElideRight; textFormat: Text.PlainText; text: tile.tile_.about; color: Theme.muted; font.pixelSize: 12 }
        }
        Text { width: parent.width; visible: text !== ""; elide: Text.ElideMiddle; textFormat: Text.PlainText; text: tile.tile_.file; color: Theme.muted; font.pixelSize: 12 }
        Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: tile.tile_.says
               color: ({good: Theme.good, error: Theme.error, warning: Theme.warning})[tile.tile_.tone] || Theme.muted; font.pixelSize: 12 }
    }
    MouseArea { id: area; anchors.fill: parent; enabled: tile.enabledLook; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tile.clicked() }
}
