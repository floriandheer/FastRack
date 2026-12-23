import QtQuick

Rectangle {
    id: item
    property var w
    property color fill
    property int ring: 0
    property color ringColor
    property bool hand: false
    property int corner: 0
    property bool live: false
    color: Theme.surface(fill)
    radius: corner
    clip: true
    border { width: ring; color: Theme.surface(ringColor) }
    MouseArea {
        anchors.fill: parent
        enabled: item.live
        visible: enabled
        hoverEnabled: true
        cursorShape: item.hand ? Qt.PointingHandCursor : Qt.ArrowCursor
        onEntered: item.w.event_("<Enter>")
        onExited: item.w.event_("<Leave>")
        onClicked: mouse => item.w.event_("<Button-1>", mouse.x, mouse.y)
        onDoubleClicked: mouse => item.w.event_("<Double-1>", mouse.x, mouse.y)
    }
}
