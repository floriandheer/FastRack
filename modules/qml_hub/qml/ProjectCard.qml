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
    property var nameOf: picture => ""      // the name of its large picture at that size (ProjectsPage)
    property var ready: name => false   // whether a picture is there already (tracker.coverReady)
    signal clicked(var mouse)
    signal opened()
    signal moreAsked(point at)

    // From where it was (dx, dy away and that much larger) to its place. A card that wasn't in view fades in.
    property real away: 0
    property real dx: 0
    property real dy: 0
    property real grown: 1
    property bool fresh
    readonly property real shownScale: 1 + (grown - 1) * away
    transform: [Scale { xScale: card.shownScale; yScale: card.shownScale }, Translate { x: card.dx * card.away; y: card.dy * card.away }]
    opacity: fresh ? 1 - away : 1
    NumberAnimation { id: glide; target: card; property: "away"; from: 1; to: 0; duration: 200; easing.type: Easing.OutCubic }
    function glideFrom(x, y, scale) { fresh = false; dx = x; dy = y; grown = scale; away = 1; glide.restart() }
    function fadeIn() { fresh = true; dx = 0; dy = 0; grown = 1; away = 1; glide.restart() }
    function settle() { glide.stop(); away = 0 }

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
                readonly property int wide: Math.ceil(44 * card.unit / 40) * 80
                readonly property string made: !card.p.picture ? "" : card.cover ? card.nameOf(card.p.picture) : wide + "x" + wide + "/" + Math.round(8 * wide / picture.width) + "/" + card.p.picture
                anchors.fill: parent
                mipmap: true
                // One that is there already shows at once, without a frame with the icon in its place.
                function load() { asynchronous = !card.ready(made); source = made ? "image://cover/" + made : "" }
                onMadeChanged: load()
                Component.onCompleted: load()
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
