import QtQuick

// The sections of Business, under the tiles in the hub's sidebar, or at the left of its own window.
Rectangle {
    id: box
    required property var business
    objectName: "businessPlaces"
    width: 268; height: rows.y + rows.height + 8
    radius: 8
    color: Theme.raised
    border { width: 1; color: Theme.line }
    Heading { x: 12; y: 10; text: "BUSINESS"; topPadding: 0 }
    Column {
        id: rows
        x: 8; y: 32; width: parent.width - 16
        Repeater {
            model: box.business.places
            Rectangle {
                id: place
                required property var modelData
                readonly property bool on: box.business.active === modelData.key
                objectName: "place-" + modelData.key
                width: rows.width; height: 38; radius: 5
                color: on ? Theme.picked : area.containsMouse ? Theme.hover : "transparent"
                Glyph { x: 8; anchors.verticalCenter: parent.verticalCenter; text: place.modelData.icon; color: place.on ? Theme.accent : Theme.muted; size: 16 }
                Text { x: 38; width: parent.width - 84; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; text: place.modelData.name; color: Theme.fg; font.pixelSize: 13 }
                Text { visible: place.modelData.count > 0; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                       text: "\u25cf " + place.modelData.count; color: Theme.warning; font { pixelSize: 12; bold: true } }
                MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: box.business.open(place.modelData.key) }
            }
        }
    }
}
