import QtQuick

// One project in the grid, the same for every category: its picture or icon, name, and what cards.py says about it.
// With `cover` the picture is on top, and large.
Rectangle {
    id: card
    required property var project       // undefined: an empty place at the end of a line
    readonly property var p: project || {pid: "", name: "", note: "", day: "", icon: "", color: Theme.none, picture: "", archived: false, starred: false}
    property bool chosen
    property bool cover
    property real unit: 1
    signal clicked(var mouse)
    signal opened()
    signal moreAsked(point at)

    visible: !!project
    radius: 8
    color: cover ? "transparent" : chosen ? Theme.picked : area.containsMouse ? Theme.hover : Theme.raised
    border { width: chosen && !cover ? 2 : 0; color: Theme.accent }

    Item {
        anchors.fill: parent
        opacity: card.p.archived ? 0.6 : 1
        Rectangle {
            id: picture
            x: card.cover ? 0 : 11 * card.unit; y: x
            width: card.cover ? card.width : 44 * card.unit; height: card.cover ? Math.round(width * 0.62) : width
            radius: 8
            color: image.status === Image.Ready ? "transparent" : Qt.alpha(card.p.color, 0.15)
            Glyph { visible: image.status !== Image.Ready; anchors.centerIn: parent; text: card.p.icon; color: Theme.tint(card.p.color); size: (card.cover ? 34 : 19) * card.unit }
            Image {
                id: image
                readonly property int wide: Math.ceil(picture.width / 40) * 40      // not made anew for every pixel of a resize
                anchors.fill: parent
                asynchronous: true
                sourceSize: Qt.size(wide, Math.round(wide * (card.cover ? 0.62 : 1)))
                source: card.p.picture ? "image://cover/8/" + card.p.picture : ""
            }
            Rectangle { visible: card.cover && (card.chosen || area.containsMouse); anchors.fill: parent; radius: 8; color: "transparent"
                        border { width: card.chosen ? 3 : 2; color: card.chosen ? Theme.accent : Theme.line } }
        }
        Item {
            x: card.cover ? 0 : 67 * card.unit
            y: card.cover ? picture.height + 6 : (parent.height - height) / 2
            width: parent.width - x - (card.cover ? 0 : 14); height: name.height + 3 + note.height
            Text { id: name; width: parent.width - (star.visible ? 22 : 0); elide: Text.ElideRight; textFormat: Text.PlainText; text: card.p.name; color: Theme.fg; font { pixelSize: 15 * card.unit; weight: Font.DemiBold } }
            Text { id: star; visible: card.p.starred; anchors { right: parent.right; verticalCenter: name.verticalCenter } text: "\u2605"; color: Theme.star; font.pixelSize: 14 * card.unit }
            Text { id: note; anchors.bottom: parent.bottom; width: parent.width - day.width - 12; elide: Text.ElideRight; textFormat: Text.PlainText; text: card.p.note; color: Theme.muted; font.pixelSize: 13 * card.unit }
            Text { id: day; anchors { right: parent.right; bottom: parent.bottom } text: card.p.day; color: Theme.faint; font.pixelSize: 13 * card.unit }
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: m => m.button === Qt.RightButton ? card.moreAsked(mapToItem(null, m.x, m.y)) : card.clicked(m)
        onDoubleClicked: m => { if (m.button === Qt.LeftButton) card.opened() }
    }
}
