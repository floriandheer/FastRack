import QtQuick

// A progress bar.
Item {
    id: item
    property var w
    property real part: 0
    property bool moving: false
    Rectangle {
        id: track
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
        height: 6; radius: 3; clip: true
        color: Theme.button
        Rectangle {
            id: fill
            height: parent.height; radius: 3; color: Theme.accent
            width: item.moving ? track.width / 4 : track.width * item.part
            Behavior on width { enabled: !item.moving; NumberAnimation { duration: 120 } }
            NumberAnimation on x { running: item.moving && item.visible; from: -track.width / 4; to: track.width; duration: 1400; loops: Animation.Infinite; onStopped: fill.x = 0 }
        }
    }
}
